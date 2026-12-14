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

## A headset on another network (2026-12-12, not tried with the headset yet)

`./start_r2.sh 192.168.0.71 --remote`: as with the Mini ([xr-client/unity/README.md](../xr-client/unity/README.md),
*From another network*), control, captions, sound and the video signalling go through the Cloudflare tunnel that
`start_meeting.sh --remote` opens. The pictures go from the laptop to the headset by WebRTC: directly where the two
networks allow it, else over a relay. With the Mini the relay came from Pollen's daemon; with the Reachy 2 the laptop
hands the pictures out itself, so `r2_video.py --relay <our service>` (set by `start_r2.sh` when `--remote` is given)
asks our own Worker for relays: `GET /turn` in [service/worker.js](../service/worker.js) answers with Cloudflare's TURN
servers and credentials for a day, made from a TURN key of Cloudflare Realtime in the project's account.

- **Needs, once:** a TURN key (Cloudflare dashboard, *Realtime > TURN Server*), its id and secret as the Worker's
  secrets `TURN_KEY_ID` and `TURN_KEY_API_TOKEN`, and the Worker deployed again ([service/README.md](../service/README.md)).
  **Not done yet on 2026-12-12:** `/turn` answers 404 until then.
- `r2-video.log` says `2 relay address(es) from <service>` once the credentials are there, and for every headset how
  many were offered. When the service does not answer: `no relays from ...`, asked again every minute, and only the
  direct ways are offered.
- Relayed traffic costs 0.05 $ a GB (Cloudflare, 2026-12): about 0.20 $ an hour at 8 Mbit/s. `/turn` asks for an
  installation id like the rest of the service, which is not a login.
- The pictures are passed on as the robot made them, about 18 Mbit/s with the camera at 9 Mbit/s a picture, and
  nothing turns them down when the way is narrow: the laptop's way out (measured 58 Mbit/s up on the lab router) and
  the headset's network have to carry that.
- The tunnel (a Cloudflare quick tunnel) and ntfy.sh are free services: not ours, and not promised to be there.

## Safety (Pollen's rules for the Reachy 2, the ones that concern us)

- The neck is strong and has no collision detection. One person has a hand at the emergency stop while the head
  follows a headset; nobody stands within reach of the head or behind the robot.
- `r2_daemon.py` never lets a joint move faster than 200 degrees a second (`--max-speed`), keeps the head inside 40
  of the neck's 45 degrees of tilt, and starts from where the head is when the motors come on. Wake-up and sleep
  take 2 s.
- Sleep in the headset lowers the head and switches the neck off. Ctrl+C on the laptop does not move the robot: the
  head stays as it was, stiff if it was on.

## Picture encoded again on the laptop, bitrate that follows the Wi-Fi (`video=hw`, 2026-12-12: tried against the stand-in only)

Passed on untouched, the robot's H.264 goes over the Wi-Fi at whatever the robot's camera sends (16 Mbit/s lost
packets on 2026-12-12), and a lost packet smears the picture until the robot's next key picture, up to 1 s: the
headset's request for one never reaches the camera. With

```bash
video=hw kbit=8000 ./start_r2.sh 192.168.0.71
```

`r2_video.py --encode hw` decodes the robot's picture with the Mac's own decoder and encodes it again (VideoToolbox,
constant bitrate, baseline like the robot's). So the robot may send as much as the cable carries, the Wi-Fi gets
what it carries, and a key picture follows when the headset asks (at most every 250 ms; otherwise every 2 s). Pacing
works as without it. This is what lets the headset be anywhere (at home, through the tunnel): the robot's own stream
has one fixed bitrate and never hears from the headset.

**The bitrate follows the link** (`robot/scripts/r2_bitrate.py`, 9 tests), like a video call: once a second the
headset's reports (share of packets lost, its requests to send one again, the round trip) set the encoder's bitrate,
between `--hw-kbit-least` (1500) and `kbit` (`--hw-kbit`, 8000), starting at half. More than 10 % lost: down at once
by half that share, no rise for 3 s; 2-10 %: stays; the round trip 100 ms above its lowest of 30 s and growing
(queues filling, before anything is lost): down 15 %; clean: up 8 % a second. `r2-video.log` says each step down
and why (`bitrate 7417 -> 6924 kbit/s (13 % lost)`), and the rate in its 5 s line. `--no-adapt`: fixed at `kbit`.
Below about 2 Mbit/s a 1440x1080 picture gets blocky; making it smaller there is not built.

Tried on the laptop: stand-in camera → `r2_video.py --encode hw` → a stand-in headset (webrtcsrc): 60 pictures a
second, baseline; three key-picture requests from the headset side went through WebRTC to the encoder and each got
one. At 1440x1080, 36 a second: decoding and encoding again add 4.4-5 ms (p95 5-8 ms); 8.2 Mbit/s out on pure
noise with constant bitrate (the encoder's average-bitrate mode gave 34 Mbit/s there, so it is not used). The
encoder takes a new bitrate while running within 0.5 s, without a key picture. With the stand-in headset losing 15 %
of the packets for 10 s (dropped inside its receiver): up from 4 to 7.4 Mbit/s while clean, five steps down to
5.4 while lost, back up to 8 after; 60 pictures a second throughout (the resends filled every gap). Not tried: a
link that is too slow rather than lossy (the round-trip rule; only in the tests).

To compare on the robot: the same minute with and without `video=hw`, head still and turning; per run the
headset's `[rtp]` lines (`adb logcat -s Unity | grep rtp`: lost, nack, pli, dropped) and `r2-video.log`
(`encoded here at ... N key pictures (M asked for)`). Then the robot's camera can go back up for the cable
(`teleop.py`, see COORDINATION 2026-12-10).

## Not known until tried on the robot

- Whether the headset decodes two H.264 streams at 60 a second, and how late the picture is then (flash test).
- How far the head may turn before the cables pull (`--yaw-max`, 90 now), and what the neck does at the edge of its
  cone.
- Which way the antennas turn for a positive angle (`--no-antennas` leaves them alone).
- Play of the neck and its delay after a command (the app assumes 0.5 degrees and the Mini's 130 ms): the head sweep
  measures both.
- Whether reading camera pictures over the SDK (for the faces) costs the video stream anything.
