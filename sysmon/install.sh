#!/usr/bin/env bash
# install.sh: install sysmon as a systemd service on the lab host. Idempotent:
# each step checks the current state first, and a second run changes nothing
# (every line says "ok"). Run with sudo, from anywhere:  sudo sysmon/install.sh
#
# Installs:
#   user      sysmon (system user, no shell, no home)
#   log dir   /var/log/sysmon            sysmon:sysmon 0755 (Telegraf reads it, ro bind)
#   log file  /var/log/sysmon/sysmon.jsonl  sysmon:sysmon 0644
#   script    /usr/local/bin/sysmon                       (from sysmon/sysmon.sh)
#   unit      /etc/systemd/system/sysmon.service          (from sysmon/sysmon.service)
#   logrotate /etc/logrotate.d/sysmon                     (from sysmon/logrotate.conf)
# then enables and starts sysmon.service, restarting it only if the script or
# unit changed.

set -euo pipefail

[[ $EUID -eq 0 ]] || { echo "install.sh: run as root: sudo $0" >&2; exit 1; }

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
USER_NAME=sysmon
LOG_DIR=/var/log/sysmon
LOG_FILE=$LOG_DIR/sysmon.jsonl

changes=0
restart=0
reload=0

say()  { printf '  %-8s %s\n' "$1" "$2"; }
mark() { changes=$((changes + 1)); }

# 1. User
if id -u "$USER_NAME" >/dev/null 2>&1; then
  say ok "user $USER_NAME"
else
  useradd --system --user-group --no-create-home --home-dir /nonexistent \
          --shell /usr/sbin/nologin "$USER_NAME"
  say created "user $USER_NAME"; mark
fi

# 2. Directory / file with exact owner and mode
ensure_path() {   # type(d|f) path owner:group mode
  local type=$1 path=$2 owner=$3 mode=$4 current
  if [[ ( $type == d && -d $path ) || ( $type == f && -f $path ) ]]; then
    current=$(stat -c '%U:%G %a' "$path")
    if [[ $current == "$owner $mode" ]]; then
      say ok "$path ($owner $mode)"; return
    fi
    chown "$owner" "$path"; chmod "$mode" "$path"
    say fixed "$path (was $current)"; mark; return
  fi
  if [[ $type == d ]]; then
    install -d -o "${owner%:*}" -g "${owner#*:}" -m "$mode" "$path"
  else
    install -o "${owner%:*}" -g "${owner#*:}" -m "$mode" /dev/null "$path"
  fi
  say created "$path"; mark
}
ensure_path d "$LOG_DIR"  "$USER_NAME:$USER_NAME" 755
# Pre-created so its owner and mode are ours; systemd only appends to it.
ensure_path f "$LOG_FILE" "$USER_NAME:$USER_NAME" 644

# 3. Files copied from the repo (root-owned; logrotate requires that for its config)
put_file() {   # src dest mode -> returns 0 if changed
  local src=$1 dest=$2 mode=$3
  if [[ -f $dest ]] && cmp -s "$src" "$dest" && [[ $(stat -c '%U:%G %a' "$dest") == "root:root $mode" ]]; then
    say ok "$dest"; return 1
  fi
  install -o root -g root -m "$mode" "$src" "$dest"
  say updated "$dest"; mark; return 0
}
if put_file "$HERE/sysmon.sh"      /usr/local/bin/sysmon               755; then restart=1; fi
if put_file "$HERE/sysmon.service" /etc/systemd/system/sysmon.service 644; then reload=1; restart=1; fi
put_file "$HERE/logrotate.conf"    /etc/logrotate.d/sysmon             644 || true

# Catch logrotate config errors now rather than at the next daily run.
logrotate --debug /etc/logrotate.d/sysmon >/dev/null 2>&1 \
  || { echo "install.sh: logrotate rejects /etc/logrotate.d/sysmon:" >&2; logrotate --debug /etc/logrotate.d/sysmon; exit 1; }

# 4. systemd
if (( reload )); then systemctl daemon-reload; say done "systemctl daemon-reload"; fi

if systemctl is-enabled --quiet sysmon.service; then
  say ok "sysmon.service enabled"
else
  systemctl enable --quiet sysmon.service; say enabled "sysmon.service"; mark
fi

if ! systemctl is-active --quiet sysmon.service; then
  systemctl start sysmon.service; say started "sysmon.service"; mark
elif (( restart )); then
  systemctl restart sysmon.service; say restart "sysmon.service (script or unit changed)"
else
  say ok "sysmon.service active"
fi

echo "install.sh: $changes change(s)."
