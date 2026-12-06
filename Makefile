# netpulse task runner. Run from WSL2/Linux: `make <target>`.
# Recipe lines MUST start with a TAB, not spaces.
#
# No sudo anywhere. sudo resets the environment, so variables loaded from .env
# would never reach containerlab. Since containerlab v0.63, members of the
# clab_admins group can run it directly.

TOPO := lab/netpulse.clab.yml

# Same tag as the prometheus node in $(TOPO): change both together.
PROM_IMAGE := prom/prometheus:v3.16.0
# promtool from that image, with prometheus/ mounted where the node mounts it,
# so rule_files paths in prometheus.yml resolve the same way.
PROMTOOL   := docker run --rm --entrypoint promtool -v $(CURDIR)/prometheus:/etc/prometheus:ro -w /etc/prometheus $(PROM_IMAGE)
# Host paths prometheus/rules/*.yml -> container paths /etc/prometheus/rules/*.yml
PROM_RULES := $(patsubst prometheus/%,/etc/prometheus/%,$(wildcard prometheus/rules/*.yml))
PROM_TESTS := $(patsubst prometheus/%,/etc/prometheus/%,$(wildcard prometheus/tests/*.yml))

# Same tag as the alertmanager node in $(TOPO): change both together.
AM_IMAGE   := prom/alertmanager:v0.33.0
AMTOOL     := docker run --rm --entrypoint amtool -v $(CURDIR)/alertmanager:/etc/alertmanager:ro $(AM_IMAGE)
# Built locally from alertmanager/receiver/; same tag as the alert-receiver node.
# Bump the version when receiver.py changes: containerlab recreates a node
# when its image name changes, not when a tag is rebuilt.
RECEIVER_IMAGE := netpulse/alert-receiver:1.0.1

# Analysis runtime (analysis/Dockerfile: pinned Python + analysis/requirements.txt).
# Bump the tag when requirements.txt changes; code is bind-mounted, not baked in.
# Runs as the host user on the host network, so PROM_URL can be the
# Prometheus node's management address and the reports belong to you.
ANALYSIS_IMAGE := netpulse/analysis:1.0.0
PROM_URL ?= http://10.80.80.41:9090
WINDOW   ?= 24h
ANALYSIS := docker run --rm --network host -u $$(id -u):$$(id -g) -e PROM_URL=$(PROM_URL) \
            -v $(CURDIR):/work -w /work $(ANALYSIS_IMAGE)

# These targets are actions, not files. .PHONY stops Make from skipping them
# if a file with the same name ever appears in the repo.
.PHONY: up down clean status check check-prometheus check-alertmanager check-dashboards \
        check-receiver check-grafana install-sysmon build-receiver \
        build-analysis report test-analysis

# Load .env into the environment, check it, then deploy.
# `set -a` marks every variable the sourced file defines for export, so
# containerlab can expand ${VAR} inside the topology file.
# It is all one shell line on purpose: each recipe line runs in its own shell,
# so variables set on one line are gone on the next.
#
# SNMP_COMMUNITY must be 8-32 chars of [A-Za-z0-9_-]. The value passes through
# Make, sh, containerlab's env expansion, containerlab's exec word-splitting and
# the SR Linux CLI. That character set is safe in all five; `$`, spaces and quotes are not.
# The placeholder from .env.example is refused, so the lab never runs with it.
# GNMI_USERNAME/GNMI_PASSWORD reach Telegraf through containerlab env expansion
# into a double-quoted YAML value (GRAFANA_ADMIN_* the same way), so double quotes, `$` and backslashes are refused.
# data/prometheus/ (Prometheus TSDB) must exist before deploy: containerlab
# refuses missing bind paths. The prometheus node runs as NETPULSE_UID:GID
# (the host user) so it can write there.
up: install-sysmon build-receiver
	@test -f .env || { echo "ERROR: .env missing. Run: cp .env.example .env  (then set SNMP_COMMUNITY)"; exit 1; }
	@set -a; . ./.env; set +a; \
	printf '%s' "$$SNMP_COMMUNITY" | grep -Eqx '[A-Za-z0-9_-]{8,32}' || \
	  { echo "ERROR: SNMP_COMMUNITY in .env must be 8-32 chars of A-Z a-z 0-9 _ -"; exit 1; }; \
	[ "$$SNMP_COMMUNITY" != "change-me-netpulse" ] || \
	  { echo "ERROR: SNMP_COMMUNITY is still the .env.example placeholder"; exit 1; }; \
	[ -n "$$GNMI_USERNAME" ] && [ -n "$$GNMI_PASSWORD" ] || \
	  { echo "ERROR: GNMI_USERNAME and GNMI_PASSWORD must be set in .env (Telegraf gNMI login)"; exit 1; }; \
	[ "$$GNMI_PASSWORD" != "change-me" ] || \
	  { echo "ERROR: GNMI_PASSWORD is still the .env.example placeholder"; exit 1; }; \
	if printf '%s%s' "$$GNMI_USERNAME" "$$GNMI_PASSWORD" | grep -q '["$$\\]'; then \
	  echo "ERROR: GNMI_USERNAME/GNMI_PASSWORD must not contain double quotes, dollar signs or backslashes"; exit 1; fi; \
	[ -n "$$GRAFANA_ADMIN_USER" ] && [ -n "$$GRAFANA_ADMIN_PASSWORD" ] || \
	  { echo "ERROR: GRAFANA_ADMIN_USER and GRAFANA_ADMIN_PASSWORD must be set in .env"; exit 1; }; \
	[ "$$GRAFANA_ADMIN_PASSWORD" != "change-me" ] || \
	  { echo "ERROR: GRAFANA_ADMIN_PASSWORD is still the .env.example placeholder"; exit 1; }; \
	if printf '%s%s' "$$GRAFANA_ADMIN_USER" "$$GRAFANA_ADMIN_PASSWORD" | grep -q '["$$\\]'; then \
	  echo "ERROR: GRAFANA_ADMIN_USER/GRAFANA_ADMIN_PASSWORD must not contain double quotes, dollar signs or backslashes"; exit 1; fi; \
	case "$${TELEGRAM_BOT_TOKEN:+t}$${TELEGRAM_CHAT_ID:+c}" in t|c) \
	  echo "ERROR: set both TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env, or neither"; exit 1;; esac; \
	if printf '%s%s' "$${TELEGRAM_BOT_TOKEN:-}" "$${TELEGRAM_CHAT_ID:-}" | grep -q '["$$\\]'; then \
	  echo "ERROR: TELEGRAM_* must not contain double quotes, dollar signs or backslashes"; exit 1; fi; \
	mkdir -p data/prometheus data/alerts; \
	export NETPULSE_UID=$$(id -u) NETPULSE_GID=$$(id -g); \
	containerlab deploy -t $(TOPO)

# Install or refresh sysmon.service on the lab host (idempotent: a second run
# reports only "ok"). Needs root, so sudo may ask for your password. `make up`
# runs it first because the telegraf node bind-mounts /var/log/sysmon, which
# containerlab requires to exist.
# Fast path without sudo: if the installed files are identical to the repo's
# and the service is enabled and running, there is nothing to do. Force a
# full run (also fixes owners/modes): sudo sysmon/install.sh
install-sysmon:
	@if cmp -s sysmon/sysmon.sh /usr/local/bin/sysmon \
	   && cmp -s sysmon/sysmon.service /etc/systemd/system/sysmon.service \
	   && cmp -s sysmon/logrotate.conf /etc/logrotate.d/sysmon \
	   && systemctl is-enabled -q sysmon && systemctl is-active -q sysmon; then \
	  echo "sysmon: installed, unchanged and running (no sudo needed)"; \
	else sudo sysmon/install.sh; fi

# The alert-receiver image (Dockerfile pins the Python base image). Docker's
# layer cache makes this a no-op when nothing changed.
build-receiver:
	docker build -q -t $(RECEIVER_IMAGE) alertmanager/receiver

# Remove the lab's containers and links. Keeps lab/clab-netpulse/ (lab CA,
# node TLS certs, generated inventory) so the next `make up` reuses them.
down:
	containerlab destroy -t $(TOPO)

# destroy --cleanup ALSO deletes lab/clab-netpulse/. Asks first.
# `$$ans` is Make's escape for a literal `$ans` in the shell.
clean:
	@printf 'This deletes lab/clab-netpulse/ (lab CA, TLS certs, node data). Continue? [y/N] '; \
	read ans; \
	case "$$ans" in y|Y) ;; *) echo "aborted"; exit 1 ;; esac; \
	containerlab destroy -t $(TOPO) --cleanup

status:
	containerlab inspect -t $(TOPO)

# Validate Prometheus config, rules and rule unit tests with promtool from the
# pinned image: no local install, and CI (.github/workflows/ci.yml) runs this
# same target, so local and CI checks cannot drift apart.
# Each part is its own target so CI shows them as separate steps.
check: check-prometheus check-alertmanager check-dashboards check-receiver test-analysis

# promtool: config (also loads the rule files), rules, and rule unit tests
# (prometheus/tests/*.yml: recording rules and alerts).
check-prometheus:
	$(PROMTOOL) check config /etc/prometheus/prometheus.yml
	$(PROMTOOL) check rules $(PROM_RULES)
	$(PROMTOOL) test rules $(PROM_TESTS)

# amtool from the pinned Alertmanager image: routes, receivers, inhibit rules.
check-alertmanager:
	$(AMTOOL) check-config /etc/alertmanager/alertmanager.yml

check-dashboards:
	python3 scripts/lint_dashboards.py grafana/dashboards

# Syntax check without writing __pycache__ into the repo.
check-receiver:
	python3 -c 'import ast,sys; ast.parse(open(sys.argv[1]).read(), sys.argv[1])' alertmanager/receiver/receiver.py

# --- Analysis (Phase 9) -------------------------------------------------------
build-analysis:
	docker build -q -t $(ANALYSIS_IMAGE) analysis

# Health report from the live lab: reports/<UTC date>/report.md + 5 PNG + 5 CSV.
#   make report               last 24 h (or as much as Prometheus holds)
#   make report WINDOW=6h
report: build-analysis
	$(ANALYSIS) python -m analysis.report --window $(WINDOW)

# Unit tests for analysis/ (no lab needed). CI runs pytest directly.
test-analysis: build-analysis
	$(ANALYSIS) python -m pytest analysis/tests -q -p no:cacheprovider

# Live check against the running lab: Grafana lists every dashboard and every
# panel query returns data through the provisioned datasource.
check-grafana:
	@set -a; . ./.env; set +a; python3 scripts/check_grafana.py
