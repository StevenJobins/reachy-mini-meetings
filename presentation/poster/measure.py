"""The poster's headset measurements, over adb (standard library only; see MEASUREMENTS.md for the whole day).

    python3 presentation/poster/measure.py status                 # headset connected? which plots are still fake?
    python3 presentation/poster/measure.py sweep                  # head sweep -> data/sweep.csv, data/sweep.poses.csv
    python3 presentation/poster/measure.py latency "ETH Wi-Fi"    # flash test -> a row in data/latency_networks.csv
    python3 presentation/poster/measure.py screenshot headset-view   # -> img/shots/headset-view.png

adb: $ADB, else the one in PATH, else Unity's (xr-client/unity/README.md).
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
DATA = HERE / "data"
PKG = "ch.ethz.reachymeetings"
ACTIVITY = f"{PKG}/com.unity3d.player.UnityPlayerGameActivity"
UNITY_ADB = "/Applications/Unity/Hub/Editor/6000.6.7f1/PlaybackEngines/AndroidPlayer/SDK/platform-tools/adb"
FILES = f"/sdcard/Android/data/{PKG}/files"
FLASH = re.compile(r"\[flash\] median (\d+) p10 (\d+) p90 (\d+) min (\d+) max (\d+) n (\d+) cells (\d+) sync ±(\d+)")
PLOTS = {"sweep.csv": "head sweep (section 4)", "sweep.poses.csv": "head sweep (section 4)",
         "latency_networks.csv": "latency per network (section 3)", "ablation.csv": "cue ablation (section 5)",
}   # distance.csv (captions vs distance): measurement D, skipped for now


def adb_path() -> str:
    for c in (os.environ.get("ADB"), shutil.which("adb"), UNITY_ADB):
        if c and Path(c).exists():
            return c
    sys.exit("adb not found: set ADB=/path/to/adb")


ADB = adb_path()


def adb(*args: str, check: bool = True, capture: bool = True) -> str:
    r = subprocess.run([ADB, *args], capture_output=capture, text=True)
    if check and r.returncode != 0:
        sys.exit(f"adb {' '.join(args)} failed: {(r.stderr or r.stdout).strip()}")
    return (r.stdout or "").strip()


def need_device() -> None:
    devices = [l.split()[0] for l in adb("devices").splitlines()[1:] if l.strip().endswith("device")]
    if not devices:
        sys.exit("No headset on adb. USB cable, or Wireless debugging: adb pair / adb connect (xr-client/unity/README.md).")
    if len(devices) > 1 and not os.environ.get("ANDROID_SERIAL"):
        sys.exit(f"More than one device {devices}: set ANDROID_SERIAL to one of them.")


def status(_args) -> None:
    devices = adb("devices", check=False)
    print("adb:", ADB)
    print(devices or "(no devices)")
    running = adb("shell", "pidof", PKG, check=False) if "\tdevice" in devices else ""
    print("app running:", "yes" if running else "no")
    print("\nposter data (presentation/poster/data):")
    for name, plot in PLOTS.items():
        p = DATA / name
        print(f"  {'OK  ' if p.exists() else 'FAKE'}  {name:22s} {plot}")


def sweep(args) -> None:
    need_device()
    adb("shell", "rm", "-f", f"{FILES}/sweep.csv", f"{FILES}/sweep.poses.csv", check=False)
    print("Starting the app with the sweep. Wear the headset (eyes closed is fine), keep it still; Reachy turns ±30°.")
    adb("shell", "am", "start", "-S", "-n", ACTIVITY, "-e", "sweep", "1")
    t0 = time.time()
    while time.time() - t0 < args.timeout:
        if adb("shell", "ls", f"{FILES}/sweep.poses.csv", check=False).endswith("sweep.poses.csv"):
            break
        print(f"\r  waiting {time.time() - t0:4.0f} s (connect, wake up, 24 s sweep) ...", end="", flush=True)
        time.sleep(2)
    else:
        sys.exit(f"\nNo sweep.csv after {args.timeout} s. Is Reachy awake and following? Is the headset worn? "
                 f"`adb logcat -s Unity | grep -E 'view|control'` shows what the app does.")
    time.sleep(1)
    DATA.mkdir(exist_ok=True)
    for name in ("sweep.csv", "sweep.poses.csv"):
        adb("pull", f"{FILES}/{name}", str(DATA / name))
    rows = list(csv.DictReader(open(DATA / "sweep.csv")))
    err = [abs(float(r["shown_yaw"]) - float(r["raw_yaw"])) for r in rows]
    yaw = [float(r["raw_yaw"]) for r in rows]
    print(f"\nPulled: {len(rows)} frames, robot yaw {min(yaw):+.0f}° .. {max(yaw):+.0f}°, "
          f"window vs measured pose: mean {sum(err) / len(err):.2f}°, max {max(err):.2f}°")
    if max(yaw) - min(yaw) < 30:
        print("  WARNING: the robot hardly turned. Was it awake and following? Run again.")


def latency(args) -> None:
    need_device()
    if not adb("shell", "pidof", PKG, check=False):
        sys.exit("The app is not running on the headset. Start it, connect to Reachy, then run this again.")
    print(f"Network: {args.network}. Needed: flash_clock.py on the robot laptop, its screen in Reachy's view, "
          f"Reachy still, the app showing video.\nReading [flash] lines for {args.minutes:g} min (Ctrl+C ends early) ...")
    adb("logcat", "-c", check=False)
    proc = subprocess.Popen([ADB, "logcat", "-s", "Unity"], stdout=subprocess.PIPE, text=True)
    last, t0, hinted = None, time.time(), False
    try:
        while time.time() - t0 < args.minutes * 60:
            line = proc.stdout.readline()
            if not line:
                break
            m = FLASH.search(line)
            if m:
                last = dict(zip(("median", "p10", "p90", "min", "max", "n", "cells", "sync"), map(int, m.groups())))
                print(f"  {time.time() - t0:4.0f} s  median {last['median']} ms  p10-p90 {last['p10']}-{last['p90']}  "
                      f"n {last['n']}  cells {last['cells']}  sync ±{last['sync']} ms", flush=True)
            elif last is None and not hinted and time.time() - t0 > 45:
                hinted = True
                print("  no [flash] line after 45 s: is flash_clock.py running and its screen in the camera's view?", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        proc.terminate()
    if last is None:
        sys.exit("No measurement: nothing written.")
    if last["n"] < 100:
        print(f"  WARNING: only {last['n']} flips in the window (want 120): run longer for a full minute of samples.")
    DATA.mkdir(exist_ok=True)
    out = DATA / "latency_networks.csv"
    rows = [r for r in csv.DictReader(open(out))] if out.exists() else []
    rows = [r for r in rows if r["network"] != args.network] + [
        {"network": args.network, **{k: last[k] for k in ("median", "p10", "p90", "min", "max", "n")}}]
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, ["network", "median", "p10", "p90", "min", "max", "n"])
        w.writeheader(); w.writerows(rows)
    print(f"Written to {out}: {args.network}: median {last['median']} ms (p10 {last['p10']}, p90 {last['p90']}, n {last['n']})")


def screenshot(args) -> None:
    need_device()
    out = HERE / "img" / "shots" / f"{args.name}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    data = subprocess.run([ADB, "exec-out", "screencap", "-p"], capture_output=True).stdout
    if len(data) < 10_000:
        sys.exit("screencap returned (almost) nothing. Alternative: the headset's own screenshot, or "
                 "`adb shell screenrecord` (xr-client/unity/README.md, Filming) and a frame from it.")
    out.write_bytes(data)
    print(f"Saved {out} ({len(data) // 1024} KB). Check that no face of a non-consenting person is in it.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status").set_defaults(fn=status)
    p = sub.add_parser("sweep"); p.add_argument("--timeout", type=float, default=120); p.set_defaults(fn=sweep)
    p = sub.add_parser("latency"); p.add_argument("network"); p.add_argument("--minutes", type=float, default=2.5)
    p.set_defaults(fn=latency)
    p = sub.add_parser("screenshot"); p.add_argument("name"); p.set_defaults(fn=screenshot)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
