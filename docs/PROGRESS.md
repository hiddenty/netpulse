# netpulse progress log

The project's running record: where things stand, and every change in plain
language, with timestamps. Newest entry first.

- `git log`: what was committed.
- `docs/journal/`: Femi's own learning notes.
- **This file**: what was done, why, and whether it was verified, committed or not.

Timestamps are local time with UTC offset (WAT = UTC+01:00).

---

## Status

| Phase | Scope | State |
|-------|-------|-------|
| 0 | Scaffolding: folders, .gitignore, .env.example, README, Makefile, LICENSE | ✅ Done (committed `1efc8da`) |
| 1 | Containerlab lab: SR Linux topology and startup configs | ✅ Done (IPv6 pin awaiting live check; not yet committed) |
| 2+ | Telegraf, Prometheus, Alertmanager, Grafana, sysmon, chaos, analysis | ⬜ Not started |

**Next step:** Femi runs `make clean && make up`, checks the pinned IPv6
addresses and cert SANs, then commits Phase 1 from WSL. Then Phase 2: Telegraf.

**Open items**
- Stale repo copy at `/mnt/c/Users/dell/Documents/projectNetpulse`. Work only
  in `~/projectNetpulse`; Femi decides whether to delete the old copy.
- Client image `wbitt/network-multitool:3.24.4-extra` is 451 MB. The base
  `3.24.4` tag (112 MB) lacks iperf3. Alternative if size matters: a small
  Dockerfile `FROM alpine:3.24.4` + `apk add iperf3`, built by a make target.
- `docs/journal/` is empty, so git will not track it. Femi adds a `.gitkeep`
  or a first entry (Claude does not write in that folder).
- CLAUDE.md shows rich-text paste artifacts (`\#`, `&#x20;`, doubled blank
  lines). On GitHub the `\#` lines render as plain text, not headings.

---

## Log

### 2026-12-05 19:44 +01:00: Phase 1 wrap-up: IPv6 mgmt pinned, phase marked done

**What**
- `lab/netpulse.clab.yml`: `mgmt-ipv6` pinned on all 5 nodes, mirroring the
  IPv4 last octet (`fd00:10:80:80::11/12/13/21/22`; hex digits, chosen for
  readability).
- Removed `lab/configs/.gitkeep` (the folder now has real files).
- CLAUDE.md "Current phase" → Phase 1 done, Phase 2 (Telegraf) next.
- Status table: Phase 0 marked committed (`1efc8da` exists; the old row was
  stale), Phase 1 done.

**Why**
- Unpinned IPv6 follows container creation order, but containerlab's TLS certs
  (which list the IPv6 address in their SANs) persist across `down`/`up`. Pinning
  keeps the SANs valid.

**Files changed**
`lab/netpulse.clab.yml`, `lab/configs/.gitkeep` (deleted), `CLAUDE.md`,
`docs/PROGRESS.md`

**Verified?** Partly. YAML parses, and every `mgmt-ipv6` falls inside
`fd00:10:80:80::/64`. The topology's only `$` are the 3 SNMP exec lines.
0 CR bytes. `git status` (in WSL) lists no `.env` or `lab/clab-netpulse/`.
Live check pending: certs only pick up the new IPv6 after
`make clean && make up`. Not committed.

### 2026-12-05 19:26 +01:00: Phase 1, Step 1.3: SNMP community from .env

**What**
- `lab/netpulse.clab.yml`: one `exec` per router after boot:
  `sr_cli -ec "set / system snmp access-group SNMPv2-RO-Community
  community-entry RO-Community community ${SNMP_COMMUNITY}"`. This replaces
  the factory community. SNMP itself was already enabled on `mgmt`.
- `Makefile` `up`: refuses to deploy unless `.env` exists and
  `SNMP_COMMUNITY` matches `^[A-Za-z0-9_-]{8,32}$` and is not the placeholder.
- `.env.example`: `SNMP_COMMUNITY=change-me-netpulse` with the character rules.

**Why**
- Read from srl1 (26.7.2) before writing: the factory config already has
  `system snmp access-group SNMPv2-RO-Community` (no-auth-no-priv,
  `community-entry RO-Community`, value stored encrypted as `$aes1$...`) and
  `network-instance mgmt admin-state enable`, oper-state up. The containerlab
  docs say the factory value is `public`.
- containerlab v0.83.0 source shows `.cli` startup-config content IS env-
  substituted (process env; unset vars left literal) and Go-templated.
  `exec` was chosen anyway: it runs on every deploy (a `.cli` file only applies
  to fresh nodes), and an unset var fails loudly in the Makefile guard instead
  of silently becoming a literal community string.
- Character rule: the value passes through Make, sh, containerlab env
  expansion, containerlab exec word-splitting and the SR Linux CLI.
- The topology's only `$` characters are the three exec lines; comments were
  reworded to avoid dollar signs (containerlab expands across the whole file).

**Files changed**
`lab/netpulse.clab.yml`, `Makefile`, `.env.example`, `docs/PROGRESS.md`

**Verified?** Partly.
- The exact `set` command was loaded into a private candidate on srl1 and
  passed `commit validate` ("All changes are valid"). Not committed; the
  running community is unchanged.
- Topology YAML parses; 0 CR bytes in all changed files.
- Makefile guard tested in a temp copy (deploy replaced by `echo`): rejects a
  missing `.env`, the placeholder, `short`, `has space x` and a value with
  `$`; accepts `Good_Value-123`.
- Live (19:40 +01:00), after Femi created `.env` and ran `make up`:
  `snmpget` with the `.env` community returned `sysName.0 = STRING: srl1`;
  community `public` timed out.
- `snmp-in-bad-community-names` read 0 right after the `public` request, but
  2 after a 6 s wait (Femi's attempt + one diff test). SR Linux refreshes
  these counters on an interval: worth remembering for poll rates in Phase 2.
  Final counters add up: in-pkts 3 = 1 valid + 2 bad; out-pkts 1.
- First `make up` attempts were correctly refused by the guard: `.env` was
  identical to `.env.example` (nano edit not saved).

Not committed.

**gNMI defaults, confirmed on srl1 (read-only)**

| gRPC server | Port | TLS | Instance | Services |
|---|---|---|---|---|
| `mgmt` | 57400 (default, not shown in running config) | `clab-profile` (containerlab cert), no client-cert auth | mgmt | gnmi gnoi gnsi gribi p4rt |
| `insecure-mgmt` | 57401 | none (plaintext; TLS attempt gets "wrong version number") | mgmt | gnmi gnoi gnsi gribi p4rt |
| `eda-mgmt` | 57410 | profile `EDA` | mgmt | oper-state **down** |
| `eda-insecure-mgmt` | 57411 | none | (none set) | gnmi gnoi gnsi |
| `eda-discovery` | 50052 | — | mgmt | gnmi gnsi |

- The `eda-*` servers are for Nokia EDA (automation platform). They were not
  in the original Phase 1 explanation. Likely 26.x factory or containerlab
  defaults; source not confirmed.
- Lab CA: `lab/clab-netpulse/.tls/ca/ca.pem` (CN `netpulse lab CA`). srl1
  cert CN `srl1.netpulse.io`, SANs `srl1`, `clab-netpulse-srl1`,
  `srl1.netpulse.io`, `10.80.80.11`, `fd00:10:80:80::2`, valid to 2027-12-05.
- `openssl s_client` to `10.80.80.11:57400` with `-CAfile ca.pem` gives
  `Verify return code: 0 (ok)`, ALPN `h2`. So Telegraf can verify TLS with
  the lab CA instead of skip-verify.
- Mgmt IPs live on the `clab-netpulse-srlN-netns` containers (they hold the
  network namespace). IPv6 mgmt addresses follow creation order (srl1 was
  `::4` at 18:27 and is `::2` now), while certs persist across `down`/`up`.
  So the cert's IPv6 SAN can go stale. Use IPv4 or hostnames for TLS, or pin
  `mgmt-ipv6`.

### 2026-12-05 19:08 +01:00: Phase 1, Step 1.2 fix: startup configs were silently not applied

**What**
- Removed `enforce-startup-config: true` from the `nokia_srlinux` kind
  (introduced in the 18:45 entry). Replaced it with a comment that states
  the real rule: apply `.cli` edits with `make clean && make up`.
- Corrected the route check for SR Linux 26.7:
  `show network-instance default ipv4 route`. The old
  `... route-table ipv4-unicast summary` no longer parses.

**Why (root cause)**
- After `make down && make up`, srl1 had no `default` network-instance, no
  interface descriptions and no BGP.
- containerlab source (`nodes/srl/srl.go`, PostDeploy) skips the default
  config and the `.cli` overlay whenever `<labdir>/config/config.json` already
  exists. `enforce-startup-config` is only consulted for JSON startup
  configs, so it is a no-op for `.cli`.
- The first deploy (no startup config) saved factory config to
  `config.json` at 18:28:22. `make down` keeps the lab dir, so the 18:54
  redeploy reused it and never applied `srl1.cli`.
- Diagnosed with read-only checks: `info from running network-instance
  default` was empty; `.state.clab.yaml` showed both settings were parsed;
  `grep -r LAB-PREFIXES lab/clab-netpulse/` found nothing; `config.json`
  mtime predated the redeploy.
- Lead for Step 1.3: containerlab main passes startup-config *content*
  through env substitution. Not yet confirmed for 0.83. Test before relying on
  it either way, and keep `$` out of `.cli` files.

**Files changed**
`lab/netpulse.clab.yml`, `docs/PROGRESS.md`

**Verified?** Yes (19:17 +01:00), after Femi ran `make clean && make up`.
- All 6 eBGP sessions `established` (srl1: [3/1/4] and [3/2/3] Rx/Active/Tx).
- srl1 route table: `10.0.0.2/32`, `10.0.0.3/32` and `192.168.3.0/24` via
  `bgp`, each through the direct neighbour.
- srl2 holds two paths to `10.0.0.1/32`: best via `10.1.12.0` (direct),
  backup via `10.1.23.1` (srl3). So triangle failover is in place.
- client1 → client2: ping 0% loss; traceroute `192.168.1.1` → `10.1.13.1` →
  `192.168.3.10`.
- The first `show ... neighbor` showed `active`: it ran seconds after
  deploy, before the sessions came up.

Not committed.

### 2026-12-05 18:45 +01:00: Phase 1, Step 1.2: router startup configs (interfaces, eBGP, policies)

**What**
- `lab/configs/srl{1,2,3}.cli`: flat `set /` partial configs. Each one sets up
  the ethernet subinterfaces and system0 loopback, creates the `default`
  network-instance, a prefix-set `LAB-PREFIXES` (loopbacks /32 in
  `10.0.0.0/24`, client LANs /24 in `192.168.0.0/22`), policies `EXPORT-LAB`
  and `IMPORT-LAB` (accept LAB-PREFIXES, reject the rest), and eBGP group
  `EBGP` with two neighbours.
- `lab/netpulse.clab.yml`: `startup-config: configs/srlN.cli` per node;
  `enforce-startup-config: true` on the `nokia_srlinux` kind.

**Why**
- containerlab's default is to reuse the config saved in the lab directory and
  ignore a changed `startup-config`. `enforce-startup-config` makes the `.cli`
  files the source of truth on every deploy, so `make down && make up` applies
  edits without `--cleanup`.
- `__clabNodeName__` is not documented for `startup-config` paths, so each
  node has an explicit path.
- The import policy filters on the same prefix-set (the earlier plan was
  accept-all). The policies match on prefix, not protocol, so a router can
  re-advertise a neighbour's loopback when a direct link fails (triangle failover).
- The live 26.7.2 node has no `default` network-instance in factory config;
  only `mgmt`.

**Files changed**
`lab/configs/srl1.cli`, `lab/configs/srl2.cli`, `lab/configs/srl3.cli` (new),
`lab/netpulse.clab.yml`, `docs/PROGRESS.md`

**Verified?** Partly. Each file was loaded into a private candidate on its own
running 26.7.2 router, then `commit validate` (never committed; the candidate
was discarded and running config is unchanged). Result "All changes are valid"
on all three, with 44/39/44 changed leaves against 45/39/45 lines (on srl1
and srl3 one line already matched the factory value). Topology YAML parses; 0 CR bytes. Not yet
redeployed. BGP not yet observed. Not committed.

### 2026-12-05 17:55 +01:00: Phase 1, Step 1.1: lab topology and Makefile targets

**What**
- `lab/netpulse.clab.yml`: 3 SR Linux nodes (`ghcr.io/nokia/srlinux:26.7.2`,
  type `ixr-d2l`), 2 Linux clients (`wbitt/network-multitool:3.24.4-extra`),
  triangle links plus one client link each on srl1/srl3.
- Pinned mgmt network `netpulse-mgmt`: `10.80.80.0/24` (IPv6 ULA
  `fd00:10:80:80::/64`). Static mgmt IPs: srl1-3 `.11-.13`, client1-2 `.21-.22`.
- Clients configured via `exec`: eth1 address and routes for `10.0.0.0/24`,
  `10.1.0.0/16`, `192.168.0.0/22` only; client2 runs `iperf3 -s -D`.
- Routers boot with no startup config yet (Step 1.2).
- `Makefile`: `up` (loads `.env` if present, then deploy), `down` (destroy,
  keeps lab dir), `clean` (destroy `--cleanup`, asks y/N first), `status`
  (inspect). No sudo.

**Why**
- Mgmt subnet: first choice `172.80.80.0/24` was public space (outside
  172.16.0.0/12). `10.80.80.0/24` is RFC 1918 and clear of docker0
  `172.17.0.0/16`, the WSL NAT network `172.21.112.0/20`, Docker's default
  pools (no `daemon.json` overrides) and every lab prefix. Client routes were
  narrowed from `10/8` and `192.168/16` so they don't overlap mgmt.
- No sudo: sudo resets the environment, which would drop `.env` variables.
  containerlab 0.83.0 is installed; user `dell` is already in `clab_admins`.
- `-extra` image: checked in a container, the plain `3.24.4` tag has no iperf3.

**Addressing plan (Phase 1)**

| What | srl1 (65001) | srl2 (65002) | srl3 (65003) |
|---|---|---|---|
| system0 | 10.0.0.1/32 | 10.0.0.2/32 | 10.0.0.3/32 |
| srl1-srl2 (e1-1/e1-1) | 10.1.12.0/31 | 10.1.12.1/31 | |
| srl2-srl3 (e1-2/e1-1) | | 10.1.23.0/31 | 10.1.23.1/31 |
| srl1-srl3 (e1-2/e1-2) | 10.1.13.0/31 | | 10.1.13.1/31 |
| client LAN (e1-3) | 192.168.1.1/24 | | 192.168.3.1/24 |

**Files changed**
`lab/netpulse.clab.yml` (new), `Makefile`, `docs/PROGRESS.md`

**Verified?** Yes (18:34 +01:00). Static: YAML parses (5 nodes, 5 links), 0 CR
bytes, all recipe lines tab-indented. Live (Femi ran it): `make up` deployed all 5
nodes at `10.80.80.11/12/13/21/22`; `netpulse-mgmt` = `10.80.80.0/24
fd00:10:80:80::/64`; client1 routes correct; client2 runs `iperf3 -s -D`;
srl1 reports `7220 IXR-D2L`, `v26.7.2`. The first attempt failed because it ran
in the stale `/mnt/c/.../projectNetpulse` copy (no topology file there;
containerlab then read the path as GitHub `owner/repo` shorthand). Not committed.

### 2026-12-05 12:16 +01:00: Phase 0 skeleton audited, line endings fixed, progress log added

**What**
- Audited the existing skeleton against the Phase 0 spec. All 13 folders,
  `.gitignore`, `.env.example`, `README.md` (9 headings), `Makefile`
  (`up`/`down`/`status`/`check`, all stubs) and MIT `LICENSE` (Shalom
  Femi-Apata) were already present, created 2026-12-05 ~04:20.
- Converted all root text files from CRLF to LF line endings.
- `.gitignore`: added `.mypy_cache/`, `.ruff_cache/`, `*:Zone.Identifier`.
- Created this file (`docs/PROGRESS.md`).
- CLAUDE.md: added an engineering rule to update this log at the end of every step.

**Why**
- `.gitattributes` says LF, but the files on disk were CRLF (git reported
  `w/crlf` for CLAUDE.md). CRLF breaks Makefiles, shell scripts and configs
  read by Linux containers. Fixing it now keeps the problem out of later phases.
- A readable log makes progress easy to follow between sessions without
  reading diffs.

**Files changed**
`.env.example`, `.gitattributes`, `.gitignore`, `LICENSE`, `Makefile`,
`README.md`, `CLAUDE.md`, `docs/PROGRESS.md` (new)

**Verified?** Yes. Every file has 0 carriage-return bytes
(`tr -cd '\r' < FILE | wc -c`), and `git diff CLAUDE.md` shows no content
change apart from the new rule. Not committed.
