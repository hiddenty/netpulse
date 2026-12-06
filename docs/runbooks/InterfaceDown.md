# InterfaceDown (critical)

**Meaning.** Interface `$INTERFACE` on `$DEVICE` is operationally down while
admin-enabled, for 1 minute. Ports disabled on purpose do not fire.

**First three commands**
```bash
docker exec clab-netpulse-$DEVICE sr_cli "info from state interface $INTERFACE" | grep -E "^    (admin-state|oper-state|oper-down-reason|last-change)"
docker exec clab-netpulse-$DEVICE sr_cli "show interface $INTERFACE"
docker exec clab-netpulse-$DEVICE ip link show e1-${INTERFACE##*/}
```
(The last command shows the container-side veth, e.g. `e1-1` for
`ethernet-1/1`: `state DOWN` or "does not exist" means the link itself is gone.)

**Likely causes**
- containerlab veth missing after a WSL/PC restart: `make down && make up`.
- Far end down (the other router or client container stopped).
- Port shut on the far end only (local admin up, remote admin down).
