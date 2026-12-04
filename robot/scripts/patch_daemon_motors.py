"""Homing offsets of OUR robot's motors: patch the Reachy Mini daemon's hardware_config.yaml (macOS desktop app).

Since the repair (2026-12-04) the arm of stewart_6 sits half a turn off: with Pollen's offset -1024 the motor reads
180 degrees wrong, is outside its angle limits and goes into "Overload Error" on wake-up. With +1024 it reads like
the others. Motors 3 and 4 are off by 35 and 17 degrees (set by eye with the motors on, see robot/README.md).
Writing the offset into the motor is not enough: at every start the daemon compares each motor with
reachy_mini/assets/config/hardware_config.yaml and writes the offset from there (reflash_motors_if_needed; no
option for another file, none to switch it off). So this script edits that file of the installed app, and the
daemon then writes the value into the motor itself at its next start.

ONLY for a robot whose arm is mounted that way: on any other Reachy it puts the motor 180 degrees off. Every Mac
that runs Reachy Mini Control with our robot needs it, otherwise its daemon sets the offset back. An app update
overwrites the file: the Reachy Meetings app puts the patch back before it opens Reachy Mini Control.

    python robot/scripts/patch_daemon_motors.py stewart_3=624 stewart_4=-830 stewart_6=1024
                                                         # patch and remember (start the daemon again)
    python robot/scripts/patch_daemon_motors.py          # what is remembered, once more
    python robot/scripts/patch_daemon_motors.py --revert # original file back and forget (after the arms
                                                         #   were put back the right way)
"""

import argparse
import json
import re
import shutil
from pathlib import Path

DEFAULT = Path.home() / ("Library/Application Support/com.pollen-robotics.reachy-mini/.venv/lib/python3.12/"
                         "site-packages/reachy_mini/assets/config/hardware_config.yaml")
REMEMBERED = Path.home() / ".config" / "reachy-meetings" / "motor_offsets.json"
MARK = "# reachy-meetings motor patch"
MOTORS = ("body_rotation", "stewart_1", "stewart_2", "stewart_3", "stewart_4", "stewart_5", "stewart_6",
          "right_antenna", "left_antenna")


def patched(text: str, offsets: dict) -> str:
    """The config with these offsets (motor name -> ticks, 4096 a turn). Only the offset lines change."""
    for motor, offset in offsets.items():
        if motor not in MOTORS:
            raise ValueError(f"unknown motor {motor!r}; one of {', '.join(MOTORS)}")
        if abs(int(offset)) > 1024:
            # 2026-12-04, stewart_5=1048: the motor kept the value but read 90 degrees off and ran into its end
            raise ValueError(f"offset {offset} of {motor}: the motors only take -1024 to 1024")
        # the motor's block: from "- name:" to its offset line, without running into the next motor
        block = re.compile(rf"(^  - {motor}:\n(?:(?!^  - ).*\n)*?^ +offset: )(-?\d+)[^\n]*$", re.M)
        text, n = block.subn(lambda m: f"{m[1]}{int(offset)}  {MARK} (was {m[2]})", text)
        if n != 1:
            raise ValueError(f"no offset of {motor} found: daemon version changed, patch by hand")
    return text


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("offsets", nargs="*", metavar="MOTOR=TICKS", help="e.g. stewart_6=1024; none: what is remembered")
    ap.add_argument("--file", type=Path, default=DEFAULT)
    ap.add_argument("--remembered", type=Path, default=REMEMBERED)
    ap.add_argument("--revert", action="store_true")
    args = ap.parse_args()
    f, orig = args.file, args.file.with_suffix(".yaml.orig")
    if args.revert:
        if orig.exists():
            shutil.copy(orig, f)
        args.remembered.unlink(missing_ok=True)
        print("restored", f, "and forgot the offsets; start the daemon again")
        return
    try:
        offsets = ({m: int(v) for m, v in (o.split("=") for o in args.offsets)} if args.offsets
                   else json.loads(args.remembered.read_text()))
    except (ValueError, OSError) as e:
        raise SystemExit(f"no offsets: give MOTOR=TICKS, e.g. stewart_6=1024 ({e})")
    src = f.read_text()
    if not orig.exists() or MARK not in src:
        # no copy yet, or an app update put a fresh file there: that is the original now
        shutil.copy(f, orig)
    try:
        src = patched(orig.read_text(), offsets)   # always from the original, so other values replace the old ones
    except ValueError as e:
        raise SystemExit(f"{f}: {e}")
    f.write_text(src)
    args.remembered.parent.mkdir(parents=True, exist_ok=True)
    args.remembered.write_text(json.dumps(offsets, indent=1))
    print(f"patched {f}: {offsets}; start the daemon again (it writes the offset into the motor)")


if __name__ == "__main__":
    main()
