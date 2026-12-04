"""Captions against distance: word error rate and caption delay per recording of scripts/record_meeting.py.

    python scripts/score_captions.py 1=~/reachy-data/<rec at 1 m> 2=~/reachy-data/<2 m> 3=~/reachy-data/<3 m> \
        --out ../presentation/poster/data/distance.csv

Each recording's room.wav goes through the real caption backend (captions.py --file, played in real time, the
same models as live; translation, notes, camera and robot off), with 15 s of silence first so the models are
loaded before anyone speaks. A small client takes every final caption as it arrives.
  delay  arrival of the final − its t_end (end of speech, backend clock; client and backend share this Mac's clock)
  WER    words of the read sentence (labels.jsonl, kind "read") against the finals that fall into its label,
         lower case, punctuation removed; Levenshtein over words, summed over all sentences
Finals are placed on the recording by the offset that puts the most of them inside a read label (the backend's
clock starts the file at an unknown moment). Takes about as long as the recordings plus ~30 s each.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

import numpy as np
import websockets

BACKEND = Path(__file__).resolve().parents[1]
LEAD_S = 15.0          # silence before the recording: the models load meanwhile
SR = 16000


def words(s: str) -> list[str]:
    return re.sub(r"[^\w\s']", " ", s.lower()).split()


def edits(a: list[str], b: list[str]) -> int:
    d = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, d[0] = d[0], i
        for j, y in enumerate(b, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (x != y))
    return d[-1]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def padded_wav(rec: Path) -> Path:
    with wave.open(str(rec / "room.wav")) as w:
        assert w.getsampwidth() == 2, "room.wav must be 16-bit"
        sr, ch, raw = w.getframerate(), w.getnchannels(), w.readframes(w.getnframes())
    out = Path(tempfile.mkdtemp(prefix="score_")) / "room_padded.wav"
    with wave.open(str(out), "wb") as w:
        w.setnchannels(ch); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(b"\0\0" * ch * int(LEAD_S * sr) + raw)
    return out


async def collect(port: int, seconds: float) -> list[dict]:
    """Finals as they arrive: the first final per caption id, with its arrival time."""
    finals: dict[int, dict] = {}
    deadline = time.time() + seconds
    while True:   # the backend needs a while to listen
        try:
            ws = await websockets.connect(f"ws://127.0.0.1:{port}", max_size=None)
            break
        except OSError:
            if time.time() > deadline:
                raise RuntimeError("the backend never started listening")
            await asyncio.sleep(0.5)
    async with ws:
        while time.time() < deadline:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=max(0.1, deadline - time.time()))
            except (asyncio.TimeoutError, websockets.ConnectionClosed):   # the backend may close once the file is over
                break
            if isinstance(raw, bytes):
                continue
            m = json.loads(raw)
            if m.get("type") == "caption" and m["final"] and m["text"].strip() and m["id"] not in finals:
                finals[m["id"]] = {**m, "arrived": time.time()}
    return list(finals.values())


def replay(rec: Path, python: str, verbose: bool) -> list[dict]:
    wav = padded_wav(rec)
    with wave.open(str(wav)) as w:
        dur = w.getnframes() / w.getframerate()
    port = free_port()
    cmd = [python, "-m", "reachy_meetings_backend.captions", "--file", str(wav), "--port", str(port),
           "--translator", "none", "--summary", "none", "--vision-camera", "none", "--daemon", "",
           "--voice-out", "none", "--no-focus-mic", "--speakers", "none"]
    log = open(wav.with_suffix(".log"), "w")
    proc = subprocess.Popen(cmd, cwd=BACKEND, env={**os.environ, "PYTHONPATH": str(BACKEND / "src")},
                            stdout=log, stderr=subprocess.STDOUT)
    started = time.time()
    try:
        finals = asyncio.run(collect(port, dur + 20))
    finally:
        proc.terminate()
        proc.wait(10)
    print(f"  {rec.name}: {len(finals)} finals in {time.time() - started:.0f} s (backend log: {wav.with_suffix('.log')})")
    if verbose:
        for f in finals:
            print(f"    {f['arrived'] - f['t_end']:5.2f} s  {f['text']}")
    return finals


def score(rec: Path, finals: list[dict]) -> dict:
    meta = json.loads((rec / "meta.json").read_text())
    t_audio = meta["audio"]["t_first_block_end"] - meta["audio"]["block"] / SR   # wall clock of room.wav's start
    reads = [json.loads(line) for line in open(rec / "labels.jsonl")]
    reads = [lb for lb in reads if lb["kind"] == "read"]
    # label windows on room.wav's time axis, finals on the backend clock: find the offset between them
    spans = [(lb["t_start"] - t_audio, lb["t_end"] - t_audio) for lb in reads]
    mids = np.array([(f["t_start"] + f["t_end"]) / 2 for f in finals])
    best = (-1, 0.0)
    for off in np.arange(mids.min() - spans[-1][1] - 5, mids.max() - spans[0][0] + 5, 0.1) if len(mids) else []:
        hits = sum(any(a <= m - off <= b for a, b in spans) for m in mids)
        if hits > best[0]:
            best = (hits, off)
    off = best[1]
    err = n = 0
    delays = []
    for lb, (a, b) in zip(reads, spans):
        mine = [f for f in finals if a <= (f["t_start"] + f["t_end"]) / 2 - off <= b]
        ref, hyp = words(lb["text"]), words(" ".join(f["text"] for f in sorted(mine, key=lambda f: f["t_start"])))
        err += edits(ref, hyp)
        n += len(ref)
        delays += [f["arrived"] - f["t_end"] for f in mine]
    return {"wer": 100 * err / max(1, n), "delay_s": float(np.median(delays)) if delays else float("nan"),
            "sentences": len(reads), "finals_matched": len(delays), "finals": len(finals)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("recordings", nargs="+", help="DISTANCE=DIR, e.g. 1=~/reachy-data/2026-12-04_101500")
    ap.add_argument("--out", help="CSV to write: distance_m,wer,delay_s (the poster reads data/distance.csv)")
    ap.add_argument("--python", default=str(Path.home() / ".venvs/reachy-backend/bin/python"),
                    help="Python with the backend's packages")
    ap.add_argument("-v", "--verbose", action="store_true", help="print every final with its delay")
    args = ap.parse_args()
    rows = []
    for item in args.recordings:
        dist, _, d = item.partition("=")
        rec = Path(d).expanduser()
        if not (rec / "room.wav").exists():
            sys.exit(f"{rec}: no room.wav")
        print(f"{dist} m: replaying {rec} ...")
        r = score(rec, replay(rec, args.python, args.verbose))
        print(f"  WER {r['wer']:.1f} %, delay {r['delay_s']:.2f} s (median), {r['finals_matched']} of {r['finals']} finals "
              f"matched to {r['sentences']} read sentences")
        rows.append((float(dist), r["wer"], r["delay_s"]))
    if args.out:
        out = Path(args.out).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("distance_m,wer,delay_s\n" + "".join(f"{d:g},{w:.1f},{s:.2f}\n" for d, w, s in sorted(rows)))
        print(f"written: {out}")


if __name__ == "__main__":
    main()
