#!/usr/bin/env bash
# bgp_flap.sh <node> <neighbour> <count> <interval>
#   Flap a BGP neighbour <count> times: admin-disable it, wait <interval> s,
#   enable it, wait <interval> s. Via sr_cli on the router.
#   Expected alert: BGPSessionFlapping (2+ re-establishments in 15 m) on both
#   ends; BGPSessionDown too if <interval> >= ~60 s.
#   Example: chaos/bgp_flap.sh srl2 10.1.12.0 3 40
#   Use an <interval> longer than the session needs to re-establish (~35 s
#   here), or later flaps hit a session that is not up yet.
set -euo pipefail
. "$(dirname "$0")/lib.sh"

[[ $# -eq 4 ]] || { sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
node=$1 nbr=$2 count=$3 interval=$4
need_srl "$node"
[[ $nbr =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] || die "neighbour must be an IPv4 address (got '$nbr')"
need_int count "$count"; need_int interval "$interval"
path="/ network-instance default protocols bgp neighbor $nbr"
sr "$node" "info from state network-instance default protocols bgp neighbor $nbr session-state" \
  | grep -q session-state || die "$node has no BGP neighbour $nbr"

done_flaps=0
finish() {   # always leave the neighbour enabled and close the event
  local rc=$?
  trap - EXIT INT TERM
  sr "$node" -ec "set $path admin-state enable" >/dev/null 2>&1 || log "WARNING: could not re-enable $nbr on $node"
  event bgp_flap "$node" end neighbour="$nbr" count="$count" interval_s="$interval" \
    flaps_done="$done_flaps" aborted="$([[ $rc -eq 0 ]] && echo false || echo true)"
  exit "$rc"
}
trap finish EXIT
trap 'exit 130' INT TERM

event bgp_flap "$node" start neighbour="$nbr" count="$count" interval_s="$interval"
for i in $(seq 1 "$count"); do
  log "flap $i/$count: disable $node neighbour $nbr"
  sr "$node" -ec "set $path admin-state disable" >/dev/null
  sleep "$interval"
  log "flap $i/$count: enable  $node neighbour $nbr"
  sr "$node" -ec "set $path admin-state enable" >/dev/null
  done_flaps=$i
  sleep "$interval"
done
log "state now: $(sr "$node" "info from state network-instance default protocols bgp neighbor $nbr session-state" | tr -s ' ')"
