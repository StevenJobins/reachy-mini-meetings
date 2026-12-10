# Handover to Dominic: Reachy 2, branch `reachy-r2` (2026-12-09)

What it is and how it differs from the Mini: [reachy2.md](reachy2.md). This page is the order in which to bring it up
on your Mac, what to look for at each step, and where to look when a step fails.

**What has been tested:** the laptop side without a robot (`r2_daemon.py` against a stand-in head: 14 tests, and by
hand with curl; the backend's 164 tests pass; the backend read 20 pictures a second from the stand-in camera stream).
**What has not:** the C# and the shader were never compiled (no Unity on Simon's Mac), and nothing has run against a
real Reachy 2 or in the headset. Expect compile errors in step 2 and surprises from step 4 on.

## 1. Laptop side, without the robot (10 min)

```bash
git fetch && git checkout reachy-r2
uv venv ~/.venvs/reachy-r2 --python 3.12
uv pip install -p ~/.venvs/reachy-r2/bin/python reachy2-sdk aiohttp pytest
~/.venvs/reachy-r2/bin/python -m pytest -q robot/tests/test_r2_daemon.py        # 14 pass
```

Quit Reachy Mini Control (it holds port 8000), then:

```bash
~/.venvs/reachy-r2/bin/python robot/scripts/r2_daemon.py --fake &
curl localhost:8000/api/daemon/status          # {"state": "running", ..., "robot": "reachy2"}
curl localhost:8000/api/r2/camera              # made-up camera values
```

## 2. Build the headset app

Changed: `RobotVideo.cs`, `VideoWindow.cs`, `SpeakerBubbles.cs`, `Pose/CameraModel.cs`, `Pose/ViewLogic.cs`
(`HeadModel`), `Shaders/VideoSphere.shader`. Places most likely not to compile, because they could not be checked:

- `RobotVideo.cs`, `PollStats`: `v.Id` on a stats object (the id of one stream; if the package names it otherwise,
  any value that tells the two video streams apart will do).
- `RobotVideo.cs`, `OnTrack`: `e.Transceiver?.Mid` (only used in a log line; delete it if it does not exist).
- `VideoSphere.shader`: `GetCameraPositionWS()`, the `EYE_INDEX` define (`unity_StereoEyeIndex` under
  `USING_STEREO_MATRICES`) and `UNITY_SETUP_STEREO_EYE_INDEX_POST_VERTEX` in the fragment part.

Run the EditMode tests (the Mini's values in `HeadModel` and `CameraModel.Calibrated()` are unchanged, so they
should pass as before). **Then try the APK with the Mini's fake camera first** (`robot/scripts/fake_camera.py`,
producer `reachymini`): the picture must look exactly as before. That shows the Mini path survived.

## 3. Robot: before any motion

- Robot on your router by cable, Mac and headset on the same network. Address: the robot's dashboard
  `http://<robot name>.local:8000`, *Network*.
- Arms hanging, head straight, then release the emergency stop. One person keeps a hand at it from here on.
- `nc -z <address> 50051 && nc -z <address> 8443` : the SDK server and the video signalling answer.

## 4. Head only, no headset

```bash
~/.venvs/reachy-r2/bin/python robot/scripts/r2_daemon.py --host <address> --max-speed 60
curl localhost:8000/api/state/full             # head_pose near 0 when the head is level and straight
curl localhost:8000/api/r2/camera              # write the numbers down: width, height, fx, cx left and right
python3 robot/scripts/axis_check.py            # looks to ITS left, then down, then right ear down
```

- A wrong sign in `axis_check.py`: fix it in `Reachy2.send()` and `Reachy2.positions()` (`r2_daemon.py`), both.
- Level head not at pitch 0: `PITCH_LEVEL` (now -10).
- `curl -X POST localhost:8000/api/move/play/goto_sleep` lowers the head and switches the neck off. Watch how the
  head falls when the motors go off; if it drops hard, lower it further first (`SLEEP_PITCH`).
- `width`/`height` of `/api/r2/camera` should have the stream's shape (4:3). If `fx` looks like it belongs to a
  larger picture than `width` says, the app's picture will be scaled wrong: tell Simon the numbers.

## 5. Whole system

```bash
./start_meeting.sh --r2 <address>              # log of the robot side: ~/Library/Logs/reachy-meetings/r2.log
adb logcat -s Unity | grep -E "video|stats|control|view"
```

In the log, in this order:

| Line | Means | If not |
|---|---|---|
| `[video] robot: Reachy 2` | producer `robot` found | `state` says "no producer yet": is port 8443 of the robot passed on (`r2.log`)? Does the robot's stream service run (dashboard)? |
| `[video] video track 0 ... left eye`, `track 1 ... right eye` | both pictures offered | one track only: the robot streams one camera |
| `[video] ice Connected` | robot reaches the headset | they are not on one network |
| `[stats] ... 960x720 60fps ... video/H264 <decoder>` | decoding works | no `[stats]` line or 0 fps: the headset does not decode H.264 from this stream. Try `-e stereo off` (still two decoders); look for a codec error in the full logcat. Fallback: ask Simon, the robot's stream settings are in Pollen's `gstreamer_webrtc` |
| `[video] Reachy 2 camera 960x720, NN degrees wide, baseline 65 mm, right picture shifted by N px` | camera read from the robot | "not known yet": `r2_daemon.py` not reachable through the gateway |

Then look, in this order:

1. Picture upright, not mirrored, straight lines straight.
2. Close one eye, then the other: left eye sees the left camera (things shift to the right when you change to the
   right eye). Inside-out depth: `-e eyes swap`.
3. Far things (the wall) single and far, near things near. Double pictures of far things: the shift between the
   two pictures is wrong, see `rightUShift` in `RobotVideo.cs` (its sign, or set it to 0 to compare).
4. Turn your head slowly: the picture stays put in the room while the robot follows (world-locked). Swimming:
   that is `-e lagms` and `-e capturems` (step 6).
5. Captions appear (the Mac's microphone), name tags sit on faces (camera values from the robot), your voice
   comes out of the Mac's speaker (`--voice-live`) and the room does not caption it.

Raise `--max-speed` (default 200) only when following looks right at 60.

## 6. Measurements for the poster

`presentation/poster/MEASUREMENTS.md` has a new section *With the Reachy 2*. Short:

- **A, head sweep:** `python3 presentation/poster/measure.py sweep`. Its result also gives the Reachy 2's delay
  after a command and its play; put them into `-e lagms` and `HeadModel.Reachy2Play`.
- **B, latency per network:** `~/.venvs/reachy-backend/bin/python robot/scripts/flash_clock.py`, screen in front
  of the left head camera, then `measure.py latency "<network>"`. The robot must be on the measured network too.
  The median minus jitter buffer and decode time (the `[stats]` line) minus about 30 ms is the new `-e capturems`.
- **C, cue ablation:** three of the five sets with the Reachy 2 (voice, mouth, voice + mouth; no microphone
  array, so no mic direction): `record_meeting.py --camera http://127.0.0.1:8000/api/r2/camera.mjpg --mic udp:8450`,
  see MEASUREMENTS.md. All five need the Mini on USB: camera, microphone array and daemon, not the motors.

## Open decisions

- **Sound.** Now: the Mac next to the robot is microphone and speaker. Better for the demo: a USB conference
  speakerphone on the Mac (`--mic <name> --voice-out <name>`). Since 2026-12-10 the robot's own microphones and
  speaker are used instead (`sound=robot` in `start_r2.sh`, the default; `sound=mac` goes back): the microphones
  come in its video stream (`r2_video.py --audio-port`, `captions.py --mic udp:8449`), what Reachy says goes back
  as a stream named `UnityClient` (`captions.py --voice-out udp:8451`, `robot/scripts/r2_speaker.py`), which the
  robot's service plays. Tried with tones: it plays, its microphones hear it 0.4 s later, and the robot cancels
  most of it out of its microphones. Not yet tried in a whole meeting. `r2_speaker.py --host <address> --test 5`
  beeps on the robot: the check that its speaker is plugged in. Logs: `r2-speaker.log`, `r2-video.log`.
- **Mac app** (`laptop-app/`): unchanged, it still opens Reachy Mini Control. With the Reachy 2 use
  `start_meeting.sh --r2`.
- **Texts in the headset** that say "Reachy Mini Control" (`Curtain.cs`, `Pairing.cs`) are unchanged.
- **Merging to main:** not before it has run on the robot. The Mini path must be checked on the repaired Mini
  first (step 2 with the fake camera is the stand-in for that until then).
