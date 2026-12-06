#!/usr/bin/env bash
# sysmon: host metrics for the netpulse lab host (the WSL VM that runs the lab).
#
# Usage: sysmon [--json] [--interval N] [--host NAME]
#   --json        one JSON object per line (JSON Lines), for Telegraf's tail input
#   --interval N  print a sample every N seconds until stopped; CPU % is measured
#                 over each interval. Without it: one sample, CPU over 1 s.
#   --host NAME   value of the "host" key (becomes the Prometheus device label).
#                 Default: the kernel hostname. sysmon.service uses "labhost".
#
# Reads only /proc, df and hostname: runs fine as an unprivileged user.
# Schema (keys, types, units, label vs value): docs/sysmon-schema.md.
# Installed as /usr/local/bin/sysmon and run by sysmon.service (sysmon/install.sh).

set -euo pipefail

VERSION="1.0.0"
json=0
interval=0
host_name=""

usage() { sed -n '4,10p' "$0" | sed 's/^# \{0,1\}//'; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --json)     json=1; shift ;;
    --interval) [[ ${2:-} =~ ^[1-9][0-9]*$ ]] || { echo "sysmon: --interval needs a positive integer" >&2; exit 2; }
                interval=$2; shift 2 ;;
    # Restricted to hostname characters: the value goes into JSON unescaped and
    # becomes a Prometheus label value.
    --host)     [[ ${2:-} =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$ ]] || { echo "sysmon: --host needs 1-63 chars of A-Z a-z 0-9 . _ -" >&2; exit 2; }
                host_name=$2; shift 2 ;;
    --version)  echo "sysmon $VERSION"; exit 0 ;;
    -h|--help)  usage; exit 0 ;;
    *)          echo "sysmon: unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
done

# Aggregate CPU line of /proc/stat -> "busy total" in jiffies (cumulative).
# idle = idle + iowait; steal/guest are ignored (not counted as busy or idle).
cpu_jiffies() {
  awk '$1=="cpu" { idle=$5+$6; total=$2+$3+$4+$5+$6+$7+$8; print total-idle, total; exit }' /proc/stat
}

# Interface of the default route (eth0 in WSL). Its counters are the host's
# traffic to the outside, not the containerlab veths.
default_iface() {
  awk '$2=="00000000" { print $1; exit }' /proc/net/route
}

emit() {   # $1 = CPU % already computed
  local cpu_pct=$1 ts host up l1 l5 l15 procs iface
  ts=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  host=${host_name:-$(cat /proc/sys/kernel/hostname)}
  read -r up _ < /proc/uptime
  read -r l1 l5 l15 procs _ < /proc/loadavg
  iface=$(default_iface)

  # MemTotal/MemAvailable/SwapTotal/SwapFree are in kB (KiB) in /proc/meminfo.
  local mem_total mem_avail swap_total swap_free
  read -r mem_total mem_avail swap_total swap_free < <(awk '
    /^MemTotal:/ {t=$2} /^MemAvailable:/ {a=$2} /^SwapTotal:/ {st=$2} /^SwapFree:/ {sf=$2}
    END { printf "%d %d %d %d\n", t*1024, a*1024, st*1024, sf*1024 }' /proc/meminfo)

  local disk_total disk_used
  read -r disk_total disk_used < <(df -B1 --output=size,used / | tail -n 1)

  local rx=0 tx=0
  if [[ -n $iface ]]; then
    read -r rx tx < <(awk -v i="$iface:" '$1==i { print $2, $10 }' /proc/net/dev)
  fi

  if (( json )); then
    printf '{"ts":"%s","host":"%s","uptime_seconds":%s,"cpu_percent":%s,"cpu_count":%d,"load1":%s,"load5":%s,"load15":%s,"procs_running":%d,"procs_total":%d,"mem_total_bytes":%d,"mem_available_bytes":%d,"swap_total_bytes":%d,"swap_free_bytes":%d,"disk_root_total_bytes":%d,"disk_root_used_bytes":%d,"net_iface":"%s","net_rx_bytes":%d,"net_tx_bytes":%d}\n' \
      "$ts" "$host" "$up" "$cpu_pct" "$(nproc)" "$l1" "$l5" "$l15" "${procs%/*}" "${procs#*/}" \
      "$mem_total" "$mem_avail" "$swap_total" "$swap_free" "$disk_total" "$disk_used" \
      "$iface" "${rx:-0}" "${tx:-0}"
  else
    awk -v ts="$ts" -v h="$host" -v c="$cpu_pct" -v l="$l1" -v mt="$mem_total" -v ma="$mem_avail" \
        -v dt="$disk_total" -v du="$disk_used" 'BEGIN {
      printf "%s %s cpu %s%% load1 %s mem %.1f/%.1f GiB available disk / %.0f%% used\n",
        ts, h, c, l, ma/2^30, mt/2^30, du*100/dt }'
  fi
}

cpu_percent() {   # $1 $2 = previous busy total, $3 $4 = current busy total
  awk -v b0="$1" -v t0="$2" -v b1="$3" -v t1="$4" 'BEGIN {
    dt = t1 - t0; printf "%.1f", (dt > 0) ? (b1 - b0) * 100 / dt : 0 }'
}

read -r busy0 total0 < <(cpu_jiffies)

if (( interval == 0 )); then
  sleep 1
  read -r busy1 total1 < <(cpu_jiffies)
  emit "$(cpu_percent "$busy0" "$total0" "$busy1" "$total1")"
  exit 0
fi

while true; do
  sleep "$interval"
  read -r busy1 total1 < <(cpu_jiffies)
  emit "$(cpu_percent "$busy0" "$total0" "$busy1" "$total1")"
  busy0=$busy1; total0=$total1
done
