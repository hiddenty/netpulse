#!/usr/bin/env python3
"""Measure how long the pipeline takes to detect a chaos fault.

Usage (repo root, while or after a chaos script runs):
    python3 chaos/detect.py <fault> <alertname|--any> [--timeout S]

Takes the latest `start` event of <fault> from chaos/events.jsonl, then polls
every 5 s until the receiver log has a firing notification for <alertname>
received after the event (or --timeout, default 600 s):
  - Prometheus /api/v1/alerts: activeAt = when the rule first matched
    (pending); firing = activeAt + the rule's `for` (from /api/v1/rules).
  - data/alerts/alerts.jsonl (alert-receiver): receivedAt = notification
    delivered (after Alertmanager group_wait or group_interval).
Prints the times relative to the event, per alert (device and labels).

--any: report every alert that becomes pending/firing after the event, until
--timeout. Used when the expected outcome may be "no alert" (impair.sh).
Standard library only.
"""
import argparse
import json
import sys
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVENTS = ROOT / "chaos" / "events.jsonl"
RECEIVER_LOG = ROOT / "data" / "alerts" / "alerts.jsonl"
PROM = "http://10.80.80.41:9090"


def ts(s):
    """RFC 3339 (Z or offset, optional fraction) -> aware datetime."""
    s = s.replace("Z", "+00:00")
    if "." in s:   # Prometheus gives nanoseconds; Python takes up to micro
        head, frac = s.split(".", 1)
        n = len(frac) - len(frac.lstrip("0123456789"))   # leading digits only
        s = f"{head}.{frac[:min(n, 6)]}{frac[n:]}"
    return datetime.fromisoformat(s)


def last_start(fault):
    starts = [e for e in map(json.loads, EVENTS.read_text().splitlines())
              if e["fault"] == fault and e["phase"] == "start"]
    if not starts:
        sys.exit(f"no start event for fault {fault!r} in {EVENTS}")
    return starts[-1]


def prom_alerts():
    with urllib.request.urlopen(f"{PROM}/api/v1/alerts", timeout=5) as r:
        return json.load(r)["data"]["alerts"]


def rule_for_seconds():
    """alertname -> the rule's `for` duration in seconds (from /api/v1/rules)."""
    with urllib.request.urlopen(f"{PROM}/api/v1/rules?type=alert", timeout=5) as r:
        groups = json.load(r)["data"]["groups"]
    return {rule["name"]: rule.get("duration", 0) for g in groups for rule in g["rules"]}


def key(labels):
    return labels["alertname"] + " " + ",".join(
        f"{k}={v}" for k, v in sorted(labels.items())
        if k not in ("alertname", "severity", "job", "instance", "source"))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("fault")
    ap.add_argument("alertname", nargs="?", help="alert to wait for (omit with --any)")
    ap.add_argument("--any", action="store_true", help="report every new alert")
    ap.add_argument("--timeout", type=int, default=600)
    args = ap.parse_args()
    if bool(args.alertname) == args.any:
        ap.error("give an alertname or --any (not both)")
    any_mode = args.any
    want = args.alertname

    ev = last_start(args.fault)
    t0 = ts(ev["ts"])
    print(f"event  {ev['ts']}  {ev['fault']} {ev['target']} {json.dumps(ev['params'])}")
    seen = {}   # key -> {"pending": dt, "firing": dt, "delivered": dt}
    for_s = rule_for_seconds()
    deadline = time.time() + args.timeout
    while time.time() < deadline:
        for a in prom_alerts():
            lab = a["labels"]
            if (want and lab["alertname"] != want) or ts(a["activeAt"]) < t0:
                continue
            s = seen.setdefault(key(lab), {})
            s.setdefault("pending", ts(a["activeAt"]))
            if a["state"] == "firing":
                # Exact: the rule fires once it has been pending for its `for`.
                s.setdefault("firing", ts(a["activeAt"]) + timedelta(seconds=for_s.get(lab["alertname"], 0)))
        if RECEIVER_LOG.exists():
            for rec in map(json.loads, RECEIVER_LOG.read_text().splitlines()):
                if rec["status"] != "firing" or (want and rec["alertname"] != want):
                    continue
                if ts(rec["receivedAt"]) < t0 or ts(rec["startsAt"]) < t0:
                    continue
                seen.setdefault(key(rec["labels"]), {}).setdefault("delivered", ts(rec["receivedAt"]))
        if want and any("delivered" in s for s in seen.values()) and \
                all("delivered" in s for s in seen.values() if "firing" in s):
            break
        time.sleep(5)

    if not seen:
        print(f"result: no {'alert' if any_mode else want} within {args.timeout}s")
        return 0 if any_mode else 1
    for k, s in sorted(seen.items()):
        rel = {p: f"+{(s[p] - t0).total_seconds():.0f}s" if p in s else "-"
               for p in ("pending", "firing", "delivered")}
        print(f"alert  {k}\n       pending {rel['pending']}  firing {rel['firing']}  delivered {rel['delivered']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
