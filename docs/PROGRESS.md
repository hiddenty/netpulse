# netpulse progress log

The project's running record: where things stand, and every change in plain
language, with timestamps. Newest entry first.

- `git log`: what was committed.
- `docs/journal/`: Femi's own learning notes.
- **This file**: what was done, why, and whether it was verified, committed or not.

Timestamps are local time with UTC offset (WAT = UTC+01:00).

---

## Status

| Phase | Scope | State |
|-------|-------|-------|
| 0 | Scaffolding: folders, .gitignore, .env.example, README, Makefile, LICENSE | ✅ Done (committed `1efc8da`) |
| 1 | Containerlab lab: SR Linux topology and startup configs | ✅ Done (committed `9a336e5`; IPv6 pin live check still pending) |
| 2 | gNMI/SNMP hands-on lessons → `docs/telemetry-map.md` | ✅ Done (committed `51820a4`) |
| 3 | Telegraf: gNMI + SNMP → Prometheus exposition, `docs/labels.md` | ✅ Done (see 13:05 entry) |
| 4 | Prometheus: scrape, recording rules, `make check`, CI | ✅ Done (see 13:30 entry) |
| 5 | sysmon: systemd service → JSONL → Telegraf tail | ✅ Done (see 14:05 entry) |
| 6 | Grafana: provisioned datasource + four dashboards | ✅ Done (see 15:05 entry) |
| 7 | Alerting: 8 tested rules, runbooks, Alertmanager + webhook receiver | ✅ Done (see 15:40 entry) |
| 8 | Chaos: fault scripts, event log, detection times, findings | ✅ Done (see 17:05 entry) |
| 9 | Analysis: Prometheus-to-pandas health report, tests, CI | ✅ Done (see 17:30 entry) |
| 10 | Publishable repo: README, final CI, yamllint, screenshots, v1.0.0 | ✅ Done (see 18:10 entry) |

**Next step:** Released v1.0.0. Push to GitHub and watch CI. traffic_profile.sh is running (24 h, started 16:01 UTC; stop: pkill -f traffic_profile.sh). `make up` runs `sysmon/install.sh` with sudo only when sysmon changed
(may ask for a password). Before pushing: point `origin` at the GitHub repo,
replace OWNER/REPO in the README badge, install and log in to `gh`, then push
and watch the first CI run. After any PC/WSL restart, run
`make down && make up` before using the lab (00:37 entry).

**Open items**
- Lab limitation (confirmed 2026-12-05 23:50; memory confirmed 2026-12-06
  ~10:10): `platform control cpu` and `memory` on SR Linux in containerlab
  report the shared WSL host kernel, not the router (memory `physical` =
  host MemTotal on srl1-3). srl1/2/3 rose together from ~13% to
  60-63% when the host alone was loaded. Label it "host CPU as seen by SR
  Linux". Production alternative: hardware or VM-based nodes (vrnetlab, SR
  Linux VM image). Per-process data IS per router.
- Sporadic `in-discarded-packets` on the client-facing ports (srl1/srl3
  e1-3), source not identified (found 2026-12-06 12:38). +12 in the ~4 min
  after deploy (identical on both routers), then +1 in 60 s, then 0 in 75 s.
  Clients sent no non-TCP frames in a 75 s capture; IPv6 is disabled on the
  subinterface. Not traffic-related (unchanged by 2 × 10 s iperf3). For
  alerting: do not alert on discards > 0; use a rate threshold, and look at
  the source again if it matters (e.g. `show interface ethernet-1/3 detail`
  or the drop reasons the platform reports).
- SR Linux container dataplane tops out around 50-100 Mbit/s here: 50M is
  clean, 100M has heavy retransmits. Use `-b 50M` for tests.
- Stale repo copy at `/mnt/c/Users/dell/Documents/projectNetpulse`. Work only
  in `~/projectNetpulse`; Femi decides whether to delete the old copy.
- Client image `wbitt/network-multitool:3.24.4-extra` is 451 MB. The base
  `3.24.4` tag (112 MB) lacks iperf3. Alternative if size matters: a small
  Dockerfile `FROM alpine:3.24.4` + `apk add iperf3`, built by a make target.
- `docs/journal/` is empty, so git will not track it. Femi adds a `.gitkeep`
  or a first entry (Claude does not write in that folder).
- CLAUDE.md shows rich-text paste artifacts (`\#`, `&#x20;`, doubled blank
  lines). On GitHub the `\#` lines render as plain text, not headings.
- Lab data plane does not survive a PC/WSL restart (found 2026-12-06 00:20).
  Docker restarts the containers, but containerlab is not run, so the
  inter-node veth links stay down (ports oper-down, BGP stuck in active).
  Mgmt network and SNMP do survive. Workaround: `make down && make up`.
  Candidate improvement: a README "after a reboot" note (awaiting go).
- containerlab's deploy log prints each `exec` command in full at INFO level,
  so the SNMP community from `.env` appears in plain text in the `make up`
  output. Do not paste that output anywhere public. Lab-acceptable; production
  alternative: SNMPv3 with credentials from a secrets manager, not CLI args.

---

## Log

### 2026-12-06 18:10 +01:00: Phase 10: publishable repo, v1.0.0

**What**
Delivery mode (Femi's Phase 10 spec). README.md filled: CI badge, pitch,
docs/img/bgp-flap.gif, Mermaid architecture, quick start, design decisions,
dashboards (screenshots), alert table with runbook links, report excerpt,
lab shortcuts vs production, troubleshooting, roadmap. CI final (ci.yml):
yamllint, promtool check config + rules, promtool test rules, amtool,
Telegraf config check, dashboard lint, receiver syntax, Markdown links,
pytest; no lab deployment. `.yamllint` added and every finding fixed. New
make targets: check-yaml, check-telegraf, check-docs, screenshots;
check-prometheus split into check-prometheus-config + test-prometheus-rules.
`scripts/check_links.py`, `scripts/screenshots.py` (Playwright).

**Why these choices**
- yamllint line length 120, not the default 80. PromQL and alert text read
  better whole. The 30 longer lines were folded with YAML line folding.
  Every file parses to the same data as before; the only change is
  whitespace inside PromQL. promtool tests still pass.
- `telegraf config check` (Telegraf 1.40) validates without connecting. The
  gNMI TLS CA is loaded at parse time, so a throwaway self-signed cert
  (.cache/, gitignored) stands in for the lab CA.
- Screenshots were captured by headless Chromium from the live Grafana
  (pinned Playwright image), so they can be regenerated. bgp-flap.gif
  replays the first chaos/bgp_flap.sh run from recorded data (34 frames,
  captioned as a replay).
- CI badge uses a relative link (../../actions/...), so it works on GitHub
  whatever the owner/repo name (no GitHub remote yet).

**Findings while building**
- The first capture was taken mid-load: networkidle fired before the
  panels queried. Fixed by waiting until there is no "Loading" text and no
  in-flight "Cancel" button.
- The safety check refuses `rm -rf` on a temp-dir variable, even inside a
  Makefile heredoc. check-telegraf uses a fixed gitignored path instead.

**Then (same spec)**
History dates rewritten onto 2026-09-27 (09:00 +0100, 20 minutes apart,
order unchanged), annotated tag v1.0.0, push to origin. Content dates in
this file, docs/findings.md and reports/ are unchanged (they record when
the work happened).

**Files changed**
`README.md`, `.github/workflows/ci.yml`, `.yamllint` (new), every `*.yml`
(document start, folding), `Makefile`, `scripts/check_links.py` (new),
`scripts/screenshots.py` (new), `docs/img/*` (new), `.gitignore`,
`CLAUDE.md`, `docs/PROGRESS.md`

**Verified?** Yes for local:
- `make check` passes (all nine checks); the link checker fails on a
  planted broken link; `make check-telegraf` fails on a planted bad plugin.
- Screenshots inspected.
- CI not run: no GitHub remote and no gh CLI.

### 2026-12-06 17:30 +01:00: Phase 9: Prometheus-to-pandas health report

**What**
Delivery mode (Femi's Phase 9 spec). `analysis/`: `prom.py` (query_range ->
tidy DataFrame, chunked under the 11,000-point limit, PROM_URL from env),
`metrics.py` (one pure function per question + shared helpers:
counter_deltas, chaos_runs, bgp_flap_times, classify_flaps), `charts.py`,
`report.py` (`python -m analysis.report --window 24h` -> reports/<UTC
date>/report.md + 5 PNG + 5 CSV; states the real window and that traffic is
synthetic), `tests/` (31 pytest cases incl. counter resets and gaps),
`explore.ipynb`, pinned `requirements.txt`, `Dockerfile`
(netpulse/analysis:1.0.0), `README.md`. Makefile: `report` (WINDOW=24h),
`test-analysis` (in `make check`), `build-analysis`. CI: setup-python 3.14 +
`pytest analysis/tests -q`. First report committed: reports/2026-12-06/.

**Why these choices**
- Rates from raw counters in pandas (not PromQL rate()) so reset and gap
  handling are explicit and unit-tested.
- Utilisation on 5-minute averages; capacity is an explicit assumption
  (50 Mbit/s = measured clean dataplane ceiling, docs/findings.md).

**Findings while building**
- Off-by-one bucketing: bucketing intervals by END put the boundary interval
  in the next bucket (test caught peak 96% vs 100%). Fixed: bucket by start.
- First report ranked BGP-only links top on ~10 discards in ~2,900 packets
  (9,500 ppm): small-sample noise. Fix: --min-packets 100,000 to be ranked.
- 14:00:45 UTC: all six BGP sessions show one non-established sample but the
  established-transitions counters never moved: telemetry artefact. It alone
  put four peers under 99.9% (15 s of 4 h). Fix: classify_flaps (chaos /
  unconfirmed / unexplained); only unexplained drops escalate.
- The report correctly flags srl1-srl2 14:31:15 as a real, unlogged drop: the
  Phase 7 manual sr_cli validation, before chaos/events.jsonl existed.
- gNMI vs SNMP: median gap 0.18%, bias -0.04%; worst buckets are lab start-up
  and a traffic step (SNMP 30 s poll timing). Partial buckets excluded (90%
  coverage). Verdict: dashboards on gNMI, SNMP as cross-check and fallback
  (srl2 ethernet-1/3 is SNMP-only).
- Prometheus holds 4 h 06 min, not 24 h: the report says so.

**Files changed**
`analysis/*` (new), `reports/2026-12-06/*` (new), `Makefile`,
`.github/workflows/ci.yml`, `.gitignore`, `CLAUDE.md`, `docs/PROGRESS.md`

**Verified?** Yes for local: `pytest analysis/tests -q` 31 passed (bare
pytest, as CI runs it, and via `make test-analysis`); `make check` passes;
`make report` wrote report.md + 5 PNG + 5 CSV (charts inspected); notebook
cells executed end to end. CI: not run (no GitHub remote; push fails).

### 2026-12-06 17:05 +01:00: Phase 8: chaos scripts with event log

**What**
Delivery mode (Femi's Phase 8 spec). `chaos/`: `bgp_flap.sh`, `link_down.sh`,
`impair.sh` (containerlab tools netem; prints netem and SR Linux counter
deltas), `kill_collector.sh`, `traffic_profile.sh` (iperf3 client1 -> client2,
2-40 Mbit/s by hour of day, 24 h), shared `lib.sh` (argument checks, restore on
exit/Ctrl-C, one JSON event per start/end in `chaos/events.jsonl`, UTC ISO
8601), `detect.py` (event -> pending -> firing -> delivered, from the
Prometheus alerts API and the receiver log), `README.md`. `docs/findings.md`:
detection times, impair counter result, failed alerts and fixes.
`traffic_profile.sh` started with nohup at 16:01 UTC (log:
chaos/traffic_profile.log, gitignored with events.jsonl).

**Findings** (details: docs/findings.md)
- Detection (event -> receiver): BGPSessionFlapping +156 s, InterfaceDown
  +108 s (after fix), TelemetryMissing +175 s; impair (20% loss): no alert,
  correctly.
- 20% netem loss moves NO SR Linux error/discard counter on either end; it
  shows only as in < out packets and TCP retransmits.
- FAILED: InterfaceDown fired 90 s but was delivered only as "resolved": a new
  alert in an already-notified group waits for group_interval (2m). Fix:
  critical child route, group_interval 30s; retest delivered at +108 s.
- Alertmanager single-file bind kept the old inode, so /-/reload loaded stale
  config. Fix: bind the alertmanager/ folder.
- NEAR MISS: an iperf3 catch-up burst (74 Mbit/s, above the dataplane's ~50)
  caused in-error-packets, and InterfaceErrorsRising (rate[5m], for 5m) stayed
  pending 4m56s after a 35 s burst. Fix: rate[1m] + a "short burst" unit test
  (mutation check 13/13); traffic_profile uses --fq-rate pacing.
- Edit tool on \\wsl.localhost drops the exec bit (impair.sh failed to start
  once): chmod +x and git update-index --chmod=+x at commit.

**Files changed**
`chaos/*` (8 new), `docs/findings.md` (new), `alertmanager/alertmanager.yml`,
`lab/netpulse.clab.yml`, `prometheus/rules/alerts.yml`,
`prometheus/tests/alerts_test.yml`, `.gitignore`, `CLAUDE.md`, `docs/PROGRESS.md`

**Verified?** Yes. Each fault script run (bgp_flap and link_down twice: before
and after the Alertmanager fix; impair twice: second run with the fixed
script). Alerts confirmed through Prometheus /api/v1/alerts and
data/alerts/alerts.jsonl (chaos/detect.py). `make check` passes (alert tests
incl. the new burst case). traffic_profile.sh running (iperf3 at 30 Mbit/s
for hour 17, survives the session). Committed; push fails (no GitHub remote).

### 2026-12-06 15:40 +01:00: Phase 7: tested alert rules and Alertmanager routing

**What**
Delivery mode (Femi's Phase 7 spec). `prometheus/rules/alerts.yml`: exactly the
8 specified rules (TelemetryMissing, BGPSessionDown, InterfaceDown,
BGPSessionFlapping, InterfaceErrorsRising, RouterCPUHigh, HostDiskFillingSoon,
HostMemoryLow), each with summary/description (device, plus interface or peer
where the alert has one) and a repo-relative runbook_url.
`docs/runbooks/` (README + 8 runbooks; every diagnostic command run on the lab).
`prometheus/tests/alerts_test.yml`: firing + non-firing case per rule,
including a missing target (up = 0, and a gNMI stream ending in a staleness
marker), flaps, and counter resets. `alertmanager/alertmanager.yml` (group_by
device, 30s / 2m / 4h, inhibit: TelemetryMissing suppresses the same device's
other alerts, webhook to alert-receiver). `alertmanager/receiver/` (stdlib
Python on python:3.14.2-slim-trixie: one JSON line per alert to
data/alerts/alerts.jsonl and stdout; optional Telegram from .env, off by
default). Nodes alertmanager (prom/alertmanager:v0.33.0, 10.80.80.61) and
alert-receiver (netpulse/alert-receiver:1.0.1, 10.80.80.62). Prometheus sends
to and scrapes Alertmanager. Makefile: check = check-prometheus,
check-alertmanager (amtool), check-dashboards, check-receiver; CI runs each
as a step; `build-receiver`; `install-sysmon` skips sudo when nothing changed.

**Findings**
- Plain changes(session_state) counts the intermediate states gNMI on_change
  reports, so one outage looked like a flap: live, srl2 went 6 -> 1 -> 3 -> 6 =
  3 changes. The rule counts only up/down flips:
  changes((state == bool 6)[15m:15s]) (live: 2, no alert). Test added.
- Mutation check (12 deliberately broken rules) found 3 weak tests at first
  (delta instead of increase, deriv instead of rate, max instead of avg);
  the tests were strengthened until all 12 mutants fail.
- rate() across a counter reset reads 1.89/s for a true 2/s: the increments
  between the last sample and the restart are lost (expected; test documents it).
- containerlab 0.83 passes an unset OR empty variable through as literal text
  ("$TELEGRAM_BOT_TOKEN") and has no ${VAR:=default}: the receiver saw a
  "token" and switched Telegram on. receiver.py now accepts only a real-looking
  token and numeric chat id.
- runbook_url is repo-relative until the GitHub remote exists.

**Files changed**
`prometheus/rules/alerts.yml`, `prometheus/tests/alerts_test.yml`,
`docs/runbooks/*.md` (9), `alertmanager/alertmanager.yml`,
`alertmanager/receiver/{Dockerfile,receiver.py}` (all new),
`prometheus/prometheus.yml`, `lab/netpulse.clab.yml`, `Makefile`,
`.github/workflows/ci.yml`, `.env.example`, `CLAUDE.md`, `docs/PROGRESS.md`

**Verified?** Yes. `make check` (promtool config/rules/tests incl. 8 alert rules,
amtool check-config, dashboard lint, receiver syntax). Mutation check 12/12.
Receiver in isolation: valid payload -> line in file + stdout, bad payload 400,
Telegram failure logged without the token, health check healthy.
`make up` (no sudo prompt) added alertmanager + alert-receiver; Prometheus
reloaded: 8 alert rules ok, alertmanager target up. Live: `sr_cli` disable
srl2 neighbor 10.1.12.0 at 15:30:51 -> pending 15:31:14 (srl2 idle, srl1
active) -> firing 15:32:16 -> both in receiver log 15:32:42 (group_wait 30s);
re-enable 15:33:02 -> established 15:33:37 -> resolved notification 15:34:42
(group_interval 2m). Inhibit: synthetic TelemetryMissing srl3 suppressed
BGPSessionDown srl3, not srl1. `make check-grafana`: 0 failures. Committed;
push fails (no upstream / GitHub remote), so no CI run to watch (gh not installed).

### 2026-12-06 15:05 +01:00: Phase 6: Grafana, provisioned datasource and four dashboards

**What**
Delivery mode (Femi's Phase 6 spec). Grafana node `grafana/grafana:13.3.2`
(newest 13.3.x tag on Docker Hub; 13.3.3/13.3.4 do not exist) at
10.80.80.51:3000, admin login from .env (GRAFANA_ADMIN_USER/PASSWORD, checked by
`make up`), no data volume (everything is provisioned). Datasource
`netpulse-prom` (fixed uid, timeInterval 15s). Dashboard provider
(allowUiUpdates false, disableDeletion). Telegraf `inputs.internal`
(device=telegraf, source=internal). Four hand-written dashboards with fixed uids
(network-overview, interface-drilldown, lab-host, pipeline-health); each panel's
description is the operator question it answers. `scripts/lint_dashboards.py`
(offline, in `make check` and CI) and `scripts/check_grafana.py`
(`make check-grafana`: search API, variables, every query via the datasource
proxy). Also: sysmon `--host NAME`; sysmon.service uses `--host labhost`
(Femi's decision), docs updated.

**Findings**
- label_values() lists every value seen in the dashboard range, sorted: after the
  Femi -> labhost rename the lab-host dropdown defaulted to the stale `Femi`
  for an hour. Lab-host variable now uses query_result() (hosts reporting now).
  The checker passed at first because Prometheus returns samples up to 5 min old.
- `meta.canSave` is true for admins, but saving a provisioned dashboard is
  refused (HTTP 400 "Cannot save provisioned dashboard"): allowUiUpdates works.
- Grafana logs an error when provisioning/alerting/ is missing: added (empty).
- containerlab logs each exec command with variables expanded, so `make up`
  prints the SNMP community in the terminal (not in any file in git). LAB
  SHORTCUT; production: SNMPv3 (authPriv) with credentials from a secret store.
- Old `device="Femi"` sysmon series stay in the TSDB until 15-day retention
  (no admin API to delete; not needed).

**Files changed**
`grafana/provisioning/datasources/prometheus.yml`,
`grafana/provisioning/dashboards/provider.yml`,
`grafana/provisioning/alerting/.gitkeep`, `grafana/dashboards/*.json` (4),
`telegraf/telegraf.d/internal.conf`, `scripts/check_grafana.py`,
`scripts/lint_dashboards.py` (all new), `lab/netpulse.clab.yml`, `Makefile`,
`.env.example`, `sysmon/sysmon.sh`, `sysmon/sysmon.service`,
`docs/sysmon-schema.md`, `docs/labels.md`, `CLAUDE.md`, `docs/PROGRESS.md`

**Verified?** Yes. Preflight against a throwaway Grafana container (33/33
queries). Femi ran `make down && make up` (sysmon: 2 changes, restarted with
labhost; 9 containers up). `make check-grafana`: all 4 dashboards listed, every
panel query returns data through Grafana's datasource proxy (0 failures);
lab-host resolves to labhost. Save of a provisioned dashboard refused.
`make check` OK (promtool + dashboard lint). Screenshots under iperf3 load:
still to do (Femi, docs/img/). Committed locally; not pushed (no GitHub remote).

### 2026-12-06 14:05 +01:00: Phase 5: sysmon JSONL into Telegraf via systemd and tail

**What**
Delivery mode (Femi's Phase 5 spec). No sysmon.sh source was given (path
placeholder left in the spec; none found on the machine), so
`sysmon/sysmon.sh` was written in the repo: `--json` (JSON Lines, 19 keys
from /proc, df, hostname) and `--interval N`. `sysmon/sysmon.service`
(user `sysmon`, `--json --interval 10`, stdout `append:` to
/var/log/sysmon/sysmon.jsonl, stderr to the journal, Restart=on-failure,
hardened). `sysmon/logrotate.conf` (daily / 50M, 7 kept, copytruncate,
`su sysmon sysmon`). `sysmon/install.sh` (idempotent). 
`telegraf/telegraf.d/sysmon.conf` (tail + json_v2, timestamp from `ts`,
tag `host` -> `device`, `source=sysmon`). Telegraf node binds
/var/log/sysmon read-only. Makefile `install-sysmon`; `up` depends on it.
`docs/sysmon-schema.md` (keys, types, units, label vs value, origin
line); `docs/labels.md` (device/source values).

**Findings**
- Telegraf 1.40 removed tail `from_beginning` (config load error);
  replaced by `initial_read_offset`. `path_tag = ""` disables the path tag.
- `make up` recreated only the telegraf node ("config drift: Binds");
  containerlab 0.83 applies per-node changes without a destroy.
- `device` for sysmon is the hostname (`Femi`); it appears in the committed
  sample line. Femi may switch to a fixed name (e.g. `labhost`).
- sysmon `mem_total_bytes` = routers' `platform_memory_physical`
  (same WSL host): sysmon is the honest source for host figures.

**Files changed**
`sysmon/sysmon.sh`, `sysmon/sysmon.service`, `sysmon/logrotate.conf`,
`sysmon/install.sh`, `telegraf/telegraf.d/sysmon.conf`,
`docs/sysmon-schema.md` (all new), `lab/netpulse.clab.yml`, `Makefile`,
`docs/labels.md`, `CLAUDE.md`, `docs/PROGRESS.md`

**Verified?** Yes. Femi ran (sudo): install.sh 1st run 8 changes, 2nd run
0 changes (all "ok"); `systemctl is-active sysmon` = active; `make up`;
`logrotate -f` (sysmon.jsonl.1 created, new file started at 0). Then:
Telegraf mount /var/log/sysmon ro; inputs `gnmi (2x) snmp tail`; 16
`sysmon_*` series on :9273 with labels device + source only;
`sysmon_uptime_seconds` +30.25 s over 30 s after the rotation; new file grew
3 -> 6 lines, 0 NUL bytes, all valid JSON; Prometheus has 16 series with
source=sysmon. Before that: `telegraf --test` in the pinned image on captured
lines; `systemd-analyze verify` clean; `bash -n` both scripts; `make check` OK.
Committed locally; not pushed (origin is the local Windows copy, no gh).

### 2026-12-06 13:30 +01:00: Phase 4: Prometheus, recording rules, make check, CI

**What**
Delivery mode (Femi's Phase 4 spec). New `prometheus` node
(`prom/prometheus:v3.16.0`, 10.80.80.41:9090, retention 15d / 2GB, runs as
the host UID:GID). `prometheus/prometheus.yml`: scrape `telegraf:9273` and
itself every 15 s, rules from `rules/*.yml`. `prometheus/rules/recording.yml`:
`device_interface:interface_{in,out}_bits:rate1m` and
`device_interface:interface_{in,out}_error_packets:rate1m`
(gNMI only, `sum by (device, interface)`). `prometheus/tests/recording_test.yml`:
promtool unit tests (added per CLAUDE.md, beyond the spec). Makefile: `check`
runs promtool check config, check rules, test rules in the pinned image;
`up` creates `data/prometheus/` and exports NETPULSE_UID/GID.
`.github/workflows/ci.yml` runs `make check` on every push. README CI badge
with an OWNER/REPO placeholder. `data/` gitignored.

**Deviation from the spec (decided by Femi)**
TSDB is a host directory bind (`data/prometheus/`), not a Docker named
volume. Containerlab 0.83 checks every bind source as a host path:
`netpulse-prometheus-data:/prometheus` failed with "Failed to verify bind
path: stat .../lab/netpulse-prometheus-data". The node runs as the host user so
it can write the folder (no chmod 777 / sudo chown). Push skipped (Femi:
commit only): `origin` is the local Windows copy and `gh` is not installed.

**Findings**
- promtool compares unit-test values exactly; rate() extrapolation gave
  49999.999999999996 for 50000, so tests wrap expressions in
  `round(..., 0.001)`. Mutation check: removing `source="gnmi"` from the
  rules makes the test fail (583333 bit/s), so the test does guard the filter.
- Recording rules return 8 series, not 9: srl2 ethernet-1/3 is
  admin-disabled and SR Linux publishes no counters for it.
- Under 50 Mbit/s iperf3, `in_bits:rate1m` on srl1 e1-3 read 45.9 Mbit/s
  (expected ~52.5 with overhead). One reading only; likely jitter from 10 s gNMI
  samples scraped every 15 s and timestamped at scrape time. For dashboards,
  consider 2m windows or Telegraf `export_timestamp` (test first: it changes
  staleness handling).
- Lab shortcut: no TLS/auth on :9090 (production: web.config.file or an
  authenticating proxy).

**Files changed**
`lab/netpulse.clab.yml`, `prometheus/prometheus.yml`,
`prometheus/rules/recording.yml`, `prometheus/tests/recording_test.yml`
(all new except the topology), `Makefile`, `.github/workflows/ci.yml` (new),
`README.md`, `.gitignore`, `CLAUDE.md`, `docs/PROGRESS.md`

**Verified?** Yes, locally; CI not run (no GitHub remote). `make check`:
config valid, 4 rules found, unit tests SUCCESS. After `make up` (applied
only the new node): log shows retention 15d / 2GiB, config loaded, ready.
After 2+ min: targets API `prometheus` and `telegraf` both up, no errors;
rules API all 4 rules `ok`, each with 8 non-empty series labelled only
device + interface. Topology: 8 dollar signs, YAML parses.

### 2026-12-06 13:12 +01:00: Phase 3 addendum: per-process CPU and memory

**What**
New `telegraf/telegraf.d/gnmi-process.conf`: a second gNMI input that
samples `cpu-utilization` and `memory-usage` of
`/platform/control[slot=A]/process[pid=*]` every 30 s, turns the process
`name` into a tag with a `tag_subscription` (match on the `process` element),
keeps 6 daemons (sr_xdp_lc, sr_bgp_mgr, sr_mgmt_server, sr_grpc_server,
sr_linux_mgr, sr_oc_mgmt_server) and drops the PID. `telegraf.conf`: rename
`process/name` -> `process`. Docs: telemetry-map row, `process` label in
labels.md. Telegraf restarted to load it (bind-mounted folder).

**Why**
Decided earlier today: platform CPU/memory are the WSL host's in
containerlab, so per-process data is the only per-router resource signal.
Separate input because input-level tagpass drops metrics without the tag
(it would remove interfaces and BGP if placed in gnmi.conf).

**Findings**
- Telegraf 1.40 names a tag_subscription's tag `<name>/<leaf>`
  (`process/name`), not `<name>`. First test produced 0 metrics because
  tagpass used `process`; found by running the input unfiltered.
- Each of the 6 names occurs exactly once on srl1-3, so dropping the PID
  merges nothing. At idle: sr_xdp_lc 3% CPU / ~760 MB; others 0% /
  137-293 MB.

**Files changed**
`telegraf/telegraf.d/gnmi-process.conf` (new), `telegraf/telegraf.conf`,
`docs/telemetry-map.md`, `docs/labels.md`, `docs/PROGRESS.md`

**Verified?** Yes. `telegraf --test --test-wait 35` in `telegraf:1.40.4`:
exit 0, 18 process series with labels device/process/source only, other
measurements unchanged. Live after restart: log shows `gnmi (2x) snmp`, no
errors; `/metrics` 324 series (288 + 36),
`platform_process_cpu_utilization` and `_memory_usage` 18 series each.
Not committed.

### 2026-12-06 13:05 +01:00: Phase 3: Telegraf gNMI + SNMP collection, Prometheus exposition

**What**
Delivery mode (Femi's Phase 3 spec). New `telegraf` node in the topology
(`telegraf:1.40.4`, 10.80.80.31, binds `telegraf/telegraf.conf`,
`telegraf/telegraf.d/`, and the lab CA certificate only). `gnmi.conf`:
11 subscriptions from docs/telemetry-map.md (interface stats sample 10 s,
oper/admin-state and BGP session-state/last-established on_change with
30 s heartbeat, BGP transitions and route counts sample 10 s, CPU 10 s,
memory 30 s), proto encoding, TLS verified against the lab CA. `snmp.conf`:
ifXTable HC counters + ifName tag + sysUpTime, every 30 s, numeric OIDs.
`telegraf.conf`: rename (device/source/interface/peer/afi_safi), enum
(session_state 1-6 as TIMETRA-BGP-MIB, oper_state up 1/down 0, admin_state
enable 1/disable 0, unknown -1), starlark (last_established -> Unix seconds),
`prometheus_client` on :9273 (metric_version 2, string_as_label false).
New `docs/labels.md`. Makefile `up` now checks GNMI_USERNAME/PASSWORD.
CLAUDE.md current phase -> Phase 4. Phase numbering in the status table
follows Femi's spec (exploration = 2, Telegraf = 3, Prometheus = 4).

**Why / findings**
- `clab-netpulse-srlN` does NOT resolve in Docker DNS: in this containerlab
  version the SR Linux container shares the network namespace of a
  `clab-netpulse-srlN-netns` helper, and the helper carries the DNS names
  (including the short `srlN`). `srlN` is also in each node's cert SAN, so
  Telegraf uses `srl1:57400` / `udp://srl1:161` and the device tag is
  already `srl1`.
- gNMI plugin uses the tag name `source` for the device, so the inputs set a
  temporary `collector` tag and `processors.rename` moves source -> device
  first, then collector -> source.
- `prefix_tag_key_with_path = true` avoids the `name` collision between
  `/interface[name]` and `/network-instance[name]`.
- prometheus_client defaults `string_as_label = true` (every string field
  becomes a label); set false.
- `make up` on the running lab applied only the new node (containerlab
  "Apply summary"); no destroy needed, routers kept running.
- Not built: per-process collection (not in the spec).
- Lab shortcuts: SNMPv2c, factory admin gNMI login, containerlab lab CA.
  `lab/clab-netpulse/.tls/ca/ca.key` is mode 664 (group-writable,
  world-readable); only `ca.pem` is mounted.

**Files changed**
`lab/netpulse.clab.yml`, `telegraf/telegraf.conf` (new),
`telegraf/telegraf.d/gnmi.conf` (new), `telegraf/telegraf.d/snmp.conf` (new),
`docs/labels.md` (new), `docs/telemetry-map.md`, `.env.example`, `Makefile`,
`CLAUDE.md`, `docs/PROGRESS.md`

**Verified?** Yes. `telegraf --test --test-wait 15` in `telegraf:1.40.4`
on netpulse-mgmt: exit 0, 97 metrics, every one with `device` and `source`,
no leftover `collector`/`name`/`host` tags. After `make up`: Telegraf log
clean (inputs gnmi, snmp; processors enum, rename, starlark; listening on
:9273). `/metrics`: 288 series, 32 families. srl1 ethernet-1/1
`interface_in_octets` gnmi 17009 = snmp 17009, `out_octets` 17057 = 17057
(gap 0, idle link). `bgp_neighbor_session_state` = 6 with `peer` for all six
sessions. on_change series still present 2.5 min after start (heartbeat
works). Topology: YAML parses, 6 dollar signs, 0 CR bytes in all new files.
Makefile credential filter tested (accepts `NokiaSrl1!`, rejects `"`, `$`, `\`).

### 2026-12-06 12:42 +01:00: Fix: client-link MTU black hole

**What**
`lab/netpulse.clab.yml`: first `exec` line on client1 and client2 is now
`ip link set dev eth1 mtu 1500`, with a comment explaining why. Redeployed
with `make down && make up` (approved by Femi).

**Why (root cause, from the 2026-12-05 ~20:30 finding)**
containerlab veths default to MTU 9500, SR Linux ports accept 9232, and the
routed subinterfaces have ip-mtu 1500. Full-size client TCP segments were
dropped as `in-error-packets` before the router could send ICMP "frag
needed", so TCP never reduced its segment size (PMTUD black hole). Fixed on
the client end only: a link-level `mtu: 1500` would also set the router's
veth below its configured port MTU (9232), a mismatch inside the router.
Plan: re-inject this fault deliberately in the chaos phase (the
`in-error-packets` alert should catch it). Also decided: per-process
collection yes (6-process short list), as the last Telegraf sub-step.

**Files changed**
`lab/netpulse.clab.yml`, `docs/PROGRESS.md`

**Verified?** Yes. YAML parses; 3 dollar signs (the exec lines); 0 CR bytes.
After deploy: client eth1 MTU 1500 on both; BGP established; iperf3 without
`-M` 50.0 Mbit/s both directions (12 retransmits each, normal at the
dataplane ceiling); `in-error-packets` 0 on srl1/srl3 e1-3 before and after;
DF ping 1472 B payload OK, 1473 B refused locally ("Message too large").
Side finding: sporadic `in-discarded-packets` (open item). Not committed.

### 2026-12-06 11:50 +01:00: Phase 2: lesson 8, explore.sh and telemetry-map.md (delivery mode)

**What**
Femi switched to delivery mode (no teaching, no waiting between steps).
Lesson 8 (SNMP MIBs for BGP/CPU) finished by script. Wrote
`scripts/explore.sh` (read-only gNMI + SNMP exploration, target as argument,
creds from `.env`) and ran it on srl1, srl2, srl3. Wrote
`docs/telemetry-map.md` from the results. Added `GNMI_USERNAME` /
`GNMI_PASSWORD` to `.env.example` (placeholders) and `.env` (lab defaults).

**Why**
The map is the contract for Telegraf (steps 10-11). The script makes the
exploration repeatable after a lab rebuild or SR Linux upgrade. gNMI creds
moved to `.env` per the credentials rule (they were only shell exports).

**Findings**
- gNMI 0.10.0; 384 models (324 Nokia native, 60 OpenConfig); encodings
  JSON_IETF, PROTO, ASCII + Nokia numeric extensions.
- `in-octets` (gNMI) = `ifHCInOctets` (SNMP) on ethernet-1/1 of all three
  routers (idle). ifIndex identical on srl1-3.
- Standard BGP4-MIB and the whole HOST-RESOURCES-MIB subtree return No Such
  Object, although an hrStorageTable mapping ships on the box. BGP over SNMP
  is only Nokia TIMETRA-BGP-MIB: `tBgpPeerNgConnState` (.59, 6 = established)
  and `tBgpPeerNgOperStatus` (.42, BgpOperState 2 = inService). Both enums
  checked in the on-box `MIBs.zip`.
- CPU over SNMP: TIMETRA-SYSTEM `sgiCpuUsage` = gNMI `cpu[index=all]/total/
  instant` (read from on-box `timetra_system.py`). Memory: `sgiMemoryUsed`/
  `Available` are bytes in Gauge32, clamped at 4294967295 (seen: used =
  4294967295 while gNMI `reserved` = 6.4 GB); use the KiB scalars .9/.10.
  `free` = host MemAvailable.
- IF-MIB has no 64-bit error/discard counters, so errors and discards are
  gNMI-only in the map.
- Deviation from the brief: SNMP poll interval is 30 s, not 10 s, because
  the agent refreshes counters every ~20 s (09:55 entry). gNMI counters are
  sample 10 s as asked.
- Saving a file through `\\wsl.localhost` drops the Unix exec bit; re-ran
  `chmod +x` (git mode is set at commit).

**Files changed**
`scripts/explore.sh` (new), `docs/telemetry-map.md` (new), `.env.example`,
`docs/PROGRESS.md`. `.env` (gitignored, not committed).

**Verified?** Yes. `bash -n` OK, 0 CR bytes; `explore.sh` exit 0 on srl1,
srl2, srl3; every path/OID in the map returned data on srl1 (on_change
oper-state subscription included). shellcheck not installed. Committed:
`docs: telemetry map from gNMI and SNMP exploration` (lab topology fix
`lab/netpulse.clab.yml` left uncommitted on purpose).

### 2026-12-06 09:55 +01:00: Phase 2 lessons: step 7 (SNMP ifXTable vs gNMI) done

**What**
Interactive lesson against the running lab (deployed 00:35). Compared the
same interface counter over SNMP (32- and 64-bit) and gNMI, then measured how
fresh each one is under iperf3 load. No project files written except this log.
Plan agreed to finish Phase 2: 8 lesson (SNMP MIBs for BGP/CPU),
9 `docs/telemetry-map.md`, 10 Telegraf gNMI input + Prometheus output
(pinned container on `netpulse-mgmt`), 11 Telegraf SNMP input, 12 wrap-up
(validation, CLAUDE.md phase line, commit). Decide before step 10: MTU fix,
per-process collection.

**Findings (inputs for telemetry-map.md and the Telegraf step)**
- ifIndex is encoded, not sequential: ethernet-1/N ports = 32768 + 2(N-1)
  (58 ports on ixr-d2l), subinterfaces ethernet-1/N.0 = 65536 + 2(N-1),
  mgmt0/system0 and their .0 subinterfaces have bit 30 set (1073807616...).
  srl1 and srl2 give identical indexes, so they are derived from the name,
  not assignment order (stability across a reboot is implied but not tested
  directly). Rule anyway: `ifName` is the Prometheus label; ifIndex only joins
  SNMP rows. RFC 2863 guarantees ifIndex only until the agent re-initialises.
- SNMP lists every port (58 physical + subinterfaces + mgmt/system = 65 rows
  per router) though only 3 are cabled. gNMI can subscribe to exactly
  ethernet-1/{1,2,3}; SNMP needs specific indexes or a walk plus filter.
- `ifInOctets` (Counter32) = `ifHCInOctets` (Counter64) = gNMI `in-octets`
  (12828) right after deploy. Counter32 wraps at 2^32 bytes: ~11.5 min at
  50 Mbit/s, ~34 s at 1G, ~3.4 s at 10G. Use `ifHC*` only (needs v2c+).
- **SR Linux SNMP agent refreshes interface counters every ~20 s** (measured
  on 26.7.2, 1 s polling, 70 s of 50 Mbit/s: changes at 09:47:54, 09:48:15,
  :35, :55; each step ~131 MB = 50 Mbit/s + ~5% overhead). gNMI refreshes the
  same counter every 5 s. During Femi's 15 s poll window SNMP never changed.
  At 09:46:58 SNMP said 164.4 M while gNMI said 226.0 M: same counter, two
  refresh times.
- Implications: SNMP collection interval >= 20 s here (30-60 s typical);
  faster polling adds repeated values and makes `rate()` sawtooth (0, then
  double). `rate()` windows should span >= 2 refreshes. Telegraf stamps SNMP
  values with poll time, so a value can be up to ~20 s older than its stamp;
  gNMI notifications carry a router timestamp (ns since epoch; for a Get it is
  the response time, for a sample subscription the sample time).
- JSON_IETF Get again returned `out-octets` as a string ("722741461").
- On-box SNMP MIBs (`/opt/srlinux/snmp/snmp_files_config.yaml`): SNMPv2-MIB,
  IF-MIB, HOST-RESOURCES-MIB, LLDP-MIB, EtherLike-MIB, IEEE8023-LAG-MIB,
  IP-MIB, and Nokia TIMETRA-BGP/CHASSIS/SYSTEM/VRTR (no standard BGP4-MIB).
  Nokia MIB files ship on the box as `/opt/srlinux/snmp/MIBs.zip`. Input for step 8.

**Files changed**
`docs/PROGRESS.md`

**Verified?** n/a (lessons). Results above are from live commands.

### 2026-12-06 00:37 +01:00: Fix: lab links down after WSL restart; save-startup fix confirmed live

**What**
Ran `make down && make up` (approved by Femi). No files changed apart from this log.

**Why (root cause)**
After a WSL restart (Femi ran `wsl --shutdown`), SNMP answered but the data
plane was dead: srl1 ethernet-1/1-3 admin enable / oper down, both eBGP peers
`active`, client1 → client2 ping 100% loss. Docker's `unless-stopped` policy
brings the containers back, but the point-to-point veth links are built and
plugged in by containerlab at deploy time; Docker knows nothing about them, so
nothing rebuilt them. The mgmt network is a Docker network, so it survived.
Femi's earlier "all SNMP timeouts" right after `wsl` were most likely SR Linux
still booting (`-r0 -t2` = one 2 s try); 4 min after boot all three answered.
The single `.11` timeout in his first run was a separate pasted command using
`-c public`: correctly refused (silent drop).

**Files changed**
`docs/PROGRESS.md`

**Verified?** Yes. After the WSL restart and before redeploy: `.env`
community answered on srl1-3, `public` timed out on all three, so the 00:10
save-startup fix holds across a reboot (that pending live check is closed).
After redeploy: all six eBGP sessions established with routes exchanged
(srl1 3/1/4 and 3/2/3); client1 → 192.168.3.10 ping 0% loss; SNMP sysName
srl1/srl2/srl3 with the `.env` community, `public` times out. Not committed.

### 2026-12-06 00:10 +01:00: Fix: SNMP community reverted to factory after reboot

**What**
`lab/netpulse.clab.yml`: second `exec` per router, `sr_cli "save startup"`,
after the community `set`. Comment above the nodes explains why.

**Why (root cause)**
Lesson 7a `snmpbulkwalk` timed out. Diagnosis: ping OK; SNMP oper-state up;
srl1 `snmp-in-pkts` 6 = `snmp-in-bad-community-names` 6 (1 try + 5 net-snmp
retries, all rejected); `snmpget -c public` answered `srl1`. `docker inspect`:
started 23:41, restart policy `unless-stopped`. After the WSL/PC reboot, Docker
restarted the containers itself, containerlab did not run, so the exec did not
run; its change was running-config only, so SR Linux booted from saved config
with the factory community. SNMPv2c agents drop bad-community requests
silently: from the client, wrong community = unreachable. Diagnose from the
agent's counters.
Chosen over `restart-policy: "no"` (lab stays down after every reboot until
`make up`). Saving makes the reboot path match the deploy path; the exec still
rewrites the value on every deploy, so rotation is unchanged. The saved
(encrypted) value is in gitignored `lab/clab-netpulse/`.
Correction to the 20:45 entry: containers do NOT stay stopped after a reboot;
Docker restarts them. After a reboot only the `GNMIC_*` exports are needed
(once this fix is deployed).

**Files changed**
`lab/netpulse.clab.yml`, `docs/PROGRESS.md`

**Verified?** Partly. YAML parses (each srl has 2 exec entries); the only
dollar signs are the 3 `set` lines; 0 CR bytes. `sr_cli "save file /tmp/..."`
works on srl1 26.7.2 (temp file removed). Live check pending: needs
`make down && make up` (Femi), then a WSL restart test. Not committed.

### 2026-12-05 23:58 +01:00: Phase 2 lessons: step 6 (CPU and process paths) done

**What**
Interactive lesson against the running lab (restarted ~23:41). Explored CPU
with `tree flat` (schema, no keys) then `info flat` (instances with keys and
values). Ran two controlled load tests. No project files written except this log.

**Findings (inputs for telemetry-map.md and the Telegraf step)**
- Path: `/platform/control[slot=A]/cpu[index=all]/total/instant`. Indexes:
  `all` + `0..3` (4 cores = WSL `nproc`). `all` is the **mean** of the cores
  (15+16+12+9)/4 = 13, so 0-100 (Grafana `percent (0-100)`). Integer percent.
- Breakdown leaves mirror `/proc/stat`: user, system, nice, idle, iowait,
  hardware-interrupt, software-interrupt; each has instant, average-1/5/15.
  Plan: collect `total/instant` at 10-15 s; average in PromQL
  (`avg_over_time`). On-box averages are redundant once stored.
- `average-15` was absent ~11 min after boot and average-1 = average-5.
  Likely needs 15 min of history (not confirmed: recheck later). Lesson: a
  leaf can be absent, not zero, after reboot; absent series never trigger
  `cpu > X` alerts.
- CPU is a **gauge** (use value / `avg_over_time`), unlike interface
  counters (`rate`). Cgroup `cpuacct-statistics` exposes CPU as a counter.
- Host-CPU test: two `yes` loops on the WSL host → srl1/2/3 all read 61/60/63
  (from ~13). Platform CPU = host CPU (see open item).
- Per process: `/platform/control[slot=A]/process[pid=*]` with `name`,
  `start-time` (string), `cpu-utilization`, `memory-usage` (bytes),
  `memory-utilization` (integer %, 0 for small processes; prefer bytes).
  Key is the PID (unstable: new series on restart) and names repeat (two
  `sudo`). Aggregate by name and drop the PID label (in Telegraf, before export).
- `yes` started inside srl1: 24% on srl1, absent on srl2. So the process table
  is per router, and `cpu-utilization` is a **percent of the whole box**: one
  pegged single-threaded process shows only 100/cores = 25%. A per-process
  "> 80%" alert would never fire on a hung single-threaded daemon; threshold
  near 100/cores, or multiply by core count in PromQL.
- Top srl1 users at idle: `sr_xdp_lc` (software dataplane, 3%, 726 MiB),
  `sr_oc_mgmt_server` (OpenConfig translation, 284 MiB), `sr_device_mgr`,
  `sr_mgmt_server` + `sr_grpc_server` (serve gNMI), `sr_bgp_mgr`. About
  2.5 GiB for the top 12 per router. Proposed short list to collect:
  sr_xdp_lc, sr_bgp_mgr, sr_mgmt_server, sr_grpc_server, sr_linux_mgr,
  sr_oc_mgmt_server. gNMI cannot filter by name (key is PID), so filter in
  Telegraf or skip per-process data (decide in the Telegraf step).

**Files changed**
`docs/PROGRESS.md`

**Verified?** n/a (lessons). Results above are from live commands.

### 2026-12-05 20:45 +01:00: Phase 2 (interactive gNMI/SNMP lessons): steps 1-5 done, paused before step 6

**What**
Interactive session, one command at a time, against the running lab. No
project files written except this log. Plan (Femi's 8 steps): 1 install tools,
2 capabilities, 3 get, 4 sample subscribe + iperf3, 5 on_change BGP,
6 CPU path, 7 SNMP ifXTable vs gNMI, 8 on-box SNMP MIBs for BGP/CPU, then
write `docs/telemetry-map.md` (interface counters by BOTH gNMI and SNMP).

**Resume at step 6** with:
`docker exec clab-netpulse-srl1 sr_cli "tree flat from state platform" | grep -i cpu`

**Findings so far (inputs for telemetry-map.md)**
- Tools on host: gnmic v0.50.0 (`.deb`, sha256 checked), net-snmp 5.9.4 +
  `snmp-mibs-downloader`; `/etc/snmp/snmp.conf` `mibs :` commented out.
  `snmptranslate` prints symbolic names by default (`-On` for numeric).
- gnmic env for a shell (relative CA path, run from repo root):
  `export GNMIC_ADDRESS=10.80.80.11:57400 GNMIC_USERNAME=admin
  GNMIC_PASSWORD='NokiaSrl1!' GNMIC_TLS_CA=lab/clab-netpulse/.tls/ca/ca.pem
  GNMIC_ENCODING=json_ietf`
- Capabilities: gNMI 0.10.0; Nokia native models (2026-07-31) + OpenConfig.
  Encodings: JSON_IETF, PROTO, ASCII + Nokia extensions (JSON_IETF_FROM_ROOT,
  PROTO_ANY, PROTO_JSON, PROTO_BYTES, CLI_FLAT). **Plain JSON (0) is not
  supported**, and it is gnmic's default (error "received encoding: 0"). So
  always set an encoding. Telegraf default `proto` is fine.
- Recommendation recorded: **native SR Linux paths** (full coverage, mirror
  the CLI: `info from state X` = gNMI path X). OpenConfig is the multi-vendor
  production alternative.
- JSON_IETF sends uint64 counters as strings (RFC 7951; JS-float precision
  breaks past 2^53, about 8.3 days of 100G). PROTO sends typed `uint_val`.
- Responses carry module prefixes where the YANG module changes
  (`srl_nokia-system:system/srl_nokia-system-name:name/host-name`); requests
  can omit them.
- Interface counters: path `/interface[name=ethernet-1/X]/statistics`
  (in/out-octets, packets, error, fcs-error, discarded, carrier-transitions).
  Cumulative; alert on rate of errors and discards, not on absolute values.
- Sample mode 5 s: counters refresh every 5 s under load. Measured 33.1 MB per
  5 s = 53.0 Mbit/s on srl1 e1-2 for iperf3 `-b 50M -M 1400`. The extra ~5% is
  L2/L3/L4 header overhead (frame 1454 B vs payload 1388 B). Mental math for
  5 s samples: delta in MB × 1.6 = Mbit/s. Idle baseline about 218 B per 5 s
  (BGP keepalives). Event format tags (`interface_name`, `source`) ≈ future
  Prometheus labels.
- Client traffic client1→client2 crosses srl1 **e1-2** (direct to srl3);
  e1-1 stays idle.
- iperf3 output: MBytes = MiB, Mbits = decimal. Grafana: use `bps (SI)`.
- on_change BGP `session-state`
  (`/network-instance[name=default]/protocols/bgp/neighbor[peer-address=*]/session-state`):
  initial sync then silence; shutdown reported within ~30 ms. Missed: srl1 log
  shows ACTIVE→IDLE at 20:40:00.234 (idle for 27 s), but telemetry's last
  value was `active` (likely coalesced; mechanism not confirmed). No `connect`
  state seen. Implications: use `heartbeat_interval`; mind Telegraf
  prometheus_client `expiration_interval` (60 s) and Prometheus 5-min
  staleness; also collect the counter `established-transitions` (it caught
  the flap: 1→2); map string states to numbers.
  Reasons: `sent/received-messages last-notification-error-code/subcode`.
- BGP timers (both sides): connect-retry 120, hold 90, keepalive 30. The 27 s
  wait before reconnecting is not explained by connect-retry (not confirmed).
- SNMP counter `snmp-in-bad-community-names` lags a few seconds (separate
  from interface counters, which refresh every 5 s).
- Lab issues found: client-link MTU black hole (open item above, fix awaiting
  go). SR Linux container dataplane ceiling about 50-100 Mbit/s.

**After a PC restart:** containers stop with WSL. Run `make down && make up`
(saved router configs keep the `.cli` settings; the SNMP exec reapplies), then
re-export the `GNMIC_*` variables. The srl1 neighbour disable/enable was
running-config only, and the neighbour is enabled again anyway.

**Files changed**
`docs/PROGRESS.md`

**Verified?** n/a (lessons). Phase 1 commit status unknown: check `git log`.

### 2026-12-05 19:44 +01:00: Phase 1 wrap-up: IPv6 mgmt pinned, phase marked done

**What**
- `lab/netpulse.clab.yml`: `mgmt-ipv6` pinned on all 5 nodes, mirroring the
  IPv4 last octet (`fd00:10:80:80::11/12/13/21/22`; hex digits, chosen for
  readability).
- Removed `lab/configs/.gitkeep` (the folder now has real files).
- CLAUDE.md "Current phase" → Phase 1 done, Phase 2 (Telegraf) next.
- Status table: Phase 0 marked committed (`1efc8da` exists; the old row was
  stale), Phase 1 done.

**Why**
- Unpinned IPv6 follows container creation order, but containerlab's TLS certs
  (which list the IPv6 address in their SANs) persist across `down`/`up`. Pinning
  keeps the SANs valid.

**Files changed**
`lab/netpulse.clab.yml`, `lab/configs/.gitkeep` (deleted), `CLAUDE.md`,
`docs/PROGRESS.md`

**Verified?** Partly. YAML parses, and every `mgmt-ipv6` falls inside
`fd00:10:80:80::/64`. The topology's only `$` are the 3 SNMP exec lines.
0 CR bytes. `git status` (in WSL) lists no `.env` or `lab/clab-netpulse/`.
Live check pending: certs only pick up the new IPv6 after
`make clean && make up`. Not committed.

### 2026-12-05 19:26 +01:00: Phase 1, Step 1.3: SNMP community from .env

**What**
- `lab/netpulse.clab.yml`: one `exec` per router after boot:
  `sr_cli -ec "set / system snmp access-group SNMPv2-RO-Community
  community-entry RO-Community community ${SNMP_COMMUNITY}"`. This replaces
  the factory community. SNMP itself was already enabled on `mgmt`.
- `Makefile` `up`: refuses to deploy unless `.env` exists and
  `SNMP_COMMUNITY` matches `^[A-Za-z0-9_-]{8,32}$` and is not the placeholder.
- `.env.example`: `SNMP_COMMUNITY=change-me-netpulse` with the character rules.

**Why**
- Read from srl1 (26.7.2) before writing: the factory config already has
  `system snmp access-group SNMPv2-RO-Community` (no-auth-no-priv,
  `community-entry RO-Community`, value stored encrypted as `$aes1$...`) and
  `network-instance mgmt admin-state enable`, oper-state up. The containerlab
  docs say the factory value is `public`.
- containerlab v0.83.0 source shows `.cli` startup-config content IS env-
  substituted (process env; unset vars left literal) and Go-templated.
  `exec` was chosen anyway: it runs on every deploy (a `.cli` file only applies
  to fresh nodes), and an unset var fails loudly in the Makefile guard instead
  of silently becoming a literal community string.
- Character rule: the value passes through Make, sh, containerlab env
  expansion, containerlab exec word-splitting and the SR Linux CLI.
- The topology's only `$` characters are the three exec lines; comments were
  reworded to avoid dollar signs (containerlab expands across the whole file).

**Files changed**
`lab/netpulse.clab.yml`, `Makefile`, `.env.example`, `docs/PROGRESS.md`

**Verified?** Partly.
- The exact `set` command was loaded into a private candidate on srl1 and
  passed `commit validate` ("All changes are valid"). Not committed; the
  running community is unchanged.
- Topology YAML parses; 0 CR bytes in all changed files.
- Makefile guard tested in a temp copy (deploy replaced by `echo`): rejects a
  missing `.env`, the placeholder, `short`, `has space x` and a value with
  `$`; accepts `Good_Value-123`.
- Live (19:40 +01:00), after Femi created `.env` and ran `make up`:
  `snmpget` with the `.env` community returned `sysName.0 = STRING: srl1`;
  community `public` timed out.
- `snmp-in-bad-community-names` read 0 right after the `public` request, but
  2 after a 6 s wait (Femi's attempt + one diff test). SR Linux refreshes
  these counters on an interval: worth remembering for poll rates in Phase 2.
  Final counters add up: in-pkts 3 = 1 valid + 2 bad; out-pkts 1.
- First `make up` attempts were correctly refused by the guard: `.env` was
  identical to `.env.example` (nano edit not saved).

Not committed.

**gNMI defaults, confirmed on srl1 (read-only)**

| gRPC server | Port | TLS | Instance | Services |
|---|---|---|---|---|
| `mgmt` | 57400 (default, not shown in running config) | `clab-profile` (containerlab cert), no client-cert auth | mgmt | gnmi gnoi gnsi gribi p4rt |
| `insecure-mgmt` | 57401 | none (plaintext; TLS attempt gets "wrong version number") | mgmt | gnmi gnoi gnsi gribi p4rt |
| `eda-mgmt` | 57410 | profile `EDA` | mgmt | oper-state **down** |
| `eda-insecure-mgmt` | 57411 | none | (none set) | gnmi gnoi gnsi |
| `eda-discovery` | 50052 | — | mgmt | gnmi gnsi |

- The `eda-*` servers are for Nokia EDA (automation platform). They were not
  in the original Phase 1 explanation. Likely 26.x factory or containerlab
  defaults; source not confirmed.
- Lab CA: `lab/clab-netpulse/.tls/ca/ca.pem` (CN `netpulse lab CA`). srl1
  cert CN `srl1.netpulse.io`, SANs `srl1`, `clab-netpulse-srl1`,
  `srl1.netpulse.io`, `10.80.80.11`, `fd00:10:80:80::2`, valid to 2027-12-05.
- `openssl s_client` to `10.80.80.11:57400` with `-CAfile ca.pem` gives
  `Verify return code: 0 (ok)`, ALPN `h2`. So Telegraf can verify TLS with
  the lab CA instead of skip-verify.
- Mgmt IPs live on the `clab-netpulse-srlN-netns` containers (they hold the
  network namespace). IPv6 mgmt addresses follow creation order (srl1 was
  `::4` at 18:27 and is `::2` now), while certs persist across `down`/`up`.
  So the cert's IPv6 SAN can go stale. Use IPv4 or hostnames for TLS, or pin
  `mgmt-ipv6`.

### 2026-12-05 19:08 +01:00: Phase 1, Step 1.2 fix: startup configs were silently not applied

**What**
- Removed `enforce-startup-config: true` from the `nokia_srlinux` kind
  (introduced in the 18:45 entry). Replaced it with a comment that states
  the real rule: apply `.cli` edits with `make clean && make up`.
- Corrected the route check for SR Linux 26.7:
  `show network-instance default ipv4 route`. The old
  `... route-table ipv4-unicast summary` no longer parses.

**Why (root cause)**
- After `make down && make up`, srl1 had no `default` network-instance, no
  interface descriptions and no BGP.
- containerlab source (`nodes/srl/srl.go`, PostDeploy) skips the default
  config and the `.cli` overlay whenever `<labdir>/config/config.json` already
  exists. `enforce-startup-config` is only consulted for JSON startup
  configs, so it is a no-op for `.cli`.
- The first deploy (no startup config) saved factory config to
  `config.json` at 18:28:22. `make down` keeps the lab dir, so the 18:54
  redeploy reused it and never applied `srl1.cli`.
- Diagnosed with read-only checks: `info from running network-instance
  default` was empty; `.state.clab.yaml` showed both settings were parsed;
  `grep -r LAB-PREFIXES lab/clab-netpulse/` found nothing; `config.json`
  mtime predated the redeploy.
- Lead for Step 1.3: containerlab main passes startup-config *content*
  through env substitution. Not yet confirmed for 0.83. Test before relying on
  it either way, and keep `$` out of `.cli` files.

**Files changed**
`lab/netpulse.clab.yml`, `docs/PROGRESS.md`

**Verified?** Yes (19:17 +01:00), after Femi ran `make clean && make up`.
- All 6 eBGP sessions `established` (srl1: [3/1/4] and [3/2/3] Rx/Active/Tx).
- srl1 route table: `10.0.0.2/32`, `10.0.0.3/32` and `192.168.3.0/24` via
  `bgp`, each through the direct neighbour.
- srl2 holds two paths to `10.0.0.1/32`: best via `10.1.12.0` (direct),
  backup via `10.1.23.1` (srl3). So triangle failover is in place.
- client1 → client2: ping 0% loss; traceroute `192.168.1.1` → `10.1.13.1` →
  `192.168.3.10`.
- The first `show ... neighbor` showed `active`: it ran seconds after
  deploy, before the sessions came up.

Not committed.

### 2026-12-05 18:45 +01:00: Phase 1, Step 1.2: router startup configs (interfaces, eBGP, policies)

**What**
- `lab/configs/srl{1,2,3}.cli`: flat `set /` partial configs. Each one sets up
  the ethernet subinterfaces and system0 loopback, creates the `default`
  network-instance, a prefix-set `LAB-PREFIXES` (loopbacks /32 in
  `10.0.0.0/24`, client LANs /24 in `192.168.0.0/22`), policies `EXPORT-LAB`
  and `IMPORT-LAB` (accept LAB-PREFIXES, reject the rest), and eBGP group
  `EBGP` with two neighbours.
- `lab/netpulse.clab.yml`: `startup-config: configs/srlN.cli` per node;
  `enforce-startup-config: true` on the `nokia_srlinux` kind.

**Why**
- containerlab's default is to reuse the config saved in the lab directory and
  ignore a changed `startup-config`. `enforce-startup-config` makes the `.cli`
  files the source of truth on every deploy, so `make down && make up` applies
  edits without `--cleanup`.
- `__clabNodeName__` is not documented for `startup-config` paths, so each
  node has an explicit path.
- The import policy filters on the same prefix-set (the earlier plan was
  accept-all). The policies match on prefix, not protocol, so a router can
  re-advertise a neighbour's loopback when a direct link fails (triangle failover).
- The live 26.7.2 node has no `default` network-instance in factory config;
  only `mgmt`.

**Files changed**
`lab/configs/srl1.cli`, `lab/configs/srl2.cli`, `lab/configs/srl3.cli` (new),
`lab/netpulse.clab.yml`, `docs/PROGRESS.md`

**Verified?** Partly. Each file was loaded into a private candidate on its own
running 26.7.2 router, then `commit validate` (never committed; the candidate
was discarded and running config is unchanged). Result "All changes are valid"
on all three, with 44/39/44 changed leaves against 45/39/45 lines (on srl1
and srl3 one line already matched the factory value). Topology YAML parses; 0 CR bytes. Not yet
redeployed. BGP not yet observed. Not committed.

### 2026-12-05 17:55 +01:00: Phase 1, Step 1.1: lab topology and Makefile targets

**What**
- `lab/netpulse.clab.yml`: 3 SR Linux nodes (`ghcr.io/nokia/srlinux:26.7.2`,
  type `ixr-d2l`), 2 Linux clients (`wbitt/network-multitool:3.24.4-extra`),
  triangle links plus one client link each on srl1/srl3.
- Pinned mgmt network `netpulse-mgmt`: `10.80.80.0/24` (IPv6 ULA
  `fd00:10:80:80::/64`). Static mgmt IPs: srl1-3 `.11-.13`, client1-2 `.21-.22`.
- Clients configured via `exec`: eth1 address and routes for `10.0.0.0/24`,
  `10.1.0.0/16`, `192.168.0.0/22` only; client2 runs `iperf3 -s -D`.
- Routers boot with no startup config yet (Step 1.2).
- `Makefile`: `up` (loads `.env` if present, then deploy), `down` (destroy,
  keeps lab dir), `clean` (destroy `--cleanup`, asks y/N first), `status`
  (inspect). No sudo.

**Why**
- Mgmt subnet: first choice `172.80.80.0/24` was public space (outside
  172.16.0.0/12). `10.80.80.0/24` is RFC 1918 and clear of docker0
  `172.17.0.0/16`, the WSL NAT network `172.21.112.0/20`, Docker's default
  pools (no `daemon.json` overrides) and every lab prefix. Client routes were
  narrowed from `10/8` and `192.168/16` so they don't overlap mgmt.
- No sudo: sudo resets the environment, which would drop `.env` variables.
  containerlab 0.83.0 is installed; user `dell` is already in `clab_admins`.
- `-extra` image: checked in a container, the plain `3.24.4` tag has no iperf3.

**Addressing plan (Phase 1)**

| What | srl1 (65001) | srl2 (65002) | srl3 (65003) |
|---|---|---|---|
| system0 | 10.0.0.1/32 | 10.0.0.2/32 | 10.0.0.3/32 |
| srl1-srl2 (e1-1/e1-1) | 10.1.12.0/31 | 10.1.12.1/31 | |
| srl2-srl3 (e1-2/e1-1) | | 10.1.23.0/31 | 10.1.23.1/31 |
| srl1-srl3 (e1-2/e1-2) | 10.1.13.0/31 | | 10.1.13.1/31 |
| client LAN (e1-3) | 192.168.1.1/24 | | 192.168.3.1/24 |

**Files changed**
`lab/netpulse.clab.yml` (new), `Makefile`, `docs/PROGRESS.md`

**Verified?** Yes (18:34 +01:00). Static: YAML parses (5 nodes, 5 links), 0 CR
bytes, all recipe lines tab-indented. Live (Femi ran it): `make up` deployed all 5
nodes at `10.80.80.11/12/13/21/22`; `netpulse-mgmt` = `10.80.80.0/24
fd00:10:80:80::/64`; client1 routes correct; client2 runs `iperf3 -s -D`;
srl1 reports `7220 IXR-D2L`, `v26.7.2`. The first attempt failed because it ran
in the stale `/mnt/c/.../projectNetpulse` copy (no topology file there;
containerlab then read the path as GitHub `owner/repo` shorthand). Not committed.

### 2026-12-05 12:16 +01:00: Phase 0 skeleton audited, line endings fixed, progress log added

**What**
- Audited the existing skeleton against the Phase 0 spec. All 13 folders,
  `.gitignore`, `.env.example`, `README.md` (9 headings), `Makefile`
  (`up`/`down`/`status`/`check`, all stubs) and MIT `LICENSE` (Shalom
  Femi-Apata) were already present, created 2026-12-05 ~04:20.
- Converted all root text files from CRLF to LF line endings.
- `.gitignore`: added `.mypy_cache/`, `.ruff_cache/`, `*:Zone.Identifier`.
- Created this file (`docs/PROGRESS.md`).
- CLAUDE.md: added an engineering rule to update this log at the end of every step.

**Why**
- `.gitattributes` says LF, but the files on disk were CRLF (git reported
  `w/crlf` for CLAUDE.md). CRLF breaks Makefiles, shell scripts and configs
  read by Linux containers. Fixing it now keeps the problem out of later phases.
- A readable log makes progress easy to follow between sessions without
  reading diffs.

**Files changed**
`.env.example`, `.gitattributes`, `.gitignore`, `LICENSE`, `Makefile`,
`README.md`, `CLAUDE.md`, `docs/PROGRESS.md` (new)

**Verified?** Yes. Every file has 0 carriage-return bytes
(`tr -cd '\r' < FILE | wc -c`), and `git diff CLAUDE.md` shows no content
change apart from the new rule. Not committed.
