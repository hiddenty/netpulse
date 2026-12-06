# Runbooks

One file per alert in `prometheus/rules/alerts.yml`; each alert's
`runbook_url` annotation points here (repo-relative).

Each runbook has: what the alert means, the first three diagnostic commands,
likely causes. Commands run on the lab host from the repo root
(`~/projectNetpulse`) and are exact: a bot sets these variables from the
alert's labels and runs them as written.

| Variable | Alert label | Example |
|---|---|---|
| `DEVICE` | `device` | `srl2`, `labhost`, `telegraf` |
| `PEER` | `peer` | `10.1.12.0` |
| `INTERFACE` | `interface` | `ethernet-1/1` |

Router containers are `clab-netpulse-$DEVICE`. Prometheus is
http://10.80.80.41:9090, Telegraf's exposition http://10.80.80.31:9273/metrics,
Alertmanager http://10.80.80.61:9093, the alert log `data/alerts/alerts.jsonl`.
