# sysmon JSON schema

Origin: no external sysmon.sh path or repo URL was given, so `sysmon/sysmon.sh` was written in this repo (neither a submodule nor a copy).

`sysmon --json` prints one JSON object per line (JSON Lines). `sysmon.service`
runs `sysmon --json --interval 10 --host labhost` and appends to `/var/log/sysmon/sysmon.jsonl`.
Telegraf tails that file (`telegraf/telegraf.d/sysmon.conf`, json_v2 parser).

## Sample line (captured 2026-12-06 on the lab host)

```json
{"ts":"2026-12-06T13:07:43Z","host":"labhost","uptime_seconds":23500.07,"cpu_percent":22.6,"cpu_count":4,"load1":6.38,"load5":4.35,"load15":3.45,"procs_running":2,"procs_total":1226,"mem_total_bytes":10431807488,"mem_available_bytes":3821539328,"swap_total_bytes":3221225472,"swap_free_bytes":3217776640,"disk_root_total_bytes":1081101176832,"disk_root_used_bytes":7762468864,"net_iface":"eth0","net_rx_bytes":418987469,"net_tx_bytes":5175945}
```

## Keys

Prometheus metric names are `sysmon_<key>`, with the labels `device` and
`source="sysmon"` (docs/labels.md).

| Key | JSON type | Unit | Source | Prometheus role |
|---|---|---|---|---|
| `ts` | string (RFC 3339, UTC, whole seconds) | time | `date -u` | **Timestamp** of the metric (`timestamp_path`), not a label or value |
| `host` | string | | `--host` (sysmon.service: `labhost`); default `/proc/sys/kernel/hostname` | **Label** `device`. One fixed value, so cardinality is bounded |
| `uptime_seconds` | number (float) | seconds | `/proc/uptime` | Value (gauge; drop = host reboot) |
| `cpu_percent` | number (float, 1 decimal) | percent, 0-100, all cores | `/proc/stat` delta over the interval | Value (gauge) |
| `cpu_count` | integer | cores | `nproc` | Value (gauge) |
| `load1`, `load5`, `load15` | number (float) | runnable tasks (load average) | `/proc/loadavg` | Value (gauge) |
| `procs_running` | integer | processes | `/proc/loadavg` | Value (gauge) |
| `procs_total` | integer | processes and threads | `/proc/loadavg` | Value (gauge) |
| `mem_total_bytes` | integer | bytes | `/proc/meminfo` MemTotal × 1024 | Value (gauge) |
| `mem_available_bytes` | integer | bytes | `/proc/meminfo` MemAvailable × 1024 | Value (gauge) |
| `swap_total_bytes` | integer | bytes | `/proc/meminfo` | Value (gauge) |
| `swap_free_bytes` | integer | bytes | `/proc/meminfo` | Value (gauge) |
| `disk_root_total_bytes` | integer | bytes | `df -B1 /` | Value (gauge) |
| `disk_root_used_bytes` | integer | bytes | `df -B1 /` | Value (gauge) |
| `net_iface` | string | | default-route interface (`/proc/net/route`) | **Neither**: not collected, documents which interface `net_*` counts |
| `net_rx_bytes` | integer | bytes, cumulative since boot | `/proc/net/dev` (that interface) | Value (**counter**: use `rate()`) |
| `net_tx_bytes` | integer | bytes, cumulative since boot | `/proc/net/dev` (that interface) | Value (**counter**: use `rate()`) |

## Notes

- **The same host the routers report.** `sysmon_mem_total_bytes` equals the
  routers' `platform_memory_physical` (10,431,807,488 B), because in
  containerlab SR Linux reports the WSL host (PROGRESS open items). sysmon is
  the honest source for these figures; the router platform metrics are not.
- Only `host` becomes a label. Every other key is a number with a fixed
  meaning, and no free-form string becomes a label (`string_as_label = false`).
- Changing a key name changes the metric name, so the same rule as
  docs/labels.md applies: add new keys, never rename existing ones.
- `net_*` counts only the default-route interface (`eth0` in WSL), meaning
  host traffic to the outside, not the containerlab veths.
