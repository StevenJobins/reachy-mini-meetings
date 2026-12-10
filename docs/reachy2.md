# Reachy 2 in place of the Reachy Mini (branch `reachy-r2`)

The Mini's head motors broke in December 2026; until it is repaired a Reachy 2 stands in. Only its head is used
(neck, antennas, the two head cameras); arms and mobile base are never switched on by our code. The Mini still works
with the same code and the same APK: which robot it is, the headset sees from the name of the video stream.

**State, 2026-12-09: written and tested without a robot and without a headset.** The laptop side runs against a
stand-in robot (`robot/tests/test_r2_daemon.py`, 14 tests). The headset code (C#, shader) has not been compiled:
there was no Unity on the machine it was written on. Nothing here has been tried on a Reachy 2 yet.

## What is different

| | Reachy Mini | Reachy 2 |
|---|---|---|
| Connection | USB to the laptop | network; has its own computer |
| Who answers on the laptop's port 8000 | Reachy Mini Control (Pollen's daemon) | `robot/scripts/r2_daemon.py`: same answers, passed on with Pollen's `reachy2-sdk` |
| Video | laptop encodes, one picture 1920x1080, VP8 | robot encodes, **two pictures** (left and right camera, 65 mm apart) 960x720 at 60 a second, H.264 |
| Video signalling (port 8443) | on the laptop | on the robot; `r2_daemon.py` passes the laptop's 8443 on to it |
| Way of the video | laptop to headset | **robot to headset directly**: both on the same network, no `--remote` |
| Camera model | our calibration (`camera.json`) | per robot, read from the robot (`GET /api/r2/camera`); pictures have no lens distortion left |
| Microphone for captions | Mini's microphone array on USB | **the robot's own**, out of its video stream (`sound=robot` in `start_r2.sh`: `r2_video.py --audio-port`, `captions.py --mic udp:<port>`); with `sound=mac` the laptop's |
| Direction of a voice | from the microphone array | **none**; who speaks is decided by face and voice only |
| Speaker in the room | Mini's, on USB | **the robot's own** (`sound=robot`: `captions.py --voice-out udp:<port>`, `r2_speaker.py` passes it on as the stream `UnityClient`, which the robot plays); with `sound=mac` the laptop's. `--voice-live` sends the remote user's own voice the same way |
| Body turning | yes | no (the mobile base stays off); the head turns up to 90 degrees to each side |
| Head level | pitch 0 | pitch joint at -10; `r2_daemon.py` hides that |

## In the headset

`VideoSphere.shader` shows the left camera to the left eye and the right camera to the right eye. For that the
sphere piece is centred on each eye instead of between the eyes, so that something far away in the room (at the
same place in both pictures) is seen far away, and near things get their depth from the two cameras alone.
Reprojection, panorama, captions, name tags, flash test and head sweep use the left picture as before.

For trying things, once on the `am start` line: `-e stereo off` (left picture for both eyes), `-e eyes swap` (if
depth looks inside out: left and right are the wrong way round), `-e lagms <ms>` and `-e capturems <ms>` (the two
delays the world-locked view assumes; their defaults are the Mini's).

## Setup, once per laptop

```bash
uv venv ~/.venvs/reachy-r2 --python 3.12
uv pip install -p ~/.venvs/reachy-r2/bin/python reachy2-sdk aiohttp
```

A new APK from this branch must be on the headset (the old one takes the wrong video stream and shows one picture).

## Run

1. Robot on, emergency stop released with the arms hanging at its sides and the head straight; laptop and headset on
   the robot's network. The robot's address: its dashboard `http://<robot name>.local:8000`, *Network* (the SDK
   needs the number, not the name).
2. Quit Reachy Mini Control on the laptop if it runs (it holds port 8000).
3. `./start_meeting.sh --r2 <robot address>`, then open the app in the headset as always.

Without a robot: `~/.venvs/reachy-r2/bin/python robot/scripts/r2_daemon.py --fake` answers on port 8000 with a head
that follows (no video).

Check the directions once, watching the robot: `python3 robot/scripts/axis_check.py` (yaw + = to its left, pitch + =
down, roll + = right ear down).

## Smooth head and even picture (2026-12-10, after the first day in the headset)

The view shook: the targets reached the robot in Wi-Fi bursts (nothing for 100-300 ms, then several at once), the
pictures reached the headset in bursts too, and the app paired the picture with a robot delay of 130 ms (the
Mini's) while the Reachy 2 took about 190. What changed, each with a way back:

| Where | What | Way back |
|---|---|---|
| App → `r2_daemon.py` | With a Reachy 2 every target carries the headset's time (`"t"`). The daemon plays the targets by that time, as long after their fastest delivery as the gaps of the last 10 s need (90 % in time, 30-250 ms, changes by at most 5 % of the time passing), and bridges a longer gap from the last speed, slowing down with 0.12 s (a head that really stopped in the gap goes on by at most speed x 0.12 s, inside `--max-speed` and the neck's limits as always). Every 30 s `r2.log` says how long it waits and how many targets came too late for it. Targets without `"t"` (an older APK, the Mini's app) are followed as before. In a test with 200 ms gaps the head turned at 95-105 % of an even speed (before: 40-155 %) | `--playout 0` |
| `start_r2.sh` | `--smooth-timed 0.02` for those targets (their path is even already); `--smooth 0.06` stays for the others | `smooth_timed=0.06` |
| `r2_video.py` | `--pace` (default): each picture keeps the spacing the robot gave it and goes out a little later, as long as the bursts of the last 5 s need (at most `--pace-most-ms`, 120), so the headset gets an even stream. Its log line says `paced N ms later`. With the stand-in camera sending in 150 ms bursts the headset side got pictures 15 ms apart (95 % within 17 ms) instead of all at once (95 % within 139 ms) | `--no-pace` |
| App, `VideoWindow.cs` | The robot's delay is learnt while it follows (`LagEstimator`: the delay that lines the modelled head up best with the measured poses of the last 1.5 s, once a second, when the head moved at least 4 degrees). Logged as `[view] robot delay N ms` when it changes by 10 ms, and in the status text (`robot N ms`). The Mini keeps its 130 ms | `-e lagms <ms>` |
| `VideoSphere.shader` | Sharpening on brightness only, not on differences below 0.012 (noise, faint blocks), no halos beyond 0.03 of the neighbours; same five samples as before | `_Coring` 0, `_Overshoot` 2 on the material |

**Not tried with the robot and the headset yet.** Tested on the laptop: the daemon (20 tests, the bursts above),
the relay against `fake_r2_camera.py --burst-ms 150`, the app's logic (99 tests under .NET) and its scripts against
Unity's assemblies; the shader was not compiled (no Unity licence on the command line). On the robot, check in
this order: `r2.log` (playout line), `r2-video.log` (`paced N ms`), `adb logcat -s Unity | grep -E "robot delay|stats"`
(the jitter buffer should fall from 56-88 ms), then the flash test for the whole delay.

**Done 2026-12-10 15:17:** the left camera at 16 instead of 9 Mbit/s (see COORDINATION). **Next, on the robot itself (not done):** the app shows the left camera to both eyes, but the robot still encodes
both (`/pollen/docker/webrtc/hires/teleop.py`, 36 pictures a second because two streams of 1440x1080 are more than
the camera's encoder manages at 60). Encoding the left camera only would free the encoder for a higher bitrate
(now 9 Mbit/s) or more pictures a second. 36 fits the headset's 72 Hz exactly (each picture shown twice); 60 would
not (60 into 72 shows some pictures twice and some once), so more pictures only help together with another display
rate.

## Safety (Pollen's rules for the Reachy 2, the ones that concern us)

- The neck is strong and has no collision detection. One person has a hand at the emergency stop while the head
  follows a headset; nobody stands within reach of the head or behind the robot.
- `r2_daemon.py` never lets a joint move faster than 200 degrees a second (`--max-speed`), keeps the head inside 40
  of the neck's 45 degrees of tilt, and starts from where the head is when the motors come on. Wake-up and sleep
  take 2 s.
- Sleep in the headset lowers the head and switches the neck off. Ctrl+C on the laptop does not move the robot: the
  head stays as it was, stiff if it was on.

## Not known until tried on the robot

- Whether the headset decodes two H.264 streams at 60 a second, and how late the picture is then (flash test).
- How far the head may turn before the cables pull (`--yaw-max`, 90 now), and what the neck does at the edge of its
  cone.
- Which way the antennas turn for a positive angle (`--no-antennas` leaves them alone).
- Play of the neck and its delay after a command (the app assumes 0.5 degrees and the Mini's 130 ms): the head sweep
  measures both.
- Whether reading camera pictures over the SDK (for the faces) costs the video stream anything.
