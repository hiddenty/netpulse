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

# These targets are actions, not files. .PHONY stops Make from skipping them
# if a file with the same name ever appears in the repo.
.PHONY: up down clean status check check-grafana install-sysmon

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
up: install-sysmon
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
	mkdir -p data/prometheus; \
	export NETPULSE_UID=$$(id -u) NETPULSE_GID=$$(id -g); \
	containerlab deploy -t $(TOPO)

# Install or refresh sysmon.service on the lab host (idempotent: a second run
# reports only "ok"). Needs root, so sudo may ask for your password. `make up`
# runs it first because the telegraf node bind-mounts /var/log/sysmon, which
# containerlab requires to exist.
install-sysmon:
	sudo sysmon/install.sh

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
check:
	$(PROMTOOL) check config /etc/prometheus/prometheus.yml
	$(PROMTOOL) check rules $(PROM_RULES)
	$(PROMTOOL) test rules $(PROM_TESTS)
	python3 scripts/lint_dashboards.py grafana/dashboards

# Live check against the running lab: Grafana lists every dashboard and every
# panel query returns data through the provisioned datasource.
check-grafana:
	@set -a; . ./.env; set +a; python3 scripts/check_grafana.py
