# robot – Reachy Mini Lite side

Python package `reachy_meetings_robot`. Turns the Reachy Mini Lite into the remote user's physical avatar:

- **Head mirroring**: the headset pose drives the robot head, and the body turns along when needed.
- **Gestures**: nod, shake, tilt, antenna emotions. They are layered *on top of* the mirroring.
- **Camera**: frames are stamped with the head pose, which the xr-client needs for reprojection.
- **Microphone + DoA** (direction of arrival): audio goes to the backend for speech-to-text and translation. The speaker direction is used for the speech bubbles.
- **Speaker**: plays the remote user's translated speech, and the antennas move while it talks.
- **Bridge**: a WebSocket server that the xr-client and the backend connect to.

## Setup (macOS, Lite over USB)

Follows the [Pollen install guide](https://huggingface.co/docs/reachy_mini/main/SDK/installation). It uses Python 3.10–3.12 and `uv`, not conda base.

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh      # once
cd robot
uv venv --python 3.12 && source .venv/bin/activate
uv pip install -e ".[dev]"            # installs reachy-mini + this package
uv pip install "reachy-mini[mujoco]"  # optional: simulation
```

## Run

```bash
# Terminal 1 – daemon (talks to the robot over USB, serves http://localhost:8000)
reachy-mini-daemon            # real robot
reachy-mini-daemon --sim      # simulation, no robot needed

# Terminal 2
python scripts/check_connection.py     # smoke test: wake up, nod, antennas, sleep
python scripts/demo_gestures.py        # every gesture once
python scripts/axis_check.py           # real robot: do yaw/pitch/roll go the documented way?
reachy-meetings --no-media             # avatar: motion + bridge on ws://0.0.0.0:8765

# Terminal 3 – fake headset until the xr-client exists
python scripts/mock_headset.py
```

Tests, without robot or daemon: `pytest -q`

## Camera calibration (`scripts/calibrate_camera.py`)

Calibrates exactly the stream the headset sees, for the VR video sphere and the face directions:

1. Wake Reachy up on the page in a desktop browser; open *Settings → Checkerboard* on a tablet or second screen.
2. Hold the board in front of Reachy at many angles and distances, also in the corners and at the edges of the picture, and press *Capture calibration frame* (or *Auto-capture every 2 s*). 30-40 frames with the whole board visible.
3. `pip install opencv-python numpy`, then `python scripts/calibrate_camera.py ~/Downloads/reachy-calib-*.png`
4. It writes `xr-client/pages/camera.json` and warns about too few frames or uncovered regions. Commit it; the page uses it automatically.

Why 30+ frames: simulated with this lens, the corner fit is ~0.2 px either way, but the error over the whole picture was 6-21 px with 16 frames and ~2.6 px with 30-40 well spread frames.

## Layout

```
src/reachy_meetings_robot/
├── main.py              Avatar (wires everything) + CLI + ReachyMiniApp for the dashboard
├── default_config.yaml  all tunables (rates, smoothing, limits, ports); override with --config
├── config.py            YAML -> dataclasses
├── connection.py        connect / wake_up / goto_sleep
├── safety.py            clamp to limits, body follow
├── state.py             shared RobotState (what was commanded, speaking, DoA …)
├── motion/
│   ├── controller.py    THE control loop: the only place that calls set_target()
│   ├── head_mirror.py   headset pose -> smoothed head target
│   └── gestures.py      gesture library (offset functions) + player
├── media/
│   ├── camera.py        pose-stamped frames
│   ├── audio_in.py      mic chunks + DoA
│   └── audio_out.py     TTS playback queue
└── bridge/
    ├── protocol.py      JSON messages (keep in sync with xr-client / backend)
    └── server.py        WebSocket server
scripts/                 check_connection, demo_gestures, mock_headset, fake_camera (video stand-in), flash_clock (latency),
                         gateway (the one door from the headset to this laptop: daemon, video signalling, backend;
                         token per headset)
tests/                   pure-logic tests
```

## Design rules

1. **Only `MotionController` moves the robot.** Everything else sends it intents (a head pose or a gesture). Otherwise the `set_target` / `goto_target` calls fight each other.
2. **Gestures are offsets, not poses.** A gesture is `f(s) -> (roll, pitch, yaw, antL, antR)` in degrees, with `s ∈ [0, 1]`. It starts and ends at 0. To add one, write the function and register it in `GESTURES`.
3. **Report what was commanded.** `RobotState` holds the head pose after clamping. The headset reprojects against exactly that.
4. **Units:** everything internal is in degrees and mm. Conversion to the SDK (4×4 pose matrix, radians) happens only in `controller.tick()`.

## SDK facts used (reachy-mini 1.11, checked against the source)

- `set_target(head=4x4, antennas=[right, left] rad, body_yaw=rad)`. **The antenna order is right, left.**
- `create_head_pose(x, y, z, roll, pitch, yaw, mm=False, degrees=True)`
- Limits: head pitch/roll ±40°, head yaw ±180°, body yaw ±160°, max 65° between head and body yaw
- Audio: float32, 16 kHz. `push_audio_sample` is non-blocking. `get_DoA()` returns `(rad, speech)`, where 0 = left, π/2 = front, π = right.
- `media.get_frame()` returns a (H, W, 3) uint8 array, and `media.get_frame_jpeg()` exists too.

## Sharper video: `scripts/patch_daemon_video.py`

The daemon gives the camera (1080p60) to webrtcsink without settings: start 2 Mbit/s, max 8, and below 2 Mbit/s webrtcsink scales the picture down to 720p/360p, which looked washed out in the headset. There is no daemon option, so the script patches `media_server.py` of the installed desktop app (backup `media_server.py.orig`): bitrate 3–15 Mbit/s (start 6). `--fps 30` adds a `videorate` to 30 fps in the WebRTC branch, but **don't use it**: with it, every headset session hung "stuck mid-negotiation" (daemon log: `signaling_state have-local-offer`, ICE `new`) about a minute after connecting, 4 times in 6 minutes, none with the bitrate-only patch. Why it was tried: with full 1080p60 arriving, VR dropped to ~19 fps (debug panel: video rx 60 fps, tex 19 fps, send 19 Hz); the page now limits the texture uploads to 30/s instead (`videosource.js`). The script always starts from the backup, so running it again with other options replaces the old patch. `--h264` also forces H264 (Apple hardware encoder `vtenc_h264_hw` is available; VP8 runs in software at its fastest/lowest setting). `--revert` restores the original. Restart the daemon afterwards (quit and reopen Reachy Mini Control); run it again after an app update. Check the result in the VR debug panel (incoming resolution, fps, bitrate, codec).

**Not after the 1.14 update yet (2026-11-06):** the update replaced `media_server.py` and dropped the patch, but `media_server.py.orig` is still the 1.11 file from 2026-10-16. The script starts from that backup, so as it is it would put the 1.11 media server into the 1.14 daemon. Delete the old backup first, or fix the script to notice a stale one. Unpatched 1.14 gives the headset 1080p60 VP8 at ~8.5 Mbit/s.

## Our robot's motors 3, 4 and 6: `scripts/patch_daemon_motors.py`

Since the repair of 2026-12-04 the arm of `stewart_6` (ID 16) sits half a turn off. With Pollen's homing offset −1024 the motor reads 180° wrong (−209° with the head held level, where the other five read ±30…50°), is outside its angle limits [1138, 2594] and went into `Overload Error` three seconds after wake-up, together with the left antenna; the head hung to one side. With +1024 it reads −22…−26° with the head held level and motor 2 next to it −26…−29° (measured 2026-12-04 after the patch, motors off).

Writing +1024 into the motor does not last: at every start the daemon runs `reflash_motors_if_needed`, which compares each motor with `reachy_mini/assets/config/hardware_config.yaml` of the installed app and writes the offset from there (the path is fixed, `--hardware-config-filepath` only sets PID gains, and there is no switch). So the script changes that one line of the file (backup `hardware_config.yaml.orig`), and the daemon writes the offset into the motor at its next start:

Motors 3 and 4 are off too, by less: with Pollen's offsets and the head held level and centred by hand, `stewart_3` read 28° more than `stewart_1` and `stewart_4` 13° less than `stewart_2` (three readings of 3 s: +27.6/+28.3/+28.3 and −14.0/−12.8/−12.3; a level head gives the same angle on 1, 3, 5 and on 2, 4, 6). The daemon then takes a head that is tilted back about 20° for level, and motors 3 and 4 run into the end of their travel before pitch −35 (stopped at 6° off their targets, 2026-12-04). Offsets 704 (1024 − 320 ticks) and −876 (−1024 + 148) bring them to within 2…3° of motors 1 and 2, which is as good as a hand holds a head. Then set by eye with the motors on (`limit_check.py --jog`): the pose that looks straight read roll +0.5°, yaw +0.5°, pitch +6.5°, and the head reached its end at pitch −27.6 instead of −35. The offsets that make that pose neutral, with motors 1, 2 and 6 left alone, are 624, −830 and 1048 for motors 3, 4 and 5 (−35°, +17° and +2° against Pollen's); with them the end that was reached lies at pitch −37. **1048 does not work: an offset must lie within −1024…1024.** The motor stored it, read 90° off and drove its arm into the end on wake-up, the head hung far to one side (the script now refuses such a value). Motor 5 therefore stays at Pollen's 1024, and the straight pose reads roll +0.8°, pitch +0.7°, yaw −1.2°. Reachy Mini Control had rewritten the offsets of motors 3 to 6 at its first start after the repair, so the repair's own values are lost (not in the log).

```bash
python scripts/patch_daemon_motors.py stewart_3=624 stewart_4=-830 stewart_6=1024   # once on every Mac that runs Reachy Mini Control with our robot
python scripts/patch_daemon_motors.py --revert         # after the arm is mounted the right way round again
```

It remembers the value in `~/.config/reachy-meetings/motor_offsets.json`. An update of Reachy Mini Control replaces the file; the Mac app puts the patch back before it opens Reachy Mini Control (`Supervisor.fix_motors`) and says *Do not wake Reachy up yet* when a daemon is already running without it. **Only for our robot:** on a Reachy with the arm mounted as Pollen does, it puts motor 6 half a turn off. A Mac without the patch sets the motor back to −1024 as soon as its Reachy Mini Control starts.

`scripts/limit_check.py` drives slowly to every limit our code can command (headset app: pitch −35/+20, roll ±15, head yaw ±100 with the body at ±40, antennas ±40; `--bridge` adds the Python bridge's yaw ±180, body ±160, z ±20 mm), one step at a time, and stops on Ctrl+C or when a head motor is more than 5° from where it was sent (the head's pose is no measure for that: one degree at the motors is about three degrees of head yaw). `--head-only` holds the body and the antennas where they are (both are broken on our robot) and raises the head itself instead of the daemon's wake-up. `--jog` runs no steps: it goes to neutral and the arrow keys (pitch, yaw) and `a`/`d` (roll) move the head half a degree per key press, to find the pose that looks straight on a robot whose motors read wrong.

## Our robot with a broken motor: the motors stay off (`~/.config/reachy-meetings/motors_off`)

Since 2026-12-04 motor 5 (`stewart_5`, ID 15) reports `Electrical Shock Error` in the second the motors are switched on and has no force. A wake-up then moves the head on five motors and drives it into the body. Until the motor is replaced the head rests (prop it up or let it lie) and only video, sound and the measured pose are used, e.g. for latency measurements.

Two things switch the motors on by themselves: **Reachy Mini Control**, at its start (motors on, then the wake-up move; closing its window also stops any daemon), and the **headset app**, when it starts to follow (`RobotControl.Wake`). So, on the Mac the robot is plugged into:

```bash
git fetch origin && git checkout motor-offset
# 1. our robot's motor offsets, or this Mac's daemon writes Pollen's back into the motors (Reachy Mini Control closed)
python robot/scripts/patch_daemon_motors.py stewart_3=624 stewart_4=-830 stewart_6=1024
# 2. the switch: while this file exists the motors stay off
touch ~/.config/reachy-meetings/motors_off
# 3. the Mac app FROM THIS CHECKOUT (the thin shell, laptop-app/build_app.sh; an installed standalone app has the old
#    code until a release). Reachy Mini Control stays closed, also afterwards.
```

With the file there, the Mac app does not open Reachy Mini Control: it starts Pollen's daemon itself, asleep (`reachy_mini.daemon.app.main --no-wake-up-on-start --no-goto-sleep-on-stop` with the Python of Reachy Mini Control, log `~/Library/Logs/reachy-meetings/daemon.log`), stops it when the app quits, and says in its window that the motors are kept off. The gateway answers a headset's `POST /api/motors/set_mode/enabled`, `/api/move/…` (wake-up, sleep, goto) and `/api/daemon/…` (restart) itself with `200` and does not pass them on; everything else passes, also the head targets, which motors that are off do not follow. The file is read at every request, no restart needed.

Check before the headset connects: `curl http://127.0.0.1:8000/api/motors/status` must say `{"mode":"disabled"}`. To switch the motors off by hand: `curl -X POST http://127.0.0.1:8000/api/motors/set_mode/disabled` (the head drops: hold it).

The daemon without the Mac app, by hand:

```bash
"$HOME/Library/Application Support/com.pollen-robotics.reachy-mini/.venv/bin/python" -m reachy_mini.daemon.app.main \
    --no-wake-up-on-start --no-goto-sleep-on-stop
```

It needs the robot's power supply, not only USB (`No motors detected` otherwise), although the motors stay off. Not covered: anything on the Mac itself that talks to the daemon on port 8000 directly (Reachy Mini Control, `axis_check.py`, `limit_check.py`, the Python bridge) goes past the gateway.

**When the motor is replaced:** `rm ~/.config/reachy-meetings/motors_off`, and once the arms are remounted on their marks `python robot/scripts/patch_daemon_motors.py --revert`.

## Fake camera for headset tests: `scripts/fake_camera.py`

Stand-in for the daemon's video when no robot is at hand: a 1080p60 test pattern through `webrtcsink` with the same signalling (`ws://<laptop>:8443`, producer `reachymini`, VP8), so the Unity app (`xr-client/unity`) connects to it exactly as to the daemon. Each frame carries the Mac's clock as a black/white strip along the top edge, and `ws://<laptop>:8444` answers with the same clock, so the headset measures the video latency itself (`VideoLatency.cs`). Run it with the Reachy Mini Control app's Python, which has GStreamer:

```bash
"$HOME/Library/Application Support/com.pollen-robotics.reachy-mini/.venv/bin/python" robot/scripts/fake_camera.py
```

H264 does not work from a Mac: `webrtcsink`'s codec discovery fails with Apple's `vtenc_h264` (`not-negotiated`, every profile tried, GStreamer 1.28.8, 2026-10-28). The daemon uses the same `webrtcsink`, so `patch_daemon_video.py --h264` most likely hits the same error; check the daemon log before relying on it.

## Real camera latency: `scripts/flash_clock.py`

Opens `flash_clock.html`, a page that flips black/white once per second on exact clock ticks, and answers on `ws://<laptop>:8444` with the Mac's clock. Point Reachy at the screen and keep it still; the Unity app shows `flash latency` by itself. Method and results: [docs/measurements/latency.md](../docs/measurements/latency.md). Same Python as `fake_camera.py`.

## Camera calibration with the real camera: `scripts/calibrate_camera_apriltag.py`

`xr-client/pages/camera.json` (loaded by the page, "Camera model: Auto") comes from this measurement, 2026-10-08: the real Reachy camera at the stream resolution 1920x1080 (read next to the daemon, AVFoundation), 6x6 AprilTag grid (tag36h11), 24 views, RMS 2.3 px.

| | measured | before |
|---|---|---|
| field of view (camera.js, edges incl. distortion) | **88.9° × 57.5°** | estimate 54° vertical; Pollen factory ~82° × 61° |
| fx / fy | 992 / 993 px (square pixels) | factory × crop 1.115: 1116 |
| principal point | 946, 549 (14 px left, 8 px below centre) | |
| distortion | k1 −0.050, k2 0.084, k3 −0.048: small in the 1080p crop | |

Model: the standard 5 coefficients, padded to camera.js's 12; the rational model fitted no better (same RMS), so more terms would only extrapolate at the edges. camera.js reproduces cv2.projectPoints with these values to 0.001 px (checked).

Traps the script handles: OpenCV returns the AprilTag corners in a different order than the printed grid (first run 133 px error); the stated gap/tag ratio 2.49/8.3 = 0.30 left ~10 px error in every view, the fit has its minimum at 0.57 (fx = fy there), and the FOV barely depends on it (56.8–57.4° vertical for 0.53–0.60). Rerun from saved images: `--from-images --out <dir> --camera-json xr-client/pages/camera.json`.

## Open TODOs

- [ ] **Verify the axis signs on the real robot** (roll/pitch/yaw, antennas), then fix the comment in `bridge/protocol.py`
- [ ] Video transport to the headset: the daemon's WebRTC stream or our own JPEG/H.264 over WebSocket, plus pose metadata (`media/camera.py`)
- [ ] Mic audio → backend (STT/translation): wire it up in `main.py`
- [ ] Measure latency: headset `t` vs. receive time, then add predictive filtering in `head_mirror.py`
- [ ] Glance at the speaker via DoA (optional, needs arbitration with mirroring)
- [ ] Tune gestures on the hardware (amplitudes, durations)


## `turn_to_speaker.py` – turn towards whoever is speaking

Uses the Direction of Arrival (DoA) of the Reachy Mini's ReSpeaker mic array (daemon endpoint `/api/state/doa`) to turn head and body towards the current speaker in one smooth motion.

- **Speaker tracking:** every speech reading updates the target; head and body turn together (max. 200°/s). Front/back cannot be distinguished by the mic array – a speaker behind the robot is reached by turning continuously.
- **"I want to speak" button:** press Enter in the terminal → Reachy turns to the centre of all speaker directions of the last 60 s (each 20° sector counts once, so everyone feels addressed), waves the right antenna and swings its body ±27° for 3 s.

```bash
# Reachy Mini Control App must be running (daemon on localhost:8000)
pip install reachy-mini numpy
python robot/turn_to_speaker.py   # Enter = I want to speak, Ctrl+C = stop
```
