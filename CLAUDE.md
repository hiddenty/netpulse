\# netpulse: project rules for Claude Code



\## What this project is

A reproducible network telemetry lab. Nokia SR Linux routers in Containerlab;

Telegraf collects gNMI, SNMP and sysmon JSONL; Prometheus stores; Alertmanager

routes alerts; Grafana dashboards are provisioned as code; a pandas layer

produces analysis reports. Published on GitHub as a portfolio project.



\## Who you're working with

Femi: network engineer (CCNP track, MSc Telecoms). Knows routing, BGP, Linux,

bash, Python, pandas, SQL. New to streaming telemetry, Prometheus, PromQL and

Grafana provisioning. The goal is real expertise, not only a working repo.



\## Teaching mode (always on)

1\. Before creating or changing files, explain in plain language what you will

&#x20;  build, which concept it relies on, and why this approach beats the obvious

&#x20;  alternative. Then stop and wait for "go".

2\. One component per step. Never generate several services at once.

3\. After writing a file, walk through the non-obvious lines only.

4\. End each step with "Verify yourself": 2-4 commands for Femi to run and what

&#x20;  correct output looks like. Do not run them unless he asks.

5\. Flag every lab shortcut (self-signed TLS, skip-verify, SNMP v2c, default

&#x20;  passwords) and name the production alternative.

6\. When Femi asks "why", answer fully before continuing.

7\. On a bug, explain the root cause and how you diagnosed it before the fix.

8\. Never write files in docs/journal/. When asked to review them, flag

&#x20;  technical errors only; don't rewrite his wording.



\## Engineering rules

\- Pin every container image to an explicit version. Never use :latest.

\- Credentials go in .env (gitignored). Commit .env.example with placeholders.

\- Each component's config lives in its own folder (telegraf/, prometheus/,

&#x20; alertmanager/, grafana/, lab/).

\- Validate before declaring done: promtool check config/rules, promtool test

&#x20; rules, amtool check-config, telegraf config validation.

\- Ask before running containerlab destroy, docker system prune, or anything

&#x20; that deletes data.

\- Conventional commits: feat:, fix:, docs:, test:, chore:.

\- Append an entry to docs/PROGRESS.md at the end of every step (timestamp

&#x20; with timezone, what, why, files changed, verified yes/no). Newest first.



\## Current phase

Phases 1-10 done: SR Linux eBGP lab (lab/); gNMI/SNMP exploration and telemetry map (docs/telemetry-map.md); Telegraf collection with Prometheus exposition (telegraf/, docs/labels.md); Prometheus with recording rules, `make check` and CI (prometheus/, .github/); sysmon JSONL via systemd + Telegraf tail (sysmon/, docs/sysmon-schema.md); Grafana with a provisioned datasource and four dashboards as code (grafana/, `make check-grafana`); alerting with 8 unit-tested rules, runbooks and Alertmanager -> webhook receiver (prometheus/rules/alerts.yml, docs/runbooks/, alertmanager/); chaos fault-injection scripts with event log and detection-time findings (chaos/, docs/findings.md); pandas health report answering five questions, with tests and CI (analysis/, reports/, `make report`). README, final CI (yamllint, promtool, amtool, telegraf config check, link check, pytest) and screenshots (docs/img/). Current phase: Released v1.0.0. (Update this line at the end of every phase.)

