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
| Microphone for captions | Mini's microphone array on USB | **the laptop's** (or a USB conference microphone on it) |
| Direction of a voice | from the microphone array | **none**; who speaks is decided by face and voice only |
| Speaker in the room | Mini's, on USB | **the laptop's** (or a USB speaker on it); `captions.py --voice-live` plays the remote user's voice there |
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
