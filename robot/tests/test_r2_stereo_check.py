"""r2_stereo_check.py finds a known shift between two pictures again.   pytest -q"""

import importlib.util
from pathlib import Path

import pytest

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

spec = importlib.util.spec_from_file_location("r2_stereo_check", Path(__file__).parents[1] / "scripts" / "r2_stereo_check.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


def scene() -> "np.ndarray":
    rng = np.random.default_rng(7)
    picture = np.full((720, 960, 3), 90, np.uint8)
    for _ in range(260):
        x, y, s = int(rng.integers(60, 900)), int(rng.integers(60, 660)), int(rng.integers(8, 30))
        colour = tuple(int(v) for v in rng.integers(0, 255, 3))
        if rng.random() < 0.5:
            cv2.rectangle(picture, (x, y), (x + s, y + s // 2 + 4), colour, -1)
        else:
            cv2.circle(picture, (x, y), s // 2 + 2, colour, -1)
    return cv2.GaussianBlur(picture, (5, 5), 0)


def test_finds_the_shift():
    right = scene()
    left = cv2.warpAffine(right, np.float32([[1, 0, -31], [0, 1, 9.5]]), (960, 720), borderValue=(90, 90, 90))
    m = check.measure(left, right)
    assert m["points"] >= 20
    assert m["right_px"] == pytest.approx(-31, abs=1)
    assert m["down_px"] == pytest.approx(9.5, abs=1)
    assert abs(m["roll_deg"]) < 0.3


def test_says_so_when_there_is_nothing_to_see():
    blank = np.full((720, 960, 3), 90, np.uint8)
    assert check.measure(blank, blank)["points"] < 20
