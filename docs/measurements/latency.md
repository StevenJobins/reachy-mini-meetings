# Camera latency measurements

**Method** (`xr-client/pages/latency.js`, page → *Settings → Measure camera latency*): the page shows a QR code with
the current time in ms, redrawn on every screen frame. Reachy films that screen; the same page copies each received
video frame and decodes the QR. Latency = time the frame was presented in the page − time in the QR. Both ends use the
same clock, so no sync is needed.

**What it includes:** the screen showing the QR, camera exposure/readout, encoding on the robot laptop (daemon),
network, the receiver's jitter buffer and decoding. **Not included:** showing the received frame on a display
(add ~1 screen frame, ~8–17 ms, for glass to glass).

**In the headset** (the realistic number, incl. Wi-Fi and the headset's decoder): open `qr.html` on the robot
laptop (next to Reachy, where the caption backend runs) and point Reachy at it; in the headset page choose
*Settings → Measure on this device (QR on robot laptop)*. The QR then carries the backend's clock, and both devices
sync to it over the caption WebSocket (`clocksync.js`, best of 12 pings; accuracy ± half the round trip, shown on
both screens and in the result row).

**Validity:** run it in a Chrome window that is in front and not covered by another window. Chrome throttles hidden
or covered windows; the QR then changes ~once a second and the result grows to seconds (a test with a fake camera
showed ~2000 ms for a real 150 ms). Since 2026-10-16 the page detects this, shows a warning and drops those samples.
A result is saved after 300 samples; *Copy result* gives the table row below (last column: notes).

Validation with a fake camera (known delay, browser pane at 60 fps): constant offset of ~65 ms at 0 and 150 ms delay,
spread ±3 ms (that offset is the fake camera's own video path).

| Date (UTC) | Page version | Median ms | p10–p90 ms | min/max ms | n | QR read | Page estimate ms | Video | Notes |
|---|---|---|---|---|---|---|---|---|---|
| 2026-10-16 11:57 | e982f9e | 233 | 217–234 | 216/251 | 300 | 100 % | 136 | 1920x1080 | **Baseline.** Stock daemon on Kevin's Mac (Reachy Mini Control, no `patch_daemon_video.py`: VP8 software encoding, default bitrate), Chrome on the **same Mac** (robot daemon and measuring page on one machine, so the video does not cross Wi-Fi; with the headset add the Wi-Fi hop, and here daemon encoding and Chrome decoding share one CPU). Very steady (p10–p90 within 17 ms). Page estimate for reprojection 136 ms vs 233 ms measured. |
| 2026-10-16 13:53 | 4c51e09 | 908 | 775–1084 | 722/1148 | 300 | 88 % | 341 | 1920x1080 | **Headset** (Galaxy XR, 2D page; the row said "desktop browser" because its browser sends a desktop user agent, fixed), QR on the robot laptop (`qr.html`), clock sync ±12 ms. **Other robot laptop than the baseline:** Simon's Intel MacBook Pro (i7-8569U, 4 cores) with daemon **1.8.4** (newest that runs on Intel), caption backend on the same Mac (tiny Whisper, no face detection). Daemon at ~180 % CPU during the run, plus the Control app's camera preview (~130 %): wide spread (p10–p90 309 ms vs 17 ms) points to queueing on the overloaded laptop. **Not valid:** the "QR here" check on the same Mac right after could only redraw the QR every ~143 ms (13 of 16 GB RAM used, 7 GB swap), so this Mac distorts the measurement itself; measure with Reachy on an Apple-silicon Mac. |
| 2026-10-28 17:02 | 591afb1+ (Unity) | 46 | 39–54 | 33/203 | 300 | – | – | 1920x1080 | **Unity app on the Galaxy XR** (`xr-client/unity`, `VideoLatency.cs`), **fake camera** (`robot/scripts/fake_camera.py`: test pattern + time strip through `webrtcsink`, VP8 software encoding as in the stock daemon) on Kevin's Mac, over Wi-Fi to the headset. Clock sync ±12 ms. **No camera in the loop** (no exposure/readout, no daemon), so not comparable to the rows above: this is encode + Wi-Fi + jitter buffer (~25 ms) + decode (4.5 ms, libvpx) + texture copy. A run right before: median 43, p10–p90 35–65. VR stayed at 72 fps with 1080p60 arriving. |
| 2026-10-30 15:46 | 4111c2a+ (Unity) | 141 | 126–183 | 110/708 | 120 | – | – | 1920x1080 | **Unity app on the Galaxy XR with the real camera**, no WebRTC audio track. Reachy Mini Lite on Kevin's Apple-silicon Mac, stock daemon 1.8.0 (VP8 software, 8.5 Mbit/s), direct to the daemon on :8443 over Wi-Fi. Method: flash test (below), not the QR method. Clock sync ±13 ms. VR 72 fps, video 60 fps, jitter buffer ~35 ms, decode ~6 ms (libvpx). |
| 2026-10-30 15:48 | 4111c2a+ (Unity) | 302 | 233–316 | 177/581 | 120 | – | – | 1920x1080 | Same setup, **with the robot's audio track accepted** (`-e audio on`): jitter buffer ~185 ms. libwebrtc holds video back to stay in sync with audio. Not playing that audio and declining it saves ~160 ms, so the app declines it by default. |
| 2026-12-10 11:21 | 2ac7d4e+ (Unity) | 358 | 343–387 | 303/816 | 120 | – | – | 1440x1080 | **Reachy 2, whole way to the headset** (poster measurement B, `measure.py latency`, flash test): left head camera at 1440x1080 and 36 pictures a second, H.264 9 Mbit/s → cable → laptop (`r2_video.py` passes the stream on, one eye) → own 5 GHz router (channel 140) → Galaxy XR. Clock sync ±13 ms. Headset during the run: 36 pictures a second, jitter buffer 56–88 ms, decode 64–67 ms (`c2.qti.avc.decoder`). The median fell during the run (485 after 40 s, 403, 376, 363, 358 at the end of 2.5 min) while the jitter buffer settled after the app's start, so the settled value may be a little lower. `FlashLatency.cs` changed on this day (cells must swing 70 % as much as the strongest one, see COORDINATION 2026-12-10 12:15); the laptop alone measured 164 and 186 ms at the relay that morning. |
| 2026-12-10 14:39 | 4d9f8a4 (Unity) | 380 | 353–409 | 326/636 | 120 | – | – | 1440x1080 | **Reachy 2, whole way to the headset, second run** (the row in `data/latency_networks.csv` now): same way and network as at 11:21, the app running for a while. Steady: 380-382 ms in seven lines over 90 s (14:38:29-14:39:56), clock sync ±14 ms. Headset during it: 35-40 pictures a second, jitter buffer 71-99 ms, decode 63-68 ms. Since 11:21 `r2_video.py` also decodes the robot's microphones and the robot plays a sound stream. |

**Flash test** (`robot/scripts/flash_clock.py` + `.html`, `FlashLatency.cs`, Unity app only): a screen flips black/white on exact clock ticks (Mac clock), Reachy films it, and the app finds the flipping cells in a 64×36 copy of the video, so no aiming is needed. Latency = Mac clock when the mean of those cells crosses the middle − the tick. Same scope as the QR method (screen, camera, encoder, network, buffer, decoder; no display), and no extra library in the app, but it is a different method: compare it with the QR rows with care. Clock sync as in `clocksync.js`. The robot must hold still.

Removed: two earlier rows (1840 ms, 381 ms, 2026-10-16) came from the fake-camera test page in Claude's browser pane,
not from Reachy.

## How video latency is measured elsewhere (state of the art)

The quantity is the **glass-to-glass delay**: from light entering the camera's lens to light leaving the display.
In VR the related quantity is motion-to-photon (from a head movement to the changed picture).

| Method | How | Includes the display | Needs | Typical accuracy |
|---|---|---|---|---|
| Light source and light sensor | An LED in the camera's view is switched on, a phototransistor on the display sees it come up, a microcontroller times the two (Bachhuber & Steinbach, ICIP 2016) | yes | LED, phototransistor, microcontroller | 0.5 ms at 2 kHz sampling in their system |
| Filming a running clock | The camera under test films a clock; a second camera photographs the clock and the display together; the difference of the two readings is the delay | yes | a second camera | limited by one display refresh and one exposure |
| Time in the picture, read by software | The scene carries the sender's time (a QR code, a time strip, or a flip on a known clock tick); the receiver decodes it from the received frame and compares it with a synchronised clock | no, ends at the decoded frame | nothing extra | clock sync plus one camera frame |
| VR end to end | A tracked object and its virtual image are filmed and the phase shift of the two motions is fitted (Steed, VRST 2008), or photodiodes follow an object moved across a gradient (Di Luca, Presence 2010); compared against a mechanical reference by Friston & Steed (2014) | yes | camera or photodiodes | see the papers |
| Receiver statistics | WebRTC reports per stream how long frames wait in the jitter buffer and how long decoding takes (`jitterBufferDelay` / `jitterBufferEmittedCount` in the W3C statistics) | no | nothing | exact, but only for that part of the way: not camera, encoder or network |

Ours are of the third kind (QR method in the web page, flash test in the Unity app), with the receiver statistics
logged next to them (`[stats]` line). They need no hardware, give two samples a second without anybody reading
anything off, and run inside the app that is measured. What they do not see is rendering and the display itself:
about one headset frame (14 ms at 72 Hz) comes on top for glass to glass. The light-sensor method would be the
reference to check them against; we have not built it.

Sources: Bachhuber & Steinbach, "A System for High Precision Glass-to-Glass Delay Measurements in Video
Communication", ICIP 2016, <https://arxiv.org/abs/1510.01134>. Steed, "A simple method for estimating the latency of
interactive, real-time graphics simulations", VRST 2008, pp. 123-129. Di Luca, "New method to measure end-to-end delay
of virtual reality", Presence 19(6), 2010, pp. 569-584, doi:10.1162/pres_a_00023. Friston & Steed, "Measuring Latency
in Virtual Environments", 2014,
<https://veiv.cs.ucl.ac.uk/105-publications/publications-2014/408-measuring-latency-in-virtual-environments.html>. W3C, "Identifiers for WebRTC's
Statistics API", <https://www.w3.org/TR/webrtc-stats/>.

## Our method in detail: the flash test and its code

1. **A screen flips on the laptop's clock.** `robot/scripts/flash_clock.html` is white while `floor(now / 500 ms)` is
   odd and black while it is even: white starts at `t mod 1000 = 500`, black at `0`.
2. **The headset learns the laptop's clock.** `robot/scripts/flash_clock.py` opens the page and answers every message
   on port 8444 with the laptop's Unix time in ms. The headset reaches it through the gateway (`/time` on port 8790).
   `xr-client/unity/Assets/Scripts/Robot/ClockSync.cs` makes 12 round trips, keeps the fastest and takes
   `offset = laptop time - middle of the round trip`. The error is at most half that round trip (±13 ms in the run
   below); it repeats every 60 s.
3. **The robot films the screen, the app finds the flips in the video** (`.../Robot/FlashLatency.cs`). Every
   headset frame (72 a second) the video texture is shrunk to 64x36 cells and read back. For every cell the app keeps
   the brightest and darkest value of the last seconds. Cells that swing by at least 80 of 255 **and** by at least
   70 % of the strongest cell are the screen, wherever it is in the picture, so nobody has to aim. Their mean
   brightness, each scaled between its own dark and bright, is one number between 0 and 1; a flip is counted when it
   crosses 0.4 going down or 0.6 going up.
4. **Latency of one flip** = laptop time when that frame was read back − the clock tick of the flip, modulo 1 s.
   The app keeps the last 120 flips (60 s) and logs `[flash] median .. p10 .. p90 .. min .. max .. n .. cells .. sync ..`
   every 20 flips, and every 5 s a line `[flash] state: ...` with what it sees (cells, level, flips, errors).
5. **Reading it out.** `presentation/poster/measure.py latency "<network>"` reads those lines over adb for 2.5 min
   and writes the last one into `presentation/poster/data/latency_networks.csv`.

**What the number includes:** the laptop screen showing the flip, camera exposure and readout, encoding on the
robot, the cable, the relay on the laptop (`robot/scripts/r2_video.py`), Wi-Fi, the headset's jitter buffer, decoding
and the copy into the texture. **Not included:** rendering and the display (about 14 ms more).

**How exact one flip is:** the camera takes a picture every 28 ms (36 a second) and the app looks every 14 ms, so one
flip is only known to those steps; that is the spread of about ±20 ms that stays on a steady link. Replayed on
laptop recordings of the same morning, this way of finding the flip reads about 20 ms more than a fit that
interpolates the crossing (187 and 206 ms against 164 and 186 ms).

**To get a valid run** (all learnt on 2026-12-10):
- Somebody wears the headset the whole time: taken off, the app closes itself ("headset asleep, closing").
- The head and the screen stay still. While the head turns, 900 to 2000 of the 2304 cells swing, the level stays
  between 0.3 and 0.55 and no flip is counted. `[flash] state` shows it: `flips 10` in 5 s is all of them.
- The flashing window stays visible (Chrome slows covered or minimised windows).
- Start measuring a minute after the app's start, not right away: see the next section.
- If adb lists the headset twice, give `ANDROID_SERIAL=<device>` to `measure.py`.

## Reachy 2 on 2026-12-10: 358 ms, and why it fell during the run

Row in the table above; data in `presentation/poster/data/latency_networks.csv`. Way of the video: left head camera
(1440x1080, 36 pictures a second, H.264) → cable → laptop → own 5 GHz router → Galaxy XR, one eye.

The median of the last 60 s over the run (app started at 12:18:20, room scan over at 12:18:43), and the headset's own
jitter buffer at about the same time:

| Time | Median ms | p10-p90 ms | Jitter buffer ms |
|---|---|---|---|
| 12:19:01 | 485 (first 20 flips) | 444-556 | not logged yet (190 right after the start of 12:07) |
| 12:19:21 | 444 | 401-487 | 112 |
| 12:19:43 | 420 | 376-473 | 94-97 |
| 12:20:08 | 403 | 362-444 | 87 |
| 12:20:21 | 389 | 360-430 | 80 |
| 12:20:53 | 372 | 344-399 | 56 |
| 12:21:18 | 359 | 343-389 | 71-77 |
| 12:21:41 | **358** (written) | 343-387 | 59 |
| 12:22:23, after the run | 386 | 344-471 | 89, then 115-148 from 12:22:40 |

**Why it fell:** the receiver's jitter buffer. libwebrtc holds frames back as long as it thinks it must to play them
evenly, and it sets that time from how unevenly frames arrived lately. Right after the app's start the picture
changes completely for 20 s (the room scan turns the head), frames are large and arrive in bursts, and the buffer goes
up to 190 ms; with a still picture and a steady link it comes down again over one to two minutes, here from 112 to
about 60 ms during the run. That alone is about 50 ms of the 86 ms between the run's first line (444) and its last (358); the
rest is that the window is 60 s long, so early, slower flips stay in the median for a minute. Decoding stayed at
64-67 ms the whole time. After the run the buffer went up again (115-148 ms) and the median followed (386 ms).

So the delay is not one fixed number: with this link it moves between about 345 ms (buffer near 60 ms) and about
440 ms (buffer above 110 ms). **358 ms is the settled value with a still picture.** Not checked: whether the relay on
the laptop or the robot's encoder add a part that changes over time as well.

### Second run at 14:39: 380 ms, steady

The app had been running since before 14:22, the video stream since 14:29 (r2_video.py restarted then). Head and screen
still from 14:38:10. The 60-s median stayed at 380-382 ms for 90 s (p10 353, p90 409), with the headset's jitter
buffer between 71 and 99 ms: no fall as in the first run, where the buffer shrank from 112 to about 60 ms while the
median went from 444 to 358. Both runs fit one rule of thumb: about 345 ms with a buffer of 60 ms, 380 with 85, 440
above 110. So 358 was the lower end of a run that was still settling, and 380 is the value for a meeting that has
been going for some minutes. `measure.py latency` ended after 12 s without a line (adb lost the headset for a
moment); the lines were read with `adb logcat -d` every 12 s instead, same `[flash] median` lines.
