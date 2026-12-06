#!/usr/bin/env python3
"""Offline checks for grafana/dashboards/*.json (run by `make check` and CI).

Per dashboard: valid JSON, a fixed uid (unique across files), unique panel ids,
and every panel/target/variable datasource pointing at the provisioned uid.
Per panel: a description (the operator question it answers), a unit on
anything that shows numbers, and at least one target.
No Grafana or Prometheus needed; scripts/check_grafana.py is the live check.
"""
import glob
import json
import sys

DS_UID = "netpulse-prom"
NO_UNIT_TYPES = {"state-timeline"}          # shows mapped text, not numbers


def lint(path, seen_uids):
    errs = []
    try:
        d = json.load(open(path))
    except json.JSONDecodeError as e:
        return [f"invalid JSON: {e}"]
    uid = d.get("uid")
    if not uid:
        errs.append("no fixed uid")
    elif uid in seen_uids:
        errs.append(f"uid {uid} also used by {seen_uids[uid]}")
    else:
        seen_uids[uid] = path
    for v in d.get("templating", {}).get("list", []):
        if v.get("type") == "query" and v.get("datasource", {}).get("uid") != DS_UID:
            errs.append(f"variable {v.get('name')}: datasource uid is not {DS_UID}")
    ids = [p.get("id") for p in d.get("panels", [])]
    if len(ids) != len(set(ids)):
        errs.append("duplicate panel ids")
    for p in d.get("panels", []):
        name = f"panel {p.get('id')} {p.get('title')!r}"
        if not p.get("description"):
            errs.append(f"{name}: no description (which question does it answer?)")
        if p.get("type") not in NO_UNIT_TYPES and not p.get("fieldConfig", {}).get("defaults", {}).get("unit"):
            errs.append(f"{name}: no unit")
        if not p.get("targets"):
            errs.append(f"{name}: no targets")
        for ds in [p.get("datasource", {})] + [t.get("datasource", {}) for t in p.get("targets", [])]:
            if ds.get("uid") != DS_UID:
                errs.append(f"{name}: datasource uid {ds.get('uid')!r} is not {DS_UID}")
                break
    return errs


def main():
    files = sorted(glob.glob(sys.argv[1] + "/*.json" if len(sys.argv) > 1 else "grafana/dashboards/*.json"))
    if not files:
        sys.exit("no dashboards found")
    seen, failed = {}, 0
    for f in files:
        errs = lint(f, seen)
        failed += bool(errs)
        print(f"{'ok  ' if not errs else 'FAIL'} {f}")
        for e in errs:
            print(f"     - {e}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
