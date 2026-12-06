# netpulse

[![CI](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml)

A reproducible network telemetry lab: three Nokia SR Linux routers streaming gNMI and SNMP
into Telegraf, Prometheus and Grafana, with tested alerts, injected faults and a pandas
health report, all defined as code and brought up with one `make up`.

![A BGP neighbour flapped three times by chaos/bgp_flap.sh, replayed on the network overview dashboard](docs/img/bgp-flap.gif)

## Overview

netpulse is a lab for learning and demonstrating streaming telemetry end to end, on one
laptop or VM:

- **Lab:** three SR Linux routers in an eBGP triangle (AS 65001/65002/65003) plus two Linux
  traffic clients, in [Containerlab](lab/netpulse.clab.yml).
- **Collection:** Telegraf subscribes to gNMI over TLS (10 s sampling, on-change for state),
  polls SNMP every 30 s, and tails the lab host's own metrics from `sysmon` (JSON Lines). Every
  metric gets the same labels (`device`, `interface`, `source`...; see [docs/labels.md](docs/labels.md)).
- **Storage and alerting:** Prometheus with recording rules and 8 alert rules, all unit-tested
  with `promtool`. Alertmanager groups, inhibits and delivers to a small webhook receiver.
- **Dashboards:** four Grafana dashboards provisioned from JSON in git.
- **Chaos:** scripts that flap BGP, take links down, add packet loss and kill the collector,
  logging every fault so detection time can be measured ([chaos/](chaos/README.md),
  [docs/findings.md](docs/findings.md)).
- **Analysis:** a Python/pandas report that answers five operational questions from the
  Prometheus API, with charts, CSVs and pytest ([analysis/](analysis/README.md)).

What was measured, what broke and how it was fixed is written up in
[docs/findings.md](docs/findings.md) and, step by step, in [docs/PROGRESS.md](docs/PROGRESS.md).

## Architecture

```mermaid
flowchart LR
  subgraph lab["Containerlab lab (lab/netpulse.clab.yml)"]
    direction TB
    srl1["srl1<br/>SR Linux"] --- srl2["srl2<br/>SR Linux"]
    srl2 --- srl3["srl3<br/>SR Linux"]
    srl3 --- srl1
    c1["client1<br/>iperf3"] --- srl1
    srl3 --- c2["client2<br/>iperf3"]
  end
  host["sysmon on the lab host<br/>systemd, JSON Lines"]

  srl1 & srl2 & srl3 -- "gNMI over TLS (10 s, on-change)<br/>SNMP v2c (30 s)" --> tg["Telegraf<br/>:9273/metrics"]
  host -- "file tail" --> tg
  tg -- "scrape 15 s" --> prom["Prometheus<br/>recording + alert rules"]
  prom --> graf["Grafana<br/>4 dashboards as code"]
  prom -- "firing alerts" --> am["Alertmanager<br/>group, inhibit, route"]
  am -- "webhook" --> rx["alert-receiver<br/>alerts.jsonl (+ Telegram)"]
  prom -- "HTTP API" --> py["pandas report<br/>reports/&lt;date&gt;/"]
  chaos["chaos/ scripts"] -. "faults" .-> lab
```

| Component | Address (from the lab host) | Config |
|---|---|---|
| srl1, srl2, srl3 | 10.80.80.11-13 (gNMI 57400, SNMP 161) | [lab/](lab/netpulse.clab.yml) |
| Telegraf | http://10.80.80.31:9273/metrics | [telegraf/](telegraf/) |
| Prometheus | http://10.80.80.41:9090 | [prometheus/](prometheus/) |
| Grafana | http://10.80.80.51:3000 | [grafana/](grafana/) |
| Alertmanager | http://10.80.80.61:9093 | [alertmanager/](alertmanager/alertmanager.yml) |
| alert-receiver | http://10.80.80.62:8080/healthz | [alertmanager/receiver/](alertmanager/receiver/receiver.py) |

## Quick start

Built and run on Ubuntu 26.04 LTS under WSL2 with 4 vCPUs and 10 GB RAM; the running lab
uses about 6 GB of it. An Ubuntu VM with the same resources and 20 GB of free disk is the
target. Nothing here depends on WSL.

**1. Prerequisites:** Docker Engine, Containerlab (0.63 or newer; built with 0.83), make,
git, python3 and openssl.

```bash
sudo apt-get update && sudo apt-get install -y make git python3 openssl curl
curl -fsSL https://get.docker.com | sudo sh                    # Docker Engine
bash -c "$(curl -sL https://get.containerlab.dev)"               # Containerlab
sudo usermod -aG docker,clab_admins "$USER"                       # then log out and back in
```

Membership of `clab_admins` lets you run containerlab without sudo, which `make up` relies on:
sudo would drop the variables loaded from `.env`.

**2. Configure:**

```bash
git clone <this repo> netpulse && cd netpulse
cp .env.example .env
```

Edit `.env`. `make up` refuses the placeholders.

| Variable | What to set |
|---|---|
| `SNMP_COMMUNITY` | any 8-32 characters of `A-Z a-z 0-9 _ -` |
| `GNMI_USERNAME`, `GNMI_PASSWORD` | the SR Linux image's factory admin login (see the [containerlab SR Linux page](https://containerlab.dev/manual/kinds/srl/)) |
| `GRAFANA_ADMIN_USER`, `GRAFANA_ADMIN_PASSWORD` | your choice |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | optional; leave both empty |

**3. Deploy:**

```bash
make up        # installs sysmon (asks for sudo once), builds the receiver image, deploys the lab
make status    # all nodes running
```

The first run pulls about 7 GB of images (SR Linux alone is 3.2 GB). SR Linux takes a minute or two to boot, and
the rates read correctly once Prometheus has a few minutes of samples.

**4. Open it:** Grafana at http://10.80.80.51:3000 (the `netpulse` folder holds the
dashboards), Prometheus at http://10.80.80.41:9090, Alertmanager at
http://10.80.80.61:9093. These are addresses on the lab's management bridge, so they work from
the lab host. From another machine, tunnel them: `ssh -L 3000:10.80.80.51:3000 <vm>`.

**5. Use it:**

```bash
nohup chaos/traffic_profile.sh > chaos/traffic_profile.log 2>&1 &   # day/night traffic for 24 h
chaos/bgp_flap.sh srl2 10.1.12.0 3 40                             # flap a BGP neighbour
python3 chaos/detect.py bgp_flap BGPSessionFlapping               # time to alert
make report                                                        # reports/<date>/report.md
make check                                                         # every static check, as in CI
make down                                                          # remove the lab (keeps data/)
```

## Design decisions

| Component | Choice | Why | Passed over |
|---|---|---|---|
| Lab orchestration | Containerlab | topology is one YAML file in git | GNS3/EVE-NG (GUI-driven, hard to share) |
| Router NOS | Nokia SR Linux | free image on ghcr.io, full YANG over gNMI, SNMP and BGP | vJunos (KVM, ~5 GB per node); cEOS (account needed); FRR (no native gNMI) |
| Collector | Telegraf | gNMI, SNMP and file-tail in one agent; processors map strings to numbers | gnmic (gNMI only) |
| Time-series store | Prometheus | industry default, PromQL, rules in git tested with promtool | InfluxDB (stretch goal) |
| Alert routing | Alertmanager | grouping, inhibition, silences separate from rules | Grafana-managed alerts (hard to review in a PR) |
| Dashboards | Grafana provisioned from JSON | reviewable, versioned, restored on make up | hand-built dashboards |
| sysmon feed | systemd + JSONL + Telegraf tail | sysmon unchanged and decoupled | sysmon in a container (/proc mixes views) |
| Analysis | Python + pandas on the Prometheus API | CSVs for Power BI, testable | Grafana-only reporting |

## Dashboards

All four are provisioned from [grafana/dashboards/](grafana/dashboards/) on `make up` and
cannot be changed in the UI (`allowUiUpdates: false`): a change is a reviewed JSON diff.
Captured under synthetic iperf3 load with `make screenshots`.

**Network overview:** BGP sessions, enabled-but-down interfaces, BGP session history, top
interfaces by traffic and by errors.
![Network overview dashboard](docs/img/network-overview.png)

**Interface drilldown:** one interface's traffic, state history, errors and discards, and its
gNMI and SNMP rates side by side. Pick the device and interface at the top.
![Interface drilldown dashboard](docs/img/interface-drilldown.png)

**Lab host:** the `sysmon` feed: CPU, memory, disk and load of the machine running the lab.
![Lab host dashboard](docs/img/lab-host.png)

**Pipeline health:** the telemetry pipeline watching itself: scrape targets, rule failures,
Telegraf buffer, gather errors and dropped metrics.
![Pipeline health dashboard](docs/img/pipeline-health.png)

## Alerts

Eight rules in [prometheus/rules/alerts.yml](prometheus/rules/alerts.yml), each with firing and
non-firing unit tests in [prometheus/tests/alerts_test.yml](prometheus/tests/alerts_test.yml) and a
runbook (meaning, first three diagnostic commands, likely causes).

| Alert | Severity | Fires when | For | Runbook |
|---|---|---|---|---|
| TelemetryMissing | critical | the scrape fails, or a device's gNMI stream stops | 2m | [runbook](docs/runbooks/TelemetryMissing.md) |
| BGPSessionDown | critical | a neighbour is not established | 1m | [runbook](docs/runbooks/BGPSessionDown.md) |
| InterfaceDown | critical | an admin-enabled interface is operationally down | 1m | [runbook](docs/runbooks/InterfaceDown.md) |
| BGPSessionFlapping | warning | 3+ up/down changes, or 2+ re-establishments, in 15 minutes | – | [runbook](docs/runbooks/BGPSessionFlapping.md) |
| InterfaceErrorsRising | warning | in or out errors above 1 packet/s | 5m | [runbook](docs/runbooks/InterfaceErrorsRising.md) |
| RouterCPUHigh | warning | 5-minute average CPU above 80% | 10m | [runbook](docs/runbooks/RouterCPUHigh.md) |
| HostDiskFillingSoon | warning | the lab host's root disk fills within 24 h at the 6 h trend | 30m | [runbook](docs/runbooks/HostDiskFillingSoon.md) |
| HostMemoryLow | warning | under 10% of the lab host's memory available | 5m | [runbook](docs/runbooks/HostMemoryLow.md) |

Alertmanager ([alertmanager/alertmanager.yml](alertmanager/alertmanager.yml)) groups alerts by
device. It sends critical alerts on a 30 s group interval and warnings on 2 minutes, and
TelemetryMissing inhibits a device's other alerts, because their data cannot be trusted. Measured
detection times (fault start to notification): 108-175 s; see [docs/findings.md](docs/findings.md).

## Analysis

`make report` answers five questions from the Prometheus API with pandas and writes
`report.md`, one chart and one CSV per question. The method is in
[analysis/README.md](analysis/README.md); the functions are pure and unit-tested. Excerpt from
the latest report, [reports/2026-12-06/report.md](reports/2026-12-06/report.md)
(4 h of data, synthetic lab traffic):

| Question | Answer |
|---|---|
| Which links need an upgrade? | None: busiest p95 is 63% of the assumed 50 Mbit/s (threshold 70%) |
| Which interfaces are degrading? | None to replace: every error burst lines up with an injected fault |
| Which BGP peers are unreliable? | srl1-srl2: one real drop not in the chaos log (14:31 UTC); 6 one-sample flaps are telemetry artefacts (counter flat) |
| How fast do we detect faults? | median 108-175 s from fault to notification; the `for` durations fit |
| Can we trust the data? | gNMI and SNMP agree within a median 0.18%: dashboards use gNMI |

![Detection time per fault type](reports/2026-12-06/q4_detection.png)

## Lab shortcuts vs production

| In this lab | In production | Why |
|---|---|---|
| gNMI TLS on the containerlab lab CA | certificates from a real CA (internal PKI) | the lab CA's key sits on the lab host; trust has to come from a CA you control and can revoke |
| SNMPv2c with a community string | SNMPv3 authPriv | v2c sends the community in clear text and has no per-user authentication |
| a single Prometheus | an HA pair, or remote_write to long-term storage (Thanos, Mimir) | one instance is a single point of failure and keeps 15 days at most |
| a single Alertmanager | an Alertmanager cluster (gossip on 9094) | alerts must still be delivered when one instance is down |
| credentials in `.env` | a secrets manager (Vault, cloud KMS), mounted as files | env vars leak through `docker inspect`, process listings and shell history |
| dial-in gNMI (Telegraf connects to each router) | dial-out gNMI (routers stream to collectors) at scale | with thousands of devices, the collector should not have to reach and track every router |

Smaller shortcuts (plain HTTP on Prometheus and Grafana, the factory admin account for gNMI,
the Telegram token in an environment variable) are flagged in the files where they live.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Image pulls fail with DNS errors (`lookup ghcr.io ... server misbehaving`) | Point Docker at a public resolver: `{"dns": ["1.1.1.1"]}` in `/etc/docker/daemon.json`, then `sudo systemctl restart docker`. |
| Pulls hang forever in a VirtualBox VM | IPv6 is broken through VirtualBox NAT. Disable it on that interface: `sudo sysctl -w net.ipv6.conf.enp0s3.disable_ipv6=1` (persist it in `/etc/sysctl.d/`). |
| A pasted heredoc wrote `$VARS` already expanded | Quote the delimiter: `cat > file << 'EOF'` keeps `$` literal. |
| The terminal prints garbage after an interactive tool | Run `reset`. |
| Rates are zero or absurd right after `make up` | `rate()` needs at least two samples in its window, and recording rules need a few evaluations. Wait 2-5 minutes. The analysis report also skips buckets with too few samples. |

## Roadmap

- **BMP routing events:** stream BGP updates via BMP into the pipeline, to see *why* a
  session or route changed, not only that it did.
- **IGP convergence:** add an IGP (IS-IS/OSPF) and measure convergence time after link faults
  with the existing chaos and event-log tooling.
- **Flow analytics:** sFlow/IPFIX from the routers for who-talks-to-whom, next to the counters.
- **Closed-loop remediation:** let selected alerts trigger a tested, reversible fix (for example
  draining a flapping link), with the same event log measuring time to repair.
