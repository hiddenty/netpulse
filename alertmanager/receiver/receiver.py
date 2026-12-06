#!/usr/bin/env python3
"""netpulse alert receiver: an Alertmanager webhook endpoint.

POST /alerts (Alertmanager webhook payload, version 4): each alert in the
notification becomes one JSON line, appended to ALERT_LOG and printed:

  {"receivedAt", "alertname", "status", "device", "labels", "runbook_url",
   "startsAt", "endsAt"}

GET /healthz returns 200 (container health check).

Optional Telegram forwarding: when TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are
both set to valid-looking values, every alert is also sent as a Telegram message. A Telegram
failure is logged and does not fail the webhook (the log line is already
written; Alertmanager would otherwise retry and duplicate it).

Standard library only.
"""
import json
import os
import re
import sys
import threading
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ALERT_LOG = os.environ.get("ALERT_LOG", "/data/alerts.jsonl")
PORT = int(os.environ.get("PORT", "8080"))
TG_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TG_CHAT = os.environ.get("TELEGRAM_CHAT_ID", "")
# Forward only when both look real (bot token "<digits>:<chars>", numeric chat
# id). An unexpanded placeholder such as "$TELEGRAM_BOT_TOKEN" (containerlab
# leaves unset variables literal) must not switch forwarding on.
TG_ON = bool(re.fullmatch(r"\d+:[A-Za-z0-9_-]+", TG_TOKEN) and re.fullmatch(r"-?\d+", TG_CHAT))
MAX_BODY = 1 << 20          # 1 MiB: far above any real notification

_write_lock = threading.Lock()   # ThreadingHTTPServer: one writer at a time


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def to_record(alert, received_at):
    labels = alert.get("labels", {})
    return {
        "receivedAt": received_at,
        "alertname": labels.get("alertname", ""),
        "status": alert.get("status", ""),
        "device": labels.get("device", ""),
        "labels": labels,
        "runbook_url": alert.get("annotations", {}).get("runbook_url", ""),
        "startsAt": alert.get("startsAt", ""),
        "endsAt": alert.get("endsAt", ""),
    }


def telegram(record, summary):
    icon = "\U0001F525" if record["status"] == "firing" else "✅"
    text = (f"{icon} {record['status'].upper()} {record['alertname']} "
            f"[{record['labels'].get('severity', '')}]\n{summary}\n"
            f"device={record['device']}  runbook: {record['runbook_url']}")
    data = urllib.parse.urlencode({"chat_id": TG_CHAT, "text": text}).encode()
    url = f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage"
    try:
        with urllib.request.urlopen(url, data=data, timeout=5) as r:
            r.read()
    except Exception as e:  # noqa: BLE001  log and carry on, see docstring
        # Never log the URL: it contains the bot token.
        log(f"telegram: send failed: {type(e).__name__}")


class Handler(BaseHTTPRequestHandler):
    server_version = "netpulse-alert-receiver/1.0"

    def _reply(self, code, body=b""):
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._reply(200, b"ok\n") if self.path == "/healthz" else self._reply(404)

    def do_POST(self):
        if self.path != "/alerts":
            return self._reply(404)
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= MAX_BODY:
            return self._reply(400, b"bad length\n")
        try:
            payload = json.loads(self.rfile.read(length))
            alerts = payload["alerts"]
        except (ValueError, KeyError, TypeError):
            return self._reply(400, b"not an Alertmanager webhook payload\n")
        received_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        records = [to_record(a, received_at) for a in alerts]
        lines = "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in records)
        with _write_lock:
            with open(ALERT_LOG, "a", encoding="utf-8") as f:
                f.write(lines)
        sys.stdout.write(lines)
        sys.stdout.flush()
        self._reply(200, b"ok\n")
        if TG_ON:
            for a, r in zip(alerts, records):
                telegram(r, a.get("annotations", {}).get("summary", ""))

    def log_message(self, fmt, *args):   # quiet access log; errors still go to stderr
        pass


def main():
    open(ALERT_LOG, "a").close()          # fail at start, not on the first alert
    log(f"alert-receiver: listening on :{PORT}, log {ALERT_LOG}, "
        f"telegram {'on' if TG_ON else 'off'}"
        + (" (TELEGRAM_* set but not valid: ignored)" if (TG_TOKEN or TG_CHAT) and not TG_ON else ""))
    ThreadingHTTPServer(("", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
