# Findings

Results of fault injection with `chaos/` (Phase 8, 2026-12-06). Event times come
from `chaos/events.jsonl`, alert times from Prometheus `/api/v1/alerts`
(`activeAt`) and the alert-receiver log (`data/alerts/alerts.jsonl`,
`receivedAt`), measured with `chaos/detect.py`. All times UTC.

## Detection time per fault

Times are relative to the fault script's `start` event.
*pending* = the rule first matched; *firing* = after the rule's `for`;
*delivered* = the notification reached the receiver.

| Fault (command) | Alert | Pending | Firing | Delivered |
|---|---|---|---|---|
| `bgp_flap.sh srl2 10.1.12.0 3 40` | BGPSessionFlapping, srl1 and srl2 | +126 s | +126 s (no `for`) | **+156 s** |
| `link_down.sh srl2 ethernet-1/1 150`, run 1 | InterfaceDown, srl1 ethernet-1/1 | +13 s | +73 s | **never as firing**: see failure 1 |
| `link_down.sh srl2 ethernet-1/1 150`, run 2 (after fix) | InterfaceDown, srl1 ethernet-1/1 | +15 s | +75 s | **+108 s** |
| same | BGPSessionDown, srl1 and srl2 | +15 s | +75 s | +108 s |
| `impair.sh srl1 ethernet-1/2 20 90` (with 20 Mbit/s traffic) | none (expected, see below) | – | – | – |
| `kill_collector.sh 200` | TelemetryMissing, telegraf (scrape) and srl1-3 (gnmi) | +25 s | +145 s | **+175 s** |

Notes
- **bgp_flap:** the rule needs 3 up/down changes. The first disable reached
  Prometheus 24 s after the `sr_cli` commit. The third change (the second
  disable, at +86 s) was scraped at +114 s, and the rule matched at its next
  evaluation, +126 s. The `established_transitions` branch would have matched
  45 s later. A second run measured +39 s / +72 s, but its 15-minute window
  still held the BGP drop from a link_down test, so +126 s is the clean figure.
- **link_down:** InterfaceDown fires on the **far end** (srl1). The near end
  (srl2) is admin-down on purpose, which the rule ignores by design. BGP over
  the link went down at once (pending +15 s), not after the 90 s hold timer:
  SR Linux tears the session down when the interface goes down.
- **kill_collector:** when Telegraf stops, the scrape fails (`up` = 0) and
  Prometheus marks all of its series stale. So both TelemetryMissing branches
  match in the same evaluation, for 4 devices. Alertmanager inhibits the
  routers' other alerts while these fire.

**Latency budget** for a state change, from the event to the rule matching:
- Telegraf flush: up to 10 s.
- Prometheus scrape: up to 15 s.
- Rule evaluation: up to 15 s.

That adds up to about 40 s at worst; the 24 s measured for bgp_flap is inside
it. Then come the rule's `for` and Alertmanager's `group_wait` (30 s), or
`group_interval` when the device's group already had a notification.

## impair.sh: which SR Linux counters move under packet loss

Setup: `containerlab tools netem` adds 20% random loss, egress, on srl1
ethernet-1/2 (toward srl3). iperf3 TCP from client1 to client2 crosses that
link (traceroute: 192.168.1.1, then 10.1.13.1, then 192.168.3.10).

| Counter during the impairment | srl1 ethernet-1/2 (sender) | srl3 ethernet-1/2 (receiver) |
|---|---|---|
| in/out-error-packets | +0 / +0 | +0 / +0 |
| in/out-discarded-packets | +0 / +0 | +0 / +0 |
| in-fcs-error-packets | +0 | +0 |
| netem qdisc (`tc -s qdisc`) | 6,441 sent, 1,490 dropped (18.8%) | – |
| iperf3 | 20 Mbit/s fell to ~0.8 Mbit/s, ~150 retransmits per 10 s | |

**Result: neither errors nor discards move.** netem drops the packet in the
Linux qdisc, after SR Linux has counted it as sent. The receiver never sees
the packet, so there is nothing to count as an error. The loss shows up only
as:
- the receiver's in-packets falling below the sender's out-packets,
- TCP retransmits and throughput.

So no alert fires, and that is correct for the current rules.
`InterfaceErrorsRising` is about corrupt or oversized frames, which this
fault does not create. BGP stayed established throughout: keepalives every
30 s against a 90 s hold time survive 20% loss.

Detecting clean loss would need a different signal. One option is a
cross-device rule comparing a link's two ends, for example
`rate(out_packets)` on one end against `rate(in_packets)` on the other. That
needs a link-to-peer mapping the labels do not carry yet. Another option is
active probing.

### Side effect found in the first impair run

The first run used `iperf3 -b 30M` without pacing. `-b` is an **average**:
once the loss stopped, iperf3 burst to 74 Mbit/s to catch up. That is above
the ~50 Mbit/s the containerlab dataplane carries cleanly. During that 50 s
burst:
- `in-error-packets` rose on both routers: srl3 +1,535, srl1 +948, up to
  45/s.
- InterfaceErrorsRising went pending for 4 min 56 s, 4 s short of firing.
  See failure 2.

## Alerts that failed to fire, and the fixes

### 1. InterfaceDown fired but was never delivered as firing

**Symptom.** In link_down run 1, InterfaceDown on srl1 ethernet-1/1 fired at
15:15:42 and resolved at 15:17:12, when the link came back. The receiver's
first message about it, at 15:18:33, was already **resolved**. An operator
would never have seen it firing.

**Root cause.** The srl1 group (group_by device) was already notified, because
BGPSessionFlapping from the bgp_flap test was still firing. Alertmanager does
not send a new alert that joins an already-notified group after `group_wait`.
It waits for the group's next `group_interval` flush, which was 2 minutes.
The alert fired for only 90 s and resolved before the next flush.

**Diagnosis.**
- `chaos/detect.py` showed firing at +73 s with no delivery.
- The receiver log showed the alert first as `resolved`, inside a batch with
  BGPSessionDown.
- Alertmanager logs and `alertmanager_notifications_failed_total` were clean,
  so this was timing, not a delivery failure.

**Fix.** `alertmanager/alertmanager.yml` gets a child route for
`severity="critical"` with `group_interval: 30s`. Warnings keep 2 m batching.
In the run 2 retest, with the same pre-notified groups, InterfaceDown was
delivered at +108 s, 33 s after firing and while the link was still down.

**Fix to the fix.** The first reload loaded the **old** config. The topology
bind-mounted the single file `alertmanager.yml`. Editing replaces the file
(new inode), but a single-file bind keeps showing the original. The node now
mounts the `alertmanager/` folder, like Prometheus, so edits plus
`curl -X POST :9093/-/reload` work. `telegraf.conf` is still a single-file
bind: after editing it, restart the container (`docker restart
clab-netpulse-telegraf`), because a reload is not enough.

### 2. InterfaceErrorsRising nearly fired on a 35-second burst

**Symptom.** The 35 s burst of errors described above held
InterfaceErrorsRising pending for 4 min 56 s, although errors stopped after
35 s. A slightly larger burst would have fired an alert that means "sustained
for 5 minutes".

**Root cause.** The rule was `rate(...[5m]) > 1` with `for: 5m`. One burst of
1,500 errors keeps the 5-minute rate above 1/s until the burst leaves the
window, about 5 minutes later. So `for: 5m` measured the window, not the
errors.

**Fix.**
- `rate(...[1m])` with the same `for: 5m`. The condition now holds only while
  errors continue, plus at most 1 minute.
- A new unit test, "short burst does not fire", uses the same burst shape.
  The old `[5m]` rule fails it, and the mutation check confirms that.
- `chaos/traffic_profile.sh` uses `--fq-rate` (kernel socket pacing) as well
  as `-b`, so a stall cannot turn into a catch-up burst.

## Open items
- Clean packet loss is invisible to the interface counters and the current
  rules (see impair above). A cross-device in/out comparison needs
  link-to-peer labels.
- `telegraf.conf` single-file bind: edits need a container restart.
