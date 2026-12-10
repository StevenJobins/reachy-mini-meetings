"""r2_sound.py keeps what both microphones hear alike and turns down what they do not.   pytest -q"""

import importlib.util
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

spec = importlib.util.spec_from_file_location("r2_sound", Path(__file__).parents[1] / "scripts" / "r2_sound.py")
sound = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sound)


def level(x) -> float:
    return 10 * np.log10((np.asarray(x, float) ** 2).mean())


def through(stereo, **how):
    front = sound.FrontVoice(**how)
    return np.concatenate([front(stereo[i:i + 320]) for i in range(0, len(stereo), 320)])   # as it comes: 20 ms a time


def test_front_stays_room_goes():
    rng = np.random.default_rng(3)
    voice = 0.01 * rng.standard_normal(32000)
    same = through(np.stack([voice, voice], 1), ceiling=1.0, gain=1.0)
    apart = through(np.stack([voice, 0.01 * rng.standard_normal(32000)], 1), ceiling=1.0, gain=1.0)
    assert len(same) == 32000 - 512 + 128
    assert abs(level(same[4000:]) - level(voice)) < 1.5          # 200 Hz of 8000 are cut
    assert level(apart[4000:]) < level(same[4000:]) - 12


def test_ceiling_and_hum():
    t = np.arange(32000) / 16000
    bang = np.where((t > 1.0) & (t < 1.05), 0.8, 0.0) * np.sin(2 * np.pi * 1000 * t)
    out = through(np.stack([bang, bang], 1))
    assert 0.3 < np.abs(out).max() < 0.5                          # 0.8 would be 4.8 after the gain
    hum = 0.02 * np.sin(2 * np.pi * 100 * t)
    assert level(through(np.stack([hum, hum], 1))[4000:]) < level(hum) - 30
