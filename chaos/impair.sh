#!/usr/bin/env bash
# impair.sh <node> <interface> <loss%> <duration>
#   Random packet loss on <interface> of <node> for <duration> s, with
#   `containerlab tools netem` (a netem qdisc on the container's kernel
#   interface, egress only), then remove it.
#   <interface>: ethernet-1/N on SR Linux nodes (kernel name e1-N), eth1 on
#   the clients. Prints which counters moved: the netem qdisc's own
#   sent/dropped, and (SR Linux) the port's error/discard/packet counters.
#   Findings: docs/findings.md.
#   Example: chaos/impair.sh client1 eth1 20 120
set -euo pipefail
. "$(dirname "$0")/lib.sh"

[[ $# -eq 4 ]] || { sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
node=$1 ifname=$2 loss=$3 duration=$4
need_node "$node"; need_num loss "$loss"; need_int duration "$duration"
kif=$(kernel_if "$ifname")
ctr="$LAB_PREFIX$node"
docker exec "$ctr" ip link show "$kif" >/dev/null 2>&1 || die "$node has no kernel interface $kif"
is_srl=false; [[ $node =~ ^srl[0-9]+$ ]] && is_srl=true

# SR Linux port counters as "name value" lines (errors, discards, packets).
srl_counters() {
  sr "$node" "info from state interface $ifname statistics" \
    | awk '$1 ~ /^(in|out)-(packets|error-packets|discarded-packets|fcs-error-packets)$/ {print $1, $2}'
}
qdisc_stats() { docker exec "$ctr" tc -s qdisc show dev "$kif" | grep -m1 -o 'Sent [0-9]* bytes [0-9]* pkt (dropped [0-9]*'; }

finish() {
  local rc=$?
  trap - EXIT INT TERM
  q=$(qdisc_stats || true)
  containerlab tools netem reset -n "$ctr" -i "$kif" >/dev/null 2>&1 || log "WARNING: netem reset failed on $node $kif"
  log "netem qdisc at end: ${q:-n/a}"
  if $is_srl && [[ -n ${before:-} ]]; then
    log "SR Linux $ifname counter deltas over the impairment:"
    join <(echo "$before") <(srl_counters | sort) | awk '{d=$3-$2; printf "    %-24s %+d%s\n", $1, d, (d!=0 && $1 ~ /error|discard/) ? "   <-- moved" : ""}'
  fi
  event impair "$node" end interface="$ifname" loss_pct="$loss" duration_s="$duration" \
    netem="${q:-n/a}" aborted="$([[ $rc -eq 0 ]] && echo false || echo true)"
  exit "$rc"
}

trap finish EXIT
trap 'exit 130' INT TERM
event impair "$node" start interface="$ifname" loss_pct="$loss" duration_s="$duration"
# Snapshot right before netem goes on: at 20 Mbit/s (~1,650 packets/s) every
# second between snapshot and impairment adds unimpaired packets to the deltas.
if $is_srl; then before=$(srl_counters | sort); fi
log "netem: ${loss}% loss on $node $kif for ${duration}s"
containerlab tools netem set -n "$ctr" -i "$kif" --loss "$loss" >/dev/null
sleep "$duration"
