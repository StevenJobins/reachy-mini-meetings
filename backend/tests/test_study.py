"""The poster study's store and leaderboard (study.py), with a result made by the headset's own code: tests/data/
study_result.json comes from Study.cs (StudySession.ToJson), so both sides read the same format.   pytest -q"""

import json
from pathlib import Path

import numpy as np

from reachy_meetings_backend.study import LevelMeter, StudyStore

SAMPLE = json.loads((Path(__file__).parent / "data" / "study_result.json").read_text())


def result(sid: str, total: float, day: str = "2026-12-14", complete: bool = True) -> dict:
    return {**SAMPLE, "id": sid, "date": day, "total_s": total if complete else None, "complete": complete,
            "rounds": [{**SAMPLE["rounds"][0], "total_s": total / 2}, {**SAMPLE["rounds"][1], "total_s": total / 2}]}


def store(tmp_path) -> StudyStore:
    return StudyStore(tmp_path, today=lambda: "2026-12-14")


def test_the_headsets_result_is_kept_without_its_trace(tmp_path):
    s = store(tmp_path)
    saved, board = s.handle(SAMPLE)
    assert saved == {"type": "study_saved", "id": SAMPLE["id"], "rank": 1, "of": 1, "total_s": SAMPLE["total_s"]}
    rec = json.loads((tmp_path / "sessions.jsonl").read_text())
    assert "trace" not in rec and rec["rounds"][0]["items"][0]["target"] == "red"
    assert (tmp_path / "traces" / f"{SAMPLE['id']}.csv").read_text() == SAMPLE["trace"]
    assert board["rows"][0]["round1_s"] == SAMPLE["rounds"][0]["total_s"]
    assert board["latest"]["n"] == 3 and board["latest"]["rank"] == 1


def test_the_same_result_twice_is_kept_once(tmp_path):
    s = store(tmp_path)
    s.handle(SAMPLE)
    saved, _ = s.handle(SAMPLE)   # the headset sends again until it hears back
    assert saved["rank"] == 1
    assert len((tmp_path / "sessions.jsonl").read_text().splitlines()) == 1


def test_ranks_are_per_day_and_only_complete_sessions_count(tmp_path):
    s = store(tmp_path)
    s.handle(result("a", 40.0))
    s.handle(result("b", 30.0))
    s.handle(result("c", 35.0, complete=False))
    s.handle(result("d", 10.0, day="2026-12-13"))
    saved, board = s.handle(result("e", 32.5))
    assert saved["rank"] == 2 and saved["of"] == 3
    assert [r["id"] for r in board["rows"]] == ["b", "e", "a"]
    assert s.rank("c") == (0, 3)


def test_a_restarted_backend_has_the_same_board(tmp_path):
    s = store(tmp_path)
    s.handle(result("a", 40.0))
    s.handle(result("b", 30.0))
    s.handle({"type": "study_name", "id": "b", "name": "Anna\n<script>"})
    again = store(tmp_path)
    board = again.board()
    assert [r["id"] for r in board["rows"]] == ["b", "a"]
    assert board["rows"][0]["name"] == "Anna<script>"[:20]
    assert board["latest"]["id"] == "b"


def test_bad_messages_change_nothing(tmp_path):
    s = store(tmp_path)
    assert s.handle({"type": "study_result", "id": "../../etc"}) == []
    assert s.handle({"type": "study_name", "id": "nope", "name": "x"}) == []
    assert s.handle({"type": "lang_rating", "lang": "Deutsch", "ok": True}) == []
    assert s.handle({"type": "lang_rating", "lang": "de", "ok": "yes"}) == []
    assert not (tmp_path / "sessions.jsonl").exists() and not (tmp_path / "languages.jsonl").exists()


def test_language_ratings_are_counted_per_language(tmp_path):
    s = store(tmp_path)
    for lang, ok in [("de", True), ("de", False), ("ja", True)]:
        (board,) = s.handle({"type": "lang_rating", "lang": lang, "ok": ok, "text": "x" * 900, "noise_db": -38.5})
    assert board["languages"] == {"de": {"n": 2, "ok": 1}, "ja": {"n": 1, "ok": 1}}
    assert board["count"] == 3 and board["ok"] == 2
    rec = json.loads((tmp_path / "languages.jsonl").read_text().splitlines()[0])
    assert len(rec["text"]) == 500 and rec["noise_db"] == -38.5
    assert store(tmp_path).lang_board()["count"] == 3


def test_level_meter_reports_the_last_second_and_the_floor():
    m = LevelMeter(every_s=1.0, window_s=10.0)
    rng = np.random.default_rng(1)
    out = []
    t = 0.0
    for i in range(300):   # 12 s of 40 ms chunks: quiet hum, then a loud voice for the last 2 s
        loud = i >= 250
        chunk = rng.standard_normal(640) * (0.1 if loud else 0.01)
        t += 0.04
        level = m.push(chunk.astype(np.float32), t)
        if level:
            out.append(level)
    assert 10 <= len(out) <= 13
    last = out[-1]
    assert abs(last["floor_db"] - -40) < 1.5     # 0.01 rms = -40 dBFS
    assert abs(last["db"] - -20) < 1.5            # the voice: 0.1 rms


def test_a_session_stopped_early_is_kept_but_not_shown_as_just_played(tmp_path):
    s = store(tmp_path)
    s.handle(result("a", 40.0))
    saved, board = s.handle(result("b", 0.0, complete=False))
    assert saved["rank"] == 0
    assert board["latest"]["id"] == "a"
    assert len((tmp_path / "sessions.jsonl").read_text().splitlines()) == 2
