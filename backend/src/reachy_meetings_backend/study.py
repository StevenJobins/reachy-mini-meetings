"""The poster-session study (docs/study.md): what the headset's "Reachy challenge" (xr-client/unity StudyGame.cs)
and the language station (backend/study/languages.html) send, kept as plain files on this computer, and the
leaderboard for the screens (backend/study/board.html).

Files in the study folder (default ~/Documents/Reachy Study, `reachy-captions --study-dir`; made on the first result):
  sessions.jsonl    one line per visitor: the headset's study_result without its trace, plus "received" (time here)
  traces/<id>.csv   that visitor's per-frame trace (where they looked, what Reachy was told, where its head was)
  languages.jsonl   one line per rated sentence at the language station
  names.json        names typed on the leaderboard screen, by session id (first names or nicknames only)
Everything is read again at the start, so a restarted backend keeps the day's leaderboard.

Client -> server (JSON):
  {"type": "study_result", "id", ...}        from the headset (Study.cs StudySession.ToJson; sent again until it is
                                             confirmed, so an id that is already here is only confirmed again)
  {"type": "study_board_request"}            from a screen when it connects
  {"type": "study_name", "id", "name"}       from the leaderboard screen
  {"type": "lang_rating", "caption_id", "session", "lang", "text", "translation", "target", "ok", "noise_db",
   "speech_db"}                              from the language station: was this sentence understood right?
Server -> every client:
  study_saved  {"id", "rank", "of", "total_s"}   rank among the day's complete sessions, 1 = fastest; 0 = not ranked
  study_board  {"day", "rows": [{"id", "n", "name", "total_s", "round1_s", "round2_s"}], "count",
                "latest": {"id", "n", "date", "total_s", "round1_s", "round2_s", "rank", "of"} | null}
  lang_board   {"day", "languages": {"de": {"n", "ok"}, ...}, "count", "ok"}
  level        {"db", "floor_db", "t"}   room loudness before the noise gate, once a second (LevelMeter)
"""

from __future__ import annotations

import json
import logging
import math
import re
import time
from collections import deque
from datetime import datetime
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

DEFAULT_DIR = "~/Documents/Reachy Study"
SAFE_ID = re.compile(r"^[A-Za-z0-9-]{1,64}$")
NAME_CHARS = 20
TEXT_CHARS = 500


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def _round_total(rec: dict, n: int) -> float | None:
    for r in rec.get("rounds") or []:
        if isinstance(r, dict) and r.get("n") == n:
            return _num(r.get("total_s"))
    return None


class StudyStore:
    def __init__(self, folder: Path, today=lambda: datetime.now().astimezone().date().isoformat()) -> None:
        self.folder = Path(folder).expanduser()
        self.today = today
        self.sessions: dict[str, dict] = {}   # id -> record (no trace), in the order received
        self.names: dict[str, str] = {}
        self.ratings: list[dict] = []
        self.latest_id: str | None = None
        self._load()

    # ------------------------------------------------------------------ files
    def _load(self) -> None:
        for line in self._lines("sessions.jsonl"):
            if isinstance(line.get("id"), str):
                self.sessions[line["id"]] = line
                self.latest_id = line["id"]
        self.ratings = list(self._lines("languages.jsonl"))
        try:
            names = json.loads((self.folder / "names.json").read_text())
            self.names = {k: v for k, v in names.items() if isinstance(k, str) and isinstance(v, str)}
        except (OSError, ValueError, AttributeError):
            pass
        if self.sessions or self.ratings:
            log.info("Study: %d sessions, %d rated sentences in %s", len(self.sessions), len(self.ratings), self.folder)

    def _lines(self, name: str):
        try:
            with (self.folder / name).open() as f:
                for line in f:
                    try:
                        rec = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(rec, dict):
                        yield rec
        except OSError:
            return

    def _append(self, name: str, rec: dict) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        with (self.folder / name).open("a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    # ------------------------------------------------------------------ messages
    def handle(self, msg: dict) -> list[dict]:
        """A client's message -> the messages to send to everyone."""
        kind = msg.get("type")
        if kind == "study_result":
            return self.add_result(msg)
        if kind == "study_board_request":
            return [self.board(), self.lang_board()]
        if kind == "study_name":
            return self.set_name(msg.get("id"), msg.get("name"))
        if kind == "lang_rating":
            return self.add_rating(msg)
        return []

    def add_result(self, msg: dict) -> list[dict]:
        sid = msg.get("id")
        if not isinstance(sid, str) or not SAFE_ID.match(sid):
            log.warning("Study: result without a usable id ignored")
            return []
        if sid not in self.sessions:
            rec = {k: v for k, v in msg.items() if k not in ("type", "trace")}
            rec["received"] = round(time.time(), 3)
            if not isinstance(rec.get("date"), str):
                rec["date"] = self.today()
            trace = msg.get("trace")
            if isinstance(trace, str) and trace:
                (self.folder / "traces").mkdir(parents=True, exist_ok=True)
                (self.folder / "traces" / f"{sid}.csv").write_text(trace)
            self._append("sessions.jsonl", rec)
            self.sessions[sid] = rec
            log.info("Study: session #%s %s, %s s, %s", rec.get("n"), sid, rec.get("total_s"),
                     "complete" if rec.get("complete") else "incomplete")
        if self.sessions[sid].get("complete"):   # one stopped early is kept, the board goes on showing the last whole one
            self.latest_id = sid
        rank, of = self.rank(sid)
        return [{"type": "study_saved", "id": sid, "rank": rank, "of": of,
                 "total_s": _num(self.sessions[sid].get("total_s"))}, self.board()]

    def set_name(self, sid, name) -> list[dict]:
        if not isinstance(sid, str) or sid not in self.sessions or not isinstance(name, str):
            return []
        name = "".join(c for c in name if c.isprintable()).strip()[:NAME_CHARS]
        if name:
            self.names[sid] = name
        else:
            self.names.pop(sid, None)
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "names.json").write_text(json.dumps(self.names, ensure_ascii=False, indent=1))
        return [self.board()]

    def add_rating(self, msg: dict) -> list[dict]:
        lang = msg.get("lang")
        if not isinstance(lang, str) or not re.match(r"^[a-z]{2,3}$", lang) or not isinstance(msg.get("ok"), bool):
            return []
        rec = {"day": self.today(), "received": round(time.time(), 3), "lang": lang, "ok": msg["ok"]}
        for key in ("text", "translation", "target", "session"):
            if isinstance(msg.get(key), str):
                rec[key] = msg[key][:TEXT_CHARS]
        for key in ("caption_id", "noise_db", "speech_db", "t_start", "t_end"):
            if _num(msg.get(key)) is not None:
                rec[key] = _num(msg[key])
        self._append("languages.jsonl", rec)
        self.ratings.append(rec)
        return [self.lang_board()]

    # ------------------------------------------------------------------ leaderboard
    def _ranked(self, day: str) -> list[dict]:
        rows = [r for r in self.sessions.values()
                if r.get("date") == day and r.get("complete") and _num(r.get("total_s")) is not None]
        return sorted(rows, key=lambda r: (_num(r["total_s"]), r.get("received", 0)))

    def rank(self, sid: str) -> tuple[int, int]:
        rec = self.sessions.get(sid)
        if rec is None:
            return 0, 0
        ranked = self._ranked(rec.get("date"))
        ids = [r["id"] for r in ranked]
        return (ids.index(sid) + 1 if sid in ids else 0), len(ids)

    def _row(self, r: dict) -> dict:
        return {"id": r["id"], "n": r.get("n"), "name": self.names.get(r["id"], ""), "total_s": _num(r.get("total_s")),
                "round1_s": _round_total(r, 1), "round2_s": _round_total(r, 2)}

    def board(self, day: str | None = None) -> dict:
        day = day or self.today()
        ranked = self._ranked(day)
        latest = None
        rec = self.sessions.get(self.latest_id) if self.latest_id else None
        if rec is not None and rec.get("date") == day:
            rank, of = self.rank(rec["id"])
            latest = {**self._row(rec), "date": day, "rank": rank, "of": of}
        return {"type": "study_board", "day": day, "rows": [self._row(r) for r in ranked], "count": len(ranked),
                "latest": latest}

    def lang_board(self, day: str | None = None) -> dict:
        day = day or self.today()
        langs: dict[str, dict] = {}
        for r in self.ratings:
            if r.get("day") != day:
                continue
            s = langs.setdefault(r["lang"], {"n": 0, "ok": 0})
            s["n"] += 1
            s["ok"] += 1 if r.get("ok") else 0
        return {"type": "lang_board", "day": day, "languages": langs, "count": sum(s["n"] for s in langs.values()),
                "ok": sum(s["ok"] for s in langs.values())}


class LevelMeter:
    """How loud the room is, from the mic signal before the noise gate: dBFS, not calibrated to dB SPL (for that, hold a
    phone sound meter next to Reachy once and note both). `db` = the last second, `floor_db` = the noise floor: the
    10th percentile of the 100 ms levels of the last `window_s`, so the hall's hum and not the voices."""

    def __init__(self, rate: int = 16000, every_s: float = 1.0, window_s: float = 10.0) -> None:
        self.block = rate // 10
        self.every_s = every_s
        self.levels: deque[tuple[float, float]] = deque()
        self.window_s = window_s
        self.acc, self.count = 0.0, 0
        self.sent = 0.0

    def push(self, chunk: np.ndarray, now: float) -> dict | None:
        x = np.asarray(chunk, dtype=np.float64)
        i = 0
        while i < len(x):
            take = min(self.block - self.count, len(x) - i)
            part = x[i:i + take]
            self.acc += float(np.dot(part, part))
            self.count += take
            i += take
            if self.count >= self.block:
                self.levels.append((now, 10 * math.log10(self.acc / self.count + 1e-12)))
                self.acc, self.count = 0.0, 0
        while self.levels and now - self.levels[0][0] > self.window_s:
            self.levels.popleft()
        if not self.levels or now - self.sent < self.every_s:
            return None
        self.sent = now
        last = [db for t, db in self.levels if now - t <= 1.0] or [self.levels[-1][1]]
        mean = 10 * math.log10(sum(10 ** (db / 10) for db in last) / len(last))
        floor = float(np.percentile([db for _, db in self.levels], 10))
        return {"type": "level", "db": round(mean, 1), "floor_db": round(floor, 1), "t": round(now, 3)}
