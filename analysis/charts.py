"""One PNG per question, drawn from the result frames of analysis/metrics.py.

Style: one light theme, thin marks, recessive grid, colour by job:
  SERIES_1 / SERIES_2  identity (the first two slots of a validated
                       colour-blind-safe categorical palette)
  CRITICAL             a status (above threshold), always with a text label
Text is never drawn in a series colour. Every chart has a single x axis.
"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

SURFACE = "#ffffff"
TEXT = "#191919"
TEXT_2 = "#666666"
GRID = "#e6e6e6"
SERIES_1 = "#257de0"
SERIES_2 = "#f47230"
CRITICAL = "#dc3c3d"
MUTED = "#cfcfcf"

plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.edgecolor": GRID, "axes.labelcolor": TEXT_2, "text.color": TEXT,
    "xtick.color": TEXT_2, "ytick.color": TEXT, "font.size": 10,
    "axes.titlesize": 12, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "axes.grid.axis": "x", "grid.color": GRID, "grid.linewidth": 0.8,
    "axes.axisbelow": True, "legend.frameon": False, "legend.fontsize": 9,
})


def _fig(n_rows: int, ncols: int = 1, width: float = 9.0):
    height = 1.6 + 0.42 * max(n_rows, 2)
    fig, ax = plt.subplots(1, ncols, figsize=(width, height), sharey=True, squeeze=False)
    return fig, ax[0]


def _finish(fig, path, subtitle: str):
    fig.text(0.01, 0.01, subtitle, color=TEXT_2, fontsize=8, ha="left", va="bottom")
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(path, dpi=144)
    plt.close(fig)


def _empty(path, title: str, message: str, subtitle: str):
    fig, ax = plt.subplots(figsize=(9, 2.2))
    ax.set_axis_off()
    ax.set_title(title)
    ax.text(0.0, 0.45, message, color=TEXT_2, transform=ax.transAxes)
    _finish(fig, path, subtitle)


def utilisation(res: pd.DataFrame, threshold_pct: float, capacity_mbps: float, path, subtitle):
    title = "Q1  Which links need an upgrade?  p95 utilisation per interface"
    if res.empty:
        return _empty(path, title, "No traffic data in the window.", subtitle)
    r = res.iloc[::-1]
    labels = [f"{d} {i} ({w})" for d, i, w in zip(r["device"], r["interface"], r["worst_direction"])]
    y = np.arange(len(r))
    fig, (ax,) = _fig(len(r))
    colors = [CRITICAL if f else SERIES_1 for f in r["flagged"]]
    ax.barh(y, r["p95_util_pct"], height=0.55, color=colors, label="p95 (5-min averages)")
    ax.scatter(r["peak_util_pct"], y, s=36, color=TEXT, zorder=3, label="peak 5-min average")
    ax.axvline(threshold_pct, color=TEXT_2, linestyle="--", linewidth=1)
    xmax = max(100.0, float(r["peak_util_pct"].max()) * 1.1)
    ax.text(threshold_pct, len(r) - 0.4, f" {threshold_pct:.0f}% upgrade threshold",
            color=TEXT_2, fontsize=8, va="bottom")
    for yi, (p95, peak, flagged) in enumerate(zip(r["p95_util_pct"], r["peak_util_pct"], r["flagged"])):
        note = "  ▲ over threshold" if flagged else ""
        ax.text(max(p95, peak) + xmax * 0.015, yi, f"p95 {p95:.1f}%{note}", va="center",
                fontsize=8, color=TEXT)
    ax.set_yticks(y, labels)
    ax.set_xlim(0, xmax)
    ax.set_ylim(-0.6, len(r) + 0.2)
    ax.set_xlabel(f"% of assumed capacity ({capacity_mbps:g} Mbit/s)")
    ax.set_title(title)
    ax.legend(loc="lower right")
    _finish(fig, path, subtitle)


def degradation(res: pd.DataFrame, path, subtitle):
    title = "Q2  Which interfaces are degrading?  errors and discards per million packets"
    r = res[res["judged"]] if not res.empty else res
    skipped = len(res) - len(r)
    if skipped:
        subtitle += f"  ·  {skipped} low-traffic interface(s) not ranked (see report)"
    if r.empty:
        return _empty(path, title, "No interface carried enough packets to judge.", subtitle)
    if (r["total_ppm"] == 0).all():
        return _empty(path, title, "No errors or discards on any ranked interface.", subtitle)
    r = r.iloc[::-1]
    y = np.arange(len(r))
    fig, (ax,) = _fig(len(r))
    ax.barh(y, r["errors_ppm"], height=0.55, color=SERIES_1, label="errors",
            edgecolor=SURFACE, linewidth=1)
    ax.barh(y, r["discards_ppm"], left=r["errors_ppm"], height=0.55, color=SERIES_2,
            label="discards", edgecolor=SURFACE, linewidth=1)
    xmax = float(r["total_ppm"].max())
    for yi, (tot, rank) in enumerate(zip(r["total_ppm"], r["rank"])):
        ax.text(tot + xmax * 0.01, yi, f"#{rank}  {tot:,.0f} ppm", va="center", fontsize=8)
    ax.set_yticks(y, [f"{d} {i}" for d, i in zip(r["device"], r["interface"])])
    ax.set_xlim(0, xmax * 1.18)
    ax.set_xlabel("per million packets (in + out)")
    ax.set_title(title)
    ax.legend(loc="lower right")
    _finish(fig, path, subtitle)


FLAP_CAUSES = [("chaos", SERIES_1, "inside a chaos fault window"),
               ("unexplained", SERIES_2, "real drop, not in the chaos log"),
               ("unconfirmed", MUTED, "unconfirmed (counter flat: artefact)")]


def bgp(res: pd.DataFrame, flaps: pd.DataFrame, path, subtitle):
    title = "Q3  Which BGP peers are unreliable?"
    if res.empty:
        return _empty(path, title, "No BGP session data in the window.", subtitle)
    r = res.iloc[::-1]
    y = np.arange(len(r))
    fig, (a1, a2) = _fig(len(r), ncols=2, width=10)
    down_min = r["downtime_s"] / 60
    a1.barh(y, down_min, height=0.55, color=SERIES_1)
    m1 = max(float(down_min.max()), 1.0)
    for yi, (dm, av) in enumerate(zip(down_min, r["availability_pct"])):
        a1.text(dm + m1 * 0.02, yi, f"{av:.3f}% available", va="center", fontsize=8)
    a1.set_xlim(0, m1 * 1.6)
    a1.set_xlabel("downtime, minutes")
    a1.set_title(title)
    a1.set_yticks(y, [f"{d} → {p}" for d, p in zip(r["device"], r["peer"])])
    by = (flaps.groupby(["device", "peer", "cause"]).size().unstack(fill_value=0)
          if not flaps.empty else pd.DataFrame())
    left = np.zeros(len(r))
    for cause, color, label in FLAP_CAUSES:
        n = np.array([by.loc[(d, p), cause] if (d, p) in by.index and cause in by.columns else 0
                      for d, p in zip(r["device"], r["peer"])], dtype=float)
        if n.any():
            a2.barh(y, n, left=left, height=0.55, color=color, label=label,
                    edgecolor=SURFACE, linewidth=1)
        left += n
    flaps_n = r["flaps"]
    m2 = max(float(flaps_n.max()), 1.0)
    for yi, (f, t) in enumerate(zip(flaps_n, r["established_transitions"])):
        extra = "" if pd.isna(t) else f"  (counter: {t:.0f})"
        a2.text(f + m2 * 0.02, yi, f"{f:.0f}{extra}", va="center", fontsize=8)
    a2.set_xlim(0, m2 * 1.6)
    a2.set_xlabel("flaps (established → down), by cause")
    a2.set_title(" ")
    if not flaps.empty:
        a2.legend(loc="lower right")
    _finish(fig, path, subtitle)


def detection(runs: pd.DataFrame, summary: pd.DataFrame, path, subtitle):
    title = "Q4  How fast do we detect faults?  fault start → alert at the receiver"
    if runs.empty:
        return _empty(path, title, "No chaos fault runs in the window (chaos/events.jsonl).", subtitle)
    faults = list(summary["fault"])[::-1]
    y_of = {f: i for i, f in enumerate(faults)}
    fig, (ax,) = _fig(len(faults))
    xmax = max(float(runs["detection_s"].max(skipna=True) if runs["detection_s"].notna().any()
                     else 0), float(summary["for_s"].max(skipna=True) or 0), 60.0) * 1.25
    for _, s in summary.iterrows():
        yi = y_of[s["fault"]]
        if pd.notna(s["for_s"]) and s["for_s"] > 0:
            ax.barh(yi, s["for_s"], height=0.5, color=MUTED, zorder=1)
        if s["expected"] == "(none)":
            ax.text(2, yi, f"no alert expected: {s['runs'] - s['alerted']} of {s['runs']} "
                           f"run(s) silent", va="center", fontsize=8, color=TEXT_2)
        elif pd.notna(s["median_s"]):
            ax.plot([s["median_s"]] * 2, [yi - 0.32, yi + 0.32], color=TEXT, linewidth=2, zorder=4)
            ax.text(s["median_s"], yi + 0.36, f"median {s['median_s']:.0f} s", ha="center",
                    fontsize=8, va="bottom")
    det = runs[runs["outcome"] == "detected"]
    ax.scatter(det["detection_s"], det["fault"].map(y_of), s=48, color=SERIES_1,
               edgecolor=SURFACE, linewidth=1.5, zorder=3, label="run (alert delivered)")
    miss = runs[runs["outcome"] == "missed"]
    if not miss.empty:
        ax.scatter([xmax * 0.96] * len(miss), miss["fault"].map(y_of), marker="x", s=60,
                   color=CRITICAL, zorder=3, label="run missed (never delivered as firing)")
        for f, n in miss.groupby("fault").size().items():
            ax.text(xmax * 0.95, y_of[f] - 0.3, f"✕ missed ×{n}", ha="right", fontsize=8,
                    va="top", color=TEXT)
    handles, labels = ax.get_legend_handles_labels()
    handles.append(Patch(color=MUTED, label="the rule's `for` (wait before firing)"))
    ax.set_yticks(range(len(faults)), faults)
    ax.set_ylim(-0.7, len(faults) - 0.1)
    ax.set_xlim(0, xmax)
    ax.set_xlabel("seconds from the fault's start event")
    ax.set_title(title)
    ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, -0.28), ncol=3)
    fig.set_figheight(fig.get_figheight() + 0.3)
    _finish(fig, path, subtitle)


def source_agreement(res: pd.DataFrame, path, subtitle):
    title = "Q5  Can we trust the data?  |SNMP − gNMI| rate gap per interface"
    r = res[res["compared"] > 0] if not res.empty else res
    if r.empty:
        return _empty(path, title, "No interface carried enough traffic in both sources to compare.",
                      subtitle)
    r = r.iloc[::-1]
    y = np.arange(len(r))
    fig, (ax,) = _fig(len(r))
    # Log axis: typical gaps are tenths of a percent, the worst buckets tens of
    # percent. Dots and a connecting line, not bars: bars on a log axis lie.
    floor = 0.01
    med = r["median_abs_gap_pct"].clip(lower=floor)
    p95 = r["p95_abs_gap_pct"].clip(lower=floor)
    ax.hlines(y, med, p95, color=MUTED, linewidth=2, zorder=1)
    ax.scatter(med, y, s=48, color=SERIES_1, edgecolor=SURFACE, linewidth=1.5, zorder=3,
               label="median gap (typical bucket)")
    ax.scatter(p95, y, s=48, color=SERIES_2, edgecolor=SURFACE, linewidth=1.5, zorder=3,
               label="p95 gap (worst buckets)")
    ax.set_xscale("log")
    ax.set_xlim(floor, max(100.0, float(p95.max()) * 2))
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}%"))
    ax.set_yticks(y, [f"{d} {i} ({di})" for d, i, di in
                      zip(r["device"], r["interface"], r["direction"])])
    ax.set_xlabel("|gap| as % of the gNMI rate, per 5-minute bucket (log scale)")
    ax.set_title(title)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=2)
    fig.set_figheight(fig.get_figheight() + 0.3)
    _finish(fig, path, subtitle)
