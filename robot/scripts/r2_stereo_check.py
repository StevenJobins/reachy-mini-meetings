"""How far apart the Reachy 2's two head pictures are: what the headset has to take out again for both eyes to fit.

The same far-away thing should sit at the same place in both pictures. It does not: on 2026-12-09 the left picture
showed everything 31 px further left than the right one (the app takes that out: the robot's own cx values say 32)
and 9.5 px lower (it does not: 1.5 degrees up and down between the eyes, which is hard to look at). This measures
both from a pair of pictures, with the robot looking at things far away (3 m or more), and prints what the robot's
own calibration says about it. Read only: the robot does not move.

    ~/.venvs/reachy-r2/bin/python robot/scripts/r2_stereo_check.py --host 192.168.0.71
    ~/.venvs/reachy-r2/bin/python robot/scripts/r2_stereo_check.py --left left.jpg --right right.jpg

Needs opencv in that environment (the reachy2-sdk brings it).
"""

import argparse
import math

import cv2
import numpy as np


def measure(left: np.ndarray, right: np.ndarray) -> dict:
    """Where the left picture shows things, compared with the right one: px to the right and down, and the roll."""
    grey = [cv2.cvtColor(p, cv2.COLOR_BGR2GRAY) if p.ndim == 3 else p for p in (left, right)]
    sift = cv2.SIFT_create(4000)
    (ka, da), (kb, db) = (sift.detectAndCompute(g, None) for g in grey)
    if da is None or db is None:
        return {"points": 0}
    pairs = [m for m in cv2.BFMatcher().knnMatch(da, db, k=2) if len(m) == 2]
    good = [a for a, b in pairs if a.distance < 0.7 * b.distance]
    at = np.array([ka[m.queryIdx].pt for m in good]).reshape(-1, 2)
    d = at - np.array([kb[m.trainIdx].pt for m in good]).reshape(-1, 2)
    keep = (np.abs(d[:, 0]) < 0.2 * left.shape[1]) & (np.abs(d[:, 1]) < 0.06 * left.shape[0])
    at, d = at[keep], d[keep]
    if len(d) < 20:
        return {"points": len(d)}
    # down = at the centre + a slope across the picture (a roll between the two) + a slope from top to bottom
    centre = np.array([left.shape[1] / 2, left.shape[0] / 2])
    fit = np.c_[np.ones(len(at)), at - centre]
    c = np.linalg.lstsq(fit, d[:, 1], rcond=None)[0]
    return {"points": len(d), "right_px": float(np.median(d[:, 0])), "down_px": float(c[0]),
            "roll_deg": math.degrees(math.atan(c[1])), "spread_px": float(np.std(d[:, 1] - fit @ c))}


def from_robot(host: str, pairs: int):
    from reachy2_sdk import ReachySDK
    from reachy2_sdk.media.camera import CameraView

    cam = ReachySDK(host=host).cameras.teleop
    for name, view in (("left", CameraView.LEFT), ("right", CameraView.RIGHT)):
        _h, _w, _model, _d, k, r, p = cam.get_parameters(view)
        r = np.array(r, dtype=float).reshape(3, 3)
        print(f"{name}: fx {float(np.array(k).reshape(3, 3)[0][0]):.1f}, cx {float(np.array(p).reshape(3, 4)[0][2]):.1f}, "
              f"cy {float(np.array(p).reshape(3, 4)[1][2]):.1f}; turned against the straightened view by "
              f"{math.degrees(math.atan2(r[2][1], r[2][2])):+.2f} deg up/down, "
              f"{math.degrees(math.asin(-r[2][0])):+.2f} deg left/right, {math.degrees(math.atan2(r[1][0], r[0][0])):+.2f} deg roll")
    for _ in range(pairs):
        yield cam.get_frame(CameraView.LEFT)[0], cam.get_frame(CameraView.RIGHT)[0]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", help="the Reachy 2's address")
    ap.add_argument("--left", help="a saved left picture, instead of --host")
    ap.add_argument("--right")
    ap.add_argument("--pairs", type=int, default=5, help="with --host: how many pairs of pictures")
    args = ap.parse_args()
    if not args.host and not (args.left and args.right):
        ap.error("--host, or --left and --right")
    got = from_robot(args.host, args.pairs) if args.host else [(cv2.imread(args.left), cv2.imread(args.right))]
    seen = []
    for left, right in got:
        m = measure(left, right)
        if m["points"] < 20:
            print(f"only {m['points']} things found in both pictures: more light, more to see?")
            continue
        seen.append(m)
        print(f"{m['points']} things in both: the left picture shows them {m['right_px']:+.1f} px to the right and "
              f"{m['down_px']:+.1f} px down, rolled by {m['roll_deg']:+.2f} deg (they scatter by {m['spread_px']:.1f} px)")
    if len(seen) > 1:
        print("in the middle: " + ", ".join(f"{key} {np.median([m[key] for m in seen]):+.2f}" for key in ("right_px", "down_px", "roll_deg")))


if __name__ == "__main__":
    main()
