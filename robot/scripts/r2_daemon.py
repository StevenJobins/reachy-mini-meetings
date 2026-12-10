"""Reachy 2 in place of the Reachy Mini: this program answers on 127.0.0.1:8000 like the Mini's daemon and passes
everything on to a Reachy 2 on the network (Pollen's reachy2-sdk, gRPC). Gateway, backend and headset app keep
talking to "the daemon"; only the head and the antennas of the Reachy 2 are ever used, never arms or mobile base.

    python robot/scripts/r2_daemon.py --host 192.168.1.42     # the robot's IP (its dashboard, Network), not .local
    python robot/scripts/r2_daemon.py --fake                  # no robot: a head that follows, to try the app

Needs its own environment (the SDK pins grpcio and numpy):  uv venv ~/.venvs/reachy-r2 --python 3.12 &&
uv pip install -p ~/.venvs/reachy-r2/bin/python reachy2-sdk aiohttp

What it answers (the part of the Mini daemon's API that app, backend and scripts use):

    GET  /api/daemon/status              {"state": "running" | "error", "error"}
    POST /api/daemon/restart             connect to the robot again
    POST /api/motors/set_mode/enabled    head motors on (stiff where it is)   .../disabled: off
    POST /api/move/play/wake_up          motors on, head to straight ahead    .../goto_sleep: head down, motors off
    POST /api/move/goto                  {"head_pose": {roll, pitch, yaw}, "duration"}   (axis_check.py)
    GET  /api/move/running               [] when no such move is running
    WS   /api/move/ws/set_target         {"target_head_pose": {roll, pitch, yaw}, "target_antennas": [right, left]} rad
    WS   /api/state/ws/full?frequency=60 {"control_mode", "head_pose", "body_yaw", "timestamp"}; GET /api/state/full
    GET  /api/state/doa                  always "no direction": the Reachy 2 has no microphone array

and, new for the Reachy 2:

    GET  /api/r2/camera                  the two head cameras as they are streamed: size, fx fy cx cy, baseline
    GET  /api/r2/camera.mjpg             the left camera as MJPEG, for the backend's face tracking (--vision-camera)

It also passes 127.0.0.1:8443 on to the robot's port 8443 (video signalling), so the gateway's /signalling route
works unchanged. The video itself goes straight from the robot to the headset: both must be on the same network.

Angles: the app's (degrees; yaw + = left, pitch + = down, roll + = right ear down) are those of the SDK, except
that the neck's pitch joint is at -10 when the head is level (PITCH_LEVEL). Targets are kept inside the neck's
range and never move faster than --max-speed, whatever arrives: this neck is much stronger than the Mini's.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import math
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timezone

log = logging.getLogger("r2")

PITCH_LEVEL = -10.0     # pitch joint with the head level (SDK: goto_posture default = [0, -10, 0])
TILT_MAX = 40.0         # the Orbita neck allows 45 degrees off its axis (roll and pitch together); 5 kept in reserve
YAW_MAX = 90.0          # mechanically free, but the cables are not: verify on the robot before raising
ANTENNA_MAX = 60.0
SLEEP_PITCH = 25.0      # app pitch of the sleep pose; the app takes more than 18 for "asleep"
MOVE_S = 2.0            # wake-up and sleep
LOOP_HZ = 100
STALE_S = 0.5           # no target for this long: the head stays where it was told last


def to_joint(roll: float, pitch: float, yaw: float, tilt_max: float = TILT_MAX, yaw_max: float = YAW_MAX):
    """App angles -> neck joints, inside the neck's range: roll and pitch together at most tilt_max off the axis
    (scaled down together, so the direction of the tilt is kept), yaw within +-yaw_max."""
    r, p = roll, pitch + PITCH_LEVEL
    tilt = math.hypot(r, p)
    if tilt > tilt_max:
        r, p = r * tilt_max / tilt, p * tilt_max / tilt
    return r, p, max(-yaw_max, min(yaw_max, yaw))


def from_joint(roll: float, pitch: float, yaw: float):
    return roll, pitch - PITCH_LEVEL, yaw


def approach(now: float, goal: float, step: float) -> float:
    return goal if abs(goal - now) <= step else now + math.copysign(step, goal - now)


class ClockMap:
    """Robot time (ns, its own clock) -> this Mac's Unix time. Every reading arrives a little late, never early:
    the smallest difference of the last minute is the offset, so the jitter of the network is not in the result."""

    def __init__(self, keep_s: float = 60.0) -> None:
        self.keep_s = keep_s
        self.seen: deque[tuple[float, float]] = deque()   # (local time, local - robot)

    def local(self, robot_ns: int, now: float) -> float:
        robot_s = robot_ns / 1e9
        self.seen.append((now, now - robot_s))
        while self.seen[0][0] < now - self.keep_s:
            self.seen.popleft()
        return robot_s + min(d for _, d in self.seen)


class FakeRobot:
    """Stands in for the Reachy 2 (--fake and the tests): joints that go where they are told, 30 ms late."""

    host = "fake"

    def __init__(self) -> None:
        self.on = False
        self.joints = [0.0, 15.0, 0.0]
        self.antennas = [0.0, 0.0]
        self.sent: list = []

    def connect(self) -> None: pass
    def connected(self) -> bool: return True
    def is_on(self) -> bool: return self.on
    def turn_on(self) -> None: self.on = True
    def turn_off(self) -> None: self.on = False
    def positions(self): return tuple(self.joints)
    def stamp_ns(self) -> int: return time.time_ns() - 30_000_000

    def send(self, joints, antennas) -> None:
        if self.on:
            self.joints, self.antennas = list(joints), list(antennas)
            self.sent.append(tuple(joints))

    def camera(self) -> dict:
        eye = {"fx": 420.0, "fy": 420.0, "cx": 480.0, "cy": 360.0}
        return {"width": 960, "height": 720, "left": eye, "right": dict(eye), "baseline_m": 0.065}

    def jpeg(self): return None


class Reachy2:
    """The few calls of reachy2-sdk that are used. Head only."""

    def __init__(self, host: str) -> None:
        self.host = host
        self.sdk = None

    def connect(self) -> None:
        from reachy2_sdk import ReachySDK

        if self.sdk is None:
            self.sdk = ReachySDK(host=self.host)
        elif not self.sdk.is_connected():
            self.sdk.connect()

    def connected(self) -> bool:
        return self.sdk is not None and self.sdk.is_connected() and self.sdk.head is not None

    @property
    def head(self):
        return self.sdk.head

    def is_on(self) -> bool: return bool(self.head.is_on())
    def turn_on(self) -> None: self.head.turn_on()
    def turn_off(self) -> None: self.head.turn_off()
    def positions(self): return tuple(self.head.get_current_positions())   # roll, pitch, yaw: joints, degrees
    def stamp_ns(self) -> int: return int(self.sdk.get_update_timestamp())

    def send(self, joints, antennas) -> None:
        neck = self.head.neck
        neck.roll.goal_position, neck.pitch.goal_position, neck.yaw.goal_position = (float(v) for v in joints)
        for antenna, deg in ((self.head.r_antenna, antennas[0]), (self.head.l_antenna, antennas[1])):
            if antenna is not None:
                antenna.goal_position = float(deg)
        self.head.send_goal_positions()

    def camera(self) -> dict:
        """The pictures as streamed are rectified: their model is P (pinhole, no distortion), per eye."""
        from reachy2_sdk.media.camera import CameraView

        cam = self.sdk.cameras.teleop
        out: dict = {}
        for name, view in (("left", CameraView.LEFT), ("right", CameraView.RIGHT)):
            height, width, _model, _d, _k, _r, p = cam.get_parameters(view)
            out.update(width=int(width), height=int(height))
            out[name] = {"fx": float(p[0][0]), "fy": float(p[1][1]), "cx": float(p[0][2]), "cy": float(p[1][2])}
            if name == "right" and p[0][0]:
                out["baseline_m"] = abs(float(p[0][3]) / float(p[0][0]))
        if not out.get("baseline_m"):
            out["baseline_m"] = 0.065   # the head's drawing; P of some robots has no translation
        return out

    def jpeg(self):
        from reachy2_sdk.media.camera import CameraView

        got = self.sdk.cameras.teleop.get_compressed_frame(CameraView.LEFT)
        return got[0] if got else None


class Head:
    """Where the head is told to be. One thread (run) owns the robot's motion; the web side only sets what is
    wanted. All angles in here are the app's."""

    def __init__(self, robot, max_speed: float = 200.0, yaw_max: float = YAW_MAX, antennas: bool = True,
                 clock=time.monotonic, smooth: float = 0.0) -> None:
        self.robot, self.max_speed, self.yaw_max, self.use_antennas, self.clock = robot, max_speed, yaw_max, antennas, clock
        self.smooth = smooth          # seconds; 0: straight to the target at max_speed
        self.speed = None             # with smooth: degrees a second, per joint
        self.lock = threading.Lock()
        self.target = None            # (roll, pitch, yaw) from the app, or None: hold
        self.target_at = 0.0
        self.antennas = (0.0, 0.0)    # right, left
        self.told = None              # joints last sent
        self.move = None              # {"id", "to" (joints), "from", "t0", "s", "then"}
        self.error = ""
        self.ok = False
        self.clockmap = ClockMap()

    # ---- wanted, from the web side
    def set_target(self, roll: float, pitch: float, yaw: float, antennas=(0.0, 0.0)) -> None:
        if not all(math.isfinite(v) for v in (roll, pitch, yaw, *antennas)):
            raise ValueError("angles must be finite numbers")
        with self.lock:
            self.target, self.target_at = (roll, pitch, yaw), self.clock()
            self.antennas = tuple(max(-ANTENNA_MAX, min(ANTENNA_MAX, a)) for a in antennas)

    def start_move(self, roll: float, pitch: float, yaw: float, seconds: float = MOVE_S, then: str = "") -> str:
        """A slow move to a pose (wake-up, sleep, goto); targets are ignored meanwhile, as the Mini's daemon does.
        then: "off" switches the motors off at the end."""
        with self.lock:
            self.move = {"id": str(uuid.uuid4()), "to": to_joint(roll, pitch, yaw, yaw_max=self.yaw_max), "from": None,
                         "t0": None, "s": max(0.3, float(seconds)), "then": then}
            self.target = None
            return self.move["id"]

    def running(self) -> list:
        with self.lock:
            return [{"uuid": self.move["id"]}] if self.move else []

    def motors(self, on: bool) -> None:
        with self.lock:
            self.target = None
            self.told = None          # starts again from where the head is
            if not on:
                self.move = None
        (self.robot.turn_on if on else self.robot.turn_off)()

    # ---- the motion thread
    def step(self, dt: float) -> None:
        """One tick: the next joints on the way to what is wanted, sent to the robot."""
        robot = self.robot
        if not robot.is_on():
            with self.lock:
                self.told, off_move = None, self.move
                if off_move and off_move["then"] == "off":
                    self.move = None                      # asked to sleep while already off: done
            if off_move and off_move["then"] != "off":
                robot.turn_on()                           # a move needs the motors (wake-up without set_mode first)
            return
        with self.lock:
            if self.told is None:
                self.told, self.speed = tuple(robot.positions()), None      # no jump: start from the measured pose
            move, now = self.move, self.clock()
            if move:
                if move["t0"] is None:
                    move["t0"], move["from"] = now, self.told
                k = min(1.0, (now - move["t0"]) / move["s"])
                ease = k * k * (3 - 2 * k)
                goal = tuple(a + ease * (b - a) for a, b in zip(move["from"], move["to"]))
                done = k >= 1.0
            else:
                done = False
                fresh = self.target is not None and now - self.target_at < STALE_S
                goal = to_joint(*self.target, yaw_max=self.yaw_max) if fresh else self.told
            step = self.max_speed * dt
            if self.smooth > 0 and not move:
                # a spring without overshoot towards the target: the head speeds up and slows down gently, and
                # trails a steady turn by 2 * smooth seconds
                w, speed = 1.0 / self.smooth, self.speed or (0.0,) * len(self.told)
                push = self.max_speed * w * dt            # full speed is reached in smooth seconds, not at once
                speed = tuple(max(-self.max_speed, min(self.max_speed, v + max(-push, min(push, (w * w * (b - a) - 2 * w * v) * dt))))
                              for a, b, v in zip(self.told, goal, speed))
                self.told, self.speed = tuple(a + v * dt for a, v in zip(self.told, speed)), speed
            else:
                self.told, self.speed = tuple(approach(a, b, step) for a, b in zip(self.told, goal)), None
            told, antennas = self.told, (self.antennas if self.use_antennas and not move else (0.0, 0.0))
            if move and done:
                self.move = None
        robot.send(told, antennas)
        if move and done and move["then"] == "off":
            robot.turn_off()
            with self.lock:
                self.told = None

    def run(self, stop: threading.Event) -> None:
        period, last = 1.0 / LOOP_HZ, self.clock()
        while not stop.is_set():
            try:
                if not self.robot.connected():
                    self.ok = False
                    self.robot.connect()
                    if not self.robot.connected():
                        raise ConnectionError(f"Reachy 2 at {self.robot.host} does not answer")
                    log.info("connected to the Reachy 2 at %s", self.robot.host)
                now = self.clock()
                self.step(min(0.05, now - last))
                last = now
                self.ok, self.error = True, ""
            except Exception as e:   # the SDK raises many kinds; none may end this thread
                if str(e) != self.error:
                    log.warning("robot: %s", e)
                self.ok, self.error = False, str(e) or type(e).__name__
                stop.wait(2.0)
                last = self.clock()
                continue
            stop.wait(max(0.0, period - (self.clock() - now)))

    # ---- measured
    def state(self) -> dict:
        robot = self.robot
        roll, pitch, yaw = from_joint(*robot.positions())
        stamp = self.clockmap.local(robot.stamp_ns(), time.time())
        return {"control_mode": "enabled" if robot.is_on() else "disabled",
                "head_pose": {"roll": math.radians(roll), "pitch": math.radians(pitch), "yaw": math.radians(yaw)},
                "body_yaw": 0.0, "antennas_position": None,
                "timestamp": datetime.fromtimestamp(stamp, timezone.utc).isoformat().replace("+00:00", "Z")}


# ---------------------------------------------------------------- web side
def make_app(head: Head):
    from aiohttp import WSMsgType, web

    def ok(data=None):
        return web.json_response({} if data is None else data)

    async def status(_):
        if head.ok:
            return ok({"state": "running", "error": None, "robot": "reachy2"})
        return ok({"state": "error" if head.error else "starting", "error": head.error or None, "robot": "reachy2"})

    async def restart(_):
        head.ok = False
        return ok()

    async def set_mode(request):
        mode = request.match_info["mode"]
        if mode not in ("enabled", "disabled"):
            raise web.HTTPNotFound()
        await asyncio.to_thread(head.motors, mode == "enabled")
        return ok({"status": f"motors {mode}"})

    async def play(request):
        name = request.match_info["name"]
        if name == "wake_up":
            return ok({"uuid": head.start_move(0, 0, 0)})
        if name == "goto_sleep":
            return ok({"uuid": head.start_move(0, SLEEP_PITCH, 0, then="off")})
        raise web.HTTPNotFound()

    async def goto(request):
        body = await request.json()
        pose = body.get("head_pose") or {}
        deg = [math.degrees(float(pose.get(k) or 0.0)) for k in ("roll", "pitch", "yaw")]
        return ok({"uuid": head.start_move(*deg, seconds=float(body.get("duration") or MOVE_S))})

    async def running(_):
        return ok(head.running())

    async def targets(request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        async for msg in ws:
            if msg.type != WSMsgType.TEXT:
                continue
            try:
                m = json.loads(msg.data)
                pose = m["target_head_pose"]
                ant = m.get("target_antennas") or [0.0, 0.0]
                head.set_target(*(math.degrees(float(pose[k])) for k in ("roll", "pitch", "yaw")),
                                antennas=(math.degrees(float(ant[0])), math.degrees(float(ant[1]))))
            except (ValueError, KeyError, TypeError, IndexError) as e:
                await ws.send_str(json.dumps({"status": "error", "detail": f"bad target: {e}"}))
        return ws

    def measured():
        return head.state() if head.ok else None

    async def state_ws(request):
        try:
            hz = max(1.0, min(100.0, float(request.query.get("frequency", 10))))
        except ValueError:
            hz = 10.0
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        gone = asyncio.ensure_future(ws.receive())   # the client sends nothing: this ends when it closes
        try:
            while not gone.done():
                s = measured()
                if s is not None:
                    await ws.send_str(json.dumps(s))
                await asyncio.sleep(1.0 / hz)
        except (ConnectionError, RuntimeError):
            pass
        finally:
            gone.cancel()
        return ws

    async def state_full(_):
        s = measured()
        if s is None:
            raise web.HTTPServiceUnavailable(text=head.error or "not connected")
        return ok(s)

    async def doa(_):
        return ok({"angle": None, "speech_detected": False})

    camera_cache: dict = {}

    async def camera(_):
        if not head.ok:
            raise web.HTTPServiceUnavailable(text=head.error or "not connected")
        if not camera_cache:
            camera_cache.update(await asyncio.to_thread(head.robot.camera))
        return ok(camera_cache)

    async def mjpeg(request):
        try:
            hz = max(1.0, min(30.0, float(request.query.get("fps", 20))))
        except ValueError:
            hz = 20.0
        resp = web.StreamResponse(headers={"Content-Type": "multipart/x-mixed-replace; boundary=frame",
                                           "Cache-Control": "no-store"})
        await resp.prepare(request)
        try:
            while True:
                t0 = time.monotonic()
                jpg = await asyncio.to_thread(head.robot.jpeg) if head.ok else None
                if jpg:
                    await resp.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                     + str(len(jpg)).encode() + b"\r\n\r\n" + jpg + b"\r\n")
                await asyncio.sleep(max(0.005, 1.0 / hz - (time.monotonic() - t0)))
        except (ConnectionError, RuntimeError):
            pass
        return resp

    app = web.Application()
    app.add_routes([
        web.get("/api/daemon/status", status), web.post("/api/daemon/restart", restart),
        web.post("/api/motors/set_mode/{mode}", set_mode), web.post("/api/move/play/{name}", play),
        web.post("/api/move/goto", goto), web.get("/api/move/running", running),
        web.get("/api/move/ws/set_target", targets), web.get("/api/state/ws/full", state_ws),
        web.get("/api/state/full", state_full), web.get("/api/state/doa", doa),
        web.get("/api/r2/camera", camera), web.get("/api/r2/camera.mjpg", mjpeg),
    ])
    return app


async def forward(listen_port: int, host: str, port: int):
    """127.0.0.1:listen_port -> host:port, bytes as they come (the robot's video signalling)."""

    async def pipe(reader, writer):
        try:
            while data := await reader.read(65536):
                writer.write(data)
                await writer.drain()
        except (ConnectionError, OSError):
            pass
        finally:
            writer.close()

    async def handle(reader, writer):
        try:
            up_r, up_w = await asyncio.wait_for(asyncio.open_connection(host, port), 5)
        except (OSError, asyncio.TimeoutError):
            writer.close()
            return
        await asyncio.gather(pipe(reader, up_w), pipe(up_r, writer))

    return await asyncio.start_server(handle, "127.0.0.1", listen_port)


async def serve(args, head: Head) -> None:
    from aiohttp import web

    runner = web.AppRunner(make_app(head))
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", args.port).start()
    log.info("answering like the Mini daemon on 127.0.0.1:%d", args.port)
    if not args.fake and args.signalling_port:
        await forward(args.signalling_port, args.host, 8443)
        log.info("video signalling: 127.0.0.1:%d -> %s:8443", args.signalling_port, args.host)
    await asyncio.Future()


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Reachy 2 behind the Mini daemon's API (see the top of the file)")
    ap.add_argument("--host", help="IP address of the Reachy 2")
    ap.add_argument("--fake", action="store_true", help="no robot: a stand-in head")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--signalling-port", type=int, default=8443, help="0: do not pass the video signalling on")
    ap.add_argument("--max-speed", type=float, default=200.0, help="degrees a second, per joint")
    ap.add_argument("--smooth", type=float, default=0.0,
                    help="seconds: the head follows its target softly, about this far behind twice over (0: off)")
    ap.add_argument("--yaw-max", type=float, default=YAW_MAX, help="how far the head may turn to each side, degrees")
    ap.add_argument("--no-antennas", action="store_true", help="leave the antennas alone")
    args = ap.parse_args(argv)
    if not args.fake and not args.host:
        ap.error("--host <IP of the Reachy 2> or --fake")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)

    head = Head(FakeRobot() if args.fake else Reachy2(args.host), args.max_speed, args.yaw_max, not args.no_antennas,
                smooth=args.smooth)
    stop = threading.Event()
    threading.Thread(target=head.run, args=(stop,), daemon=True).start()
    try:
        asyncio.run(serve(args, head))
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()   # the head stays where it is, motors as they were: nothing drops


if __name__ == "__main__":
    main()
