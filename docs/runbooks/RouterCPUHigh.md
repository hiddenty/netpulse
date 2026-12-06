# RouterCPUHigh (warning)

**Meaning.** `$DEVICE`'s 5-minute average CPU has been above 80% for 10
minutes. LAB LIMITATION: in containerlab SR Linux reports the shared WSL
host's CPU, so all routers fire together and the cause is usually on the host.

**First three commands**
```bash
docker exec clab-netpulse-$DEVICE sr_cli "info from state platform control A cpu all total"
docker stats --no-stream --format "{{.Name}} {{.CPUPerc}} {{.MemUsage}}"
top -b -n 1 -o %CPU | head -n 15
```

**Likely causes**
- Heavy iperf3 traffic: the software dataplane (sr_xdp_lc) burns CPU per packet.
- Another workload on the WSL host or Windows (top / Task Manager).
- A routing process spinning (on hardware: compare per-process CPU,
  `platform_process_cpu_utilization` in Prometheus).
