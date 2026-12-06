"""analysis/prom.py without a server: the HTTP call is replaced by a fake."""
import pandas as pd
import pytest

from analysis import prom


def test_matrix_to_frame_tidy():
    result = [
        {"metric": {"__name__": "x", "job": "telegraf", "device": "srl1", "interface": "e1"},
         "values": [[1765022400, "1"], [1765022415, "2.5"]]},
        {"metric": {"__name__": "x", "device": "srl2"}, "values": [[1765022400, "NaN"]]},
    ]
    df = prom.matrix_to_frame(result)
    assert list(df.columns) == ["timestamp", "device", "interface", "value"]
    assert str(df["timestamp"].dt.tz) == "UTC"
    assert df.loc[1, "value"] == 2.5
    assert df.loc[2, "interface"] == ""          # missing label -> "" as in PromQL
    assert pd.isna(df.loc[2, "value"])


def test_matrix_to_frame_empty():
    df = prom.matrix_to_frame([])
    assert list(df.columns) == ["timestamp", "value"] and df.empty


def test_query_range_chunks_long_ranges(monkeypatch):
    calls = []

    def fake_api(path, params, url=None, timeout=60, method="POST"):
        calls.append((params["start"], params["end"]))
        s, e, st = params["start"], params["end"], params["step"]
        n = int(round((e - s) / st)) + 1
        return {"resultType": "matrix", "result": [
            {"metric": {"device": "a"}, "values": [[s + i * st, str(s + i * st)] for i in range(n)]}]}

    monkeypatch.setattr(prom, "_api", fake_api)
    monkeypatch.setattr(prom, "MAX_POINTS", 100)
    df = prom.query_range("x", 0, 250 * 15, 15, url="http://fake")
    assert len(calls) == 3                       # 251 points in chunks of 100
    assert len(df) == 251                        # no duplicates at the seams
    assert df["timestamp"].is_monotonic_increasing


def test_prom_url_required(monkeypatch):
    monkeypatch.delenv("PROM_URL", raising=False)
    with pytest.raises(prom.PromError):
        prom.prom_url()
    monkeypatch.setenv("PROM_URL", "http://p:9090/")
    assert prom.prom_url() == "http://p:9090"


def test_naive_timestamp_refused():
    with pytest.raises(ValueError):
        prom.query_range("x", pd.Timestamp("2026-12-06 12:00"), 0, 15)
