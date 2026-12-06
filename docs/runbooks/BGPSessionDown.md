# BGPSessionDown (critical)

**Meaning.** The BGP session from `$DEVICE` to neighbour `$PEER` has not been
`established` for 1 minute (`session_state` other than 6). Routes from that
peer are withdrawn; traffic takes another path or is dropped.

**First three commands**
```bash
docker exec clab-netpulse-$DEVICE sr_cli "show network-instance default protocols bgp neighbor"
docker exec clab-netpulse-$DEVICE sr_cli "info from state network-instance default protocols bgp neighbor $PEER" | grep -E "admin-state|session-state|last-state|last-event|last-established|established-transitions"
docker exec clab-netpulse-$DEVICE ip netns exec srbase-default ping -c 3 -W 1 $PEER
```

**Likely causes**
- Neighbour administratively disabled on either side (`admin-state disable`).
- Link down underneath (check InterfaceDown; ping fails).
- Peer router down or rebooting (its own alerts, or TelemetryMissing for it).
- Config mismatch after an edit: peer-as, address, or policy; `last-event`
  shows e.g. `recvNotification`.
