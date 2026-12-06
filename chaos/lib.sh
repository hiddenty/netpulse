# Shared helpers for the chaos scripts. Source it: . "$(dirname "$0")/lib.sh"
#
# Event log: chaos/events.jsonl (gitignored runtime data; override with
# CHAOS_EVENTS=path). One JSON object per line:
#   {"ts": "2026-12-06T14:40:00Z", "fault": "bgp_flap", "target": "srl2",
#    "params": {...}, "phase": "start"|"end"}
# ts is UTC ISO 8601 (whole seconds), the same clock as the alert receiver's
# receivedAt, so detection time = receivedAt - start ts.

CHAOS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CHAOS_EVENTS="${CHAOS_EVENTS:-$CHAOS_DIR/events.jsonl}"
LAB_PREFIX="clab-netpulse-"

# log <message...>: timestamped progress line on stdout.
log() { printf '%s  %s\n' "$(date -u +%H:%M:%SZ)" "$*"; }

die() { printf 'ERROR: %s\n' "$*" >&2; exit 2; }

# event <fault> <target> <phase> [key=value ...]
# Values that look like numbers are stored as numbers, true/false as booleans.
event() {
  python3 - "$@" >> "$CHAOS_EVENTS" <<'PY'
import json, re, sys
from datetime import datetime, timezone
fault, target, phase, *kv = sys.argv[1:]
params = {}
for item in kv:
    k, _, v = item.partition("=")
    if re.fullmatch(r"-?\d+", v):
        v = int(v)
    elif re.fullmatch(r"-?\d+\.\d+", v):
        v = float(v)
    elif v in ("true", "false"):
        v = v == "true"
    params[k] = v
print(json.dumps({"ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                  "fault": fault, "target": target, "params": params, "phase": phase},
                 separators=(",", ":")))
PY
  log "event: $1 $2 phase=$3"
}

# Argument checks.
need_int()  { [[ $2 =~ ^[1-9][0-9]*$ ]] || die "$1 must be a positive integer (got '$2')"; }
need_num()  { [[ $2 =~ ^[0-9]+(\.[0-9]+)?$ ]] || die "$1 must be a number (got '$2')"; }
need_node() {   # the container must exist and run
  [[ $1 =~ ^[a-z0-9-]+$ ]] || die "node must be a containerlab node name like srl2 (got '$1')"
  [[ $(docker inspect -f '{{.State.Running}}' "$LAB_PREFIX$1" 2>/dev/null) == true ]] \
    || die "container $LAB_PREFIX$1 is not running"
}
need_srl() { need_node "$1"; [[ $1 =~ ^srl[0-9]+$ ]] || die "$1 is not an SR Linux node (srlN)"; }
need_srl_if() { [[ $1 =~ ^ethernet-1/[0-9]+$ ]] || die "interface must look like ethernet-1/2 (got '$1')"; }

# sr <node> <cli...>: run an SR Linux CLI command (read or -ec commit).
sr() { local n=$1; shift; docker exec "$LAB_PREFIX$n" sr_cli "$@"; }

# Kernel name of an interface inside the container: ethernet-1/2 -> e1-2
# (SR Linux); anything else (eth1 on the clients) unchanged.
kernel_if() { if [[ $1 =~ ^ethernet-([0-9]+)/([0-9]+)$ ]]; then echo "e${BASH_REMATCH[1]}-${BASH_REMATCH[2]}"; else echo "$1"; fi; }
