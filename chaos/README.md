# chaos: fault injection

Scripts that break the lab on purpose, so the telemetry, dashboards and alerts
can be tested against known faults. Run them from the repo root while the lab
is up (`make up`). Each script:
- checks its arguments,
- prints what it does,
- restores the lab on exit, Ctrl-C included,
- appends a `start` and an `end` event to `chaos/events.jsonl`.

`chaos/events.jsonl` is gitignored runtime data.

| Script | Fault | Expected alert |
|---|---|---|
| `bgp_flap.sh <node> <neighbour> <count> <interval>` | neighbour admin disable/enable via sr_cli | BGPSessionFlapping (both ends) |
| `link_down.sh <node> <interface> <duration>` | interface admin-disable, then restore | InterfaceDown on the far end, BGPSessionDown |
| `impair.sh <node> <interface> <loss%> <duration>` | netem random loss (`containerlab tools netem`) | none: clean loss moves no error/discard counter |
| `kill_collector.sh <duration>` | stop, then start Telegraf | TelemetryMissing (telegraf + every router) |
| `traffic_profile.sh [hours]` | iperf3 client1 -> client2, rate by hour of day | none (background load) |

Examples:

```bash
chaos/bgp_flap.sh srl2 10.1.12.0 3 40
chaos/link_down.sh srl2 ethernet-1/1 150
chaos/impair.sh srl1 ethernet-1/2 20 90
chaos/kill_collector.sh 200
nohup chaos/traffic_profile.sh > chaos/traffic_profile.log 2>&1 &
```

Measure detection time for the latest run of a fault (event to pending, to
firing, to the alert-receiver):

```bash
python3 chaos/detect.py bgp_flap BGPSessionFlapping
python3 chaos/detect.py impair --any --timeout 300   # report any alert at all
```

Event line format (UTC, ISO 8601):

```json
{"ts":"2026-12-06T15:02:51Z","fault":"bgp_flap","target":"srl2","params":{"neighbour":"10.1.12.0","count":3,"interval_s":40},"phase":"start"}
```

Results, detection times and the fixes they led to: [docs/findings.md](../docs/findings.md).
