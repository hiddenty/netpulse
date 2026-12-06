"""Minimal Prometheus HTTP API client that returns tidy pandas DataFrames.

query_range() is the workhorse: one row per (series, timestamp), one column per
label, and a float `value` column. That shape ("tidy" or "long") is what
groupby / pivot need, and it is the shape the functions in metrics.py take.

The server comes from the PROM_URL environment variable
(e.g. http://10.80.80.41:9090). Nothing here is netpulse-specific.
"""
from __future__ import annotations

import math
import os
from datetime import datetime

import pandas as pd
import requests

# Prometheus refuses a range query that would return more than 11,000 points
# per series. Longer ranges are split into chunks of this many steps.
MAX_POINTS = 10_000
# Labels that identify the scrape, not the thing measured: dropped by default.
DEFAULT_DROP = ("__name__", "instance", "job", "host")


class PromError(RuntimeError):
    """The server answered with status "error", or PROM_URL is not set."""


def prom_url() -> str:
    url = os.environ.get("PROM_URL", "").strip()
    if not url:
        raise PromError("PROM_URL is not set, e.g. export PROM_URL=http://10.80.80.41:9090")
    return url.rstrip("/")


def _seconds(t) -> float:
    """Unix seconds from a datetime, pandas Timestamp or number."""
    if isinstance(t, (int, float)):
        return float(t)
    ts = pd.Timestamp(t)
    if ts.tzinfo is None:
        raise ValueError(f"naive timestamp {t!r}: give a timezone (UTC)")
    return ts.timestamp()


def _step_seconds(step) -> float:
    if isinstance(step, (int, float)):
        return float(step)
    return pd.Timedelta(step).total_seconds()


def _api(path: str, params: dict, url: str | None = None, timeout: float = 60,
         method: str = "POST") -> dict:
    # POST for queries: a long PromQL expression cannot overflow the URL length
    # limit. Endpoints without a POST form (rules) use GET.
    full = f"{url or prom_url()}/api/v1/{path}"
    if method == "POST":
        r = requests.post(full, data=params, timeout=timeout)
    else:
        r = requests.get(full, params=params, timeout=timeout)
    try:
        body = r.json()
    except ValueError:
        r.raise_for_status()
        raise PromError(f"{path}: HTTP {r.status_code}, body is not JSON") from None
    if body.get("status") != "success":
        raise PromError(f"{path}: {body.get('errorType')}: {body.get('error')}")
    return body["data"]


def matrix_to_frame(result: list[dict], drop=DEFAULT_DROP) -> pd.DataFrame:
    """Prometheus matrix result -> tidy DataFrame (timestamp, labels..., value).

    timestamp is UTC, tz-aware. Label columns are sorted by name. A label a
    series lacks is an empty string, as PromQL treats a missing label.
    """
    rows = []
    label_names: set[str] = set()
    for series in result:
        labels = {k: v for k, v in series["metric"].items() if k not in drop}
        label_names.update(labels)
        for t, v in series["values"]:
            rows.append({**labels, "timestamp": t, "value": float(v)})
    cols = ["timestamp", *sorted(label_names), "value"]
    df = pd.DataFrame(rows, columns=cols)
    df["timestamp"] = pd.to_datetime(df["timestamp"].astype(float), unit="s", utc=True)
    df["value"] = df["value"].astype(float)
    for c in label_names:
        df[c] = df[c].fillna("").astype(str)
    return df


def query_range(query: str, start, end, step, url: str | None = None,
                drop=DEFAULT_DROP) -> pd.DataFrame:
    """Run a range query; return a tidy DataFrame (timestamp, labels..., value).

    start/end: tz-aware datetimes or unix seconds. step: seconds or a pandas
    duration string ("15s"). Ranges longer than MAX_POINTS steps are fetched
    in chunks and joined. No data -> an empty frame with timestamp and value.
    """
    s, e, st = _seconds(start), _seconds(end), _step_seconds(step)
    if e < s:
        raise ValueError("end is before start")
    frames = []
    chunk = MAX_POINTS * st
    n = max(1, math.ceil((e - s) / chunk))
    for i in range(n):
        cs = s + i * chunk
        # Chunks touch, they do not overlap: the next one starts one step on.
        ce = min(e, cs + chunk - st) if i < n - 1 else e
        data = _api("query_range", {"query": query, "start": cs, "end": ce, "step": st}, url)
        if data.get("resultType") != "matrix":
            raise PromError(f"query_range returned {data.get('resultType')}, expected matrix")
        frames.append(matrix_to_frame(data["result"], drop))
    df = pd.concat(frames, ignore_index=True) if len(frames) > 1 else frames[0]
    keys = [c for c in df.columns if c != "value"]
    return df.sort_values(keys, kind="stable").reset_index(drop=True)


def alert_rules(url: str | None = None) -> pd.DataFrame:
    """Alerting rules loaded in Prometheus: alertname, for_s, severity."""
    data = _api("rules", {"type": "alert"}, url, method="GET")
    rows = [
        {"alertname": r["name"], "for_s": float(r.get("duration", 0)),
         "severity": r.get("labels", {}).get("severity", "")}
        for g in data["groups"] for r in g["rules"]
    ]
    return pd.DataFrame(rows, columns=["alertname", "for_s", "severity"])


def now_utc() -> pd.Timestamp:
    return pd.Timestamp(datetime.now().astimezone()).tz_convert("UTC")
