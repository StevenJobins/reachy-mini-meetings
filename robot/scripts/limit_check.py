"""Drive slowly to every limit our code can command, one at a time, to check a fresh motor calibration.

    python robot/scripts/limit_check.py              # daemon must run (Reachy Mini Control or reachy-mini-daemon)
    python robot/scripts/limit_check.py --dry-run    # only list the steps
    python robot/scripts/limit_check.py --only pitch,roll --speed 5
    python robot/scripts/limit_check.py --bridge     # also the wider limits of the Python bridge (config yaml)
    python robot/scripts/limit_check.py --head-only  # body and antennas broken: they are held where they are
    python robot/scripts/limit_check.py --head-only --jog --max-error 12   # no steps: move the head with the keys

Close the headset app first: nothing else may command the robot meanwhile.

Each step asks before it moves, goes from neutral to the limit at --speed, holds, and comes back.
STOP: Ctrl+C at any time. The robot stops where it is; then choose: back to neutral, motors off, or leave it.
It also stops by itself when a head motor is more than --max-error away from where it was sent for 0.5 s (a motor
that cannot reach its target; without --head-only also the body rotation or an antenna), and then asks the same
question.

Convention (create_head_pose, see axis_check.py), seen FROM BEHIND the robot:
    yaw + = looks to ITS left, pitch + = looks down, roll + = right ear down, antennas + = up
"""

import argparse
import http.client
import json
import math
import os
import re
import select
import shutil
import sys
import termios
import time
import tty
from urllib.parse import urlparse

# Headset app: xr-client/unity/Assets/Scripts/Pose/Pose.cs (HeadMirror, YawRange), Robot/RobotControl.cs,
# Pose/Gestures.cs. Same pitch/roll in xr-client/pages/pose.js and robot/.../default_config.yaml.
PITCH_UP, PITCH_DOWN, ROLL = 35, 20, 15
YAW = 100        # YawRange.MaxDeg: head yaw, body included
TWIST = 60       # RobotControl keeps the body within 60° of the head, so the body ends at 100 − 60 = 40
ANTENNA = 40     # NodShake.AntennaMax and the peak of thumbs up (thumbs down −38, hand raised ±35)
# Python bridge only: robot/src/reachy_meetings_robot/default_config.yaml (limits)
BRIDGE_TWIST, BRIDGE_YAW, BRIDGE_BODY, BRIDGE_Z_MM = 65, 180, 160, 20

# --jog: key -> axis, direction, lowest, highest
JOG = {"A": ("pitch", -1, -PITCH_UP, PITCH_DOWN), "B": ("pitch", 1, -PITCH_UP, PITCH_DOWN),
       "D": ("yaw", 1, -30, 30), "C": ("yaw", -1, -30, 30), "a": ("roll", -1, -ROLL, ROLL), "d": ("roll", 1, -ROLL, ROLL)}

AXES = ("roll", "pitch", "yaw", "body", "ant_r", "ant_l", "x", "y", "z")   # degrees; x, y, z in mm
HEAD = ("roll", "pitch", "yaw", "x", "y", "z")
HZ = 30


def steps(bridge: bool) -> list[tuple[str, str, dict]]:
    """(group, what to expect, pose). Axes not named are 0."""
    out = [
        ("pitch", f"pitch −{PITCH_UP}° → looks UP", dict(pitch=-PITCH_UP)),
        ("pitch", f"pitch +{PITCH_DOWN}° → looks DOWN", dict(pitch=PITCH_DOWN)),
        ("roll", f"roll +{ROLL}° → right ear down", dict(roll=ROLL)),
        ("roll", f"roll −{ROLL}° → left ear down", dict(roll=-ROLL)),
        ("twist", f"head yaw +{TWIST}°, body still → head to ITS LEFT", dict(yaw=TWIST)),
        ("twist", f"head yaw −{TWIST}°, body still → head to ITS RIGHT", dict(yaw=-TWIST)),
        ("yaw", f"head yaw +{YAW}°, body +{YAW - TWIST}° → both to ITS LEFT", dict(yaw=YAW, body=YAW - TWIST)),
        ("yaw", f"head yaw −{YAW}°, body −{YAW - TWIST}° → both to ITS RIGHT", dict(yaw=-YAW, body=-(YAW - TWIST))),
        ("antennas", f"both antennas +{ANTENNA}° → up", dict(ant_r=ANTENNA, ant_l=ANTENNA)),
        ("antennas", f"both antennas −{ANTENNA}° → down", dict(ant_r=-ANTENNA, ant_l=-ANTENNA)),
        ("antennas", f"right +{ANTENNA}°, left −{ANTENNA}°", dict(ant_r=ANTENNA, ant_l=-ANTENNA)),
        ("antennas", f"right −{ANTENNA}°, left +{ANTENNA}°", dict(ant_r=-ANTENNA, ant_l=ANTENNA)),
    ]
    # corners: everything the headset can ask for at once
    for yaw in (0, YAW, -YAW):
        body = math.copysign(YAW - TWIST, yaw) if yaw else 0
        for pitch in (-PITCH_UP, PITCH_DOWN):
            for roll in (ROLL, -ROLL):
                out.append(("corners", f"corner: yaw {yaw:+d}°, pitch {pitch:+d}°, roll {roll:+d}°",
                            dict(yaw=yaw, body=body, pitch=pitch, roll=roll)))
    if bridge:
        out += [
            ("bridge", f"head yaw +{BRIDGE_TWIST}°, body still", dict(yaw=BRIDGE_TWIST)),
            ("bridge", f"head yaw −{BRIDGE_TWIST}°, body still", dict(yaw=-BRIDGE_TWIST)),
            ("bridge", f"head up +{BRIDGE_Z_MM} mm", dict(z=BRIDGE_Z_MM)),
            ("bridge", f"head down −{BRIDGE_Z_MM} mm", dict(z=-BRIDGE_Z_MM)),
            ("bridge", f"body +{BRIDGE_BODY}°, head +{BRIDGE_YAW}° → faces BACKWARDS over its left. MIND THE CABLE",
             dict(yaw=BRIDGE_YAW, body=BRIDGE_BODY)),
            ("bridge", f"body −{BRIDGE_BODY}°, head −{BRIDGE_YAW}° → faces BACKWARDS over its right. MIND THE CABLE",
             dict(yaw=-BRIDGE_YAW, body=-BRIDGE_BODY)),
        ]
    return [(g, text, {a: float(p.get(a, 0)) for a in AXES}) for g, text, p in out]


class Stopped(Exception):
    pass


class Daemon:
    def __init__(self, url: str) -> None:
        self.hold = None   # --head-only: body and antennas stay at these angles, head yaw counts from this body angle
        u = urlparse(url)
        self.conn = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=3)

    def call(self, method: str, path: str, body: dict | None = None):
        data = json.dumps(body).encode() if body is not None else None
        for again in (True, False):
            try:
                self.conn.request(method, path, body=data, headers={"Content-Type": "application/json"})
                res = self.conn.getresponse()
                text = res.read()
                break
            except ConnectionError:   # the daemon closes a connection that was quiet for 5 s (waiting for Enter)
                self.conn.close()
                if not again:
                    raise
            except BaseException:   # also Ctrl+C in the middle of a request: the next call needs a fresh connection
                self.conn.close()
                raise
        if res.status >= 300:
            raise RuntimeError(f"{method} {path}: {res.status} {text[:200]!r}")
        return json.loads(text) if text else None

    def state(self) -> tuple[str, dict]:
        """Motor mode and the measured pose (same units as the commands), with the head motor furthest from its
        target ("motor", "motor_err" in degrees)."""
        s = self.call("GET", "/api/state/full?with_head_joints=true&with_target_head_joints=true")
        h, ant = s["head_pose"], s["antennas_position"]   # antennas: [right, left], like the command
        deg = math.degrees
        m = dict(roll=deg(h["roll"]), pitch=deg(h["pitch"]), yaw=deg(h["yaw"]), body=deg(s["body_yaw"]),
                 ant_r=deg(ant[0]), ant_l=deg(ant[1]), x=h["x"] * 1000, y=h["y"] * 1000, z=h["z"] * 1000)
        if self.hold:
            m["yaw"] = (m["yaw"] - self.hold["body"] + 180) % 360 - 180
        # joints: body rotation, then the six motors of the head
        m["motor_err"] = None   # a daemon that does not say where it sent the motors (the mockup)
        if s.get("target_head_joints"):
            off = [abs(deg(a - b)) for a, b in zip(s["head_joints"][1:], s["target_head_joints"][1:])]
            m["motor_err"] = max(off)
            m["motor"] = f"motor {off.index(m['motor_err']) + 1}"
        return s["control_mode"], m

    def send(self, p: dict) -> None:
        rad = math.radians
        if self.hold:
            p = p | self.hold | {"yaw": p["yaw"] + self.hold["body"]}
        r = self.call("POST", "/api/move/set_target", {
            "target_head_pose": {"x": p["x"] / 1000, "y": p["y"] / 1000, "z": p["z"] / 1000, "roll": rad(p["roll"]),
                                 "pitch": rad(p["pitch"]), "yaw": rad(p["yaw"])},
            "target_antennas": [rad(p["ant_r"]), rad(p["ant_l"])],
            "target_body_yaw": rad(p["body"]),
        })
        if r.get("status") != "ok":
            raise RuntimeError(f"daemon refused the target: {r} (is something else moving the robot?)")


def error(cmd: dict, meas: dict, axes=AXES) -> tuple[float, str]:
    """Largest distance between command and measurement (degrees; z in mm counts like degrees) and its axis."""
    worst, where = 0.0, ""
    for a in axes:
        e = abs(cmd[a] - meas[a])
        if a in ("yaw", "roll", "pitch"):
            e = min(e, 360 - e)   # ±180 is the same direction
        if e > worst:
            worst, where = e, a
    return worst, where


def line(cmd: dict, meas: dict, err: float, where: str) -> str:
    def f(p):
        return (f"r{p['roll']:+6.1f} p{p['pitch']:+6.1f} y{p['yaw']:+7.1f} b{p['body']:+7.1f} "
                f"a{p['ant_r']:+4.0f}/{p['ant_l']:+4.0f} z{p['z']:+4.0f}")
    text = f"  err {err:4.1f} {where:7s} | cmd {f(cmd)} | meas {f(meas)}"
    return "\r" + text[:shutil.get_terminal_size().columns - 1]   # a longer line would not be overwritten


class Runner:
    def __init__(self, daemon: Daemon, args) -> None:
        self.d, self.args = daemon, args
        self.cmd = dict.fromkeys(AXES, 0.0)
        self.bad_since = None
        # What stops the run: a head motor that is not where it was sent, and (not with --head-only) body and antennas.
        # Not the head's pose: one degree at the motors is about three degrees of head yaw.
        self.axes = () if args.head_only else ("body", "ant_r", "ant_l")

    def tick(self, pose: dict) -> None:
        """Send one target, read back, stop when the robot does not follow."""
        if self.d.hold:
            pose = pose | self.d.hold
        self.d.send(pose)
        self.cmd = pose
        _, meas = self.d.state()
        if meas["motor_err"] is None:
            err, where = error(pose, meas, HEAD + self.axes)
        else:
            err, where = max(error(pose, meas, self.axes), (meas["motor_err"], meas["motor"]))
        sys.stdout.write(line(pose, meas, err, where))
        sys.stdout.flush()
        now = time.monotonic()
        if err <= self.args.max_error:
            self.bad_since = None
        elif self.bad_since is None:
            self.bad_since = now
        elif now - self.bad_since > 0.5:
            raise Stopped(f"{where} is {err:.1f} off its target (limit {self.args.max_error})")

    def move(self, goal: dict, hold: float = 0.0) -> None:
        """Straight line from the last command to goal at the given speeds, then hold."""
        start = dict(self.cmd)
        speed = {a: self.args.speed for a in AXES} | dict.fromkeys(("ant_r", "ant_l"), self.args.antenna_speed) \
            | dict.fromkeys(("x", "y", "z"), self.args.z_speed)
        duration = max(abs(goal[a] - start[a]) / speed[a] for a in AXES if a not in (self.d.hold or ()))
        n = max(1, math.ceil((duration + hold) * HZ))
        t0 = time.monotonic()
        for i in range(1, n + 1):
            f = min(1.0, i / HZ / duration) if duration > 0 else 1.0
            self.tick({a: start[a] + f * (goal[a] - start[a]) for a in AXES})
            time.sleep(max(0.0, t0 + i / HZ - time.monotonic()))

    def freeze(self) -> None:
        """Stop pushing: make the measured pose the target (unless the measurement looks wrong)."""
        self.bad_since = None
        try:
            _, meas = self.d.state()
            if error(self.cmd, meas, HEAD if self.args.head_only else AXES)[0] < 3 * self.args.max_error:
                self.d.send(meas)
                self.cmd = meas
        except Exception as e:
            print(f"\n  could not freeze at the measured pose ({e}); the robot holds the last command")

    def stopped(self, why: str) -> bool:
        """After a stop. True: go on with the next step."""
        self.freeze()
        while True:
            print(f"\n  STOPPED: {why}")
            c = self.cmd
            print(f"  at roll {c['roll']:+.1f} pitch {c['pitch']:+.1f} yaw {c['yaw']:+.1f} body {c['body']:+.1f} "
                  f"antennas {c['ant_r']:+.0f}/{c['ant_l']:+.0f} z {c['z']:+.0f}")
            try:
                a = input("  [Enter] slowly back to neutral   [o] motors OFF (the head drops)   [q] leave it here: ")
            except (KeyboardInterrupt, EOFError):
                a = "q"
            a = a.strip().lower()
            if a == "o":
                self.d.call("POST", "/api/motors/set_mode/disabled")
                print("  motors off.")
                return False
            if a == "q":
                return False
            try:
                self.move(dict.fromkeys(AXES, 0.0))
                print()
                return True
            except KeyboardInterrupt:
                why = "Ctrl+C"
                self.freeze()
            except Stopped as e:
                why = str(e)
                self.freeze()

    def jog(self) -> None:
        """To neutral, then the keys move the head: to find the pose that looks straight on a robot whose motors
        read wrong. A key moves on from where the head is commanded, so it stops half a degree after the key."""
        fd = sys.stdin.fileno()
        saved = termios.tcgetattr(fd)
        try:
            print("Slowly to neutral…")
            try:
                self.move(dict.fromkeys(AXES, 0.0))
            except Stopped as e:
                self.freeze()
                print(f"\n  stopped: {e}; the keys go on from here")
            print("\n  ↑ ↓ looks up / down   ← → turns to ITS left / right   a d left / right ear down   "
                  "(hold a key to keep moving)\n  [Enter] done   [Ctrl+C] stop")
            goal = dict(self.cmd)
            tty.setcbreak(fd)
            while True:
                t0 = time.monotonic()
                if select.select([fd], [], [], 0)[0]:
                    keys = os.read(fd, 64).decode(errors="ignore")
                    if "\n" in keys or "\r" in keys:
                        break
                    for k in re.findall(r"\x1b[\[O][ABCD]|[ad]", keys):
                        axis, sign, low, high = JOG[k[-1]]
                        goal[axis] = min(high, max(low, self.cmd[axis] + sign * 0.5))
                step = self.args.speed / HZ
                try:
                    self.tick({a: self.cmd[a] + max(-step, min(step, goal[a] - self.cmd[a])) for a in AXES})
                except Stopped as e:
                    self.freeze()
                    goal = dict(self.cmd)
                    print(f"\n  stopped: {e}; the keys go on from here")
                time.sleep(max(0.0, t0 + 1 / HZ - time.monotonic()))
        except KeyboardInterrupt:
            pass
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, saved)
        c = self.cmd
        print(f"\n  commanded: roll {c['roll']:+.1f} pitch {c['pitch']:+.1f} yaw {c['yaw']:+.1f}")
        try:
            a = input("  [Enter] leave it standing   [o] motors OFF (hold the head first): ")
        except (KeyboardInterrupt, EOFError):
            a = ""
        if a.strip().lower() == "o":
            self.d.call("POST", "/api/motors/set_mode/disabled")
            print("  motors off.")

    def run(self, todo: list[tuple[str, str, dict]]) -> None:
        neutral = dict.fromkeys(AXES, 0.0)
        results = []
        try:
            print("Slowly to neutral…")
            self.move(neutral)
            print()
            for i, (_, text, pose) in enumerate(todo, 1):
                a = input(f"\n[{i}/{len(todo)}] {text}\n  [Enter] go   [s] skip   [q] quit: ").strip().lower()
                if a == "q":
                    break
                if a == "s":
                    results.append((text, "skipped"))
                    continue
                try:
                    self.move(pose, hold=self.args.hold)
                    self.move(neutral)
                    print()
                    results.append((text, "reached"))
                except (KeyboardInterrupt, Stopped) as e:
                    why = "Ctrl+C" if isinstance(e, KeyboardInterrupt) else str(e)
                    results.append((text, f"STOPPED ({why})"))
                    if not self.stopped(why):
                        break
        except (KeyboardInterrupt, EOFError):
            print("\nCtrl+C")
        except Stopped as e:
            self.stopped(str(e))
        print("\nResult:")
        for text, r in results:
            print(f"  {r:10s} {text}")
        for _, text, _ in todo[len(results):]:
            print(f"  {'not run':10s} {text}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--daemon", default="http://127.0.0.1:8000")
    ap.add_argument("--speed", type=float, default=8, help="head and body, deg/s (default 8; the headset moves up to 150)")
    ap.add_argument("--antenna-speed", type=float, default=15, help="deg/s")
    ap.add_argument("--z-speed", type=float, default=5, help="head up/down and sideways, mm/s")
    ap.add_argument("--hold", type=float, default=2, help="seconds at each limit")
    ap.add_argument("--max-error", type=float, default=5, help="stop when a motor is further from its target (deg)")
    ap.add_argument("--only", help="comma-separated groups: pitch,roll,twist,yaw,antennas,corners,bridge")
    ap.add_argument("--bridge", action="store_true", help="add the Python bridge's limits (yaw ±180, body ±160, z ±20 mm)")
    ap.add_argument("--head-only", action="store_true",
                    help="body and antennas broken: hold them where they are, skip the steps that need them, "
                         "and raise the head slowly instead of the daemon's wake-up (which moves them)")
    ap.add_argument("--jog", action="store_true",
                    help="no steps: go to neutral, then move the head with the arrow keys (pitch, yaw) and a/d (roll)")
    ap.add_argument("--dry-run", action="store_true", help="list the steps, do not connect")
    args = ap.parse_args()

    only = set(args.only.split(",")) if args.only else None
    todo = [s for s in steps(args.bridge or bool(only and "bridge" in only)) if not only or s[0] in only]
    if args.head_only:
        todo = [s for s in todo if not any(s[2][a] for a in AXES if a not in HEAD)]
    if not todo:
        sys.exit(f"no steps for --only {args.only}")
    if not args.jog:
        print(f"{len(todo)} steps at {args.speed:g}°/s:")
        for g, text, _ in todo:
            print(f"  {g:9s} {text}")
    if args.dry_run:
        return

    d = Daemon(args.daemon)
    try:
        mode, meas = d.state()
    except OSError as e:
        sys.exit(f"no daemon at {args.daemon} ({e}). Start Reachy Mini Control or `reachy-mini-daemon`.")
    print(f"\nDaemon {args.daemon}: motors {mode}; head roll {meas['roll']:+.1f} pitch {meas['pitch']:+.1f} "
          f"yaw {meas['yaw']:+.1f}, body {meas['body']:+.1f}, antennas {meas['ant_r']:+.0f}/{meas['ant_l']:+.0f}")
    if args.head_only:
        if mode != "enabled":
            input("Motors are off. [Enter] switch them on (the robot holds its pose; the head then rises slowly)   "
                  "[Ctrl+C] quit: ")
            d.call("POST", "/api/motors/set_mode/enabled")   # the daemon pins the targets to where the robot is
        d.hold = {a: meas[a] for a in ("body", "ant_r", "ant_l")}
        mode, meas = d.state()
        if mode != "enabled":
            sys.exit(f"motors are still {mode}")
    elif mode != "enabled" or meas["z"] < -25:   # asleep: the head sits 50 mm low
        input("The robot is asleep. [Enter] wake it up (it moves to its start pose)   [Ctrl+C] quit: ")
        if mode != "enabled":
            d.call("POST", "/api/motors/set_mode/enabled")   # the daemon pins the targets to where the robot is
        d.call("POST", "/api/move/play/wake_up")
        t0 = time.monotonic()
        while d.call("GET", "/api/move/running") or time.monotonic() - t0 < 1:
            if time.monotonic() - t0 > 15:
                sys.exit("wake-up did not finish")
            time.sleep(0.2)
        mode, meas = d.state()
        if mode != "enabled":
            sys.exit(f"motors are still {mode} after wake-up")
    input("Headset app closed, hand near the cable? Ctrl+C stops at any time. [Enter] start: ")
    r = Runner(d, args)
    r.cmd = meas   # start from where the robot is, no jump
    if args.jog:
        r.jog()
    else:
        r.run(todo)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nCtrl+C")
