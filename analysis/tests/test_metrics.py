"""Unit tests for analysis/metrics.py: small hand-made frames, exact answers.

Every series is sampled every 15 s (the Prometheus scrape interval) unless a
test says otherwise. Two cases every counter function must survive:
  - a counter reset (the value falls back towards 0: router restart), and
  - a gap (no samples for longer than max_gap_s: Telegraf stopped).
"""
import math

import numpy as np
import pandas as pd
import pytest

from analysis import metrics as m

T0 = pd.Timestamp("2026-12-06T12:00:00Z")
STEP = 15


def series(values, step=STEP, start=T0, **labels):
    """Tidy frame for one series; None in values = no sample (a gap)."""
    rows = [{**labels, "timestamp": start + pd.Timedelta(seconds=i * step), "value": float(v)}
            for i, v in enumerate(values) if v is not None]
    return pd.DataFrame(rows)


def ramp(rate, n, start_value=0.0, step=STEP):
    """Counter values growing by `rate` per second, n samples."""
    return [start_value + rate * step * i for i in range(n)]


# --- counter_deltas -----------------------------------------------------------

def test_counter_deltas_steady():
    d = m.counter_deltas(series([0, 30, 60, 90], device="a"), max_gap_s=60)
    assert list(d["delta"]) == [30, 30, 30]
    assert list(d["seconds"]) == [15, 15, 15]
    assert list(d.columns) == ["device", "start", "end", "seconds", "delta"]


def test_counter_deltas_reset_counts_new_value():
    # 90 -> 20: the counter restarted from 0 and has counted 20 since.
    d = m.counter_deltas(series([60, 90, 20, 50], device="a"), max_gap_s=60)
    assert list(d["delta"]) == [30, 20, 30]
    assert (d["delta"] >= 0).all()


def test_counter_deltas_gap_is_dropped_not_averaged():
    # Samples 2-6 missing (75 s): that interval's increase is unknown.
    d = m.counter_deltas(series([0, 30, None, None, None, None, 200, 230], device="a"),
                         max_gap_s=60)
    assert list(d["delta"]) == [30, 30]
    assert d["seconds"].max() == 15


def test_counter_deltas_keeps_series_apart():
    df = pd.concat([series([0, 10, 20], device="a"), series([100, 200, 300], device="b")])
    d = m.counter_deltas(df, max_gap_s=60)
    assert d.groupby("device")["delta"].sum().to_dict() == {"a": 20, "b": 200}


def test_counter_deltas_empty():
    d = m.counter_deltas(pd.DataFrame(columns=["timestamp", "device", "value"]), 60)
    assert d.empty and "delta" in d.columns


# --- Q1 link_utilisation ------------------------------------------------------

def octets(device, interface, direction, bytes_per_s, n=41, **kw):
    return series(ramp(bytes_per_s, n, **kw), device=device, interface=interface,
                  direction=direction)


def test_link_utilisation_p95_and_flag():
    cap = 50e6  # 50 Mbit/s
    df = pd.concat([
        octets("srl1", "e1", "in", 40e6 / 8),    # 40 Mbit/s = 80 %
        octets("srl1", "e1", "out", 5e6 / 8),    # 10 %
        octets("srl2", "e1", "in", 10e6 / 8),    # 20 %
        octets("srl2", "e1", "out", 1e6 / 8),
    ])
    r = m.link_utilisation(df, capacity_bps=cap, bucket="5min")
    assert list(r["device"]) == ["srl1", "srl2"]          # busiest first
    top = r.iloc[0]
    assert top["worst_direction"] == "in"
    assert top["p95_util_pct"] == pytest.approx(80)
    assert top["p95_mbps"] == pytest.approx(40)
    assert bool(top["flagged"]) is True
    assert bool(r.iloc[1]["flagged"]) is False
    assert r.iloc[1]["p95_util_pct"] == pytest.approx(20)


def test_link_utilisation_p95_ignores_one_spike():
    # 20 five-minute buckets at 10 Mbit/s, one at 50 Mbit/s: p95 stays near 10.
    rate_low, rate_high = 10e6 / 8, 50e6 / 8
    vals, v = [0.0], 0.0
    for b in range(21):
        r = rate_high if b == 10 else rate_low
        for _ in range(20):
            v += r * STEP
            vals.append(v)
    df = series(vals, device="srl1", interface="e1", direction="out")
    res = m.link_utilisation(df, capacity_bps=50e6)
    assert res.iloc[0]["peak_util_pct"] == pytest.approx(100)
    assert res.iloc[0]["p95_util_pct"] < 25
    assert not res.iloc[0]["flagged"]


def test_link_utilisation_reset_and_gap():
    # 20 Mbit/s with a counter reset at sample 10 and a 2-minute gap at 25-32:
    # neither may produce a negative, zero or huge rate.
    vals = ramp(20e6 / 8, 41)
    vals = vals[:10] + [v - vals[10] + 1000 for v in vals[10:]]   # reset
    vals = [None if 25 <= i <= 32 else v for i, v in enumerate(vals)]  # gap
    df = series(vals, device="srl1", interface="e1", direction="in")
    r = m.link_utilisation(df, capacity_bps=50e6, bucket="1min")
    assert r.iloc[0]["peak_util_pct"] <= 41
    assert r.iloc[0]["p95_util_pct"] == pytest.approx(40, rel=0.05)


# --- Q2 interface_degradation -------------------------------------------------

def counters(device, interface, **rates):
    """One frame with a ramp per counter name; rates in units/s, 21 samples."""
    return pd.concat([series(ramp(r, 21), device=device, interface=interface, counter=c)
                      for c, r in rates.items()])


def test_degradation_ppm_and_rank():
    base = dict(in_packets=1000, out_packets=1000, out_error_packets=0,
                in_discarded_packets=0, out_discarded_packets=0)
    df = pd.concat([
        counters("srl1", "e1", in_error_packets=2, **base),   # 2 / 2000 = 1000 ppm
        counters("srl2", "e1", in_error_packets=0, **{**base, "in_discarded_packets": 0.2}),  # 100 ppm
        counters("srl3", "e1", in_error_packets=0, **base),   # clean
    ])
    r = m.interface_degradation(df)
    assert list(r["device"]) == ["srl1", "srl2", "srl3"]
    assert list(r["rank"]) == [1, 2, 3]
    assert r.iloc[0]["errors_ppm"] == pytest.approx(1000)
    assert r.iloc[1]["discards_ppm"] == pytest.approx(100)
    assert r.iloc[1]["errors"] == 0
    assert r.iloc[2]["total_ppm"] == 0
    assert pd.isna(r.iloc[2]["worst_at"])


def test_degradation_reset_and_gap():
    # in_packets resets mid-window; in_error_packets has a gap with a jump
    # across it: the jump's errors are unknown, not counted.
    n = 21
    pk = ramp(1000, n)
    pk = pk[:8] + [v - pk[8] for v in pk[8:]]                 # reset at sample 8
    err = [0, 1, 2, 3, None, None, None, None, None, 500, 501] + [501 + i for i in range(1, 11)]
    df = pd.concat([
        series(pk, device="srl1", interface="e1", counter="in_packets"),
        series([0] * n, device="srl1", interface="e1", counter="out_packets"),
        series(err, device="srl1", interface="e1", counter="in_error_packets"),
    ])
    r = m.interface_degradation(df).iloc[0]
    # 20 intervals x 15 000 packets, minus the one lost at the reset (sample 8 = 0).
    assert r["packets"] == 19 * 15000
    assert r["errors"] == 3 + 1 + 10                           # not 500
    assert r["worst_at"] == T0 + pd.Timedelta(seconds=15)      # first error interval
    assert r["discards"] == 0                                  # counters absent -> 0


def test_degradation_no_traffic_is_nan_and_last():
    df = pd.concat([
        counters("idle", "e1", in_packets=0, out_packets=0, in_error_packets=0),
        counters("busy", "e1", in_packets=100, out_packets=100, in_error_packets=0),
    ])
    r = m.interface_degradation(df)
    assert list(r["device"]) == ["busy", "idle"]
    assert math.isnan(r.iloc[1]["total_ppm"])


def test_degradation_low_volume_not_ranked():
    # A BGP-only link: 3 discards in ~6,000 packets = 500 ppm, but too little
    # traffic to judge. The busy link with 50 ppm is ranked #1.
    quiet = counters("srl2", "e1", in_packets=0.5, out_packets=0.5, in_discarded_packets=0.0005)
    busy = counters("srl1", "e2", in_packets=1000, out_packets=1000, in_error_packets=0.1)
    r = m.interface_degradation(pd.concat([quiet, busy]), min_packets=100_000)
    assert list(r["device"]) == ["srl1", "srl2"]
    assert r.iloc[0]["rank"] == 1 and bool(r.iloc[0]["judged"])
    assert pd.isna(r.iloc[1]["rank"]) and not r.iloc[1]["judged"]
    assert r.iloc[1]["total_ppm"] > r.iloc[0]["total_ppm"]


# --- Q3 bgp_reliability -------------------------------------------------------

def test_bgp_availability_and_flaps():
    # 4 h-like toy: established, one down for 3 samples (45 s), back up.
    st = [6] * 10 + [1, 1, 3] + [6] * 7                       # 20 samples, 19 intervals
    df = pd.concat([series(st, device="srl1", peer="10.1.12.1"),
                    series([6] * 20, device="srl1", peer="10.1.13.1")])
    r = m.bgp_reliability(df)
    worst = r.iloc[0]
    assert worst["peer"] == "10.1.12.1"
    assert worst["flaps"] == 1                                 # 6->1, not 1->3
    assert worst["downtime_s"] == 45
    assert worst["observed_s"] == 19 * 15
    assert worst["availability_pct"] == pytest.approx(100 * (285 - 45) / 285)
    assert r.iloc[1]["availability_pct"] == 100 and r.iloc[1]["flaps"] == 0
    assert r["established_transitions"].isna().all()           # no counter given


def test_bgp_gap_is_unobserved_not_down():
    # Telegraf stopped for 2 minutes while the session was up.
    st = [6] * 5 + [None] * 8 + [6] * 5
    r = m.bgp_reliability(series(st, device="srl2", peer="p")).iloc[0]
    assert r["availability_pct"] == 100
    assert r["observed_s"] == 8 * 15                           # 4 + 4 intervals
    assert r["flaps"] == 0


def test_bgp_transitions_counter_with_reset():
    st = series([6] * 10, device="srl1", peer="p")
    # Counter: 5 -> 7 (2 transitions), then router restart: 0 -> 1 (1 more).
    tr = series([5, 5, 6, 7, 7, 0, 0, 1, 1, 1], device="srl1", peer="p")
    r = m.bgp_reliability(st, tr).iloc[0]
    assert r["established_transitions"] == 3
    assert r["flaps"] == 0                                     # sub-step flaps


def test_bgp_flap_times():
    st = [6, 6, 1, 3, 6, None, None, 6, 2, 6]
    f = m.bgp_flap_times(series(st, device="srl2", peer="p"))
    assert list(f["timestamp"]) == [T0 + pd.Timedelta(seconds=30), T0 + pd.Timedelta(seconds=120)]
    assert m.bgp_flap_times(series([6] * 5, device="a", peer="p")).empty


def test_chaos_runs_pairs_start_and_end():
    ev = pd.DataFrame([
        {"ts": T0, "fault": "bgp_flap", "target": "srl2", "phase": "start"},
        {"ts": T0 + pd.Timedelta(minutes=1), "fault": "traffic", "target": "c", "phase": "start"},
        {"ts": T0 + pd.Timedelta(minutes=4), "fault": "bgp_flap", "target": "srl2", "phase": "end"},
        {"ts": T0 + pd.Timedelta(minutes=9), "fault": "link_down", "target": "srl1", "phase": "start"},
    ])
    r = m.chaos_runs(ev)
    assert list(r["fault"]) == ["bgp_flap", "link_down"]          # traffic is not a fault
    assert r.iloc[0]["end"] == T0 + pd.Timedelta(minutes=4)
    assert r.iloc[1]["end"] == r.iloc[1]["start"]                  # no end event yet


def test_classify_flaps_three_causes():
    # peer a: real drop at 30 s (counter moves on recovery), inside a chaos run
    # peer b: one-sample blip at 30 s, counter flat -> unconfirmed
    # peer c: real drop at 30 s (counter moves), no chaos run near -> unexplained
    st = pd.concat([series([6, 6, 1, 1, 6, 6], device="srl1", peer=p) for p in ("a", "c")]
                   + [series([6, 6, 3, 6, 6, 6], device="srl1", peer="b")])
    tr = pd.concat([series([4, 4, 4, 4, 5, 5], device="srl1", peer=p) for p in ("a", "c")]
                   + [series([2] * 6, device="srl1", peer="b")])
    runs = pd.DataFrame([{"fault": "bgp_flap", "target": "srl1", "start": T0, "end": T0 + pd.Timedelta(seconds=40)}])
    r = m.classify_flaps(st, tr, runs[runs["target"] == "srl1"].iloc[0:0], margin_s=20)
    assert dict(zip(r["peer"], r["cause"])) == {"a": "unexplained", "b": "unconfirmed", "c": "unexplained"}
    # With the run: everything near it is chaos, whatever the counter says.
    r2 = m.classify_flaps(st, tr, runs, margin_s=20)
    assert set(r2["cause"]) == {"chaos"}


def test_classify_flaps_still_down_is_real():
    st = series([6, 6, 1, 1, 1], device="srl1", peer="a")
    tr = series([4] * 5, device="srl1", peer="a")
    r = m.classify_flaps(st, tr, m.chaos_runs(pd.DataFrame(columns=["ts", "fault", "target", "phase"])))
    assert list(r["cause"]) == ["unexplained"]


# --- Q4 detection_times / detection_summary -----------------------------------

def ts(s):
    return pd.Timestamp(f"2026-12-06T{s}Z")


EVENTS = pd.DataFrame([
    {"ts": ts("15:00:00"), "fault": "bgp_flap", "target": "srl2", "phase": "start"},
    {"ts": ts("15:04:00"), "fault": "bgp_flap", "target": "srl2", "phase": "end"},
    {"ts": ts("15:10:00"), "fault": "link_down", "target": "srl2", "phase": "start"},
    {"ts": ts("15:20:00"), "fault": "link_down", "target": "srl2", "phase": "start"},
    {"ts": ts("15:30:00"), "fault": "impair", "target": "srl1", "phase": "start"},
    {"ts": ts("15:40:00"), "fault": "bgp_flap", "target": "srl2", "phase": "start"},
    {"ts": ts("15:45:00"), "fault": "traffic", "target": "c1-c2", "phase": "start"},
])


def alert(received, name, status="firing", device="srl1", starts=None):
    return {"receivedAt": ts(received), "alertname": name, "status": status,
            "device": device, "startsAt": ts(starts or received)}


ALERTS = pd.DataFrame([
    alert("14:59:00", "BGPSessionFlapping", starts="14:58:00"),      # before the fault
    alert("15:02:36", "BGPSessionFlapping", device="srl1", starts="15:02:06"),
    alert("15:02:36", "BGPSessionFlapping", device="srl2", starts="15:02:06"),
    alert("15:11:00", "BGPSessionDown", starts="15:10:20"),          # not the expected alert
    alert("15:13:00", "InterfaceDown", status="resolved", starts="15:11:15"),  # never firing
    alert("15:21:48", "InterfaceDown", starts="15:21:15"),
    alert("15:41:00", "BGPSessionFlapping", starts="15:35:00"),      # started before this run
    alert("15:42:00", "BGPSessionFlapping", starts="15:41:30"),
])
EXPECTED = {"bgp_flap": ["BGPSessionFlapping"], "link_down": ["InterfaceDown"], "impair": []}
RULES = pd.DataFrame({"alertname": ["BGPSessionFlapping", "InterfaceDown"], "for_s": [0.0, 60.0]})


def test_detection_times_per_run():
    r = m.detection_times(EVENTS, ALERTS, EXPECTED, RULES)
    assert list(r["fault"]) == ["bgp_flap", "link_down", "link_down", "impair", "bgp_flap"]
    assert list(r["outcome"]) == ["detected", "missed", "detected", "silent", "detected"]
    assert list(r["detection_s"].fillna(-1)) == [156, -1, 108, -1, 120]
    assert r.iloc[0]["devices"] == "srl1,srl2"
    assert r.iloc[2]["for_s"] == 60
    assert r.iloc[1]["for_s"] == 60          # missed: the expected rule's for


def test_detection_window_stops_at_next_fault():
    # An InterfaceDown received after the next fault started is not credited.
    late = pd.concat([ALERTS, pd.DataFrame([alert("15:31:00", "InterfaceDown", starts="15:30:30")])])
    r = m.detection_times(EVENTS, late, EXPECTED, RULES)
    assert r.iloc[2]["detection_s"] == 108
    assert r.iloc[3]["outcome"] == "alerted"  # impair window: any alert counts


def test_detection_summary():
    s = m.detection_summary(m.detection_times(EVENTS, ALERTS, EXPECTED, RULES)).set_index("fault")
    assert s.loc["bgp_flap", "runs"] == 2
    assert s.loc["bgp_flap", "median_s"] == 138
    assert s.loc["bgp_flap", "worst_s"] == 156
    assert s.loc["bgp_flap", "overhead_s"] == 138
    assert s.loc["link_down", "missed"] == 1 and s.loc["link_down", "detected"] == 1
    assert s.loc["link_down", "median_s"] == 108
    assert s.loc["link_down", "overhead_s"] == 48
    assert s.loc["impair", "alerted"] == 0 and np.isnan(s.loc["impair", "median_s"])


def test_detection_no_events():
    r = m.detection_times(EVENTS.iloc[0:0], ALERTS, EXPECTED)
    assert r.empty
    assert m.detection_summary(r).empty


# --- Q5 source_agreement ------------------------------------------------------

def test_source_agreement_gap_bias_and_coverage():
    n = 81  # 20 minutes
    df = pd.concat([
        series(ramp(10e6 / 8, n), device="srl1", interface="e1", direction="in", source="gnmi"),
        # SNMP reads 2 % high, and resets once (agent restart) halfway.
        series([v if i < 40 else v - ramp(10.2e6 / 8, n)[40] for i, v in
                enumerate(ramp(10.2e6 / 8, n))],
               device="srl1", interface="e1", direction="in", source="snmp"),
        # Only SNMP reports this one.
        series(ramp(1e6 / 8, n), device="srl2", interface="e3", direction="in", source="snmp"),
    ])
    r = m.source_agreement(df, bucket="5min").set_index(["device", "interface"])
    a = r.loc[("srl1", "e1")]
    assert a["compared"] >= 3
    assert a["bias_pct"] == pytest.approx(2, abs=0.6)          # reset bucket loses one step
    assert a["median_abs_gap_pct"] == pytest.approx(2, abs=0.6)
    assert a["gnmi_coverage_pct"] == 100 and a["snmp_coverage_pct"] == 100
    only = r.loc[("srl2", "e3")]
    assert only["compared"] == 0 and only["gnmi_coverage_pct"] == 0
    assert np.isnan(only["median_abs_gap_pct"])


def test_source_agreement_gap_and_idle():
    n = 81
    gnmi = ramp(10e6 / 8, n)
    gnmi = [None if 30 <= i <= 50 else v for i, v in enumerate(gnmi)]   # 5-minute gNMI gap
    df = pd.concat([
        series(gnmi, device="srl1", interface="e1", direction="out", source="gnmi"),
        series(ramp(10e6 / 8, n), device="srl1", interface="e1", direction="out", source="snmp"),
        # Idle link: below min_bps, so never compared (no % of nothing).
        series(ramp(10, n), device="srl3", interface="e2", direction="out", source="gnmi"),
        series(ramp(12, n), device="srl3", interface="e2", direction="out", source="snmp"),
    ])
    r = m.source_agreement(df, bucket="5min").set_index(["device", "interface"])
    a = r.loc[("srl1", "e1")]
    assert a["gnmi_coverage_pct"] < a["snmp_coverage_pct"] == 100
    assert a["median_abs_gap_pct"] == pytest.approx(0, abs=1e-9)
    assert r.loc[("srl3", "e2"), "compared"] == 0


def test_source_agreement_partial_bucket_excluded_and_worst_bucket():
    # SNMP starts 2 minutes into the first bucket (start-up) at a value that
    # makes that bucket read 50 % high. With min_coverage 0.9 the partial
    # bucket is not compared; with 0.5 it is, and it is the worst bucket.
    n = 81
    gnmi = ramp(10e6 / 8, n)
    snmp = [None] * 8 + [v * 1.0 for v in ramp(10e6 / 8, n)[8:]]
    snmp[8] = snmp[9] - 10e6 / 8 * STEP * 1.5 * 2      # big first step
    df = pd.concat([
        series(gnmi, device="srl1", interface="e1", direction="in", source="gnmi"),
        series(snmp, device="srl1", interface="e1", direction="in", source="snmp"),
    ])
    strict = m.source_agreement(df, bucket="5min").iloc[0]
    assert strict["median_abs_gap_pct"] == pytest.approx(0, abs=1e-9)
    assert strict["worst_bucket"] != T0
    loose = m.source_agreement(df, bucket="5min", min_coverage=0.5).iloc[0]
    assert loose["worst_bucket"] == T0
    assert loose["p95_abs_gap_pct"] > 10
