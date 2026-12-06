#!/usr/bin/env python3
"""Check the provisioned Grafana: dashboards listed, every panel query returns data.

Usage (from the repo root, credentials from .env):
    set -a; . ./.env; set +a; python3 scripts/check_grafana.py [--url URL]

1. GET /api/search: every dashboard in grafana/dashboards/ (by uid) must be listed.
2. For each dashboard, resolve its query variables (label_values(selector, label)
   or query_result(expr) + regex)
   to their first value seen in the last 5 minutes (Grafana's dropdown uses the
   dashboard range; the shorter window skips values that stopped reporting).
3. Run every panel query through Grafana's datasource proxy
   (/api/datasources/proxy/uid/<uid>/api/v1/...), so the path tested is
   Grafana -> provisioned datasource -> Prometheus, not Prometheus directly.
   Instant targets use /query, others /query_range over the last 10 minutes.
   A query that returns no series is a failure.

Standard library only. Exit status 0 = all good, 1 = at least one failure.
"""
import argparse
import base64
import glob
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

DS_UID = "netpulse-prom"
# Values Grafana would put in for its built-in variables (dashboard range: 1 h).
BUILTINS = {"$__rate_interval": "1m", "$__interval": "15s", "$__range": "1h"}


def api(base, auth, path, params=None):
    url = base + path
    if params:
        url += "?" + urllib.parse.urlencode(params, doseq=True)
    req = urllib.request.Request(url, headers={"Authorization": auth})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def prom(base, auth, path, params):
    return api(base, auth, f"/api/datasources/proxy/uid/{DS_UID}/api/v1/{path}", params)


def substitute(expr, variables):
    for name in sorted(variables, key=len, reverse=True):   # $interface before $i...
        expr = expr.replace("$" + name, variables[name])
    for k, v in BUILTINS.items():
        expr = expr.replace(k, v)
    return expr


def resolve_vars(base, auth, dash):
    variables = {}
    for v in dash.get("templating", {}).get("list", []):
        q = v.get("definition") or v.get("query", {}).get("query", "")
        qr = re.fullmatch(r"\s*query_result\((.*)\)\s*", q)
        if qr:
            # Instant query; Grafana matches the variable regex against each
            # result rendered as {label="value",...} and keeps capture group 1.
            pattern = re.compile(v.get("regex", "").strip("/") or ".*")
            res = prom(base, auth, "query", {"query": substitute(qr.group(1), variables)})["data"]["result"]
            values = []
            for r in res:
                text = "{" + ",".join(f'{k}="{val}"' for k, val in r["metric"].items()) + "}"
                mm = pattern.search(text)
                if mm:
                    values.append(mm.group(1) if mm.groups() else mm.group(0))
            if not values:
                raise ValueError(f"variable {v['name']}: query_result returned nothing")
            variables[v["name"]] = sorted(values)[0]
            continue
        m = re.fullmatch(r"\s*label_values\((.*),\s*(\w+)\)\s*", q)
        if not m:
            raise ValueError(f"variable {v['name']}: unsupported query {q!r}")
        selector, label = substitute(m.group(1), variables), m.group(2)
        # Last 5 minutes only: a value that stopped reporting (e.g. a renamed
        # device) must not be picked, or every panel would query a stale series.
        now = int(time.time())
        values = prom(base, auth, f"label/{label}/values",
                      {"match[]": selector, "start": now - 300, "end": now})["data"]
        if not values:
            raise ValueError(f"variable {v['name']}: label_values returned nothing")
        variables[v["name"]] = sorted(values)[0]
    return variables


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", default="http://10.80.80.51:3000")
    ap.add_argument("--dashboards", default="grafana/dashboards")
    args = ap.parse_args()
    base = args.url.rstrip("/")
    user, pw = os.environ.get("GRAFANA_ADMIN_USER"), os.environ.get("GRAFANA_ADMIN_PASSWORD")
    if not user or not pw:
        sys.exit("GRAFANA_ADMIN_USER / GRAFANA_ADMIN_PASSWORD not set (set -a; . ./.env; set +a)")
    auth = "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode()
    failures = 0

    print("health:", api(base, auth, "/api/health").get("database"))
    expected = {json.load(open(f))["uid"] for f in glob.glob(f"{args.dashboards}/*.json")}
    listed = {d["uid"]: d["title"] for d in api(base, auth, "/api/search", {"type": "dash-db"})}
    for uid in sorted(expected):
        ok = uid in listed
        failures += not ok
        print(f"search  {'ok  ' if ok else 'FAIL'} {uid}  {listed.get(uid, 'NOT LISTED')}")

    now = int(time.time())
    for uid in sorted(expected & listed.keys()):
        dash = api(base, auth, f"/api/dashboards/uid/{uid}")["dashboard"]
        try:
            variables = resolve_vars(base, auth, dash)
        except ValueError as e:
            print(f"\n{uid}: FAIL {e}")
            failures += 1
            continue
        print(f"\n{uid}  vars={variables or '-'}")
        for p in dash["panels"]:
            for t in p.get("targets", []):
                expr = substitute(t["expr"], variables)
                if t.get("instant"):
                    res = prom(base, auth, "query", {"query": expr, "time": now})
                else:
                    res = prom(base, auth, "query_range",
                               {"query": expr, "start": now - 600, "end": now, "step": 15})
                n = len(res["data"]["result"]) if res.get("status") == "success" else 0
                failures += n == 0
                print(f"  {'ok  ' if n else 'FAIL'} {n:3d} series  {p['title']} [{t['refId']}]")

    print(f"\n{failures} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
