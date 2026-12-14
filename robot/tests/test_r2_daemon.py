"""r2_daemon.py (the Reachy 2 behind the Mini daemon's API) with its stand-in robot: no robot, no SDK.   pytest -q"""

import asyncio
import importlib.util
import json
import math
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("r2_daemon", Path(__file__).parents[1] / "scripts" / "r2_daemon.py")
r2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r2)


class Clock:
    def __init__(self): self.t = 100.0
    def __call__(self): return self.t


def make(**kw):
    clock = Clock()
    robot = r2.FakeRobot()
    return r2.Head(robot, clock=clock, **kw), robot, clock


def run(head, clock, seconds, dt=0.01):
    for _ in range(round(seconds / dt)):
        clock.t += dt
        head.step(dt)


# ---------------------------------------------------------------- angles
def test_level_head_is_pitch_joint_minus_ten():
    assert r2.to_joint(0, 0, 0) == (0, -10, 0)
    assert r2.from_joint(0, -10, 0) == (0, 0, 0)
    assert r2.from_joint(*r2.to_joint(5, 12, -30)) == pytest.approx((5, 12, -30))


def test_targets_stay_inside_the_neck():
    roll, pitch, yaw = r2.to_joint(0, -35, 170)          # the app's look-up limit: joint -45, the edge of the cone
    assert math.hypot(roll, pitch) == pytest.approx(r2.TILT_MAX) and yaw == r2.YAW_MAX
    roll, pitch, _ = r2.to_joint(40, 50, 0)
    assert math.hypot(roll, pitch) == pytest.approx(r2.TILT_MAX)
    assert roll / pitch == pytest.approx(40 / 40)        # the direction of the tilt is kept
    assert r2.to_joint(0, 0, -170)[2] == -r2.YAW_MAX


# ---------------------------------------------------------------- motion
def test_nothing_is_sent_while_the_motors_are_off():
    head, robot, clock = make()
    head.set_target(0, 0, 30)
    run(head, clock, 0.5)
    assert robot.sent == [] and not robot.on


def test_wake_up_goes_slowly_to_straight_ahead_and_reports_the_move():
    head, robot, clock = make()
    head.motors(True)
    head.start_move(0, 0, 0)
    assert len(head.running()) == 1
    run(head, clock, 1.0)
    assert head.running() and -10 < robot.joints[1] < 15   # on the way
    run(head, clock, 1.2)
    assert head.running() == []
    assert robot.joints == pytest.approx([0, -10, 0])
    assert head.state()["control_mode"] == "enabled"
    assert math.degrees(head.state()["head_pose"]["pitch"]) == pytest.approx(0)


def test_wake_up_without_set_mode_switches_the_motors_on():
    head, robot, clock = make()
    head.start_move(0, 0, 0)
    run(head, clock, 2.5)
    assert robot.on and head.running() == []


def test_targets_are_ignored_during_a_move_and_followed_after():
    head, robot, clock = make()
    head.motors(True)
    head.start_move(0, 0, 0)
    head.set_target(0, 0, 40)
    run(head, clock, 2.2)
    assert robot.joints[2] == pytest.approx(0)
    head.set_target(0, 5, 20, antennas=(30, -30))
    run(head, clock, 0.5)
    assert robot.joints == pytest.approx([0, -5, 20]) and robot.antennas == [30, -30]


def test_a_jump_in_the_target_is_never_faster_than_max_speed():
    head, robot, clock = make(max_speed=100.0)
    head.motors(True)
    head.start_move(0, 0, 0)
    run(head, clock, 2.2)
    robot.sent.clear()
    for _ in range(50):                       # the app keeps sending the far target
        head.set_target(0, 0, 80)
        run(head, clock, 0.01)
    yaws = [j[2] for j in robot.sent]
    assert max(b - a for a, b in zip(yaws, yaws[1:])) <= 1.0 + 1e-9   # 100 deg/s at 100 Hz
    assert yaws[-1] == pytest.approx(50, abs=1.5)


def test_a_target_that_stops_coming_holds_the_head():
    head, robot, clock = make(max_speed=50.0)
    head.motors(True)
    head.start_move(0, 0, 0)
    run(head, clock, 2.2)
    head.set_target(0, 0, 80)
    run(head, clock, 0.1)
    run(head, clock, r2.STALE_S)              # nothing new: stale from here on
    yaw = robot.joints[2]
    run(head, clock, 1.0)
    assert robot.joints[2] == pytest.approx(yaw) and yaw < 80


def test_sleep_ends_head_down_with_motors_off():
    head, robot, clock = make()
    head.motors(True)
    head.start_move(0, 0, 0)
    run(head, clock, 2.2)
    head.start_move(0, r2.SLEEP_PITCH, 0, then="off")
    run(head, clock, 2.5)
    s = head.state()
    assert not robot.on and head.running() == [] and s["control_mode"] == "disabled"
    assert math.degrees(s["head_pose"]["pitch"]) > 18     # what the app takes for "asleep"


def test_motors_on_starts_from_where_the_head_is():
    head, robot, clock = make()
    robot.joints = [3.0, 12.0, -25.0]         # moved by hand while off
    head.motors(True)
    run(head, clock, 0.2)
    assert robot.sent and all(j == pytest.approx((3, 12, -25)) for j in robot.sent)


def test_bad_numbers_are_refused():
    head, _, _ = make()
    with pytest.raises(ValueError):
        head.set_target(0, float("nan"), 0)


def test_clock_map_takes_the_least_delayed_reading():
    m = r2.ClockMap()
    assert m.local(1_000_000_000, 501.05) == pytest.approx(501.05)   # robot clock 500 s behind, 50 ms on the way
    assert m.local(1_100_000_000, 501.11) == pytest.approx(501.11)   # 10 ms on the way: the better estimate
    assert m.local(1_200_000_000, 501.29) == pytest.approx(501.21)   # 90 ms late, but stamped when it was read


def test_state_has_what_the_app_reads():
    head, _, _ = make()
    s = head.state()
    assert set(s) >= {"control_mode", "head_pose", "body_yaw", "timestamp"}
    assert s["timestamp"].endswith("Z") and s["body_yaw"] == 0.0


# ---------------------------------------------------------------- web side
def test_the_web_side_answers_like_the_daemon():
    aiohttp = pytest.importorskip("aiohttp")
    from aiohttp.test_utils import TestClient, TestServer

    async def scenario():
        head, robot, clock = make()
        head.ok = True
        async with TestClient(TestServer(r2.make_app(head))) as c:
            assert (await (await c.get("/api/daemon/status")).json())["state"] == "running"
            assert (await (await c.get("/api/move/running")).text()).strip() == "[]"    # the app compares the text
            assert (await c.post("/api/motors/set_mode/enabled")).status == 200 and robot.on
            assert "uuid" in await (await c.post("/api/move/play/wake_up")).json()
            assert len(await (await c.get("/api/move/running")).json()) == 1
            run(head, clock, 2.2)
            ws = await c.ws_connect("/api/move/ws/set_target")
            await ws.send_str(json.dumps({"target_head_pose": {"roll": 0, "pitch": 0, "yaw": math.radians(10)},
                                          "target_antennas": [0, 0], "target_body_yaw": 0.3}))
            await ws.send_str("{\"nonsense\": 1}")
            assert "bad target" in (await ws.receive_str())
            run(head, clock, 0.3)
            assert robot.joints[2] == pytest.approx(10)
            state = await c.ws_connect("/api/state/ws/full?frequency=60&with_head_pose=true")
            s = json.loads(await state.receive_str())
            assert math.degrees(s["head_pose"]["yaw"]) == pytest.approx(10) and s["control_mode"] == "enabled"
            assert (await (await c.get("/api/state/doa")).json())["angle"] is None
            cam = await (await c.get("/api/r2/camera")).json()
            assert cam["width"] == 960 and cam["left"]["fx"] > 0 and cam["baseline_m"] == pytest.approx(0.065)
            assert (await c.post("/api/move/play/dance")).status == 404
            await ws.close(); await state.close()

    asyncio.run(scenario())


# ---------------------------------------------------------------- targets with the headset's time
def turn_in_bursts(timed: bool, gap: float = 0.2, speed: float = 10.0, seconds: float = 8.0):
    """A steady turn sent at 72 a second that the Wi-Fi hands over every `gap` seconds only: the head's path at the
    end, as steps relative to an even turn."""
    head, robot, clock = make(max_speed=400, smooth=0.06, smooth_timed=0.02)
    head.motors(True)
    run(head, clock, 0.1)
    told, queue, n = [], [], 0
    for k in range(round(seconds * 100)):
        while n < int(k * 0.01 * 72) + 1:                       # the headset sends every 1/72 s, on its own clock
            queue.append((5000.0 + n / 72, speed * n / 72))
            n += 1
        if k % round(gap * 100) == 0:
            for sent, yaw in queue:
                head.set_target(0, 0, yaw, sent=sent if timed else None)
            queue.clear()
        clock.t += 0.01
        head.step(0.01)
        told.append(head.told[2])
    late = told[len(told) * 5 // 8:]                              # once the delay has settled
    return [(b - a) / (speed * 0.01) for a, b in zip(late, late[1:])], head


def test_playout_evens_out_targets_that_arrive_in_bursts():
    steps, head = turn_in_bursts(timed=True)
    assert 0.9 < min(steps) and max(steps) < 1.1                  # within 10 % of an even turn
    assert 0.15 < head.playout.delay < 0.22                       # as long as the gaps need


def test_without_the_time_the_same_bursts_shake_the_head():
    steps, _ = turn_in_bursts(timed=False)                        # the way before: stops and jumps
    assert min(steps) < 0.5 and max(steps) > 1.4


def test_playout_bridges_a_gap_then_holds():
    p = r2.Playout(most=0.05, least=0.05, extrapolate=0.1)
    for i in range(10):                                    # 10 deg/s, then nothing more
        p.push(i * 0.1, 1000 + i * 0.1, (0, 0, i * 1.0))
    last = 1000 + 0.9
    assert p.at(last + 0.05)[2] == pytest.approx(9.0)                  # its own time
    assert p.at(last + 0.06)[2] == pytest.approx(9.1, abs=0.01)        # bridged on at the last speed ...
    assert p.at(last + 1.00)[2] == pytest.approx(10.0, abs=0.01)       # ... slowing down: at most speed x 0.1 on


def test_playout_forgets_a_clock_that_jumped():
    p = r2.Playout(most=0.05, least=0.05)
    p.push(10.0, 1000.0, (0, 0, 5.0))
    p.push(10.1, 1000.1, (0, 0, 6.0))
    p.push(3.0, 1000.2, (0, 0, -20.0))                     # another headset, another clock
    assert p.at(1000.4) == (0, 0, -20.0)


def test_targets_without_time_are_followed_as_they_arrive():
    head, robot, clock = make(max_speed=1000)
    head.motors(True)
    run(head, clock, 0.1)
    head.set_target(0, 0, 3)
    run(head, clock, 0.05)
    assert head.told[2] == pytest.approx(3)


def test_a_step_that_was_held_up_does_not_throw_the_head_past_the_target():
    head, robot, clock = make(smooth=0.02)
    head.motors(True)
    run(head, clock, 0.1)
    for i in range(60):                        # a turn of 40 degrees a second
        target = 0.4 * i
        head.set_target(0, 0, target)
        dt = 0.05 if i == 30 else 0.01         # one step came 50 ms late
        clock.t += dt
        head.step(dt)
        assert head.told[2] <= target + 0.05


def test_the_web_side_passes_the_time_on():
    head, robot, clock = make()

    async def go():
        from aiohttp.test_utils import TestClient, TestServer
        async with TestClient(TestServer(r2.make_app(head))) as client:
            ws = await client.ws_connect("/api/move/ws/set_target")
            await ws.send_str(json.dumps({"target_head_pose": {"roll": 0, "pitch": 0, "yaw": 0.1}, "t": 12.5}))
            await ws.close()
            await asyncio.sleep(0.05)
    asyncio.run(go())
    assert head.timed and head.playout.samples[-1][0] == 12.5
