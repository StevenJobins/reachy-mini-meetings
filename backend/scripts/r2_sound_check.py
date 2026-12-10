"""Which way of making one sound out of the Reachy 2's two microphones serves the captions best? On a recording.

    python scripts/r2_sound_check.py ~/reachy-data/<date_time>            # of record_meeting.py --mic-raw udp:8452
    python scripts/r2_sound_check.py ~/reachy-data/<date_time> --no-words  # voices only (seconds instead of minutes)

For each way (the sound as it was recorded, one microphone, both mixed, robot/scripts/r2_sound.py as it is and
without its ceiling) and the "read" labels of the recording:
  voices  the voice prints (speakers.py) of the readings: how alike two readings of one reader are, how alike those of
          two readers, and how many readings are closest to their own reader's other readings. fusion.py takes a
          voice for a new one below 0.25 and for a known one above 0.60: two readers at 0.56 become one voice
          (the Reachy 2 on 2026-12-10; the Mini's microphone gave 0.21).
  words   Whisper on each reading against the sentence that was read: words wrong of all words, per language.
Without room_raw.wav only the sound as recorded is looked at. Nothing is written.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "robot" / "scripts"))
RATE = 16000


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, w.getnchannels()).astype(np.float32) / 32768


def front(raw: np.ndarray, **how) -> np.ndarray:
    from r2_sound import FrontVoice

    f = FrontVoice(**how)
    out = np.concatenate([f(raw[i:i + 320]) for i in range(0, len(raw), 320)])
    return np.concatenate([np.zeros(f.N - f.HOP, np.float32), out])   # as late as the microphones, for the labels


def words(text: str) -> list[str]:
    return re.sub(r"[^a-zäöüß0-9 ]", "", text.lower()).split()


def wrong(ref: list[str], hyp: list[str]) -> int:
    d = list(range(len(hyp) + 1))
    for i in range(1, len(ref) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(hyp) + 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (ref[i - 1] != hyp[j - 1]))
    return d[len(hyp)]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("recording", type=Path)
    ap.add_argument("--no-words", action="store_true", help="voices only, without Whisper")
    ap.add_argument("--model", default="large-v3-turbo")
    args = ap.parse_args()
    rec = args.recording.expanduser()
    meta = json.loads((rec / "meta.json").read_text())
    labels = [lb for lb in map(json.loads, (rec / "labels.jsonl").read_text().splitlines()) if lb["kind"] == "read"]
    ways = {"as recorded": (read_wav(rec / "room.wav")[:, 0], meta["audio"]["t_first_block_end"] - meta["audio"]["block"] / RATE)}
    if (rec / "room_raw.wav").exists():
        raw = read_wav(rec / "room_raw.wav")
        t = meta["audio_raw"]["t_first_block_end"] - meta["audio_raw"]["block"] / RATE
        level = 0.05 / (np.sqrt((raw ** 2).mean()) + 1e-9)             # every way about as loud, for Whisper
        ways |= {"left microphone": (raw[:, 0] * level, t), "right microphone": (raw[:, 1] * level, t),
                 "both mixed": (raw.mean(1) * level, t), "r2_sound.py": (front(raw), t),
                 "r2_sound.py, no ceiling": (front(raw, ceiling=10.0, gain=1.0) * level, t)}
    else:
        print("no room_raw.wav (record_meeting.py --mic-raw udp:8452): only the sound as it was recorded")

    from reachy_meetings_backend.speakers import VoiceIds

    voices = VoiceIds()
    deadline = time.time() + 120
    while voices.model is None and time.time() < deadline:
        time.sleep(0.2)
    stt = None
    if not args.no_words:
        from reachy_meetings_backend.stt import Transcriber

        stt = Transcriber(args.model)
    langs = sorted({lb["lang"] for lb in labels})
    print(f"{len(labels)} readings of {len({lb['person'] for lb in labels})} readers\n")
    print(f"{'way':26s} same reader  two readers  closest to own" + "".join(f"   words wrong {lg}" for lg in langs if stt))
    for name, (x, t0) in ways.items():
        embs, who, bad, total = [], [], dict.fromkeys(langs, 0), dict.fromkeys(langs, 0)
        for lb in labels:
            seg = np.clip(x[max(int((lb["t_start"] - t0) * RATE), 0):int((lb["t_end"] - t0) * RATE)], -1, 1).astype(np.float32)
            if len(seg) < RATE:
                continue
            if (obs := voices._embed(seg, True)) is not None:
                embs.append(obs.emb / np.linalg.norm(obs.emb))
                who.append(lb["person"])
            if stt:
                ref = words(lb["text"])
                bad[lb["lang"]] += wrong(ref, words(stt(seg, lb["lang"])[0]))
                total[lb["lang"]] += len(ref)
        line = f"{name:26s} "
        if len(set(who)) > 1:
            sim, n = np.array(embs) @ np.array(embs).T, len(who)
            pairs = [(i, j) for i in range(n) for j in range(i + 1, n)]
            same = np.mean([sim[i, j] for i, j in pairs if who[i] == who[j]])
            other = np.mean([sim[i, j] for i, j in pairs if who[i] != who[j]])
            own = sum(max(set(who), key=lambda p: np.mean([sim[i, j] for j in range(n) if j != i and who[j] == p] or [-1])) == who[i]
                      for i in range(n))
            line += f"   {same:5.2f}        {other:5.2f}       {own:2d} of {n:2d}  "
        else:
            line += f"   (voice prints of {len(set(who))} reader{'s' * (len(set(who)) != 1)}: nothing to compare)  "
        print(line + "".join(f"   {bad[lg]:3d} of {total[lg]:3d}    " for lg in langs if stt))


if __name__ == "__main__":
    main()
