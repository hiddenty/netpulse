#!/usr/bin/env bash
# link_down.sh <node> <interface> <duration>
#   Admin-disable <interface> on SR Linux <node> for <duration> s, then enable it.
#   Expected alerts: InterfaceDown on the FAR end (oper down while admin up;
#   the near end is admin down on purpose, which InterfaceDown ignores), and
#   BGPSessionDown for sessions over the link. Both need <duration> > ~90 s
#   (for: 1m + scrape/evaluation + group_wait 30s).
#   Example: chaos/link_down.sh srl2 ethernet-1/1 150
set -euo pipefail
. "$(dirname "$0")/lib.sh"

[[ $# -eq 3 ]] || { sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
node=$1 ifname=$2 duration=$3
need_srl "$node"; need_srl_if "$ifname"; need_int duration "$duration"
sr "$node" "info from state interface $ifname oper-state" | grep -q oper-state \
  || die "$node has no interface $ifname"

finish() {
  local rc=$?
  trap - EXIT INT TERM
  sr "$node" -ec "set / interface $ifname admin-state enable" >/dev/null 2>&1 \
    || log "WARNING: could not re-enable $ifname on $node"
  event link_down "$node" end interface="$ifname" duration_s="$duration" \
    aborted="$([[ $rc -eq 0 ]] && echo false || echo true)"
  log "$ifname: $(sr "$node" "info from state interface $ifname oper-state" | tr -s ' ')"
  exit "$rc"
}
trap finish EXIT
trap 'exit 130' INT TERM

event link_down "$node" start interface="$ifname" duration_s="$duration"
log "disable $node $ifname for ${duration}s"
sr "$node" -ec "set / interface $ifname admin-state disable" >/dev/null
sleep "$duration"
log "enable $node $ifname"
