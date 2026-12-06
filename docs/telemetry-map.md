# Telemetry map

What netpulse collects from srl1-3, over which protocol, how often, and why.
Implemented in `telegraf/telegraf.d/gnmi.conf`, `gnmi-process.conf` and `snmp.conf`. Labels are
defined in `docs/labels.md`. Every path and OID below was
checked against the running lab (SR Linux 26.7.2, containerlab) on
2026-12-06 with `scripts/explore.sh`. Nothing here is assumed from vendor docs.

## Rules

1. **gNMI is the primary source.** Native SR Linux paths (they match
   `info from state` in the CLI). OpenConfig is the multi-vendor alternative.
2. **Interface counters are collected over both gNMI and SNMP**, so the two
   protocols can be compared in Grafana. Everything else is gNMI only. The SNMP
   OIDs listed for those rows are for reference.
3. **Only 64-bit counters.** SNMP uses `ifHC*` (ifXTable, Counter64).
   `ifInOctets`/`ifOutOctets` (Counter32) wrap every ~34 s at 1 Gbit/s.
   IF-MIB has no 64-bit error or discard counters, so those come from gNMI
   only (all gNMI counters are uint64).
4. **gNMI:** state leaves use `on_change` with `heartbeat_interval = 30s`.
   Counters and gauges use `sample` every 10 s.
   - The heartbeat re-sends unchanged values, so the series stay alive in Telegraf
     (`prometheus_client` `expiration_interval` 60 s) and in Prometheus
     (5 min staleness). It also covers transitions that SR Linux coalesces,
     which happened in lesson 5.
5. **SNMP poll interval is 30 s, not 10 s.** The SR Linux SNMP agent refreshes
   interface counters only every ~20 s (measured). Polling every 10 s returns
   the same value twice and then a double step, so `rate()` draws a sawtooth.
   Use `rate()` windows of at least 2 min on SNMP series.
6. **Labels:** interface name (`ifName` in SNMP, the `name` key in gNMI),
   never ifIndex. Label BGP by `peer-address`. Label everything by `source`
   (router).
7. **String states become numbers** before export, because Prometheus stores
   only floats. BGP uses the same integers as Nokia's SNMP enum
   (`tBgpPeerNgConnState`): idle 1, connect 2, active 3, opensent 4,
   openconfirm 5, established 6. Interface `oper-state` is up 1, down 0.
8. **Telegraf gNMI encoding is `proto`.** JSON_IETF sends uint64 values as
   strings, and SR Linux rejects plain JSON.

Path prefixes used below:
- `IF` = `/interface[name=ethernet-1/*]`
- `NBR` = `/network-instance[name=default]/protocols/bgp/neighbor[peer-address=*]`
- `CTL` = `/platform/control[slot=A]`
- `IFX` = `1.3.6.1.2.1.31.1.1.1` (IF-MIB ifXTable)
- `NOK` = `1.3.6.1.4.1.6527` (Nokia/Timetra enterprise)

## Interfaces

`ethernet-1/*` matches all 58 ports, of which 55 are uncabled and report
`down`. Telegraf keeps ethernet-1/1-3 on every router. That includes srl2's
uncabled ethernet-1/3, which shows `admin_state` 0 (disabled). The gNMI
subscription takes the whole `statistics` container, so it also exports
`in_packets`, `out_packets`, `interface_transitions` and `link_transitions`.
Mirror counters are dropped.

| Metric | gNMI path / SNMP OID | Protocol | Mode, interval | Reason |
|---|---|---|---|---|
| Bytes in | `IF/statistics/in-octets` | gNMI | sample 10s | Main utilisation counter; uint64, router timestamp |
| Bytes in | `IFX.6` ifHCInOctets | SNMP | poll 30s | Same counter over both protocols, for comparison (rule 2) |
| Bytes out | `IF/statistics/out-octets` | gNMI | sample 10s | As above |
| Bytes out | `IFX.10` ifHCOutOctets | SNMP | poll 30s | As above |
| Unicast pkts in/out | `IF/statistics/in-unicast-packets`, `out-unicast-packets` | gNMI | sample 10s | Packet rate; average packet size = octets / packets |
| Unicast pkts in/out | `IFX.7` ifHCInUcastPkts, `IFX.11` ifHCOutUcastPkts | SNMP | poll 30s | Cross-check |
| Multicast pkts in/out | `IF/statistics/in-multicast-packets`, `out-multicast-packets` | gNMI | sample 10s | Control-plane noise baseline |
| Multicast pkts in/out | `IFX.8` ifHCInMulticastPkts, `IFX.12` ifHCOutMulticastPkts | SNMP | poll 30s | Cross-check |
| Broadcast pkts in/out | `IF/statistics/in-broadcast-packets`, `out-broadcast-packets` | gNMI | sample 10s | Broadcast storms show here first |
| Broadcast pkts in/out | `IFX.9` ifHCInBroadcastPkts, `IFX.13` ifHCOutBroadcastPkts | SNMP | poll 30s | Cross-check |
| Errors in/out | `IF/statistics/in-error-packets`, `out-error-packets` | gNMI | sample 10s | Alert on rate > 0 (an oversized-frame / MTU black hole shows here). SNMP has only Counter32 `ifInErrors` (rule 3) |
| FCS errors in | `IF/statistics/in-fcs-error-packets` | gNMI | sample 10s | Layer-1 / cabling faults; no IF-MIB equivalent |
| Discards in/out | `IF/statistics/in-discarded-packets`, `out-discarded-packets` | gNMI | sample 10s | Congestion and policy drops. Baseline has sporadic discards (source unknown), so alert on a rate threshold, not > 0 |
| Carrier transitions | `IF/statistics/carrier-transitions` | gNMI | sample 10s | Counter of link flaps, so a flap between samples is still caught |
| Oper state | `IF/oper-state` | gNMI | on_change, hb 30s | Link down reported within ms. Ref: `ifOperStatus` 1.3.6.1.2.1.2.2.1.8 |
| Admin state | `IF/admin-state` | gNMI | on_change, hb 30s | Tells "shut by operator" apart from "failed" |
| Name / description | `ifName` `IFX.1` (tag), `ifAlias` `IFX.18` | SNMP | poll 30s | Turns SNMP rows into labels that match gNMI |

## BGP

| Metric | gNMI path / SNMP OID | Protocol | Mode, interval | Reason |
|---|---|---|---|---|
| Session state | `NBR/session-state` | gNMI | on_change, hb 30s | Transitions pushed within ~30 ms. Ref: `NOK.3.1.2.14.4.7.1.59` tBgpPeerNgConnState |
| Established transitions | `NBR/established-transitions` | gNMI | sample 10s | Counter: catches a flap even if the on_change update was coalesced (lesson 5) |
| Last established | `NBR/last-established` | gNMI | on_change, hb 30s | Timestamp string, so session age can be shown in Grafana |
| Received routes | `NBR/afi-safi[afi-safi-name=ipv4-unicast]/received-routes` | gNMI | sample 10s | Gauge: a sudden drop means the peer withdrew routes |
| Active routes | `NBR/afi-safi[afi-safi-name=ipv4-unicast]/active-routes` | gNMI | sample 10s | Gauge: routes this router is actually using |
| Sent routes | `NBR/afi-safi[afi-safi-name=ipv4-unicast]/sent-routes` | gNMI | sample 10s | Gauge: what this router is advertising to the peer |
| Peer oper status | Ref only: `NOK.3.1.2.14.4.7.1.42` tBgpPeerNgOperStatus | (none) | (none) | Already covered by session-state. BgpOperState: 2 inService, 3 outOfService |

## Platform

**Lab limitation:** in containerlab, CPU and memory are the WSL host's
figures, not the router's. srl1-3 report identical memory (`physical` =
host MemTotal, 10,431,807,488 B). Label these panels "host as seen by SR
Linux". The production alternative is hardware or VM-based SR Linux.

| Metric | gNMI path / SNMP OID | Protocol | Mode, interval | Reason |
|---|---|---|---|---|
| CPU total % | `CTL/cpu[index=all]/total/instant` | gNMI | sample 10s | Gauge, mean of all cores. Average in PromQL (`avg_over_time`). Ref: `NOK.3.1.2.1.1.1` sgiCpuUsage (same leaf, no cores) |
| Memory physical / reserved / free (bytes) | `CTL/memory/physical`, `reserved`, `free` | gNMI | sample 30s | Gauge, changes slowly. `free` = host MemAvailable; `reserved` = physical - free |
| Memory utilisation % | `CTL/memory/utilization` | gNMI | sample 30s | Integer percent, ready for panels and alerts |
| Memory (SNMP) | Ref only: `NOK.3.1.2.1.1.9` / `.10` sgiKbMemoryUsed/Available (KiB) | (none) | (none) | Never use `.2` / `.3` (bytes, Gauge32): clamped at 4294967295 above 4 GiB |
| Per-process CPU % / memory bytes | `CTL/process[pid=*]/cpu-utilization`, `memory-usage` (+ `name` as tag) | gNMI | sample 30s | The only truly per-router resource data in containerlab. 6 daemons only: sr_xdp_lc, sr_bgp_mgr, sr_mgmt_server, sr_grpc_server, sr_linux_mgr, sr_oc_mgmt_server. Labelled by name, PID dropped (`telegraf.d/gnmi-process.conf`). CPU % is of the whole box: one pegged thread = 100/cores = 25 |

## What SNMP does not offer here

Probed, not assumed (see `scripts/explore.sh`):

| MIB | Result on SR Linux 26.7.2 (containerlab) |
|---|---|
| BGP4-MIB `1.3.6.1.2.1.15` | No Such Object. BGP over SNMP exists only in Nokia's TIMETRA-BGP-MIB |
| HOST-RESOURCES-MIB `1.3.6.1.2.1.25` | No Such Object, although an hrStorageTable mapping ships on the box. There was never an hrProcessorTable |
| TIMETRA-SYSTEM-MIB `NOK.3.1.2.1.1` | `.1 .2 .3 .9 .10` only (`.4`-`.8` not implemented) |
| ifTable error/discard counters | Counter32 only, so they are not used (rule 3) |

On SR Linux, each MIB is a YAML file that maps gNMI paths to OIDs, plus a
Python script, all under `/opt/srlinux/snmp/`. SNMP values are therefore
translated from the same state database gNMI reads, served from a cache that
refreshes about every 20 s. The Nokia MIB files are on each node at
`/opt/srlinux/snmp/MIBs.zip`.

## Lab shortcuts in this map

- SNMPv2c with a community string. Production: SNMPv3 authPriv.
- gNMI with the factory `admin` login (from `.env`). Production: a read-only
  telemetry user authenticated via TACACS+/RADIUS.
- TLS certificates issued by containerlab's own CA. Production: certificates
  issued by the organisation's PKI.
