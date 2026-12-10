"""Draws the hands of the headset tutorial (Tutorial.cs) as white-on-clear icons, like the menu's: pinch0.png to
pinch5.png (the right hand from the back, thumb and index finger from apart to together, the OK sign) and
thumb-up.png. Run it again when the drawing changes; the PNGs are in the repository.
    ~/.venvs/reachy-backend/bin/python xr-client/unity/make_hand_icons.py

Each part is a rounded bar (a capsule, as a distance field); the parts are joined with a soft minimum so the hand has
no seams, and thin gaps between the fingers are cut out, as in the hand icon of the menu.
"""

from pathlib import Path

import numpy as np
from PIL import Image

OUT = Path(__file__).resolve().parent / "Assets" / "Resources" / "Icons"
N, SIZE, GAP = 1024, 256, 0.011   # drawn at N px, saved at SIZE px; GAP in units of the picture's width
FRAMES = 6

ys, xs = np.mgrid[0:N, 0:N]
px = (xs + 0.5) / N
py = 1 - (ys + 0.5) / N   # y up


def capsule(a, b, r):
    bax, bay = b[0] - a[0], b[1] - a[1]
    pax, pay = px - a[0], py - a[1]
    h = np.clip((pax * bax + pay * bay) / (bax * bax + bay * bay), 0, 1)
    return np.hypot(pax - bax * h, pay - bay * h) - r


def chain(points, r0, r1):
    """A finger: capsules from point to point, getting thinner from r0 to r1."""
    d = None
    for i in range(len(points) - 1):
        c = capsule(points[i], points[i + 1], r0 + (r1 - r0) * i / max(1, len(points) - 2))
        d = c if d is None else np.minimum(d, c)
    return d


def smin(a, b, k):
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0, 1)
    return b * (1 - h) + a * h - k * h * (1 - h)


def lerp(a, b, k):
    return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k


def pinch(k):
    """k = 0: thumb and index finger apart (a C), 1: together (the OK sign); the other three fingers up."""
    palm = capsule((0.56, 0.3), (0.56, 0.42), 0.16)
    body = smin(palm, capsule((0.6, -0.1), (0.57, 0.25), 0.12), 0.05)
    fingers = [
        chain([(0.5, 0.5), (0.495, 0.7), (0.495, 0.86)], 0.052, 0.047),
        chain([(0.605, 0.49), (0.62, 0.68), (0.635, 0.81)], 0.05, 0.045),
        chain([(0.7, 0.45), (0.73, 0.6), (0.76, 0.71)], 0.045, 0.04),
    ]
    index = chain([(0.42, 0.5), lerp((0.35, 0.69), (0.33, 0.66), k), lerp((0.25, 0.71), (0.255, 0.555), k)], 0.052, 0.047)
    thumb = chain([(0.47, 0.28), lerp((0.33, 0.34), (0.34, 0.36), k), lerp((0.21, 0.4), (0.255, 0.485), k)], 0.06, 0.052)
    shape = smin(smin(body, thumb, 0.04), index, 0.03)
    for f in fingers:
        shape = smin(shape, f, 0.02)
    a = (shape <= 0).astype(np.float32)
    parts = [index] + fingers
    for i in range(len(parts) - 1):   # a gap along each finger where it lies against the next one
        a[(np.abs(parts[i + 1]) < GAP) & (parts[i] < GAP) & (palm > 0.01)] = 0
    return a * np.clip((py - 0.04) / 0.18, 0, 1)   # the arm fades out


def thumb_up():
    """A fist from the side, the thumb up."""
    fist = capsule((0.4, 0.35), (0.5, 0.36), 0.18)
    rolls = [capsule((0.48, y), (0.69 - 0.02 * i, y), 0.056) for i, y in enumerate((0.5, 0.385, 0.27, 0.16))]
    thumb = capsule((0.37, 0.5), (0.39, 0.77), 0.075)
    shape = smin(smin(fist, capsule((0.36, -0.1), (0.4, 0.2), 0.12), 0.05), thumb, 0.04)
    for r in rolls:
        shape = np.minimum(shape, r)
    a = (shape <= 0).astype(np.float32)
    for r in rolls:   # gaps between the curled fingers, and along the thumb
        a[(np.abs(r) < GAP) & (px > 0.45) & (shape < 0) & (thumb > 0)] = 0
    a[(np.abs(thumb) < GAP) & (fist < 0) & (px > 0.4)] = 0
    return a * np.clip(py / 0.15, 0, 1)


def save(alpha, name):
    mask = Image.fromarray((alpha * 255).astype(np.uint8), "L").resize((SIZE, SIZE), Image.LANCZOS)
    icon = Image.new("RGBA", (SIZE, SIZE), (255, 255, 255, 0))
    icon.putalpha(mask)
    icon.save(OUT / name)
    print(OUT / name)


for i in range(FRAMES):
    save(pinch(i / (FRAMES - 1)), f"pinch{i}.png")
save(thumb_up(), "thumb-up.png")
