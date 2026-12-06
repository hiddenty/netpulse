#!/usr/bin/env python3
"""Capture docs/img/ from the running lab's Grafana: `make screenshots`.

Headless Chromium (Playwright) logs in with GRAFANA_ADMIN_USER/PASSWORD
(from .env, passed by make) and saves:
  network-overview.png, interface-drilldown.png, lab-host.png,
  pipeline-health.png   each dashboard over the last 3 hours
  bgp-flap.gif          a replay of the first chaos/bgp_flap.sh run in
                        chaos/events.jsonl: the network overview rendered at
                        successive end times (15-minute window) from the data
                        Prometheus recorded during that run. Real data,
                        time-lapsed; the caption says so.
GRAFANA_URL defaults to the grafana node's management address.
"""
from __future__ import annotations

import base64
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

GRAFANA = os.environ.get("GRAFANA_URL", "http://10.80.80.51:3000").rstrip("/")
OUT = Path("docs/img")
VIEW = {"width": 1600, "height": 1150}
DASHBOARDS = [
    ("network-overview", "netpulse-network-overview", ""),
    ("interface-drilldown", "netpulse-interface-drilldown", "&var-device=srl1&var-interface=ethernet-1/2"),
    ("lab-host", "netpulse-lab-host", ""),
    ("pipeline-health", "netpulse-pipeline-health", ""),
]


def url(uid: str, frm: str, to: str, extra: str = "") -> str:
    # kiosk: no Grafana chrome; refresh= (empty): no auto-refresh while capturing.
    return f"{GRAFANA}/d/{uid}/?orgId=1&from={frm}&to={to}&kiosk&refresh={extra}"


def settle(page, timeout_s: float = 45) -> None:
    """Wait until Grafana has drawn every panel: the app shell has loaded
    (no "Loading ..."), no query is in flight (the refresh picker shows
    "Cancel" while one is), and that has held for a moment."""
    try:
        page.wait_for_load_state("networkidle", timeout=20_000)
    except Exception:  # a panel still polling: carry on with the checks below
        pass
    deadline = time.monotonic() + timeout_s
    quiet = 0
    while time.monotonic() < deadline and quiet < 3:
        busy = (page.get_by_text("Loading ...", exact=True).count()
                + page.get_by_role("button", name="Cancel").count())
        quiet = quiet + 1 if busy == 0 else 0
        time.sleep(0.5)
    time.sleep(1.0)


def first_flap() -> tuple[datetime, datetime, str]:
    start = end = None
    params = ""
    for line in Path("chaos/events.jsonl").read_text().splitlines():
        e = json.loads(line)
        if e["fault"] != "bgp_flap":
            continue
        ts = datetime.strptime(e["ts"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        if e["phase"] == "start" and start is None:
            start = ts
            p = e["params"]
            params = f"{e['target']} {p['neighbour']} {p['count']} {p['interval_s']}"
        elif e["phase"] == "end" and start is not None and end is None:
            end = ts
    if start is None:
        sys.exit("no bgp_flap run in chaos/events.jsonl: run chaos/bgp_flap.sh first")
    return start, end or start + timedelta(minutes=5), params


def caption(img: Image.Image, text: str) -> Image.Image:
    bar = 34
    out = Image.new("RGB", (img.width, img.height + bar), "#111217")
    out.paste(img, (0, bar))
    draw = ImageDraw.Draw(out)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 17)
    except OSError:
        font = ImageFont.load_default()
    draw.text((12, 7), text, fill="#d8d9da", font=font)
    return out


def main() -> int:
    user, pw = os.environ.get("GRAFANA_ADMIN_USER"), os.environ.get("GRAFANA_ADMIN_PASSWORD")
    if not user or not pw:
        sys.exit("GRAFANA_ADMIN_USER / GRAFANA_ADMIN_PASSWORD not set (make screenshots loads .env)")
    auth = "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode()
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_context(viewport=VIEW, extra_http_headers={"Authorization": auth}).new_page()

        for name, uid, extra in DASHBOARDS:
            page.goto(url(uid, "now-3h", "now", extra))
            settle(page)
            page.screenshot(path=str(OUT / f"{name}.png"))
            print(f"wrote {OUT / name}.png")

        start, end, params = first_flap()
        frames = []
        t = start - timedelta(seconds=60)
        while t <= end + timedelta(seconds=180):
            frm = int((t - timedelta(minutes=15)).timestamp() * 1000)
            page.goto(url("netpulse-network-overview", str(frm), str(int(t.timestamp() * 1000))))
            settle(page)
            shot = OUT / ".frame.png"
            page.screenshot(path=str(shot), clip={"x": 0, "y": 0, "width": VIEW["width"], "height": 620})
            img = Image.open(shot).convert("RGB")
            img = img.resize((1100, round(img.height * 1100 / img.width)), Image.LANCZOS)
            frames.append(caption(img, f"{t:%H:%M:%S} UTC   replay of chaos/bgp_flap.sh {params}   "
                                       "(recorded lab data, time-lapse)"))
            t += timedelta(seconds=15)
        shot.unlink(missing_ok=True)
        browser.close()

    pal = [f.quantize(colors=128, method=Image.Quantize.MEDIANCUT) for f in frames]
    durations = [450] * (len(pal) - 1) + [2500]
    pal[0].save(OUT / "bgp-flap.gif", save_all=True, append_images=pal[1:], duration=durations,
                loop=0, optimize=True)
    print(f"wrote {OUT}/bgp-flap.gif ({len(pal)} frames)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
