#!/usr/bin/env bash
# kill_collector.sh <duration>
#   Stop the Telegraf container for <duration> s, then start it again.
#   Expected alert: TelemetryMissing for device=telegraf (scrape target down)
#   and for every router (gNMI series gone), after for: 2m + group_wait 30s,
#   so use <duration> > ~180 s. While it fires, Alertmanager inhibits the
#   routers' other alerts.
#   Example: chaos/kill_collector.sh 200
set -euo pipefail
. "$(dirname "$0")/lib.sh"

[[ $# -eq 1 ]] || { sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
duration=$1
need_int duration "$duration"
need_node telegraf

finish() {
  local rc=$?
  trap - EXIT INT TERM
  docker start "${LAB_PREFIX}telegraf" >/dev/null || log "WARNING: could not start telegraf"
  event kill_collector telegraf end duration_s="$duration" \
    aborted="$([[ $rc -eq 0 ]] && echo false || echo true)"
  log "telegraf: $(docker inspect -f '{{.State.Status}}' "${LAB_PREFIX}telegraf")"
  exit "$rc"
}
trap finish EXIT
trap 'exit 130' INT TERM

event kill_collector telegraf start duration_s="$duration"
log "stop telegraf for ${duration}s"
docker stop "${LAB_PREFIX}telegraf" >/dev/null
sleep "$duration"
log "start telegraf"
