# netpulse health report, 2026-12-06

Generated 2026-12-06 16:27 UTC by `python -m analysis.report --window 24h` from Prometheus (raw counters every 15s), `chaos/events.jsonl` and `data/alerts/alerts.jsonl`.

> **All traffic in this report is synthetic lab traffic.** It comes from iperf3 between two lab clients (`chaos/traffic_profile.sh`, 2-40 Mbit/s by hour of day) and from faults injected on purpose (`chaos/`). The figures describe a containerlab lab on one laptop, not a production network; the decisions show how the method would be used.

## Data window

- Requested: **24h**, 2026-12-05 16:27 to 2026-12-06 16:27 UTC.
- Data found: **2026-12-06 12:21 to 16:27 UTC = 4 h 06 min**.
- **Prometheus holds less than the requested window**: its oldest sample is 2026-12-06 12:21 UTC. Every figure below covers the 4 h 06 min that exist, not 24h.
- Telemetry gaps (no gNMI sample for more than 60 s): 15:43:15–15:47:00 (4 min). Gaps are left out of every rate and of BGP availability (unknown, not zero).
- Chaos faults injected in the window: bgp_flap ×2, impair ×2, kill_collector ×1, link_down ×2 (`chaos/events.jsonl`). Errors, flaps and alerts near them are expected.

## 1. Which links need an upgrade?

**Metric:** p95 utilisation per interface, flagged above 70%.

**Method:** gNMI byte counters (in and out) → per-interval increase, reset-aware, gaps dropped → 5-minute average rates (capacity planning ignores 10-second spikes) → utilisation = rate / capacity → 95th percentile per direction; the busier direction is shown. Capacity is **assumed 50 Mbit/s per link**: the measured clean ceiling of the containerlab software dataplane (`docs/findings.md`), not the nominal port speed, which the lab cannot reach.

| Device | Interface | Busier dir. | p95 util % | Peak 5-min % | p95 Mbit/s | > 70% |
|---|---|---|---|---|---|---|
| srl1 | ethernet-1/2 | out | 62.8 | 62.8 | 31.4 | no |
| srl1 | ethernet-1/3 | in | 62.8 | 62.8 | 31.4 | no |
| srl3 | ethernet-1/2 | in | 62.8 | 63.0 | 31.4 | no |
| srl3 | ethernet-1/3 | out | 62.8 | 63.0 | 31.4 | no |
| srl2 | ethernet-1/1 | in | 0.0 | 0.0 | 0.0 | no |
| srl1 | ethernet-1/1 | out | 0.0 | 0.0 | 0.0 | no |
| srl2 | ethernet-1/2 | out | 0.0 | 0.0 | 0.0 | no |
| srl3 | ethernet-1/1 | in | 0.0 | 0.0 | 0.0 | no |

![Q1 utilisation](q1_utilisation.png)

**Decision (capacity spend):** No link's p95 is above 70%: **no capacity spend indicated**. Busiest: srl1 ethernet-1/2 (out) at p95 63% (31.4 Mbit/s). Re-run over at least a full week before deciding on real money.

## 2. Which interfaces are degrading?

**Metric:** errors or discards per million packets, ranked.

**Method:** gNMI in/out error, discard and packet counters → reset-aware increases over the window (gaps dropped) → (errors + discards) / (in + out packets) × 10⁶. Per million packets makes a busy link and a quiet one comparable. Only interfaces with at least 100,000 packets are ranked: below that a ratio is noise (3 discards on a BGP-only link read as 1,000 per million). `worst_at` is the sample interval with the largest increase, checked against chaos events.

| # | Device | Interface | Packets | Errors | Discards | Per million | Worst at (UTC) |
|---|---|---|---|---|---|---|---|
| 1 | srl3 | ethernet-1/2 | 7,252,258 | 1,204 | 17 | 168.4 | 15:36:15 |
| 2 | srl1 | ethernet-1/2 | 7,254,551 | 750 | 9 | 104.6 | 15:36:15 |
| 3 | srl1 | ethernet-1/3 | 7,252,168 | 543 | 141 | 94.3 | 15:36:15 |
| 4 | srl3 | ethernet-1/3 | 7,249,176 | 300 | 9 | 42.6 | 15:36:15 |
| – | srl1 | ethernet-1/1 | 3,004 | 0 | 28 | 9,320.9 | 15:33:15 |
| – | srl2 | ethernet-1/1 | 2,986 | 0 | 12 | 4,018.8 | 12:55:00 |
| – | srl2 | ethernet-1/2 | 2,837 | 0 | 10 | 3,524.9 | 12:46:30 |
| – | srl3 | ethernet-1/1 | 2,836 | 0 | 8 | 2,820.9 | 12:53:00 |

![Q2 degradation](q2_degradation.png)

**Decision (which optic or cable to replace):** srl3 ethernet-1/2: 168 per million, worst at 15:36 UTC, during chaos link_down srl2 (15:30), impair srl1 (15:33); srl1 ethernet-1/2: 105 per million, worst at 15:36 UTC, during chaos link_down srl2 (15:30), impair srl1 (15:33); srl1 ethernet-1/3: 94 per million, worst at 15:36 UTC, during chaos link_down srl2 (15:30), impair srl1 (15:33); srl3 ethernet-1/3: 43 per million, worst at 15:36 UTC, during chaos link_down srl2 (15:30), impair srl1 (15:33). **No optic or cable to replace:** every interface's worst error burst lines up with an injected fault (within 5 minutes of a chaos run; causes in `docs/findings.md`). Recheck if errors appear outside chaos windows. Not ranked (4 interfaces under 100,000 packets): 0 errors and 58 discards in total, too few packets for a ratio to mean anything.

## 3. Which BGP peers are unreliable?

**Metric:** flap count and availability % per peer.

**Method:** gNMI `session-state` per peer, each sample held until the next (sample-and-hold). Availability = time established / time observed; telemetry gaps are unobserved, not down. A flap = established → any other state. The router's `established-transitions` counter (reset-aware) is shown too: it also catches flaps shorter than the 15 s sample step.

| Device | Peer | Availability % | Downtime s | Flaps | Transitions (counter) |
|---|---|---|---|---|---|
| srl1 | 10.1.12.1 | 93.306 | 975 | 10 | 9 |
| srl2 | 10.1.12.0 | 93.306 | 975 | 10 | 9 |
| srl1 | 10.1.13.1 | 99.897 | 15 | 1 | 0 |
| srl2 | 10.1.23.1 | 99.897 | 15 | 1 | 0 |
| srl3 | 10.1.13.0 | 99.897 | 15 | 1 | 0 |
| srl3 | 10.1.23.0 | 99.897 | 15 | 1 | 0 |

![Q3 BGP](q3_bgp.png)

**Decision (which peering to escalate):** 24 flaps: 16 inside chaos fault windows (±2 min), 6 unconfirmed, 2 unexplained. Unconfirmed (14:00:45 UTC): one non-established sample, but the router's established-transitions counter did not move, so the session never re-established: a telemetry artefact, not a drop. It still costs a 15 s sample of 'downtime', which over a few hours is enough to dip a peer under 99.9%: availability is only as fine as the sample step. **Escalate / investigate:** srl1→10.1.12.1 (1 real drop(s) not in the chaos log, first 14:31:15 UTC), srl2→10.1.12.0 (1 real drop(s) not in the chaos log, first 14:31:15 UTC). In production: a peer with real drops below 99.9% availability, or 3+ drops a day, goes to the peer's NOC.

## 4. How fast do we detect faults?

**Metric:** detection time per fault type, median and worst.

**Method:** each chaos fault's `start` event (`chaos/events.jsonl`) joined to the first **firing** notification of the expected alert in the alert-receiver log (`data/alerts/alerts.jsonl`), received within 15 minutes and before the next fault started, for an alert that started after the fault. That is the full path an operator sees: collection, scrape, rule `for`, Alertmanager grouping, webhook. A run with no such notification is **missed**.

| Fault | Expected alert | Runs | Detected | Missed | Median s | Worst s | Rule `for` s | Median − for s |
|---|---|---|---|---|---|---|---|---|
| bgp_flap | BGPSessionFlapping | 2 | 2 | 0 | 114 | 156 | 0 | 114 |
| impair | (none) | 2 | 0 | 0 | – | – | – | – |
| kill_collector | TelemetryMissing | 1 | 1 | 0 | 175 | 175 | 120 | 55 |
| link_down | InterfaceDown | 2 | 1 | 1 | 108 | 108 | 60 | 48 |

Per run:

| Start (UTC) | Fault | Target | Outcome | Alert | Devices | Detection s |
|---|---|---|---|---|---|---|
| 15:02:51 | bgp_flap | srl2 | detected | BGPSessionFlapping | srl1,srl2 | 156 |
| 15:14:29 | link_down | srl2 | missed |  |  | – |
| 15:25:48 | bgp_flap | srl2 | detected | BGPSessionFlapping | srl1,srl2 | 72 |
| 15:30:12 | link_down | srl2 | detected | InterfaceDown | srl1 | 108 |
| 15:33:28 | impair | srl1 | silent |  |  | – |
| 15:43:17 | kill_collector | telegraf | detected | TelemetryMissing | srl1,srl2,srl3,telegraf | 175 |
| 15:56:21 | impair | srl1 | silent |  |  | – |

![Q4 detection](q4_detection.png)

**Decision (are the alert `for` durations right?):** bgp_flap: median 114 s, worst 156 s, of which the rule's `for` is 0 s; kill_collector: median 175 s, worst 175 s, of which the rule's `for` is 120 s; link_down: median 108 s, worst 108 s, of which the rule's `for` is 60 s. For bgp_flap the `for` is under half the delay: the pipeline (Telegraf flush, scrape, rule evaluation: up to ~40 s) and Alertmanager grouping (30 s) dominate, so a shorter `for` would buy little and add false pages. For kill_collector (69%), link_down (56%) the `for` is most of the delay: that is the price of not paging on short blips. Shorten it only if outages shorter than the `for` matter. **Verdict: keep the `for` values unless shorter outages of those types must page.** **Missed runs:** link_down ×1. A missed run means the alert never reached the receiver as firing. Find its cause before trusting the median (the link_down miss and its fix are in `docs/findings.md`). impair: 2 of 2 run(s) raised no alert, as expected (clean loss moves no counter).

## 5. Can we trust the data?

**Metric:** gap between gNMI and SNMP rates per interface.

**Method:** byte counters from both sources → reset-aware rates in the same 5-minute buckets → gap = (SNMP − gNMI) / gNMI per bucket, where gNMI carries at least 0.1 Mbit/s (a percentage of an idle link is noise). Bias = median signed gap (which source reads higher); coverage = share of buckets in which each source had data. A bucket is compared only if both sources' samples span at least 90% of it: partial buckets (start-up, collector restart) compare different stretches of time. SNMP is polled every 30 s, so part of any per-bucket gap is poll timing (at most 30 s of 300 s), which should average out.

| Device | Interface | Dir. | Buckets compared | Median |gap| % | p95 |gap| % | Bias % | Worst bucket | gNMI cover % | SNMP cover % |
|---|---|---|---|---|---|---|---|---|---|
| srl3 | ethernet-1/3 | out | 9 | 0.24 | 49.17 | -0.00 | 12:25:00 | 100 | 100 |
| srl3 | ethernet-1/2 | in | 9 | 0.24 | 49.17 | -0.00 | 12:25:00 | 100 | 100 |
| srl3 | ethernet-1/2 | out | 6 | 0.19 | 3.09 | -0.17 | 16:00:00 | 100 | 100 |
| srl3 | ethernet-1/3 | in | 6 | 0.19 | 3.09 | -0.17 | 16:00:00 | 100 | 100 |
| srl1 | ethernet-1/3 | out | 6 | 0.17 | 3.46 | -0.07 | 16:00:00 | 100 | 100 |
| srl1 | ethernet-1/2 | in | 6 | 0.17 | 3.46 | -0.07 | 16:00:00 | 100 | 100 |
| srl1 | ethernet-1/3 | in | 9 | 0.10 | 49.87 | +0.00 | 12:25:00 | 100 | 100 |
| srl1 | ethernet-1/2 | out | 9 | 0.10 | 49.87 | +0.00 | 12:25:00 | 100 | 100 |
| srl1 | ethernet-1/1 | in | 0 | – | – | – | – | 100 | 100 |
| srl1 | ethernet-1/1 | out | 0 | – | – | – | – | 100 | 100 |
| srl2 | ethernet-1/1 | in | 0 | – | – | – | – | 100 | 100 |
| srl2 | ethernet-1/1 | out | 0 | – | – | – | – | 100 | 100 |
| srl2 | ethernet-1/2 | in | 0 | – | – | – | – | 100 | 100 |
| srl2 | ethernet-1/2 | out | 0 | – | – | – | – | 100 | 100 |
| srl2 | ethernet-1/3 | in | 0 | – | – | – | – | 0 | 100 |
| srl2 | ethernet-1/3 | out | 0 | – | – | – | – | 0 | 100 |
| srl3 | ethernet-1/1 | in | 0 | – | – | – | – | 100 | 100 |
| srl3 | ethernet-1/1 | out | 0 | – | – | – | – | 100 | 100 |

![Q5 source agreement](q5_source_agreement.png)

**Decision (which source dashboards should use):** Across 8 interface-directions with traffic, the sources differ by a median 0.18% (worst p95 49.9%), bias -0.04%. The largest gaps: 12:25 (lab start-up); 16:00 (traffic rate change to 30 Mbit/s, chaos impair). **Dashboards should use gNMI**: it agrees with SNMP, samples every 10 s instead of 30 s, and streams state changes the moment they happen. Keep SNMP as the cross-check. Only SNMP reports srl2 ethernet-1/3: SNMP is the fallback there.

---

Files: [`q1_utilisation.csv`](q1_utilisation.csv), [`q2_degradation.csv`](q2_degradation.csv), [`q3_bgp.csv`](q3_bgp.csv), [`q4_detection.csv`](q4_detection.csv), [`q5_source_agreement.csv`](q5_source_agreement.csv). Method and code: `analysis/metrics.py` (tested in `analysis/tests/`).
