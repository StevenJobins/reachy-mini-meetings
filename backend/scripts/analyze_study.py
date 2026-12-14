"""Numbers and figures for the report from the poster study (docs/study.md): reads the study folder that the backend
writes (study.py: sessions.jsonl, languages.jsonl) and compares the world-locked view (latency hiding) with the
head-locked one, visitor by visitor.

    python3 backend/scripts/analyze_study.py                                  # ~/Documents/Reachy Study
    python3 backend/scripts/analyze_study.py "/path/to/Reachy Study" --day 2026-12-14
    python3 backend/scripts/analyze_study.py --day 2026-12-14 --day 2027-01-20 --out report/study
        # two days side by side: demo day vs. the measurement after the fixes (same balls, same extra delay!)

Writes to --out (default: <study folder>/analysis): summary.md, items.csv (one row per ball), people.csv (one row per
visitor and view) and, with matplotlib installed, paired.png, amplitude.png, days.png, languages.png.

Statistics: per visitor the median time per ball in each view; the two views compared with the Wilcoxon
signed-rank test (exact for up to 25 visitors, else the normal approximation) and the matched-pairs rank-biserial
correlation as effect size. "Which round felt more direct" with the exact binomial test against 50 %. Standard
library only for the numbers.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path

SHORT_DEG = 45   # moves up to this: the ball was already in the live picture (half the camera's ~88° width)


# ------------------------------------------------------------------ statistics
def wilcoxon(diffs: list[float]) -> dict:
    """Two-sided Wilcoxon signed-rank test of the differences against 0 (zeros dropped, ties get average ranks)."""
    d = [x for x in diffs if x != 0]
    n = len(d)
    if n == 0:
        return {"n": 0, "w_plus": 0.0, "p": 1.0, "r": 0.0}
    order = sorted(range(n), key=lambda i: abs(d[i]))
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and abs(d[order[j + 1]]) == abs(d[order[i]]):
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    w_plus = sum(r for r, x in zip(ranks, d) if x > 0)
    total = n * (n + 1) / 2
    r = (2 * w_plus - total) / total    # matched-pairs rank-biserial correlation, -1..1
    if n <= 25:
        # exact: the distribution of W+ over all 2^n sign patterns, ranks doubled so they stay integers
        doubled = [round(2 * x) for x in ranks]
        counts = {0: 1}
        for rk in doubled:
            nxt = defaultdict(int)
            for s, c in counts.items():
                nxt[s] += c
                nxt[s + rk] += c
            counts = nxt
        w2 = round(2 * w_plus)
        lo = sum(c for s, c in counts.items() if s <= w2)
        hi = sum(c for s, c in counts.items() if s >= w2)
        p = min(1.0, 2 * min(lo, hi) / 2 ** n)
    else:
        mean = total / 2
        sd = math.sqrt(n * (n + 1) * (2 * n + 1) / 24)
        z = (w_plus - mean) / sd
        p = math.erfc(abs(z) / math.sqrt(2))
    return {"n": n, "w_plus": w_plus, "p": p, "r": r}


def binomial(k: int, n: int) -> float:
    """Two-sided exact binomial test of k out of n against 1/2."""
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(k, n - k) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def med(xs) -> float | None:
    xs = [x for x in xs if x is not None and not (isinstance(x, float) and math.isnan(x))]
    return statistics.median(xs) if xs else None


def f(x, digits=2) -> str:
    return "–" if x is None else f"{x:.{digits}f}"


def pval(p: float) -> str:
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}"


# ------------------------------------------------------------------ data
def read_lines(path: Path) -> list[dict]:
    out = []
    try:
        with path.open() as fh:
            for line in fh:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def items_of(sessions: list[dict]) -> list[dict]:
    rows = []
    for s in sessions:
        for rnd in s.get("rounds") or []:
            for i, it in enumerate(rnd.get("items") or []):
                path = it.get("robot_path_deg")
                rows.append({
                    "session": s["id"], "n": s.get("n"), "date": s.get("date"), "order": s.get("order"),
                    "lag_ms": s.get("lag_ms"), "round": rnd.get("n"), "view": rnd.get("view"),
                    "sequence": rnd.get("sequence"), "index": i + 1, "target": it.get("target"),
                    "amplitude_deg": it.get("amplitude_deg"), "start_error_deg": it.get("start_error_deg"),
                    "time_s": it.get("time_s"), "first_in_s": it.get("first_in_s"), "timed_out": it.get("timed_out"),
                    "entries": it.get("entries"), "overshoot_deg": it.get("overshoot_deg"), "robot_path_deg": path,
                    "head_path_deg": it.get("head_path_deg"),
                    "efficiency": (it.get("start_error_deg") / path) if path else None,
                    "video_delay_ms": rnd.get("video_delay_ms"), "vr_fps": rnd.get("vr_fps"),
                })
    return rows


def per_person(items: list[dict], keep=lambda it: True) -> dict[str, dict[str, dict]]:
    """session -> view -> medians over that visitor's balls."""
    by = defaultdict(lambda: defaultdict(list))
    for it in items:
        if keep(it):
            by[it["session"]][it["view"]].append(it)
    out = {}
    for sid, views in by.items():
        out[sid] = {}
        for view, its in views.items():
            out[sid][view] = {
                "time_s": med(it["time_s"] for it in its),
                "entries": statistics.mean(it["entries"] or 0 for it in its),
                "overshoot_deg": med(it["overshoot_deg"] for it in its),
                "efficiency": med(it["efficiency"] for it in its),
                "timeouts": sum(1 for it in its if it["timed_out"]),
                "n": len(its),
            }
    return out


def paired(pp: dict, key: str) -> tuple[list[float], list[float]]:
    world, head = [], []
    for views in pp.values():
        w, h = views.get("world", {}).get(key), views.get("head", {}).get(key)
        if w is not None and h is not None:
            world.append(w)
            head.append(h)
    return world, head


def compare_line(name: str, pp: dict, key: str, unit: str, digits=2) -> str:
    world, head = paired(pp, key)
    if not world:
        return f"| {name} | – | – | – | – |"
    test = wilcoxon([h - w for w, h in zip(world, head)])
    u = f" {unit}" if unit else ""
    return (f"| {name} | {f(med(world), digits)}{u} | {f(med(head), digits)}{u} | "
            f"{f(med([h - w for w, h in zip(world, head)]), digits)}{u} | {pval(test['p'])}, r = {test['r']:.2f}, "
            f"n = {len(world)} |")


# ------------------------------------------------------------------ report
def analyse(folder: Path, days: list[str], out: Path) -> str:
    sessions = [s for s in read_lines(folder / "sessions.jsonl") if s.get("complete") and (not days or s.get("date") in days)]
    ratings = [r for r in read_lines(folder / "languages.jsonl") if not days or r.get("day") in days]
    items = items_of(sessions)
    out.mkdir(parents=True, exist_ok=True)
    md = [f"# Poster study: {', '.join(days) if days else 'all days'}", ""]

    if not sessions:
        md.append("No complete sessions.")
    else:
        lags = Counter(s.get("lag_ms") for s in sessions)
        order = Counter(s.get("order") for s in sessions)
        timeouts = Counter(it["view"] for it in items if it["timed_out"])
        delays = {v: med(it["video_delay_ms"] for it in items if it["view"] == v) for v in ("world", "head")}
        fps = {v: med(it["vr_fps"] for it in items if it["view"] == v) for v in ("world", "head")}
        s0 = sessions[0]
        md += [
            f"- **{len(sessions)} complete sessions** ({order['world-first']} world-locked first, {order['head-first']} head-locked first)",
            (f"- extra delay: {', '.join(f'{k} ms ({v}×)' for k, v in lags.items())}; zone {s0.get('zone_deg')}°, "
             f"hold {s0.get('dwell_s')} s, timeout {s0.get('timeout_s')} s"),
            (f"- timeouts: world-locked {timeouts['world']}, head-locked {timeouts['head']} "
             "(counted with the timeout as their time)"),
            (f"- video delay (WebRTC jitter buffer + decode, median): world {f(delays['world'], 0)} ms, "
             f"head {f(delays['head'], 0)} ms; VR {f(fps['world'], 0)} / {f(fps['head'], 0)} fps"),
            "",
        ]

        pp = per_person(items)
        md += ["## World-locked vs. head-locked (per visitor, median per ball)", "",
               "| | world-locked | head-locked | head − world | Wilcoxon |", "|---|---|---|---|---|",
               compare_line("time per ball", pp, "time_s", "s"),
               compare_line("entries into the zone", pp, "entries", ""),
               compare_line("largest distance after reaching it", pp, "overshoot_deg", "°", 1),
               compare_line("path efficiency (shortest / travelled)", pp, "efficiency", ""), ""]
        md += ["## By how far the head had to turn", "",
               f"Short moves (≤ {SHORT_DEG}°): the ball was already in the live picture when it was shown. Long moves: it was not.", "",
               "| | world-locked | head-locked | head − world | Wilcoxon |", "|---|---|---|---|---|"]
        for label, keep in ((f"short ≤ {SHORT_DEG}°", lambda it: (it["amplitude_deg"] or 0) <= SHORT_DEG),
                            (f"long > {SHORT_DEG}°", lambda it: (it["amplitude_deg"] or 0) > SHORT_DEG)):
            md.append(compare_line(f"time per ball, {label}", per_person(items, keep), "time_s", "s"))
        md.append("")
        if len(days) > 1:
            md += ["## By day", "", "The same task on each day: the report's before / after.", "",
                   "| | world-locked | head-locked | head − world | Wilcoxon |", "|---|---|---|---|---|"]
            for day in days:
                ids = {s["id"] for s in sessions if s.get("date") == day}
                md.append(compare_line(f"time per ball, {day}", {k: v for k, v in pp.items() if k in ids}, "time_s", "s"))
            md.append("")

        # learning: round 2 against round 1, whatever the view
        r1 = {s["id"]: next((r["total_s"] for r in s["rounds"] if r["n"] == 1), None) for s in sessions}
        r2 = {s["id"]: next((r["total_s"] for r in s["rounds"] if r["n"] == 2), None) for s in sessions}
        pairs = [(r1[k], r2[k]) for k in r1 if r1[k] is not None and r2.get(k) is not None]
        t = wilcoxon([b - a for a, b in pairs])
        md += ["## Order", "",
               (f"Round 2 − round 1 (total time, whatever the view): median {f(med([b - a for a, b in pairs]))} s, "
                f"{pval(t['p'])}, n = {len(pairs)}. The alternating order spreads this over both views."), ""]

        # which felt more direct: the round's view
        chose = Counter()
        for s in sessions:
            dr = (s.get("answers") or {}).get("direct_round")
            view = next((r["view"] for r in s["rounds"] if r["n"] == dr), None)
            if view:
                chose[view] += 1
        n = chose["world"] + chose["head"]
        md += ["## Questions", "",
               (f"- *Which round felt more direct?* world-locked {chose['world']}, head-locked {chose['head']} of {n} "
                f"(binomial test against 50 %: {pval(binomial(chose['world'], n))})")]
        fms = [{r["view"]: r["fms"] for r in s["rounds"]} for s in sessions
               if all(isinstance(r.get("fms"), (int, float)) for r in s["rounds"])]
        if fms:
            world, head = [x["world"] for x in fms], [x["head"] for x in fms]
            diffs = [h - w for w, h in zip(world, head)]
            t = wilcoxon(diffs)
            md.append(f"- *Fast Motion Sickness Scale* (0–20, asked right after each round): world-locked median "
                      f"{med(world):g}, head-locked median {med(head):g}, head − world median {med(diffs):g}, "
                      f"{pval(t['p'])}, r = {t['r']:.2f}, max {max(world + head):g}, n = {len(fms)}. The second rating "
                      "carries what the first round left; the alternating order spreads that over both views.")
        vr = Counter((s.get("answers") or {}).get("vr_experience") for s in sessions)
        md += [f"- VR experience: never {vr['never']}, a few times {vr['sometimes']}, often {vr['often']}, no answer {vr[None]}", ""]

        write_csv(out / "items.csv", items)
        write_csv(out / "people.csv", [{"session": sid, "view": v, **vals} for sid, views in pp.items() for v, vals in views.items()])
        figures(out, pp, items, sessions, days)

    if ratings:
        right = sum(1 for r in ratings if r["ok"])
        md += ["## Language station", "",
               (f"{len(ratings)} rated sentences, {len({r['lang'] for r in ratings})} languages, "
                f"{right} understood right ({100 * right / len(ratings):.0f} %)."), "",
               "| language | sentences | right |", "|---|---|---|"]
        by = defaultdict(list)
        for r in ratings:
            by[r["lang"]].append(r["ok"])
        for lang, oks in sorted(by.items(), key=lambda kv: -len(kv[1])):
            md.append(f"| {lang} | {len(oks)} | {sum(oks)} |")
        noisy = [r for r in ratings if r.get("noise_db") is not None]
        if noisy:
            cut = med(r["noise_db"] for r in noisy)
            quiet = [r["ok"] for r in noisy if r["noise_db"] <= cut]
            loud = [r["ok"] for r in noisy if r["noise_db"] > cut]
            md += ["", (f"Hall noise floor (dBFS, not calibrated): median {cut:.1f}. Understood right at or below it: "
                        f"{sum(quiet)}/{len(quiet)}, above it: {sum(loud)}/{len(loud)}.")]
        md.append("")
        figures_languages(out, ratings)

    text = "\n".join(md)
    (out / "summary.md").write_text(text)
    return text


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def figures(out: Path, pp: dict, items: list[dict], sessions: list[dict], days: list[str]) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("(matplotlib not installed: no figures)")
        return
    blue, grey = "#2f80c8", "#8a8f98"
    world, head = paired(pp, "time_s")
    fig, ax = plt.subplots(figsize=(3.4, 3.2), dpi=200)
    for w, h in zip(world, head):
        ax.plot([0, 1], [w, h], color=grey, alpha=0.45, lw=0.8)
    ax.scatter([0] * len(world), world, color=blue, s=12, zorder=3)
    ax.scatter([1] * len(head), head, color=grey, s=12, zorder=3)
    ax.plot([0, 1], [med(world), med(head)], color="black", lw=2, marker="o", zorder=4)
    ax.set_xticks([0, 1], ["world-locked", "head-locked"])
    ax.set_xlim(-0.4, 1.4)
    ax.set_ylabel("median time per ball (s)")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(out / "paired.png")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(3.6, 3.2), dpi=200)
    data, labels = [], []
    for label, keep in ((f"≤ {SHORT_DEG}°", lambda it: (it["amplitude_deg"] or 0) <= SHORT_DEG),
                        (f"> {SHORT_DEG}°", lambda it: (it["amplitude_deg"] or 0) > SHORT_DEG)):
        p = per_person(items, keep)
        w, h = paired(p, "time_s")
        data += [w, h]
        labels += [f"world\n{label}", f"head\n{label}"]
    box = ax.boxplot(data, patch_artist=True, widths=0.6, showfliers=False, medianprops={"color": "black"})
    for i, patch in enumerate(box["boxes"]):
        patch.set_facecolor(blue if i % 2 == 0 else grey)
        patch.set_alpha(0.7)
    ax.set_xticks(range(1, len(labels) + 1), labels, fontsize=7)
    ax.set_ylabel("median time per ball (s)")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(out / "amplitude.png")
    plt.close(fig)

    if len(days) > 1:   # demo day vs. later: the same task, the improvement
        fig, ax = plt.subplots(figsize=(4.2, 3.2), dpi=200)
        data, labels = [], []
        for day in days:
            ids = {s["id"] for s in sessions if s.get("date") == day}
            p = {k: v for k, v in pp.items() if k in ids}
            w, h = paired(p, "time_s")
            data += [w, h]
            labels += [f"world\n{day}", f"head\n{day}"]
        box = ax.boxplot(data, patch_artist=True, widths=0.6, showfliers=False, medianprops={"color": "black"})
        for i, patch in enumerate(box["boxes"]):
            patch.set_facecolor(blue if i % 2 == 0 else grey)
            patch.set_alpha(0.7)
        ax.set_xticks(range(1, len(labels) + 1), labels, fontsize=6)
        ax.set_ylabel("median time per ball (s)")
        ax.spines[["top", "right"]].set_visible(False)
        fig.tight_layout()
        fig.savefig(out / "days.png")
        plt.close(fig)


def figures_languages(out: Path, ratings: list[dict]) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return
    by = defaultdict(list)
    for r in ratings:
        by[r["lang"]].append(r["ok"])
    langs = sorted(by, key=lambda k: -len(by[k]))[:15]
    fig, ax = plt.subplots(figsize=(4.5, 3), dpi=200)
    ax.bar(langs, [len(by[k]) for k in langs], color="#c9ced6", label="rated")
    ax.bar(langs, [sum(by[k]) for k in langs], color="#2f80c8", label="understood right")
    ax.set_ylabel("sentences")
    ax.legend(frameon=False, fontsize=7)
    ax.tick_params(axis="x", labelsize=7)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(out / "languages.png")
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", nargs="?", default="~/Documents/Reachy Study")
    ap.add_argument("--day", action="append", default=[], help="only this day (yyyy-mm-dd); repeat to compare days")
    ap.add_argument("--out", help="where to write (default: <folder>/analysis)")
    args = ap.parse_args()
    folder = Path(args.folder).expanduser()
    out = Path(args.out).expanduser() if args.out else folder / "analysis"
    print(analyse(folder, args.day, out))
    print(f"\nWritten to {out}")


if __name__ == "__main__":
    main()
