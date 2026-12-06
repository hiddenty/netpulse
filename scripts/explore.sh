#!/usr/bin/env bash
# explore.sh: read-only gNMI + SNMP exploration of one netpulse SR Linux node.
#
# Usage (from anywhere, lab running):   scripts/explore.sh srl1 | tee /tmp/srl1.txt
#   target = srl1|srl2|srl3, a clab name (clab-netpulse-srl1) or a mgmt IP.
# Reads SNMP_COMMUNITY, GNMI_USERNAME, GNMI_PASSWORD from .env (never printed).
# Only gets, once-subscriptions and walks: safe to run repeatedly.
# Findings are summarised in docs/telemetry-map.md.
#
# LAB SHORTCUTS: SNMPv2c (production: SNMPv3 authPriv); lab CA from
# containerlab (production: PKI-issued certs); factory admin login for gNMI
# (production: read-only telemetry user via TACACS+/RADIUS).

set -uo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
TARGET=${1:?usage: $0 <srl1|srl2|srl3|clab-name|mgmt-ip>}
[[ $TARGET =~ ^srl[0-9]+$ ]] && TARGET="clab-netpulse-$TARGET"   # /etc/hosts entry from clab

for t in gnmic snmpget snmpbulkwalk; do
  command -v "$t" >/dev/null || { echo "ERROR: $t not installed (gnmic v0.50.0, net-snmp)"; exit 1; }
done
[[ -f $ROOT/.env ]] || { echo "ERROR: $ROOT/.env missing (cp .env.example .env)"; exit 1; }
set -a; . "$ROOT/.env"; set +a
: "${SNMP_COMMUNITY:?not set in .env}" "${GNMI_USERNAME:?not set in .env}" "${GNMI_PASSWORD:?not set in .env}"

# gnmic reads GNMIC_* env vars, so the password never appears in `ps` output.
export GNMIC_ADDRESS="$TARGET:57400" GNMIC_USERNAME="$GNMI_USERNAME" \
       GNMIC_PASSWORD="$GNMI_PASSWORD" GNMIC_TLS_CA="$ROOT/lab/clab-netpulse/.tls/ca/ca.pem" \
       GNMIC_ENCODING=json_ietf   # SR Linux rejects gnmic's default (plain JSON)
SNMP=(-v2c -c "$SNMP_COMMUNITY" -r1 -t3)
NOKIA=1.3.6.1.4.1.6527            # Nokia (ex-Timetra) enterprise number
IF=ethernet-1/1

section() { printf '\n===== %s =====\n' "$*"; }
gget()    { gnmic get --format flat --path "$1"; }

section "gNMI capabilities ($TARGET)"
gnmic capabilities | awk '
  /^gNMI version/              { print; next }
  /^supported models/          { m=1; next }
  /^supported encodings/       { m=0; print; next }
  m && /^ *- /                 { n++; if (/Nokia/) nk++; if (/openconfig/) oc++; next }
  !m && /^ *- /                { print }
  END { printf "models: %d total, %d Nokia native, %d OpenConfig\n", n, nk, oc }'

section "gNMI get: system name"
gget /system/name/host-name

section "gNMI get: $IF statistics"
gget "/interface[name=$IF]/statistics"

section "gNMI subscribe once: $IF statistics"
gnmic subscribe --mode once --format flat --path "/interface[name=$IF]/statistics"

section "gNMI subscribe once: BGP neighbor session-state"
gnmic subscribe --mode once --format flat \
  --path "/network-instance[name=default]/protocols/bgp/neighbor[peer-address=*]/session-state"

section "gNMI get: CPU (native path, all cores averaged, integer %)"
gget "/platform/control[slot=A]/cpu[index=all]/total/instant"

section "gNMI get: memory (bytes; in containerlab = WSL host)"
gget "/platform/control[slot=A]/memory"

section "SNMP walk IF-MIB::ifXTable (row/column counts)"
snmpbulkwalk "${SNMP[@]}" "$TARGET" IF-MIB::ifXTable | awk -F'[:.]' '{c[$3]++} END {for (k in c) n++; print n " columns"}'
snmpbulkwalk "${SNMP[@]}" "$TARGET" IF-MIB::ifName | wc -l | sed 's/$/ rows (ifName)/'

section "SNMP ifIndex -> ifName (physical, cabled ports + system)"
snmpbulkwalk "${SNMP[@]}" "$TARGET" IF-MIB::ifName | grep -E 'STRING: (ethernet-1/[123](\.0)?|mgmt0|system0)$'

section "ifHCInOctets ($IF): SNMP vs gNMI"
IDX=$(snmpbulkwalk "${SNMP[@]}" -Oqs "$TARGET" IF-MIB::ifName | awk -v n="$IF" '$2==n {sub(/ifName\./,"",$1); print $1}')
if [[ -z $IDX ]]; then
  echo "ERROR: $IF not found in ifName"
else
  S=$(snmpget "${SNMP[@]}" -Oqv "$TARGET" "IF-MIB::ifHCInOctets.$IDX")
  G=$(gget "/interface[name=$IF]/statistics/in-octets" | awk '{print $NF}')
  echo "ifIndex=$IDX  snmp=$S  gnmi=$G"
  # SNMP agent refreshes ~every 20 s, gNMI every 5 s: equal on an idle link.
  [[ $S == "$G" ]] && echo "MATCH" || echo "DIFFER (expected under traffic: SNMP cache ~20 s, gNMI 5 s)"
fi

section "SNMP probe: standard MIBs for BGP/CPU (No Such Object = not served)"
snmpbulkwalk "${SNMP[@]}" "$TARGET" 1.3.6.1.2.1.15 | head -3   # BGP4-MIB (whole subtree)
# HOST-RESOURCES-MIB: a mapping file for hrStorageTable ships on the box, but in
# containerlab (26.7.2) the agent serves nothing under 1.3.6.1.2.1.25 at all.
snmpbulkwalk "${SNMP[@]}" "$TARGET" 1.3.6.1.2.1.25 | head -3   # HOST-RESOURCES (whole subtree)

section "SNMP: TIMETRA-SYSTEM-MIB sysGenInfo scalars (CPU %, memory)"
# .1 sgiCpuUsage  .2/.3 sgiMemoryUsed/Available (bytes, CLAMPED at 4294967295)
# .9/.10 sgiKbMemoryUsed/Available (KiB, use these)
snmpbulkwalk "${SNMP[@]}" "$TARGET" "$NOKIA.3.1.2.1.1"

section "SNMP: TIMETRA-BGP-MIB tBgpPeerNgConnState (6 = established)"
# index = instance.addrType(1=ipv4).addrLen(4).a.b.c.d
snmpbulkwalk "${SNMP[@]}" "$TARGET" "$NOKIA.3.1.2.14.4.7.1.59"

section "SNMP: TIMETRA-BGP-MIB tBgpPeerNgOperStatus (BgpOperState: 2 = inService, 3 = outOfService)"
snmpbulkwalk "${SNMP[@]}" "$TARGET" "$NOKIA.3.1.2.14.4.7.1.42"
