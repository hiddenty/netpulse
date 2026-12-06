"""The five netpulse health questions, one pure function each.

Tidy DataFrames in, one result DataFrame out. Pure means: no Prometheus, no
files, no clock. The same input always gives the same output, which is what
lets analysis/tests/ check every function with small hand-made frames.

Input frames are tidy (the shape analysis.prom.query_range returns): a
`timestamp` column (UTC), one column per label, and a float `value`.

Rates are computed here from RAW counter samples, not with PromQL rate(),
so that the two things that make counters hard are visible and tested:
  - a counter reset (router restart: the value falls back towards 0), and
  - a gap (no samples, e.g. Telegraf stopped): unknown, so it is left out,
    never filled with zero or interpolated.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# bgp_neighbor_session_state value for "established" (docs/telemetry-map.md).
ESTABLISHED = 6

_DEGRADATION_COUNTERS = (
    "in_packets", "out_packets",
    "in_error_packets", "out_error_packets",
    "in_discarded_packets", "out_discarded_packets",
)


def _keys(df: pd.DataFrame) -> list[str]:
    """Label columns: everything except timestamp and value."""
    return [c for c in df.columns if c not in ("timestamp", "value")]


def counter_deltas(samples: pd.DataFrame, max_gap_s: float) -> pd.DataFrame:
    """Counter samples -> one row per interval between consecutive samples.

    Returns the label columns plus start, end, seconds, delta.
    - Reset: if a sample is lower than the one before, the counter restarted
      from 0, so the increase over that interval is the new value itself.
      Like Prometheus increase(), the increments between the last sample
      before the restart and the restart itself are lost.
    - Gap: an interval longer than max_gap_s is dropped. Its increase is
      unknown and would otherwise be spread as a flat average over the gap.
    """
    keys = _keys(samples)
    cols = [*keys, "start", "end", "seconds", "delta"]
    d = samples.dropna(subset=["value"])
    if d.empty:
        return pd.DataFrame(columns=cols)
    d = d.sort_values([*keys, "timestamp"]).reset_index(drop=True)
    g = d.groupby(keys, sort=False) if keys else d.groupby(np.zeros(len(d)), sort=False)
    prev_v = g["value"].shift()
    prev_t = g["timestamp"].shift()
    seconds = (d["timestamp"] - prev_t).dt.total_seconds()
    delta = np.where(d["value"] < prev_v, d["value"], d["value"] - prev_v)
    out = d[keys].assign(start=prev_t, end=d["timestamp"], seconds=seconds, delta=delta)
    keep = prev_t.notna() & (seconds <= max_gap_s)
    return out[keep].reset_index(drop=True)[cols]


def _bucket_rates(deltas: pd.DataFrame, keys: list[str], bucket: str,
                  min_coverage: float = 0.5) -> pd.DataFrame:
    """Per-second rate per time bucket: sum of increases / seconds covered.

    A bucket with samples covering less than min_coverage of its length (the
    edges of a gap) is dropped rather than reported from a sliver of data.
    """
    cols = [*keys, "bucket", "delta", "seconds", "rate"]
    if deltas.empty:
        return pd.DataFrame(columns=cols)
    length = pd.Timedelta(bucket).total_seconds()
    # By interval START: the interval [12:04:45, 12:05:00) belongs to the
    # 12:00 bucket. Flooring the end (12:05:00) would push it into the next.
    d = deltas.assign(bucket=deltas["start"].dt.floor(bucket))
    b = (d.groupby([*keys, "bucket"], sort=True)
          .agg(delta=("delta", "sum"), seconds=("seconds", "sum"))
          .reset_index())
    b = b[b["seconds"] >= min_coverage * length].copy()
    b["rate"] = b["delta"] / b["seconds"]
    return b[cols].reset_index(drop=True)


# --- Q1: which links need an upgrade? -----------------------------------------

def link_utilisation(octets: pd.DataFrame, capacity_bps: float, threshold: float = 0.70,
                     bucket: str = "5min", max_gap_s: float = 60) -> pd.DataFrame:
    """p95 utilisation per interface, flagged above `threshold`.

    octets: byte counters with columns device, interface, direction (in/out).
    Rates are 5-minute averages (the usual capacity-planning resolution: a
    10-second spike is not a reason to buy a bigger link); the p95 is taken
    over those buckets, per direction, and the busier direction is reported.
    """
    keys = ["device", "interface", "direction"]
    b = _bucket_rates(counter_deltas(octets[[*keys, "timestamp", "value"]], max_gap_s), keys, bucket)
    cols = ["device", "interface", "worst_direction", "p95_util_pct", "peak_util_pct",
            "mean_util_pct", "p95_mbps", "buckets", "flagged"]
    if b.empty:
        return pd.DataFrame(columns=cols)
    b["util_pct"] = b["rate"] * 8 / capacity_bps * 100
    per = (b.groupby(keys)["util_pct"]
             .agg(p95_util_pct=lambda s: s.quantile(0.95), peak_util_pct="max",
                  mean_util_pct="mean", buckets="size")
             .reset_index())
    worst = per.loc[per.groupby(["device", "interface"])["p95_util_pct"].idxmax()]
    res = worst.rename(columns={"direction": "worst_direction"})
    res["p95_mbps"] = res["p95_util_pct"] / 100 * capacity_bps / 1e6
    res["flagged"] = res["p95_util_pct"] > threshold * 100
    res = res.sort_values(["p95_util_pct", "device", "interface"], ascending=[False, True, True])
    return res[cols].reset_index(drop=True)


# --- Q2: which interfaces are degrading? --------------------------------------

def interface_degradation(counters: pd.DataFrame, min_packets: float = 100_000,
                          max_gap_s: float = 60) -> pd.DataFrame:
    """Errors and discards per million packets per interface, ranked worst first.

    counters: packet counters with columns device, interface, counter, where
    counter is one of in/out_packets, in/out_error_packets,
    in/out_discarded_packets. Per million packets (both directions) makes a
    busy link and a quiet one comparable; raw counts would rank by traffic.
    No packets in the window -> ppm is NaN.
    judged: at least min_packets in the window. Below that a ratio is
    noise: 3 discards on a BGP-only link with 3,000 packets read as 1,000
    ppm. Judged interfaces are ranked; the rest follow with no rank.
    worst_at: end of the sample interval with the most errors + discards,
    to line the damage up with events (e.g. chaos/events.jsonl).
    """
    keys = ["device", "interface", "counter"]
    d = counter_deltas(counters[[*keys, "timestamp", "value"]], max_gap_s)
    cols = ["rank", "device", "interface", "judged", "packets", "errors", "discards",
            "errors_ppm", "discards_ppm", "total_ppm", "worst_at"]
    if d.empty:
        return pd.DataFrame(columns=cols)
    tot = d.pivot_table(index=["device", "interface"], columns="counter", values="delta",
                        aggfunc="sum", fill_value=0.0)
    for c in _DEGRADATION_COUNTERS:
        if c not in tot.columns:
            tot[c] = 0.0
    res = pd.DataFrame(index=tot.index)
    res["packets"] = tot["in_packets"] + tot["out_packets"]
    res["errors"] = tot["in_error_packets"] + tot["out_error_packets"]
    res["discards"] = tot["in_discarded_packets"] + tot["out_discarded_packets"]
    per_million = res["packets"].where(res["packets"] > 0) / 1e6
    res["errors_ppm"] = res["errors"] / per_million
    res["discards_ppm"] = res["discards"] / per_million
    res["total_ppm"] = (res["errors"] + res["discards"]) / per_million

    bad = d[d["counter"].str.contains("error|discard", regex=True) & (d["delta"] > 0)]
    if bad.empty:
        res["worst_at"] = pd.NaT
    else:
        per_interval = bad.groupby(["device", "interface", "end"])["delta"].sum().reset_index()
        top = per_interval.loc[per_interval.groupby(["device", "interface"])["delta"].idxmax()]
        res["worst_at"] = top.set_index(["device", "interface"])["end"]
    res["judged"] = res["packets"] >= min_packets
    res = res.reset_index().sort_values(["judged", "total_ppm", "errors", "device", "interface"],
                                        ascending=[False, False, False, True, True],
                                        na_position="last")
    n = int(res["judged"].sum())
    res.insert(0, "rank", pd.array(list(range(1, n + 1)) + [pd.NA] * (len(res) - n), dtype="Int64"))
    return res[cols].reset_index(drop=True)


# --- Q3: which BGP peers are unreliable? --------------------------------------

def bgp_reliability(state: pd.DataFrame, transitions: pd.DataFrame | None = None,
                    max_gap_s: float = 60) -> pd.DataFrame:
    """Flap count and availability % per BGP peer.

    state: bgp_neighbor_session_state samples with columns device, peer.
    Each sample holds until the next one (sample-and-hold). Availability =
    time established / time observed; an interval longer than max_gap_s is
    unobserved (no data is unknown, not down) and counts in neither.
    flaps: established -> not established changes between samples. A flap
    shorter than the sample step is invisible here, so established_transitions
    adds the router's own counter (reset-aware), which catches it.
    """
    keys = ["device", "peer"]
    cols = ["device", "peer", "availability_pct", "downtime_s", "observed_s",
            "flaps", "established_transitions"]
    d = state[[*keys, "timestamp", "value"]].dropna(subset=["value"])
    if d.empty:
        return pd.DataFrame(columns=cols)
    d = d.sort_values([*keys, "timestamp"]).reset_index(drop=True)
    g = d.groupby(keys, sort=False)
    prev_v = g["value"].shift()
    seconds = (d["timestamp"] - g["timestamp"].shift()).dt.total_seconds()
    observed = prev_v.notna() & (seconds <= max_gap_s)
    was_up = prev_v == ESTABLISHED
    d["observed_s"] = seconds.where(observed, 0.0)
    d["up_s"] = seconds.where(observed & was_up, 0.0)
    d["flap"] = (was_up & (d["value"] != ESTABLISHED)).astype(int)
    res = d.groupby(keys).agg(observed_s=("observed_s", "sum"), up_s=("up_s", "sum"),
                              flaps=("flap", "sum")).reset_index()
    res["availability_pct"] = (res["up_s"] / res["observed_s"].where(res["observed_s"] > 0)) * 100
    res["downtime_s"] = res["observed_s"] - res["up_s"]
    if transitions is not None and not transitions.empty:
        t = counter_deltas(transitions[[*keys, "timestamp", "value"]], max_gap_s)
        res = res.merge(t.groupby(keys)["delta"].sum().rename("established_transitions"),
                        on=keys, how="left")
        res["established_transitions"] = res["established_transitions"].fillna(0.0)
    else:
        res["established_transitions"] = np.nan
    res = res.sort_values(["availability_pct", "flaps", "device", "peer"],
                          ascending=[True, False, True, True], na_position="last")
    return res[cols].reset_index(drop=True)


def bgp_flap_times(state: pd.DataFrame) -> pd.DataFrame:
    """When each flap (established -> not established) was first seen:
    device, peer, timestamp. The same rule as bgp_reliability's flap count,
    kept separate so a report can line flaps up with events."""
    keys = ["device", "peer"]
    d = state[[*keys, "timestamp", "value"]].dropna(subset=["value"])
    if d.empty:
        return pd.DataFrame(columns=[*keys, "timestamp"])
    d = d.sort_values([*keys, "timestamp"]).reset_index(drop=True)
    prev_v = d.groupby(keys, sort=False)["value"].shift()
    down = (prev_v == ESTABLISHED) & (d["value"] != ESTABLISHED)
    return d.loc[down, [*keys, "timestamp"]].reset_index(drop=True)


def chaos_runs(events: pd.DataFrame) -> pd.DataFrame:
    """Pair each fault's start event with its end event: fault, target, start,
    end (= start if the end event is missing). fault=traffic is load, not a
    fault, and is left out."""
    cols = ["fault", "target", "start", "end"]
    ev = events[events["fault"] != "traffic"].sort_values("ts")
    rows = []
    for _, s in ev[ev["phase"] == "start"].iterrows():
        ends = ev[(ev["phase"] == "end") & (ev["fault"] == s["fault"])
                  & (ev["target"] == s["target"]) & (ev["ts"] >= s["ts"])]
        rows.append({"fault": s["fault"], "target": s["target"], "start": s["ts"],
                     "end": ends["ts"].iloc[0] if not ends.empty else s["ts"]})
    return pd.DataFrame(rows, columns=cols)


def classify_flaps(state: pd.DataFrame, transitions: pd.DataFrame, runs: pd.DataFrame,
                   margin_s: float = 120) -> pd.DataFrame:
    """Each flap (bgp_flap_times) with a cause, so only real, unexplained
    session drops are escalated:
      chaos        within margin_s of a chaos run (runs: chaos_runs output)
      unconfirmed  the session was established again by the next samples, but
                   the router's established-transitions counter did not move
                   between the flap and that recovery (+margin_s): it never
                   re-established, so the state sample was a telemetry artefact
      unexplained  a real drop with no injected fault to explain it
    A session still down at the end of the data counts as real.
    """
    cols = ["device", "peer", "timestamp", "cause"]
    flaps = bgp_flap_times(state)
    if flaps.empty:
        return pd.DataFrame(columns=cols)
    m = pd.Timedelta(seconds=margin_s)
    causes = []
    for f in flaps.itertuples():
        if not runs.empty and ((runs["start"] - m <= f.timestamp) & (f.timestamp <= runs["end"] + m)).any():
            causes.append("chaos")
            continue
        peer = (state["device"] == f.device) & (state["peer"] == f.peer)
        later = state[peer & (state["timestamp"] > f.timestamp) & (state["value"] == ESTABLISHED)]
        if later.empty:
            causes.append("unexplained")
            continue
        recovered = later["timestamp"].min()
        tr = transitions[(transitions["device"] == f.device) & (transitions["peer"] == f.peer)
                         & (transitions["timestamp"] >= f.timestamp - m)
                         & (transitions["timestamp"] <= recovered + m)]
        moved = tr["value"].max() > tr["value"].min() if not tr.empty else True
        causes.append("unexplained" if moved else "unconfirmed")
    return flaps.assign(cause=causes)[cols]


# --- Q4: how fast do we detect faults? ----------------------------------------

def detection_times(events: pd.DataFrame, alerts: pd.DataFrame,
                    expected: dict[str, list[str]], rule_for: pd.DataFrame | None = None,
                    horizon_s: float = 900) -> pd.DataFrame:
    """One row per chaos fault run: how long until the matching alert reached
    the receiver (chaos/events.jsonl joined to the alert-receiver log).

    events: ts, fault, target, phase. alerts: receivedAt, alertname, status,
    device, startsAt. expected: fault -> alertnames that should detect it
    ([] = no alert expected). A run's window runs from its start event for
    horizon_s, or until the next fault starts if that is sooner, so one
    fault's alerts are never credited to another. A notification counts if
    it is `firing`, received in the window, and the alert started after the
    fault did (startsAt >= start: not an older alert re-notified).
    outcome: detected / missed (alert expected), silent / alerted (none expected).
    """
    cols = ["fault", "target", "start", "expected", "outcome", "alert", "devices",
            "detection_s", "for_s"]
    starts = events[(events["phase"] == "start") & events["fault"].isin(list(expected))]
    starts = starts.sort_values("ts").reset_index(drop=True)
    if starts.empty:
        return pd.DataFrame(columns=cols)
    for_s = {} if rule_for is None else dict(zip(rule_for["alertname"], rule_for["for_s"]))
    firing = alerts[alerts["status"] == "firing"] if not alerts.empty else alerts
    next_start = starts["ts"].shift(-1)
    rows = []
    for i, run in starts.iterrows():
        t0 = run["ts"]
        t1 = t0 + pd.Timedelta(seconds=horizon_s)
        if pd.notna(next_start[i]):
            t1 = min(t1, next_start[i])
        want = list(expected[run["fault"]])
        cand = firing
        if not cand.empty:
            cand = cand[(cand["receivedAt"] >= t0) & (cand["receivedAt"] < t1)
                        & (cand["startsAt"] >= t0)]
            if want:
                cand = cand[cand["alertname"].isin(want)]
        hit = not cand.empty
        if hit:
            first = cand.sort_values("receivedAt").iloc[0]
            alert = first["alertname"]
            same = cand[(cand["alertname"] == alert) & (cand["receivedAt"] == first["receivedAt"])]
            devices = ",".join(sorted(set(same["device"])))
            secs = (first["receivedAt"] - t0).total_seconds()
        else:
            alert, devices, secs = "", "", np.nan
        if want:
            outcome = "detected" if hit else "missed"
        else:
            outcome = "alerted" if hit else "silent"
        rule = alert or (want[0] if want else "")
        rows.append({"fault": run["fault"], "target": run["target"], "start": t0,
                     "expected": ",".join(want) or "(none)", "outcome": outcome,
                     "alert": alert, "devices": devices, "detection_s": secs,
                     "for_s": for_s.get(rule, np.nan)})
    return pd.DataFrame(rows, columns=cols)


def detection_summary(runs: pd.DataFrame) -> pd.DataFrame:
    """Per fault type: runs, detected, missed, median and worst detection time,
    the rule's `for`, and overhead = median - for (pipeline + Alertmanager)."""
    cols = ["fault", "expected", "runs", "detected", "missed", "alerted",
            "median_s", "worst_s", "for_s", "overhead_s"]
    if runs.empty:
        return pd.DataFrame(columns=cols)
    g = runs.groupby(["fault", "expected"], sort=True)
    res = g.agg(runs=("outcome", "size"),
                detected=("outcome", lambda s: int((s == "detected").sum())),
                missed=("outcome", lambda s: int((s == "missed").sum())),
                alerted=("outcome", lambda s: int((s == "alerted").sum())),
                median_s=("detection_s", "median"),
                worst_s=("detection_s", "max"),
                for_s=("for_s", "max")).reset_index()
    no_alert_expected = res["expected"] == "(none)"
    res.loc[no_alert_expected, ["median_s", "worst_s"]] = np.nan
    res["overhead_s"] = res["median_s"] - res["for_s"]
    return res[cols]


# --- Q5: can we trust the data? -----------------------------------------------

def source_agreement(octets: pd.DataFrame, bucket: str = "5min", min_bps: float = 1e5,
                     min_coverage: float = 0.9, max_gap_s: float = 60) -> pd.DataFrame:
    """Gap between gNMI and SNMP traffic rates per interface and direction.

    octets: byte counters with columns device, interface, direction, source
    (gnmi / snmp). Both sources' rates are averaged into the same buckets;
    gap_pct = (snmp - gnmi) / gnmi * 100 per bucket, compared only where gNMI
    carries at least min_bps (a % of almost nothing is noise).
    bias_pct (median signed gap) says which source reads higher;
    median/p95_abs_gap_pct say how far apart they are.
    coverage_pct: share of buckets (where either source had data) in which
    each source had data: an interface only one source reports shows 0.
    min_coverage: a bucket counts only if its samples span at least this
    share of it. Partial buckets (start-up, a collector restart) compare two
    sources over different stretches of time and inflate the gap.
    worst_bucket: start of the bucket with the largest |gap|, to line it up
    with events.
    """
    keys = ["device", "interface", "direction"]
    cols = [*keys, "compared", "median_abs_gap_pct", "p95_abs_gap_pct", "bias_pct",
            "worst_bucket", "mean_gnmi_mbps", "gnmi_coverage_pct", "snmp_coverage_pct"]
    b = _bucket_rates(counter_deltas(octets[[*keys, "source", "timestamp", "value"]], max_gap_s),
                      [*keys, "source"], bucket, min_coverage)
    if b.empty:
        return pd.DataFrame(columns=cols)
    b["bps"] = b["rate"] * 8
    wide = b.pivot_table(index=[*keys, "bucket"], columns="source", values="bps", aggfunc="first")
    for s in ("gnmi", "snmp"):
        if s not in wide.columns:
            wide[s] = np.nan
    wide = wide.reset_index()
    cov = wide.groupby(keys).agg(gnmi_coverage_pct=("gnmi", lambda s: s.notna().mean() * 100),
                                 snmp_coverage_pct=("snmp", lambda s: s.notna().mean() * 100),
                                 mean_gnmi_mbps=("gnmi", lambda s: s.mean() / 1e6))
    both = wide.dropna(subset=["gnmi", "snmp"])
    both = both[both["gnmi"] >= min_bps].copy()
    both["gap_pct"] = (both["snmp"] - both["gnmi"]) / both["gnmi"] * 100
    both["abs_gap_pct"] = both["gap_pct"].abs()
    gap = both.groupby(keys).agg(compared=("gap_pct", "size"),
                                 median_abs_gap_pct=("abs_gap_pct", "median"),
                                 p95_abs_gap_pct=("abs_gap_pct", lambda s: s.quantile(0.95)),
                                 bias_pct=("gap_pct", "median"))
    if not both.empty:
        top = both.loc[both.groupby(keys)["abs_gap_pct"].idxmax()]
        gap["worst_bucket"] = top.set_index(keys)["bucket"]
    else:
        gap["worst_bucket"] = pd.NaT
    res = cov.join(gap, how="left").reset_index()
    res["compared"] = res["compared"].fillna(0).astype(int)
    res = res.sort_values(["median_abs_gap_pct", "device", "interface", "direction"],
                          ascending=[False, True, True, True], na_position="last")
    return res[cols].reset_index(drop=True)
