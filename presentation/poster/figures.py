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

RED, GREEN, BLUE, PETROL, PURPLE, BRONZE, GREY = "#B7352D", "#627313", "#215CAF", "#007894", "#A30774", "#8E6713", "#6F6F6F"
LIGHT = "#cfcac0"
plt.rcParams.update({
    "svg.fonttype": "none", "font.family": "Barlow", "font.size": 9, "axes.titlesize": 9.5, "axes.labelsize": 9,
    "xtick.labelsize": 8.5, "ytick.labelsize": 8.5, "legend.fontsize": 8, "axes.spines.top": False,
    "axes.spines.right": False, "axes.edgecolor": "#555", "axes.linewidth": .7, "xtick.color": "#333", "ytick.color": "#333",
    "axes.grid": True, "grid.color": "#e4e4e4", "grid.linewidth": .6, "axes.axisbelow": True, "legend.frameon": False,
})
rng = np.random.default_rng(14122026)
FIGS: dict[str, dict] = {}


def save(name: str, fig, fake_for: str | None = None) -> None:
    """fake_for: the measurement that will replace this plot's fake data (None = real data)."""
    if fake_for:
        fig.text(.5, .5, "PLACEHOLDER · FAKE DATA", ha="center", va="center", rotation=18, fontsize=15,
                 color="#e8590c", alpha=.28, fontweight="bold")
    buf = io.StringIO()
    fig.savefig(buf, format="svg", bbox_inches="tight", pad_inches=.02, transparent=True)
    plt.close(fig)
    svg = buf.getvalue()
    svg = svg[svg.index("<svg"):]
    FIGS[name] = {"svg": svg, "fake": fake_for}


def read_csv(name: str) -> list[dict] | None:
    p = DATA / name
    return list(csv.DictReader(open(p))) if p.exists() else None


# ------------------------------------------------------------------ latency budget (real, docs/measurements/latency.md)
def latency_budget():
    # flash test 2026-10-30, Unity on Galaxy XR, real camera, VP8 8.5 Mbit/s: median 141 ms, jitter buffer ~35, decode ~6;
    # same with the robot's audio track accepted: 302 ms, jitter buffer ~185; fake camera 2026-10-28: 46 ms, buffer ~25, decode 4.5
    rows = [("audio track accepted", 302, 185, 6), ("audio declined (ours)", 141, 35, 6), ("no camera (test pattern)", 46, 25, 4.5)]
    fig, ax = plt.subplots(figsize=(158 * MM, 37 * MM))
    for i, (lab, tot, buf, dec) in enumerate(rows):
        rest = tot - buf - dec
        ax.barh(i, rest, color=GREY, height=.6)
        ax.barh(i, buf, left=rest, color=RED if buf > 100 else BRONZE, height=.6)
        ax.barh(i, dec, left=rest + buf, color=PETROL, height=.6)
        ax.text(tot + 5, i, f"{tot:.0f} ms", va="center", fontsize=9, fontweight="bold")
    ax.set_yticks(range(len(rows)), [r[0] for r in rows])
    ax.invert_yaxis()
    ax.set_xlim(0, 350)
    ax.set_xlabel("camera → headset, median [ms]")
    ax.grid(axis="y", visible=False)
    from matplotlib.patches import Patch
    ax.legend([Patch(color=GREY), Patch(color=BRONZE), Patch(color=PETROL)],
              ["capture, encode, Wi-Fi", "jitter buffer", "decode"], ncol=3, loc="lower center", bbox_to_anchor=(.45, 1.0))
    save("latency_budget", fig)


# ------------------------------------------------------------------ latency per network (MEASUREMENT: flash test x3)
def latency_networks():
    rows = read_csv("latency_networks.csv")   # network,median,p10,p90,min,max  (one [flash] line per network)
    fake = rows is None
    if fake:
        rows = [{"network": "ETH Wi-Fi", "median": 158, "p10": 133, "p90": 236, "min": 118, "max": 612},
                {"network": "phone hotspot", "median": 204, "p10": 166, "p90": 318, "min": 141, "max": 840},
                {"network": "own 5 GHz router", "median": 136, "p10": 124, "p90": 162, "min": 112, "max": 301}]
    fig, ax = plt.subplots(figsize=(158 * MM, 33 * MM))
    for i, r in enumerate(rows):
        m, a, b, lo, hi = (float(r[k]) for k in ("median", "p10", "p90", "min", "max"))
        ax.plot([lo, hi], [i, i], color=GREY, lw=.8)
        ax.barh(i, b - a, left=a, height=.5, color=BLUE, alpha=.85)
        ax.plot([m, m], [i - .25, i + .25], color="white", lw=2)
        ax.text(hi + 8, i, f"{m:.0f} ms", va="center", fontsize=8.5)
    ax.set_yticks(range(len(rows)), [r["network"] for r in rows])
    ax.invert_yaxis()
    ax.set_xlabel("camera → headset [ms]   (bar p10–p90, white median, line min–max; last 60 s)")
    ax.grid(axis="y", visible=False)
    save("latency_networks", fig, "flash test on 3 networks" if fake else None)


# ------------------------------------------------------------------ head sweep (MEASUREMENT: -e sweep 1)
def sweep():
    """Real: data/sweep.csv (now,shown_yaw,delay,raw_yaw) + data/sweep.poses.csv (arrived,local,yaw) from the headset.
    Reference: the measured pose by the daemon's timestamp at the shown frame's time (raw_yaw).
    Naive: the newest pose that had *arrived* by then (what the first version placed the window at)."""
    rec, poses = read_csv("sweep.csv"), read_csv("sweep.poses.csv")
    fake = rec is None or poses is None
    if fake:
        t = np.arange(0, 24, 1 / 72)
        cmd = 30 * np.sin(2 * np.pi * t / 4)
        # robot: play of +-3 deg (backlash) and 120 ms delay
        y, out = 0.0, []
        for c in np.interp(t - .12, t, cmd):
            y = min(max(y, c - 3), c + 3)
            out.append(y)
        meas = np.array(out)
        # poses arrive in bursts: 60 Hz by timestamp, Wi-Fi groups them
        pt = np.arange(0, 24, 1 / 60)
        arrived = pt + .02 + np.repeat(rng.exponential(.03, len(pt) // 4 + 1), 4)[:len(pt)]
        arrived = np.maximum.accumulate(arrived)
        pyaw = np.interp(pt, t, meas) + rng.normal(0, .05, len(pt))
        delay = .19
        shown = np.interp(t - delay, t, meas) + rng.normal(0, .12, len(t)) + .5 * np.sin(2 * np.pi * t / 4 + 1.2)
        ref = np.interp(t - delay, t, meas)
        idx = np.searchsorted(arrived, t - delay) - 1
        naive = np.where(idx >= 0, pyaw[np.clip(idx, 0, None)], 0)
        cmd_only = np.interp(t - delay - .13, t, cmd)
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
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(168 * MM, 98 * MM), sharex=True, gridspec_kw={"height_ratios": [2.2, 1]})
    win = (t > 8) & (t < 12)
    a1.plot(t[win], ref[win], color="#222", lw=1.6, label="robot pose (daemon timestamp)")
    a1.plot(t[win], naive[win], color=RED, lw=1, drawstyle="steps-post", label="v1: newest pose received")
    if cmd_only is not None:
        a1.plot(t[win], cmd_only[win], color=BRONZE, lw=1, ls="--", label="v2: command, delayed")
    a1.plot(t[win], shown[win], color=BLUE, lw=1.3, label="ours: command + play model + correction")
    a1.set_ylabel("yaw [°]")
    a1.legend(loc="upper left", ncol=2, bbox_to_anchor=(0, 1.3), fontsize=7.8)
    a2.plot(t[win], np.abs(naive - ref)[win], color=RED, lw=.9)
    if cmd_only is not None:
        a2.plot(t[win], np.abs(cmd_only - ref)[win], color=BRONZE, lw=.9, ls="--")
    a2.plot(t[win], np.abs(shown - ref)[win], color=BLUE, lw=1.1)
    a2.set_ylabel("error [°]")
    a2.set_xlabel("time [s]  (±30° sweep, 4 s period)")
    save("sweep", fig, "head sweep (-e sweep 1)" if fake else None)


# ------------------------------------------------------------------ mechanical play (real, docs/measurements/head-motion.md)
def play():
    fig, ax = plt.subplots(figsize=(52 * MM, 46 * MM))
    x = np.linspace(0, 62, 100)
    ax.plot(x, x, color=GREY, lw=.8, ls=":", label="no play")
    ax.plot(x, np.maximum(0, x - 6), color=BRONZE, lw=1, label="model: ±3° play")
    ax.scatter([60, 12, 6], [53.7, 3.3, 0.2], color=RED, zorder=3, s=22, label="sine, 72 Hz targets")
    ax.scatter([30], [29.6], color=BLUE, marker="s", zorder=3, s=22, label="steps")
    ax.set_xlabel("commanded span [°]")
    ax.set_ylabel("measured span [°]")
    ax.set_xlim(0, 64); ax.set_ylim(0, 64)
    ax.legend(loc="upper left", fontsize=7.5, handlelength=1.2)
    save("play", fig)


# ------------------------------------------------------------------ who said what: simulated meetings (real, backend/README.md)
def scenarios():
    rows = [("2 at the table", 99, 0, 1), ("similar voices", 99, 0, 0), ("8° apart", 99, 0, 0), ("similar + 8° apart", 98, 1, 0),
            ("1 never in picture", 95, 3, 2), ("nobody in picture", 94, 2, 4), ("nobody, similar voices", 91, 7, 2),
            ("... mic useless", 92, 6, 2), ("3, head follows", 99, 0, 1), ("3, similar voices", 98, 1, 0),
            ("far faces (15 % found)", 98, 0, 2), ("4, two never seen", 92, 5, 3)]
    fig, ax = plt.subplots(figsize=(112 * MM, 147 * MM))
    for i, (lab, r, w, n) in enumerate(rows):
        ax.barh(i, r, color=GREEN, height=.7)
        ax.barh(i, w, left=r, color=RED, height=.7)
        ax.barh(i, n, left=r + w, color=LIGHT, height=.7)
        ax.text(r - 2, i, f"{r}", va="center", ha="right", color="white", fontsize=7.5, fontweight="bold")
    ax.set_yticks(range(len(rows)), [r[0] for r in rows], fontsize=7.8)
    ax.invert_yaxis()
    ax.set_xlim(80, 100)
    ax.set_xlabel("utterances [%]: right / wrong / no name")
    ax.grid(axis="y", visible=False)
    save("scenarios", fig)


# ------------------------------------------------------------------ voice model EER (real, backend/README.md eval_voices.py)
def eer():
    # eval_voices.py bench, CAM++: equal error rate 9.3 / 2.7 / 1.2 % for 1.5 / 3 / 6 s clips
    rows = [("short remark\n1.5 s", 9.3, RED), ("a sentence\n3 s", 2.7, BRONZE), ("long\n6 s", 1.2, GREEN)]
    fig, ax = plt.subplots(figsize=(96 * MM, 90 * MM))
    for i, (lab, v, col) in enumerate(rows):
        ax.bar(i, v, .62, color=col)
        ax.text(i, v + .25, f"{v:.0f} %" if v >= 2 else f"{v:.1f} %", ha="center", fontsize=13, fontweight="bold", color=col)
    ax.set_xticks(range(3), [r[0] for r in rows], fontsize=9.5)
    ax.set_ylabel("voices mixed up [%]")
    ax.set_ylim(0, 11)
    ax.set_title("Voice alone mixes people up\nwhen they say little", fontsize=10.5, fontweight="bold", loc="left")
    ax.grid(axis="x", visible=False)
    save("eer", fig)


# ------------------------------------------------------------------ cue ablation (MEASUREMENT: record_meeting.py, 3 people)
def ablation():
    rows = read_csv("ablation.csv")   # cues,right,wrong,none  (percent of read utterances)
    fake = rows is None
    if fake:
        rows = [{"cues": c, "right": r, "wrong": w, "none": 100 - r - w} for c, r, w in
                [("voice", 68, 24), ("mouth", 74, 9), ("voice + mouth", 87, 6), ("mouth + mic", 80, 7), ("all three", 91, 4)]]
    fig, ax = plt.subplots(figsize=(96 * MM, 104 * MM))
    for i, r in enumerate(rows):
        a, b, c = float(r["right"]), float(r["wrong"]), float(r["none"])
        ax.bar(i, a, color=GREEN, width=.7); ax.bar(i, b, bottom=a, color=RED, width=.7); ax.bar(i, c, bottom=a + b, color=LIGHT, width=.7)
        ax.text(i, a - 3, f"{a:.0f}", ha="center", va="top", color="white", fontsize=7.5, fontweight="bold")
    ax.set_xticks(range(len(rows)), [r["cues"].replace(" + ", "\n+ ") for r in rows], fontsize=7.3)
    ax.set_ylabel("read utterances [%]")
    ax.set_ylim(0, 100)
    ax.grid(axis="x", visible=False)
    save("ablation", fig, "cue ablation, 3 people" if fake else None)


# ------------------------------------------------------------------ translate me, end to end (real, backend/README.md)
def translate():
    # bench_translate_me.py, 8 German sentences x 2 rounds, A/B interleaved, median and p90 [s]
    rows = [("before", 7.08, 10.88, 10.60, 15.60), ("faster stages", 3.56, 5.09, 3.04, 4.36), ("+ early start", 2.12, 2.92, 2.71, 5.69)]
    fig, ax = plt.subplots(figsize=(150 * MM, 111 * MM))
    x = np.arange(len(rows))
    ax.bar(x - .19, [r[1] for r in rows], .36, color=PURPLE, label="quiet room")
    ax.bar(x + .19, [r[3] for r in rows], .36, color="#d58fbd", label="busy room")
    ax.errorbar(x - .19, [r[1] for r in rows], yerr=[[0] * 3, [r[2] - r[1] for r in rows]], fmt="none", ecolor="#333", lw=.7, capsize=2)
    ax.errorbar(x + .19, [r[3] for r in rows], yerr=[[0] * 3, [r[4] - r[3] for r in rows]], fmt="none", ecolor="#333", lw=.7, capsize=2)
    for xi, r in zip(x, rows):
        ax.text(xi - .19, r[1] - .25, f"{r[1]:.1f}", ha="center", va="top", fontsize=8.5, color="white", fontweight="bold")
        ax.text(xi + .19, r[3] - .25, f"{r[3]:.1f}", ha="center", va="top", fontsize=8.5, color="white", fontweight="bold")
    ax.set_xticks(x, [r[0] for r in rows], fontsize=7.8)
    ax.set_ylabel("seconds")
    ax.set_title("Translate me: end of your sentence → Reachy says it", fontsize=10.5, fontweight="bold", loc="left")
    ax.legend(fontsize=7.3)
    ax.grid(axis="x", visible=False)
    save("translate", fig)


# ------------------------------------------------------------------ captions vs distance (MEASUREMENT: speech test at 1/2/3 m)
def distance():
    rows = read_csv("distance.csv")   # distance_m,wer,delay_s
    fake = rows is None
    if fake:
        rows = [{"distance_m": d, "wer": w, "delay_s": s} for d, w, s in [(1, 5.8, 1.32), (2, 10.4, 1.41), (3, 18.9, 1.63)]]
    d = [float(r["distance_m"]) for r in rows]
    fig, ax = plt.subplots(figsize=(79 * MM, 118 * MM))
    ax.bar(d, [float(r["wer"]) for r in rows], .5, color=PETROL, label="word error rate")
    ax.set_xlabel("speaker distance to Reachy [m]")
    ax.set_ylabel("word error rate [%]", color=PETROL)
    ax.set_xticks(d)
    ax.grid(axis="x", visible=False)
    a2 = ax.twinx()
    a2.plot(d, [float(r["delay_s"]) for r in rows], "-o", color=RED, ms=4)
    a2.set_ylabel("caption delay [s]", color=RED)
    a2.set_ylim(0, 2.5)
    a2.spines["right"].set_visible(True)
    a2.grid(False)
    save("distance", fig, "captions vs distance (1/2/3 m)" if fake else None)


for f in (latency_budget, latency_networks, sweep, play, eer, ablation, translate):   # distance(): measurement D, skipped for now
    f()
(HERE / "figures.js").write_text("const FIGS = " + json.dumps(FIGS) + ";\n")
print("figures.js:", ", ".join(f"{k}{' (FAKE)' if v['fake'] else ''}" for k, v in FIGS.items()))
