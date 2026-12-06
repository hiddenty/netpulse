# InterfaceErrorsRising (warning)

**Meaning.** `$INTERFACE` on `$DEVICE` has been receiving (`direction=in`) or
sending (`direction=out`) more than 1 error packet per second for 5 minutes.
Errors are frames dropped as malformed or oversized, not congestion discards.

**First three commands**
```bash
docker exec clab-netpulse-$DEVICE sr_cli "info from state interface $INTERFACE statistics" | grep -E "error|discard|fcs"
docker exec clab-netpulse-$DEVICE sr_cli "info from state interface $INTERFACE mtu"
docker exec clab-netpulse-$DEVICE sr_cli "info from state interface $INTERFACE subinterface 0 ip-mtu"
```

**Likely causes**
- MTU mismatch: the far end sends frames larger than this port accepts. In
  this lab the clients' eth1 must be 1500 (see the client exec lines in
  `lab/netpulse.clab.yml`); 9500 recreated the 2026-12-05 PMTUD black hole.
- Corrupt frames from a faulty link (on hardware: optics, cabling; `fcs` errors).
- Traffic generator sending malformed packets.
