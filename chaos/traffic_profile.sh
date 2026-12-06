#!/usr/bin/env bash
# traffic_profile.sh [hours]
#   iperf3 (TCP) from client1 to client2 (192.168.3.10), at a rate that follows
#   the local hour of day: low at night, ramping up in the morning, high during
#   the working day, down in the evening. Runs for [hours] (default 24),
#   changing rate on each hour boundary. One start/end event pair per hour
#   (fault=traffic), so analysis can line traffic up with the metrics.
#   Peak 40 Mbit/s stays under the ~50 Mbit/s the containerlab software
#   dataplane carries cleanly.
#   Run in the background:
#     nohup chaos/traffic_profile.sh > chaos/traffic_profile.log 2>&1 &
#   Only one iperf3 client can use client2's server at a time: manual iperf3
#   tests fail while this runs (stop it: pkill -f traffic_profile.sh).
set -euo pipefail
. "$(dirname "$0")/lib.sh"

[[ $# -le 1 ]] || { sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
hours=${1:-24}
need_int hours "$hours"
need_node client1; need_node client2
SERVER=192.168.3.10

# Mbit/s per local hour 00..23.
RATES=(2 2 2 2 2 2 5 10 20 35 35 35 30 30 40 40 40 30 20 15 15 10 5 5)

end_epoch=$(( $(date +%s) + hours * 3600 ))
current=""
finish() {
  local rc=$?
  trap - EXIT INT TERM
  docker exec "${LAB_PREFIX}client1" pkill -f "iperf3 -c $SERVER" 2>/dev/null || true
  [[ -n $current ]] && event traffic client1-client2 end rate_mbps="$current" \
    aborted="$([[ $rc -eq 0 ]] && echo false || echo true)"
  log "traffic profile stopped"
  exit "$rc"
}
trap finish EXIT
trap 'exit 130' INT TERM

log "traffic profile for ${hours}h, client1 -> $SERVER, rates by hour: ${RATES[*]} Mbit/s"
while (( $(date +%s) < end_epoch )); do
  now=$(date +%s)
  hour=$((10#$(date +%H)))
  rate=${RATES[$hour]}
  # Seconds until the next hour boundary (or the end of the run).
  slot_end=$(( (now / 3600 + 1) * 3600 ))
  (( slot_end > end_epoch )) && slot_end=$end_epoch
  secs=$(( slot_end - now ))
  (( secs < 1 )) && { sleep 1; continue; }
  event traffic client1-client2 start rate_mbps="$rate" hour="$hour" seconds="$secs"
  current=$rate
  log "hour $hour: ${rate} Mbit/s for ${secs}s"
  # Retry inside the slot if iperf3 fails (server busy, lab restarting).
  # --fq-rate caps the socket's send rate in the kernel. -b alone is an
  # AVERAGE: after a stall iperf3 bursts to catch up, and above ~50 Mbit/s the
  # containerlab dataplane counts in-error-packets (chaos/impair.sh finding,
  # docs/findings.md), which would raise alerts the profile did not intend.
  while (( $(date +%s) < slot_end )); do
    left=$(( slot_end - $(date +%s) ))
    docker exec "${LAB_PREFIX}client1" iperf3 -c "$SERVER" -b "${rate}M" --fq-rate "${rate}M" -t "$left" \
      --forceflush -i 60 2>&1 | grep -E "sender|receiver|error" || true
    (( $(date +%s) < slot_end )) && { log "iperf3 ended early, retry in 10s"; sleep 10; }
  done
  event traffic client1-client2 end rate_mbps="$rate" hour="$hour"
  current=""
done
