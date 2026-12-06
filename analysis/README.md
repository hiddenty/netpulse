# analysis: Prometheus to pandas health report

Answers five questions about the lab from Prometheus, with plain pandas:

| # | Question | Metric | Decision it informs |
|---|---|---|---|
| 1 | Which links need an upgrade? | p95 utilisation per interface, flagged above 70% | capacity spend |
| 2 | Which interfaces are degrading? | errors or discards per million packets, ranked | which optic or cable to replace |
| 3 | Which BGP peers are unreliable? | flap count and availability % per peer | which peering to escalate |
| 4 | How fast do we detect faults? | detection time per fault type, median and worst | whether alert `for` durations are right |
| 5 | Can we trust the data? | gap between gNMI and SNMP rates per interface | which source dashboards should use |

```bash
make report                 # last 24 h (or as much as Prometheus holds)
make report WINDOW=6h
make test-analysis          # unit tests, no lab needed (also part of make check)
```

Output: `reports/<UTC date>/report.md`, one PNG and one CSV per question. Both
targets run in `netpulse/analysis:<tag>` (`analysis/Dockerfile`: pinned Python and
`requirements.txt`), so the host needs only Docker. Without Docker:
`pip install -r analysis/requirements.txt`, then
`PROM_URL=http://10.80.80.41:9090 python -m analysis.report --window 24h`.

## Layout

| File | Role |
|---|---|
| `prom.py` | `query_range()`: Prometheus range query to a tidy DataFrame (timestamp, one column per label, value). Splits long ranges into chunks under the 11,000-point limit. `PROM_URL` from the environment. |
| `metrics.py` | One pure function per question (DataFrames in, DataFrame out), plus the helpers they share. No I/O, so every function is unit-tested. |
| `charts.py` | One matplotlib PNG per question. |
| `report.py` | The I/O: fetch, call the metrics, write `report.md`, PNGs, CSVs. States the real data window if Prometheus holds less than requested. |
| `tests/` | pytest with small hand-made frames, including counter resets and gaps. |
| `explore.ipynb` | Scratch notebook. Not part of the report path. |

## Method choices worth knowing

- **Rates come from raw counters, not PromQL `rate()`.** That way a counter reset
  (the value falls, so the increase is the new value) and a gap (no samples, so
  the increase is unknown and left out, never zero) are explicit and tested.
- **Utilisation uses 5-minute averages.** Capacity planning does not buy links for
  10-second spikes. Capacity is an **assumption** (`--capacity-mbps`, default 50):
  the clean ceiling of the containerlab software dataplane (`docs/findings.md`),
  not the nominal port speed.
- **Error ratios need volume.** Interfaces with fewer than `--min-packets`
  (default 100,000) in the window are listed but not ranked: 3 discards on a
  BGP-only link would read as 1,000 per million.
- **A BGP flap needs the router to agree.** A state flap that the
  `established-transitions` counter does not confirm is classed as a telemetry
  artefact, and one inside a chaos fault window as injected. Only the rest is
  escalated.
- **Detection = event to receiver.** The start event in `chaos/events.jsonl` is
  matched to the first *firing* notification of the expected alert in the
  alert-receiver log. That is the whole path an operator waits through.

## Lab shortcuts

- `PROM_URL` is plain HTTP with no authentication: Prometheus is reachable only
  on the lab's management bridge. In production, put Prometheus behind TLS and
  authentication (reverse proxy or `web.yml`) and give the client a CA bundle
  and credentials from the environment.
- Traffic is synthetic (`chaos/traffic_profile.sh`) and faults are injected, so the
  report's decisions show the method, not the state of a real network.
