"""robot/scripts/patch_daemon_motors.py on a copy of the daemon's file.   pytest -q"""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("patch_daemon_motors",
                                              Path(__file__).parents[1] / "scripts" / "patch_daemon_motors.py")
pm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pm)

CONFIG = """version: beta

motors:
  - stewart_5:
      id: 15
      offset: 1024
      lower_limit: 1252
  - stewart_6:
      id: 16
      offset: -1024
      lower_limit: 1138
  - right_antenna:
      id: 17
      offset: 0
"""


def test_only_the_offset_line_of_that_motor_changes():
    out = pm.patched(CONFIG, {"stewart_6": 1024})
    assert out == CONFIG.replace("      offset: -1024\n", "      offset: 1024  # reachy-meetings motor patch (was -1024)\n")
    both = pm.patched(CONFIG, {"stewart_6": 1024, "right_antenna": -5})
    assert "offset: -5  # reachy-meetings motor patch (was 0)" in both and "      offset: 1024\n" in both


def test_a_motor_that_is_not_one_or_not_in_the_file_is_refused():
    with pytest.raises(ValueError, match="unknown motor"):
        pm.patched(CONFIG, {"stewart_7": 1})
    with pytest.raises(ValueError, match="no offset of stewart_1"):
        pm.patched(CONFIG, {"stewart_1": 1})
    with pytest.raises(ValueError, match="only take"):
        pm.patched(CONFIG, {"stewart_6": 1048})


def run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["patch_daemon_motors.py", *map(str, args)])
    pm.main()


def test_patch_remember_patch_again_after_an_update_and_revert(tmp_path, monkeypatch):
    f, mem = tmp_path / "hardware_config.yaml", tmp_path / "config" / "motor_offsets.json"
    f.write_text(CONFIG)
    run(monkeypatch, "stewart_6=1024", "--file", f, "--remembered", mem)
    assert "offset: 1024  # reachy-meetings motor patch (was -1024)" in f.read_text()
    assert json.loads(mem.read_text()) == {"stewart_6": 1024}
    newer = CONFIG.replace("version: beta", "version: 2")       # an update of Reachy Mini Control: a fresh file
    f.write_text(newer)
    run(monkeypatch, "--file", f, "--remembered", mem)          # what the app does before it opens Reachy Mini Control
    assert "version: 2" in f.read_text() and "(was -1024)" in f.read_text()
    run(monkeypatch, "--file", f, "--remembered", mem)          # again: no "(was 1024)" of its own patch
    assert f.read_text().count("reachy-meetings motor patch") == 1 and "(was -1024)" in f.read_text()
    run(monkeypatch, "--revert", "--file", f, "--remembered", mem)
    assert f.read_text() == newer and not mem.exists()


def test_without_offsets_nothing_is_touched(tmp_path, monkeypatch):
    f = tmp_path / "hardware_config.yaml"
    f.write_text(CONFIG)
    with pytest.raises(SystemExit, match="no offsets"):
        run(monkeypatch, "--file", f, "--remembered", tmp_path / "motor_offsets.json")
    assert f.read_text() == CONFIG
