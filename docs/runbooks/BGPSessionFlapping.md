# BGPSessionFlapping (warning)

**Meaning.** The session `$DEVICE` -> `$PEER` changed state 3 or more times in
15 minutes (seen in `session_state`, or as 2+ re-establishments in
`established_transitions`, which also catches flaps faster than a scrape).
Each flap withdraws and re-learns routes.

**First three commands**
```bash
docker exec clab-netpulse-$DEVICE sr_cli "info from state network-instance default protocols bgp neighbor $PEER" | grep -E "session-state|last-state|last-event|last-established|established-transitions"
docker exec clab-netpulse-$DEVICE sh -c "grep sr_bgp_mgr /var/log/srlinux/buffer/messages | tail -n 20"
docker exec clab-netpulse-$DEVICE sr_cli "show interface" 
```

**Likely causes**
- Unstable link underneath (carrier transitions on the interface toward
  `$PEER`; see the Interface drill-down dashboard, "Link flaps in range").
- Hold-timer expiry under load (CPU saturation on the WSL host; check
  RouterCPUHigh and the Lab host dashboard).
- Someone repeatedly disabling/enabling the neighbour (log shows admin events).
- A router restart also counts (state goes down and up again).
