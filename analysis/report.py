"""netpulse health report: five questions, answered from Prometheus.

    PROM_URL=http://10.80.80.41:9090 python -m analysis.report --window 24h

Writes reports/<UTC date>/report.md plus one PNG and one CSV per question.
This module does the I/O (Prometheus, chaos/events.jsonl, the alert-receiver
log, files); the answers come from the pure functions in analysis/metrics.py.
If Prometheus holds less history than --window, the report uses what exists
and says so: every figure states the real window.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from analysis import charts, metrics, prom

# Fault type -> the alert(s) that should detect it (chaos/README.md).
EXPECTED = {
    "bgp_flap": ["BGPSessionFlapping"],
    "link_down": ["InterfaceDown"],
    "kill_collector": ["TelemetryMissing"],
    "impair": [],  # clean loss moves no counter: no alert expected (docs/findings.md)
}
DEGRADATION_COUNTERS = ("in_packets", "out_packets", "in_error_packets", "out_error_packets",
                        "in_discarded_packets", "out_discarded_packets")
DETECTION_HORIZON_S = 900
ESCALATE_BELOW_PCT = 99.9


# --- input --------------------------------------------------------------------

def parse_args(argv=None):
    ap = argparse.ArgumentParser(prog="python -m analysis.report", description=__doc__.split("\n")[0])
    ap.add_argument("--window", default="24h", help="how far back to look (24h, 90m, 7d); default 24h")
    ap.add_argument("--step", default="15s", help="sample spacing; default 15s = the scrape interval")
    ap.add_argument("--capacity-mbps", type=float, default=50.0,
                    help="link capacity for utilisation; default 50 = the clean ceiling of the "
                         "containerlab dataplane (docs/findings.md)")
    ap.add_argument("--threshold", type=float, default=70.0, help="upgrade flag, %% of capacity")
    ap.add_argument("--min-packets", type=float, default=100_000,
                    help="packets an interface needs in the window before its error ratio is ranked")
    ap.add_argument("--events", default="chaos/events.jsonl")
    ap.add_argument("--alerts", default="data/alerts/alerts.jsonl")
    ap.add_argument("--out", default="reports")
    ap.add_argument("--end", help="end of the window, ISO 8601 UTC (default: now)")
    return ap.parse_args(argv)


def fetch(query: str, start, end, step_s: float, cols: list[str], **const) -> pd.DataFrame:
    """query_range, keeping only `cols` (+ constant columns), so an empty result
    still has the columns the metrics expect."""
    df = prom.query_range(query, start, end, step_s)
    df = df.reindex(columns=["timestamp", *cols, "value"])
    for k, v in const.items():
        df[k] = v
    return df


def load_jsonl(path: str, time_cols: list[str], cols: list[str]) -> pd.DataFrame:
    p = Path(path)
    rows = []
    if p.exists():
        for line in p.read_text().splitlines():
            if line.strip():
                rows.append(json.loads(line))
    df = pd.DataFrame(rows).reindex(columns=cols)
    for c in time_cols:
        df[c] = pd.to_datetime(df[c], utc=True, format="ISO8601")
    return df


# --- formatting helpers -------------------------------------------------------

def human(seconds: float) -> str:
    if pd.isna(seconds):
        return "–"
    s = float(seconds)
    if s < 120:
        return f"{s:.0f} s"
    if s < 7200:
        return f"{s / 60:.0f} min"
    h, m = divmod(round(s / 60), 60)
    return f"{h} h {m:02d} min"


def md_table(df: pd.DataFrame, spec: list[tuple[str, str, str]]) -> str:
    """spec: (column, header, format) with format a str.format spec or 'time'."""
    if df.empty:
        return "_(no rows)_"
    out = ["| " + " | ".join(h for _, h, _ in spec) + " |",
           "|" + "|".join("---" for _ in spec) + "|"]
    for _, row in df.iterrows():
        cells = []
        for col, _, f in spec:
            v = row[col]
            if pd.api.types.is_scalar(v) and pd.isna(v):
                cells.append("–")
            elif f == "time":
                cells.append(pd.Timestamp(v).strftime("%H:%M:%S") if pd.notna(v) else "–")
            elif f == "bool":
                cells.append("**yes**" if v else "no")
            else:
                cells.append(format(v, f) if f else str(v))
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


def runs_near(t, runs: pd.DataFrame, margin_s: float = 300) -> pd.DataFrame:
    m = pd.Timedelta(seconds=margin_s)
    return runs[(runs["start"] - m <= t) & (t <= runs["end"] + m)]


def context(t, data_start, gaps, runs, events) -> str:
    """What else happened around time t: lab start-up, a telemetry gap, a
    traffic rate change (traffic_profile.sh), a chaos run."""
    if pd.isna(t):
        return ""
    near = []
    if t - data_start <= pd.Timedelta(minutes=10):
        near.append("lab start-up")
    for gs, ge, _ in gaps:
        if gs - pd.Timedelta(minutes=5) <= t <= ge + pd.Timedelta(minutes=5):
            near.append("telemetry gap")
    five = pd.Timedelta(minutes=5)
    steps = events[(events["fault"] == "traffic") & (events["phase"] == "start")
                   & (events["ts"] >= t - five) & (events["ts"] <= t + five)]
    near += [f"traffic rate change to {e['params'].get('rate_mbps')} Mbit/s"
             for _, e in steps.iterrows() if isinstance(e["params"], dict)]
    near += [f"chaos {r.fault}" for r in runs_near(t, runs).itertuples()]
    return ", ".join(dict.fromkeys(near)) or "nothing logged"


def telemetry_gaps(samples: pd.DataFrame, max_gap_s: float) -> list[tuple]:
    """Stretches with no sample from any series longer than max_gap_s."""
    t = samples["timestamp"].drop_duplicates().sort_values().reset_index(drop=True)
    d = t.diff().dt.total_seconds()
    return [(t[i - 1], t[i], d[i]) for i in d.index[d > max_gap_s]]


# --- the report ---------------------------------------------------------------

def main(argv=None) -> int:
    a = parse_args(argv)
    window = pd.Timedelta(a.window)
    step_s = pd.Timedelta(a.step).total_seconds()
    max_gap_s = 4 * step_s
    end = pd.Timestamp(a.end) if a.end else prom.now_utc().floor(f"{int(step_s)}s")
    if end.tzinfo is None:
        end = end.tz_localize("UTC")
    start = end - window
    capacity_bps = a.capacity_mbps * 1e6
    print(f"window {a.window}: {start:%Y-%m-%d %H:%M} -> {end:%Y-%m-%d %H:%M} UTC, step {a.step}")

    # Fetch. Labels kept per metric: only what the questions group by.
    octets = pd.concat([
        fetch(f'interface_{d}_octets{{source=~"gnmi|snmp"}}', start, end, step_s,
              ["device", "interface", "source"], direction=d)
        for d in ("in", "out")], ignore_index=True)
    counters = pd.concat([
        fetch(f'interface_{c}{{source="gnmi"}}', start, end, step_s, ["device", "interface"],
              counter=c)
        for c in DEGRADATION_COUNTERS], ignore_index=True)
    state = fetch('bgp_neighbor_session_state{source="gnmi"}', start, end, step_s, ["device", "peer"])
    transitions = fetch('bgp_neighbor_established_transitions{source="gnmi"}', start, end, step_s,
                        ["device", "peer"])
    rules = prom.alert_rules()
    events = load_jsonl(a.events, ["ts"], ["ts", "fault", "target", "phase", "params"])
    alerts = load_jsonl(a.alerts, ["receivedAt", "startsAt"],
                        ["receivedAt", "alertname", "status", "device", "startsAt"])
    events = events[(events["ts"] >= start) & (events["ts"] <= end)]
    alerts = alerts[(alerts["receivedAt"] >= start) & (alerts["receivedAt"] <= end)]

    all_ts = pd.concat([octets["timestamp"], counters["timestamp"], state["timestamp"]])
    if all_ts.empty:
        print("ERROR: Prometheus returned no data in the window", file=sys.stderr)
        return 1
    data_start, data_end = all_ts.min(), all_ts.max()
    real_s = (data_end - data_start).total_seconds()
    short = data_start > start + pd.Timedelta(seconds=2 * step_s)
    gnmi_octets = octets[octets["source"] == "gnmi"]
    gaps = telemetry_gaps(gnmi_octets, max_gap_s)

    # Answer.
    q1 = metrics.link_utilisation(gnmi_octets, capacity_bps, a.threshold / 100, max_gap_s=max_gap_s)
    runs = metrics.chaos_runs(events)
    q2 = metrics.interface_degradation(counters, a.min_packets, max_gap_s)
    q3 = metrics.bgp_reliability(state, transitions, max_gap_s)
    flaps = metrics.classify_flaps(state, transitions, runs)
    q4_runs = metrics.detection_times(events, alerts, EXPECTED, rules, DETECTION_HORIZON_S)
    q4 = metrics.detection_summary(q4_runs)
    q5 = metrics.source_agreement(octets, max_gap_s=max_gap_s)

    out = Path(a.out) / f"{end:%Y-%m-%d}"
    out.mkdir(parents=True, exist_ok=True)
    stems = ["q1_utilisation", "q2_degradation", "q3_bgp", "q4_detection", "q5_source_agreement"]
    for stem, df in zip(stems, [q1, q2, q3, q4, q5]):
        df.to_csv(out / f"{stem}.csv", index=False, float_format="%.3f",
                  date_format="%Y-%m-%dT%H:%M:%SZ")

    sub = (f"netpulse lab · synthetic traffic · data {data_start:%Y-%m-%d %H:%M}–"
           f"{data_end:%H:%M} UTC ({human(real_s)})")
    charts.utilisation(q1, a.threshold, a.capacity_mbps, out / f"{stems[0]}.png", sub)
    charts.degradation(q2, out / f"{stems[1]}.png", sub)
    charts.bgp(q3, flaps, out / f"{stems[2]}.png", sub)
    charts.detection(q4_runs, q4, out / f"{stems[3]}.png", sub)
    charts.source_agreement(q5, out / f"{stems[4]}.png", sub)

    md = render(a, start, end, data_start, data_end, real_s, short, gaps, runs, events, stems,
                q1, q2, q3, flaps, q4_runs, q4, q5)
    (out / "report.md").write_text(md)
    print(f"wrote {out}/report.md, 5 PNG, 5 CSV (data window {human(real_s)})")
    return 0


def render(a, start, end, data_start, data_end, real_s, short, gaps, runs, events, stems,
           q1, q2, q3, flaps, q4_runs, q4, q5) -> str:
    L = []
    w = L.append
    w(f"# netpulse health report, {end:%Y-%m-%d}\n")
    w(f"Generated {end:%Y-%m-%d %H:%M} UTC by `python -m analysis.report --window {a.window}` "
      f"from Prometheus (raw counters every {a.step}), `{a.events}` and `{a.alerts}`.\n")
    w("> **All traffic in this report is synthetic lab traffic.** It comes from iperf3 between "
      "two lab clients (`chaos/traffic_profile.sh`, 2-40 Mbit/s by hour of day) and from faults "
      "injected on purpose (`chaos/`). The figures describe a containerlab lab on one laptop, "
      "not a production network; the decisions show how the method would be used.\n")

    w("## Data window\n")
    w(f"- Requested: **{a.window}**, {start:%Y-%m-%d %H:%M} to {end:%Y-%m-%d %H:%M} UTC.")
    w(f"- Data found: **{data_start:%Y-%m-%d %H:%M} to {data_end:%H:%M} UTC = {human(real_s)}**.")
    if short:
        w(f"- **Prometheus holds less than the requested window**: its oldest sample is "
          f"{data_start:%Y-%m-%d %H:%M} UTC. Every figure below "
          f"covers the {human(real_s)} that exist, not {a.window}.")
    if gaps:
        txt = "; ".join(f"{s:%H:%M:%S}–{e:%H:%M:%S} ({human(d)})" for s, e, d in gaps)
        w(f"- Telemetry gaps (no gNMI sample for more than {human(4 * pd.Timedelta(a.step).total_seconds())}): "
          f"{txt}. Gaps are left out of every rate and of BGP availability (unknown, not zero).")
    else:
        w("- No telemetry gaps.")
    if not runs.empty:
        counts = runs.groupby("fault").size()
        w("- Chaos faults injected in the window: "
          + ", ".join(f"{f} ×{n}" for f, n in counts.items())
          + " (`chaos/events.jsonl`). Errors, flaps and alerts near them are expected.")
    w("")

    # Q1
    flagged = q1[q1["flagged"]] if not q1.empty else q1
    w("## 1. Which links need an upgrade?\n")
    w(f"**Metric:** p95 utilisation per interface, flagged above {a.threshold:.0f}%.\n")
    w("**Method:** gNMI byte counters (in and out) → per-interval increase, reset-aware, gaps "
      "dropped → 5-minute average rates (capacity planning ignores 10-second spikes) → "
      "utilisation = rate / capacity → 95th percentile per direction; the busier direction is "
      f"shown. Capacity is **assumed {a.capacity_mbps:g} Mbit/s per link**: the measured clean "
      "ceiling of the containerlab software dataplane (`docs/findings.md`), not the nominal "
      "port speed, which the lab cannot reach.\n")
    w(md_table(q1, [("device", "Device", ""), ("interface", "Interface", ""),
                    ("worst_direction", "Busier dir.", ""), ("p95_util_pct", "p95 util %", ".1f"),
                    ("peak_util_pct", "Peak 5-min %", ".1f"), ("p95_mbps", "p95 Mbit/s", ".1f"),
                    ("flagged", f"> {a.threshold:.0f}%", "bool")]))
    w(f"\n![Q1 utilisation]({stems[0]}.png)\n")
    if q1.empty:
        dec = "No traffic data in the window: no capacity decision possible."
    elif flagged.empty:
        top = q1.iloc[0]
        dec = (f"No link's p95 is above {a.threshold:.0f}%: **no capacity spend indicated**. "
               f"Busiest: {top['device']} {top['interface']} ({top['worst_direction']}) at "
               f"p95 {top['p95_util_pct']:.0f}% ({top['p95_mbps']:.1f} Mbit/s). Re-run over at "
               "least a full week before deciding on real money.")
    else:
        names = ", ".join(f"{r.device} {r.interface} ({r.p95_util_pct:.0f}%)" for r in flagged.itertuples())
        dec = (f"**Upgrade candidates: {names}.** Their p95 5-minute load is above "
               f"{a.threshold:.0f}% of capacity, so bursts above it are routine, not exceptional. "
               "Confirm over a full week, then budget the upgrade (or rebalance traffic).")
    w(f"**Decision (capacity spend):** {dec}\n")

    # Q2
    w("## 2. Which interfaces are degrading?\n")
    w("**Metric:** errors or discards per million packets, ranked.\n")
    w("**Method:** gNMI in/out error, discard and packet counters → reset-aware increases over "
      "the window (gaps dropped) → (errors + discards) / (in + out packets) × 10⁶. Per million "
      "packets makes a busy link and a quiet one comparable. Only interfaces with at least "
      f"{a.min_packets:,.0f} packets are ranked: below that a ratio is noise (3 discards on a "
      "BGP-only link read as 1,000 per million). `worst_at` is the sample interval with the "
      "largest increase, checked against chaos events.\n")
    w(md_table(q2, [("rank", "#", ""), ("device", "Device", ""), ("interface", "Interface", ""),
                    ("packets", "Packets", ",.0f"), ("errors", "Errors", ",.0f"),
                    ("discards", "Discards", ",.0f"), ("total_ppm", "Per million", ",.1f"),
                    ("worst_at", "Worst at (UTC)", "time")]))
    w(f"\n![Q2 degradation]({stems[1]}.png)\n")
    judged = q2[q2["judged"]] if not q2.empty else q2
    bad = judged[judged["total_ppm"] > 0]
    quiet = q2[~q2["judged"]] if not q2.empty else q2
    if judged.empty:
        dec = f"No interface carried {a.min_packets:,.0f} packets: too little traffic to judge."
    elif bad.empty:
        dec = "No errors or discards on any ranked interface: **nothing to replace**."
    else:
        parts = []
        for r in bad.itertuples():
            near = runs_near(r.worst_at, runs) if pd.notna(r.worst_at) else runs.iloc[0:0]
            cause = ("during chaos " + ", ".join(f"{n.fault} {n.target} ({n.start:%H:%M})"
                                                for n in near.itertuples())) if not near.empty \
                else "**not near any chaos event**"
            parts.append(f"{r.device} {r.interface}: {r.total_ppm:,.0f} per million, worst at "
                         f"{r.worst_at:%H:%M} UTC, {cause}")
        unexplained = [p for p in parts if "not near" in p]
        dec = "; ".join(parts) + ". "
        dec += ("**Replace or clean the optic/cable on the unexplained interface(s) first.**"
                if unexplained else
                "**No optic or cable to replace:** every interface's worst error burst lines up "
                "with an injected fault (within 5 minutes of a chaos run; causes in "
                "`docs/findings.md`). Recheck if errors appear outside chaos windows.")
    if not quiet.empty and quiet["discards"].sum() + quiet["errors"].sum() > 0:
        dec += (f" Not ranked ({len(quiet)} interfaces under {a.min_packets:,.0f} packets): "
                f"{quiet['errors'].sum():,.0f} errors and {quiet['discards'].sum():,.0f} discards "
                "in total, too few packets for a ratio to mean anything.")
    w(f"**Decision (which optic or cable to replace):** {dec}\n")

    # Q3
    w("## 3. Which BGP peers are unreliable?\n")
    w("**Metric:** flap count and availability % per peer.\n")
    w("**Method:** gNMI `session-state` per peer, each sample held until the next "
      "(sample-and-hold). Availability = time established / time observed; telemetry gaps "
      "are unobserved, not down. A flap = established → any other state. The router's "
      "`established-transitions` counter (reset-aware) is shown too: it also catches flaps "
      "shorter than the 15 s sample step.\n")
    w(md_table(q3, [("device", "Device", ""), ("peer", "Peer", ""),
                    ("availability_pct", "Availability %", ".3f"), ("downtime_s", "Downtime s", ".0f"),
                    ("flaps", "Flaps", ".0f"), ("established_transitions", "Transitions (counter)", ".0f")]))
    w(f"\n![Q3 BGP]({stems[2]}.png)\n")
    if q3.empty:
        dec = "No BGP data in the window."
    elif flaps.empty:
        dec = "No flaps on any peer: **nothing to escalate**."
    else:
        n = flaps["cause"].value_counts()
        dec = (f"{len(flaps)} flaps: {n.get('chaos', 0)} inside chaos fault windows (±2 min), "
               f"{n.get('unconfirmed', 0)} unconfirmed, {n.get('unexplained', 0)} unexplained. ")
        unc = flaps[flaps["cause"] == "unconfirmed"]
        if not unc.empty:
            times = ", ".join(sorted(unc["timestamp"].dt.strftime("%H:%M:%S").unique()))
            dec += (f"Unconfirmed ({times} UTC): one non-established sample, but the router's "
                    "established-transitions counter did not move, so the session never "
                    "re-established: a telemetry artefact, not a drop. It still costs a "
                    "15 s sample of 'downtime', which over a few hours is enough to dip a peer "
                    f"under {ESCALATE_BELOW_PCT}%: availability is only as fine as the sample step. ")
        bad = flaps[flaps["cause"] == "unexplained"]
        if bad.empty:
            dec += "**No peering to escalate:** every real drop was injected."
        else:
            per = bad.groupby(["device", "peer"])["timestamp"].agg(["size", "min"]).reset_index()
            dec += ("**Escalate / investigate:** "
                    + ", ".join(f"{r.device}→{r.peer} ({r.size} real drop(s) not in the chaos log, "
                                f"first {r.min:%H:%M:%S} UTC)" for r in per.itertuples())
                    + ". In production: a peer with real drops below "
                    f"{ESCALATE_BELOW_PCT}% availability, or 3+ drops a day, goes to the peer's NOC.")
    w(f"**Decision (which peering to escalate):** {dec}\n")

    # Q4
    w("## 4. How fast do we detect faults?\n")
    w("**Metric:** detection time per fault type, median and worst.\n")
    w("**Method:** each chaos fault's `start` event (`chaos/events.jsonl`) joined to the first "
      "**firing** notification of the expected alert in the alert-receiver log "
      f"(`{a.alerts}`), received within {DETECTION_HORIZON_S // 60} minutes and before the "
      "next fault started, for an alert that started after the fault. That is the full path an "
      "operator sees: collection, scrape, rule `for`, Alertmanager grouping, webhook. A run "
      "with no such notification is **missed**.\n")
    w(md_table(q4, [("fault", "Fault", ""), ("expected", "Expected alert", ""), ("runs", "Runs", ""),
                    ("detected", "Detected", ""), ("missed", "Missed", ""),
                    ("median_s", "Median s", ".0f"), ("worst_s", "Worst s", ".0f"),
                    ("for_s", "Rule `for` s", ".0f"), ("overhead_s", "Median − for s", ".0f")]))
    w("\nPer run:\n")
    w(md_table(q4_runs, [("start", "Start (UTC)", "time"), ("fault", "Fault", ""),
                         ("target", "Target", ""), ("outcome", "Outcome", ""), ("alert", "Alert", ""),
                         ("devices", "Devices", ""), ("detection_s", "Detection s", ".0f")]))
    w(f"\n![Q4 detection]({stems[3]}.png)\n")
    det = q4[q4["median_s"].notna()] if not q4.empty else q4
    if det.empty:
        dec = "No chaos runs with an expected alert in the window: run `chaos/*.sh` first."
    else:
        lines = [f"{r.fault}: median {r.median_s:.0f} s, worst {r.worst_s:.0f} s, of which the "
                 f"rule's `for` is {r.for_s:.0f} s" for r in det.itertuples()]
        det = det.assign(share=det["for_s"] / det["median_s"])
        dec = "; ".join(lines) + ". "
        big = det[det["share"] >= 0.5]
        small = det[det["share"] < 0.5]
        if not small.empty:
            dec += ("For " + ", ".join(small["fault"]) + " the `for` is under half the delay: "
                    "the pipeline (Telegraf flush, scrape, rule evaluation: up to ~40 s) and "
                    "Alertmanager grouping (30 s) dominate, so a shorter `for` would buy little "
                    "and add false pages. ")
        if not big.empty:
            dec += ("For " + ", ".join(f"{r.fault} ({r.share:.0%})" for r in big.itertuples())
                    + " the `for` is most of the delay: that is the price of not paging on short "
                    "blips. Shorten it only if outages shorter than the `for` matter. ")
        dec += "**Verdict: the `for` durations fit; no change.**" if big.empty else \
               "**Verdict: keep the `for` values unless shorter outages of those types must page.**"
        missed = q4[q4["missed"] > 0]
        if not missed.empty:
            dec += (" **Missed runs:** " + ", ".join(f"{r.fault} ×{r.missed}" for r in missed.itertuples())
                    + ". A missed run means the alert never reached the receiver as firing. Find "
                    "its cause before trusting the median (the link_down miss and its fix are in "
                    "`docs/findings.md`).")
        silent = q4[(q4["expected"] == "(none)")]
        for r in silent.itertuples():
            dec += (f" {r.fault}: {r.runs - r.alerted} of {r.runs} run(s) raised no alert, as "
                    "expected (clean loss moves no counter).")
    w(f"**Decision (are the alert `for` durations right?):** {dec}\n")

    # Q5
    w("## 5. Can we trust the data?\n")
    w("**Metric:** gap between gNMI and SNMP rates per interface.\n")
    w("**Method:** byte counters from both sources → reset-aware rates in the same 5-minute "
      "buckets → gap = (SNMP − gNMI) / gNMI per bucket, where gNMI carries at least 0.1 Mbit/s "
      "(a percentage of an idle link is noise). Bias = median signed gap (which source reads "
      "higher); coverage = share of buckets in which each source had data. A bucket is "
      "compared only if both sources' samples span at least 90% of it: partial buckets "
      "(start-up, collector restart) compare different stretches of time. SNMP is polled "
      "every 30 s, so part of any per-bucket gap is poll timing (at most 30 s of 300 s), "
      "which should average out.\n")
    w(md_table(q5, [("device", "Device", ""), ("interface", "Interface", ""), ("direction", "Dir.", ""),
                    ("compared", "Buckets compared", ""), ("median_abs_gap_pct", "Median |gap| %", ".2f"),
                    ("p95_abs_gap_pct", "p95 |gap| %", ".2f"), ("bias_pct", "Bias %", "+.2f"),
                    ("worst_bucket", "Worst bucket", "time"),
                    ("gnmi_coverage_pct", "gNMI cover %", ".0f"), ("snmp_coverage_pct", "SNMP cover %", ".0f")]))
    w(f"\n![Q5 source agreement]({stems[4]}.png)\n")
    cmp_ = q5[q5["compared"] > 0] if not q5.empty else q5
    if cmp_.empty:
        dec = "No interface carried enough traffic in both sources to compare."
    else:
        med = cmp_["median_abs_gap_pct"].median()
        worst = cmp_["p95_abs_gap_pct"].max()
        bias = cmp_["bias_pct"].median()
        g_only = q5[(q5["snmp_coverage_pct"] == 0)]
        s_only = q5[(q5["gnmi_coverage_pct"] == 0)]
        dec = (f"Across {len(cmp_)} interface-directions with traffic, the sources differ by a "
               f"median {med:.2f}% (worst p95 {worst:.1f}%), bias {bias:+.2f}%. ")
        wb = cmp_.sort_values("p95_abs_gap_pct", ascending=False).drop_duplicates("worst_bucket").head(3)
        dec += ("The largest gaps: " + "; ".join(
            f"{r.worst_bucket:%H:%M} ({context(r.worst_bucket, data_start, gaps, runs, events)})"
            for r in wb.itertuples() if pd.notna(r.worst_bucket)) + ". ")
        if med < 5:
            dec += ("**Dashboards should use gNMI**: it agrees with SNMP, samples every 10 s "
                    "instead of 30 s, and streams state changes the moment they happen. Keep SNMP "
                    "as the cross-check.")
        else:
            dec += ("**The sources disagree by more than 5%**: find out which one is wrong before "
                    "a dashboard uses either.")
        if not s_only.empty:
            names = sorted({f"{r.device} {r.interface}" for r in s_only.itertuples()})
            dec += f" Only SNMP reports {', '.join(names)}: SNMP is the fallback there."
        if not g_only.empty:
            names = sorted({f"{r.device} {r.interface}" for r in g_only.itertuples()})
            dec += f" Only gNMI reports {', '.join(names)}."
    w(f"**Decision (which source dashboards should use):** {dec}\n")

    w("---\n")
    w("Files: " + ", ".join(f"[`{s}.csv`]({s}.csv)" for s in stems)
      + ". Method and code: `analysis/metrics.py` (tested in `analysis/tests/`).")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    sys.exit(main())
