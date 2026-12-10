"""Draws the poster's plots and writes them to figures.js (inline SVG, so the page can use its own font).

    ~/.venvs/reachy-backend/bin/python presentation/poster/figures.py   # any Python with numpy and matplotlib

Real numbers are written out below with where they come from. The four measurements planned for the poster
(MEASUREMENTS.md) are read from data/; while a file is missing, the plot is drawn from FAKE data, stamped
"PLACEHOLDER", and the page frames it in orange with the name of the measurement that replaces it.
"""

import csv
import io
import os
import json
from pathlib import Path

import matplotlib
matplotlib.use("svg")
import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).parent
DATA = Path(os.environ.get("POSTER_DATA", HERE / "data"))   # POSTER_DATA: test the real-data paths elsewhere
MM = 1 / 25.4

# One visual language: ETH blue for "ours" and the main series in every plot, greys for baselines, red for what goes
# wrong. (PETROL, GREEN, PURPLE are the names the plots use for their column; all the same blue now.)
BLUE = PETROL = GREEN = PURPLE = "#215CAF"
PURPLE_L = "#A9BEE3"
RED, INK, GREY, LIGHT = "#B7352D", "#1d1d1b", "#8a8a86", "#dddcd6"
# figure() takes poster mm; index.html draws every plot SCALE x its SVG size, so 9.5 pt here prints at 13.3 pt.
SCALE = 1.4
plt.rcParams.update({
    "svg.fonttype": "none", "font.family": "Barlow", "font.size": 9.5, "axes.titlesize": 10, "axes.labelsize": 9.5,
    "xtick.labelsize": 9, "ytick.labelsize": 9, "legend.fontsize": 8.8, "axes.spines.top": False,
    "axes.spines.right": False, "axes.spines.left": False, "axes.edgecolor": "#444", "axes.linewidth": .6,
    "xtick.color": "#333", "ytick.color": "#333", "ytick.left": False, "xtick.major.width": .6,
    "axes.labelcolor": "#333", "axes.grid": True, "axes.grid.axis": "y", "grid.color": "#dcdbd6", "grid.linewidth": .6,
    "axes.axisbelow": True, "legend.frameon": False, "legend.handlelength": 1.4,
})
# POSTER_STYLE=classic: the plots of classic.html (the plain academic version): one blue, boxed axes, Helvetica,
# sized for its three wider columns; written to figures-classic.js.
CLASSIC = os.environ.get("POSTER_STYLE") == "classic"
SIZES = {"latency_networks": (250, 76), "sweep": (250, 136), "eer": (120, 108), "ablation": (120, 108), "translate": (250, 108)}
CUR = ""    # the plot being drawn
if CLASSIC:
    PETROL = GREEN = PURPLE = BLUE = "#1F407A"
    PURPLE_L = "#A9B8D6"
    plt.rcParams.update({
        "font.family": "Helvetica", "font.size": 11, "axes.titlesize": 11, "axes.labelsize": 11, "xtick.labelsize": 10.5,
        "ytick.labelsize": 10.5, "legend.fontsize": 10, "axes.spines.top": True, "axes.spines.right": True,
        "axes.spines.left": True, "axes.edgecolor": "#000", "axes.linewidth": .8, "ytick.left": True,
        "xtick.color": "#000", "ytick.color": "#000", "axes.labelcolor": "#000", "grid.color": "#cfcfcf",
        "grid.linestyle": ":", "grid.linewidth": .7, "legend.frameon": True, "legend.edgecolor": "#888", "legend.fancybox": False,
    })
rng = np.random.default_rng(14122026)
FIGS: dict[str, dict] = {}


def figure(w_mm: float, h_mm: float, rows: int = 1, cols: int = 1, **kw):
    """A figure that prints w_mm x h_mm on the poster."""
    if CLASSIC:
        w_mm, h_mm = SIZES[CUR]
    return plt.subplots(rows, cols, figsize=(w_mm / SCALE * MM, h_mm / SCALE * MM), **kw)


def save(name: str, fig, fake_for: str | None = None) -> None:
    """fake_for: the measurement that will replace this plot's fake data (None = real data)."""
    if fake_for:
        fig.text(.5, .5, "PLACEHOLDER · FAKE DATA", ha="center", va="center", rotation=14, fontsize=14,
                 color="#e8590c", alpha=.25, fontweight="bold")
    buf = io.StringIO()
    fig.savefig(buf, format="svg", bbox_inches="tight", pad_inches=.02, transparent=True)
    plt.close(fig)
    svg = buf.getvalue()
    svg = svg[svg.index("<svg"):]
    FIGS[name] = {"svg": svg, "fake": fake_for}


def read_csv(name: str) -> list[dict] | None:
    p = DATA / name
    return list(csv.DictReader(open(p))) if p.exists() else None


# ------------------------------------------------------------------ latency per network (MEASUREMENT B: flash test x3)
def latency_networks():
    rows = read_csv("latency_networks.csv")   # network,median,p10,p90,min,max  (one [flash] line per network)
    fake = rows is None
    if fake:
        rows = [{"network": "ETH Wi-Fi", "median": 158, "p10": 133, "p90": 236, "min": 118, "max": 612},
                {"network": "phone hotspot", "median": 204, "p10": 166, "p90": 318, "min": 141, "max": 840},
                {"network": "own 5 GHz router", "median": 136, "p10": 124, "p90": 162, "min": 112, "max": 301}]
    fig, ax = figure(178, 86)
    for i, r in enumerate(rows):
        m, a, b, lo, hi = (float(r[k]) for k in ("median", "p10", "p90", "min", "max"))
        ax.plot([lo, hi], [i, i], color=GREY, lw=.9, solid_capstyle="butt")
        ax.barh(i, b - a, left=a, height=.52, color=BLUE)
        ax.plot([m, m], [i - .26, i + .26], color="white", lw=2.2)
        ax.text(hi + 10, i, f"{m:.0f} ms", va="center", fontsize=10, fontweight="bold", color=INK)
    ax.set_yticks(range(len(rows)), [r["network"] for r in rows], fontsize=9.5)
    ax.invert_yaxis()
    ax.set_xlabel("camera → headset [ms]: bar p10–p90, white median, line min–max")
    ax.grid(axis="x", visible=True); ax.grid(axis="y", visible=False)
    if not CLASSIC:
        ax.spines["bottom"].set_visible(False); ax.tick_params(axis="x", length=0)
    save("latency_networks", fig, "flash test on 3 networks (B)" if fake else None)
    FIGS["latency_networks"]["best"] = round(min(float(r["median"]) for r in rows))


# ------------------------------------------------------------------ head sweep (MEASUREMENT A: -e sweep 1)
def sweep():
    """Real: data/sweep.csv (now,shown_yaw,delay,raw_yaw) + data/sweep.poses.csv (arrived,local,yaw) from the headset.
    Reference: the measured pose by the robot's timestamp at the shown frame's time (raw_yaw).
    Naive: the newest pose that had *arrived* by then (what the first version placed the window at)."""
    rec, poses = read_csv("sweep.csv"), read_csv("sweep.poses.csv")
    fake = rec is None or poses is None
    if fake:
        t = np.arange(0, 24, 1 / 72)
        cmd = 30 * np.sin(2 * np.pi * t / 4)
        meas = np.interp(t - .10, t, cmd)                      # a stiff neck: no play, 100 ms behind
        pt = np.arange(0, 24, 1 / 60)
        arrived = pt + .02 + np.repeat(rng.exponential(.03, len(pt) // 4 + 1), 4)[:len(pt)]
        arrived = np.maximum.accumulate(arrived)
        pyaw = np.interp(pt, t, meas) + rng.normal(0, .05, len(pt))
        delay = .16
        shown = np.interp(t - delay, t, meas) + rng.normal(0, .1, len(t)) + .3 * np.sin(2 * np.pi * t / 4 + 1.2)
        ref = np.interp(t - delay, t, meas)
        idx = np.searchsorted(arrived, t - delay) - 1
        naive = np.where(idx >= 0, pyaw[np.clip(idx, 0, None)], 0)
        cmd_only = np.interp(t - delay - .06, t, cmd)
    else:
        t = np.array([float(r["now"]) for r in rec]); t -= t[0]
        shown = np.array([float(r["shown_yaw"]) for r in rec])
        ref = np.array([float(r["raw_yaw"]) for r in rec])
        delay = np.array([float(r["delay"]) for r in rec])
        arr = np.array([float(p["arrived"]) for p in poses]); pyaw = np.array([float(p["yaw"]) for p in poses])
        t0 = float(rec[0]["now"])
        idx = np.searchsorted(arr, t + t0 - delay) - 1
        naive = np.where(idx >= 0, pyaw[np.clip(idx, 0, None)], np.nan)
        cmd_only = None
    fig, (a1, a2) = figure(178, 106, 2, 1, sharex=True, gridspec_kw={"height_ratios": [1.7, 1], "hspace": .1})
    win = (t > 6) & (t < 14)
    e_naive, e_ours = np.abs(naive - ref), np.abs(shown - ref)
    a1.plot(t[win], ref[win], color=INK, lw=2.6, label="robot head, measured", solid_capstyle="round")
    a1.plot(t[win], naive[win], color=RED, lw=1.2, label="newest pose received")
    if cmd_only is not None:
        a1.plot(t[win], cmd_only[win], color=GREY, lw=1.1, ls="--", label="command, delayed")
    a1.plot(t[win], shown[win], color=PETROL, lw=2, label="ours")
    a1.set_ylabel("yaw [°]"); a1.set_yticks([-30, -15, 0, 15, 30]); a1.margins(x=0)
    a1.legend(loc="lower left", ncol=3, bbox_to_anchor=(-.02, 1.0), fontsize=8.6, handlelength=1.3, columnspacing=1.0, handletextpad=.45)
    fig.subplots_adjust(left=.075, right=.999, top=.9, bottom=.09)
    a2.fill_between(t[win], e_naive[win], color=RED, alpha=.16, lw=0)
    a2.plot(t[win], e_naive[win], color=RED, lw=1.1)
    a2.fill_between(t[win], e_ours[win], color=PETROL, alpha=.3, lw=0)
    a2.plot(t[win], e_ours[win], color=PETROL, lw=1.6)
    a2.set_ylim(0, None); a2.margins(x=0)
    top = a2.get_ylim()[1]
    a2.text(.995, .93, f"median {np.nanmedian(e_naive):.1f}°", transform=a2.transAxes, ha="right", va="top", color=RED, fontsize=10.5, fontweight="bold")
    a2.text(.995, .74, f"ours {np.nanmedian(e_ours):.1f}°", transform=a2.transAxes, ha="right", va="top", color=PETROL, fontsize=10.5, fontweight="bold")
    a2.set_ylabel("error [°]")
    a2.set_xlabel("time [s]   (two ±30° swings, 4 s each)")
    save("sweep", fig, "head sweep on the Reachy 2 (A)" if fake else None)
    med = lambda e: None if e is None else float(np.nanmedian(np.abs(e - ref)))   # the table under the plot
    FIGS["sweep"]["stats"] = {"v1": med(naive), "v2": med(cmd_only), "ours": med(shown)}


# ------------------------------------------------------------------ voice model EER (real, backend/README.md eval_voices.py)
def eer():
    # eval_voices.py bench, CAM++: equal error rate 9.3 / 2.7 / 1.2 % for 1.5 / 3 / 6 s clips
    rows = [("remark\n1.5 s", 9.3, RED), ("sentence\n3 s", 2.7, GREY), ("long\n6 s", 1.2, GREY)]
    fig, ax = figure(86, 118)
    for i, (lab, v, col) in enumerate(rows):
        ax.bar(i, v, .6, color=col)
        ax.text(i, v + .3, f"{v:.0f} %" if v >= 2 else f"{v:.1f} %", ha="center", fontsize=13, fontweight="bold", color=col)
    ax.set_xticks(range(3), [r[0] for r in rows], fontsize=9)
    ax.tick_params(axis="x", length=0)
    ax.set_ylabel("voices mixed up [%]")
    ax.set_ylim(0, 11)
    save("eer", fig)


# ------------------------------------------------------------------ cue ablation (MEASUREMENT C: record_meeting.py, 3 people)
def ablation():
    rows = read_csv("ablation.csv")   # cues,right,wrong,none  (percent of read utterances)
    fake = rows is None
    if fake:
        rows = [{"cues": c, "right": r, "wrong": w, "none": 100 - r - w} for c, r, w in
                [("voice", 68, 24), ("mouth", 74, 9), ("voice + mouth", 87, 6)]]
    # the Reachy 2 has no microphone array: only the sets without the mic direction are shown
    rows = [r for r in rows if "mic" not in r["cues"] and r["cues"] != "all three"]
    fig, ax = figure(86, 118)
    for i, r in enumerate(rows):
        a, b, c = float(r["right"]), float(r["wrong"]), float(r["none"])
        ax.bar(i, a, color=GREEN, width=.6); ax.bar(i, b, bottom=a, color=RED, width=.6); ax.bar(i, c, bottom=a + b, color=LIGHT, width=.6)
        ax.text(i, a - 3, f"{a:.0f}", ha="center", va="top", color="white", fontsize=11, fontweight="bold")
    ax.set_xticks(range(len(rows)), [r["cues"].replace(" + ", "\n+ ") for r in rows], fontsize=9)
    ax.tick_params(axis="x", length=0)
    ax.set_ylabel("read sentences [%]")
    ax.set_ylim(0, 100)
    from matplotlib.patches import Patch
    ax.legend([Patch(color=GREEN), Patch(color=RED), Patch(color=LIGHT)], ["right", "wrong", "nobody"],
              ncol=3, loc="lower left", bbox_to_anchor=(0, 1.0), handlelength=1)
    save("ablation", fig, "cue ablation, 3 people (C)" if fake else None)
    FIGS["ablation"]["best"] = round(max(float(r["right"]) for r in rows))


# ------------------------------------------------------------------ translate me, end to end (real, backend/README.md)
def translate():
    # bench_translate_me.py, 8 German sentences x 2 rounds, A/B interleaved, median and p90 [s]
    rows = [("before", 7.08, 10.88, 10.60, 15.60), ("faster stages", 3.56, 5.09, 3.04, 4.36), ("+ early start", 2.12, 2.92, 2.71, 5.69)]
    fig, ax = figure(178, 138)
    x = np.arange(len(rows))
    ax.bar(x - .2, [r[1] for r in rows], .38, color=PURPLE, label="quiet room")
    ax.bar(x + .2, [r[3] for r in rows], .38, color=PURPLE_L, label="busy room")
    ax.errorbar(x - .2, [r[1] for r in rows], yerr=[[0] * 3, [r[2] - r[1] for r in rows]], fmt="none", ecolor="#444", lw=.8, capsize=2.5)
    ax.errorbar(x + .2, [r[3] for r in rows], yerr=[[0] * 3, [r[4] - r[3] for r in rows]], fmt="none", ecolor="#444", lw=.8, capsize=2.5)
    for xi, r in zip(x, rows):
        ax.text(xi - .2, r[1] - .3, f"{r[1]:.1f}", ha="center", va="top", fontsize=10, color="white", fontweight="bold")
        ax.text(xi + .2, r[3] - .3, f"{r[3]:.1f}", ha="center", va="top", fontsize=10, color=INK, fontweight="bold")
    ax.set_xticks(x, [r[0] for r in rows], fontsize=9.5)
    ax.tick_params(axis="x", length=0)
    ax.set_ylabel("end of your sentence → spoken [s]")
    ax.legend(loc="upper right")
    save("translate", fig)


for f in (latency_networks, sweep, eer, ablation, translate):
    CUR = f.__name__
    f()
(HERE / ("figures-classic.js" if CLASSIC else "figures.js")).write_text("const FIGS = " + json.dumps(FIGS) + ";\n")
print("figures-classic.js:" if CLASSIC else "figures.js:", ", ".join(f"{k}{' (FAKE)' if v['fake'] else ''}" for k, v in FIGS.items()))
