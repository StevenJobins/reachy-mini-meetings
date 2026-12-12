# Poster measurements: run sheet

Three measurements replace the orange placeholder plots (D is skipped for now). Each one writes a file into `presentation/poster/data/`;
then `figures.py` + `build.sh` redraw the poster and the orange frame goes away by itself.

```bash
cd ~/Documents/Coding/reachy-mini-meetings
python3 presentation/poster/measure.py status        # headset on adb? which plots are still fake?
```

| # | Plot (section) | Needs | Time | Writes |
|---|---|---|---|---|
| A | Head sweep (4) | robot, headset, 1 person | 10 min | `sweep.csv`, `sweep.poses.csv` |
| B | Latency per network (3) | robot, headset, 3 networks | 25 min | `latency_networks.csv` |
| C | Who said what, cue ablation (5) | robot, 3 people | 30 min + 10 min replay | `ablation.csv` |
| D | *skipped for now:* captions vs distance | robot, 1 speaker | 15 min + 5 min replay | `distance.csv` (not on the poster) |

Before A and B: the meeting runs as usual (Mac app or `./start_meeting.sh`), the headset app is installed and paired,
and the headset is on adb (USB, or Wireless debugging: `adb pair` / `adb connect`, see `xr-client/unity/README.md`).
C and D need the camera and the mic for themselves: **stop the caption backend** (quit the Mac app or Ctrl+C
`start_meeting.sh`); Reachy Mini Control keeps running.

## With the Reachy 2 (branch `reachy-r2`, while the Mini is broken)

Start with `./start_meeting.sh --r2 <robot address>` instead of Reachy Mini Control ([docs/reachy2.md](../../docs/reachy2.md));
the headset needs the APK built from that branch. The numbers are then the Reachy 2's, not the Mini's: say so on the poster.

- **A** runs unchanged. Somebody keeps a hand at the robot's emergency stop while the head turns.
  **Done on 2026-12-10** with the Reachy 2: `data/sweep.csv` (1500 rows, 20.8 s, yaw -30 to +30 degrees) and
  `data/sweep.poses.csv`, `figures.js` redrawn, the sweep plot is real now. Window against the measured pose: mostly
  0.8-2 degrees (newest pose received: 2.1-4.3, peaks of 13 in the plot's seconds 8-12), own peaks of 6-7 degrees
  where the pose stream arrives in bursts on Wi-Fi. The last second of the file is not usable (the reference poses
  had not arrived yet); the plot does not show it. To do for the poster: the label "command + play model +
  correction" is the Mini's wording, and the numbers are the Reachy 2's. What went wrong before it worked: with the
  headset listed twice on adb the script needs `ANDROID_SERIAL=<device> python3 presentation/poster/measure.py sweep`;
  the wearer keeps the hands out of view (a pinch on the menu's Reachy tile sent it to sleep after 6 s); the app now
  saves also when the sweep ends with fewer than 1500 rows. Details in `docs/COORDINATION.md`, 2026-12-10, 11:15.
- **B** (not yet run): since 2026-12-10 the video goes robot > cable > laptop > Wi-Fi > headset (`./start_r2.sh`), so
  only laptop and headset change the network and the robot stays on its cable. `flash_clock.py` runs with Reachy
  Mini Control's Python as in section B; the screen goes in front of the robot's **left** head camera, which is the
  picture the app measures on. Not known whether the app logs its `[flash]` line on the Galaxy XR: none was seen
  that day, try one run first. Read on the laptop alone, the flash test gave 164 and 186 ms (1440x1080, 36 pictures
  a second), without the headset's buffer and decoder.
- **C** with the Reachy 2 gives three of the five sets: voice, mouth, voice + mouth. It has no microphone array, so
  there is no microphone direction, and `ablation` leaves the two sets with the mic out by itself. All five need the
  Mini (camera, microphone array and daemon, not its motors).
  The meeting may keep running: started with `./start_r2.sh <address>` and `sound=robot` in it, the robot's
  microphones go to the backend on UDP port 8449 and to a recording on 8450 (and, as they come, on 8452), and the
  robot's camera takes several readers. Set up as the first run on 2026-12-10 was not (60 % right of 10 readings
  that counted, [COORDINATION.md](../../docs/COORDINATION.md)):

  1. Readers **1 m** from the robot, next to each other in the middle of the picture, faces towards the robot
     (at 1.5 m a face is 40-49 px wide and its track breaks). **Nobody else in the picture**, also not at its edge.
  2. **Headset off and lying still**, so the head does not move: its motors are as loud as a voice in its microphones.
  3. One reader has the laptop and presses Enter, **then** the sentence is read, Enter again when it is over. The
     script then asks for 2 s of quiet before it shows the next sentence (without a pause two readings become one
     utterance and neither counts).
  4. Before the first Enter one reader claps three times in view (checks picture against sound: 80 ms on 2026-12-10).

  ```bash
  cd backend
  ~/.venvs/reachy-backend/bin/python scripts/record_meeting.py --camera http://127.0.0.1:8000/api/r2/camera.mjpg --mic udp:8450 --mic-raw udp:8452 --people 3 --parts read --rounds 6 --note "Reachy 2, its microphones, 3 people, 1 m"
  ```

  With two readers `--people 2 --rounds 9` (the same 36 readings, no sentence comes twice). Then, besides `prepare`
  and `ablation`:

  ```bash
  ~/.venvs/reachy-backend/bin/python scripts/r2_sound_check.py ~/reachy-data/<date_time>
  ```

  It tries other ways of making one sound out of the two microphones on `room_raw.wav` and says, for each, how well
  the voice prints tell the readers apart and how many words Whisper gets wrong. On 2026-12-10 two readers were 0.56
  alike in the robot's sound and one reader with himself 0.63; fusion.py takes a voice for a new one below 0.25, so
  both became one voice. If no way gets two readers well below one reader, the thresholds in fusion.py do not fit
  the Reachy 2's sound (Kevin's file).

  `prepare` and `ablation` as in C below: `prepare` searches the faces as the live backend does with the Reachy 2
  (6x4 pieces, confidence 0.4), `run` places them with the robot's camera values, which the recording keeps in
  `meta.json`. If "... s without sound from the robot" appears during a sentence, read that sentence again (the
  robot's video service started again). `--mic MacBook` records the laptop's microphone instead. On the poster:
  Reachy 2, its camera and its microphones, no microphone direction.
  State 2026-12-10: one run with the robot, two readers at about 1.5 m: voice 50 %, mouth 40 %, voice + mouth 60 %
  right of 10 readings (chance 50 %); not written to `data/`. The robot's sound is 80 ms after its pictures.
  **Done on 2026-12-12** (`~/reachy-data/2026-12-12_112744`, `data/ablation.csv`): three readers at 1.5-2 m (meeting
  distance, not 1 m), head still, 36 readings: voice 65.8 %, mouth 68.4 %, voice + mouth 92.1 % right of 38
  utterances (chance 33 %). Details in `docs/COORDINATION.md`, 2026-12-12.

## A. Head sweep

```bash
python3 presentation/poster/measure.py sweep
```

Restarts the app with `-e sweep 1`: Reachy turns ±30° by itself for 24 s while the app records where it puts the
video. Wear the headset (it sleeps otherwise; eyes closed is fine) and keep your head still. The script waits, pulls
both files and prints how far Reachy turned; if it hardly turned, run it again.

## B. Latency on three networks

**Done on 2026-12-10 with the Reachy 2, one network, two runs:** 380 ms median (p10 353, p90 409, 120 flips) from the
camera to the decoded picture in the headset, steady over 90 s at 14:39: row "own 5 GHz router" in
`data/latency_networks.csv`. The first run at 11:21 gave 358 ms (p10 343, p90 387) while the headset's buffer was still
shrinking. The video now goes robot →
cable → laptop → Wi-Fi → headset, so the robot stays on the cable and other networks only change the last leg. Method,
its code, the sources and why the value fell during the run: [docs/measurements/latency.md](../../docs/measurements/latency.md).
For a valid run: somebody wears the headset the whole time, head and screen still, flashing window visible, start a
minute after the app's start, and with the Reachy 2 start the clock with `~/.venvs/reachy-backend/bin/python` or the
Python below.

On the robot laptop, a screen in Reachy's view (laptop display turned towards it, window in front, Reachy still):

```bash
"$HOME/Library/Application Support/com.pollen-robotics.reachy-mini/.venv/bin/python" robot/scripts/flash_clock.py
```

Then, with the app running and showing video, once per network (laptop **and** headset on that network):

```bash
python3 presentation/poster/measure.py latency "ETH Wi-Fi"
```
```bash
python3 presentation/poster/measure.py latency "phone hotspot"
```
```bash
python3 presentation/poster/measure.py latency "own 5 GHz router"
```

Each takes 2.5 min and keeps the last minute of flips (120 samples). A second run of the same network replaces its
row. If the headset does not find the laptop on a network, switch on *Other networks* in the Mac app.

## C. Who said what: cue ablation

Three people at the table, 1–1.5 m from Reachy, all in the camera's view; Reachy looks straight ahead.

```bash
cd backend
~/.venvs/reachy-backend/bin/python scripts/record_meeting.py --people 3 --parts read --rounds 6 --note "3 people, 1.2 m"
```

Each person reads the sentence shown (English and German), Enter before and after: 36 sentences. The laptop sits in front of
the middle person, who presses Enter and stays in view; read towards Reachy, not down at the screen (turned faces do
not count for the mouth). Then, from the recording it
names (`~/reachy-data/<date_time>`):

```bash
~/.venvs/reachy-backend/bin/python scripts/replay_meeting.py prepare ~/reachy-data/<date_time>
```
```bash
~/.venvs/reachy-backend/bin/python scripts/replay_meeting.py ablation ~/reachy-data/<date_time> --out ../presentation/poster/data/ablation.csv
```

`ablation` runs the speaker labelling five times: voice only, mouth only, voice + mouth, mouth + mic, all three.
(Mic alone is not a set: the mic direction calibrates itself from the mouths, so alone it never names anyone.)

## D. Captions vs distance (skipped for now, not on the poster)

The delay hardly depends on distance (it is mostly the 0.8 s end-of-sentence wait), so this would mostly measure the
microphone. A background-noise version (quiet vs. chatter at 1.5 m) fits the "crowded bar" limitation better. To bring
it back: run the steps below, then add `distance` to the list at the end of `figures.py` and the plot to `index.html`.


One speaker in front of Reachy, normal voice; one recording per distance (1, 2, 3 m, measured from the robot):

```bash
cd backend
~/.venvs/reachy-backend/bin/python scripts/record_meeting.py --people 1 --parts read --rounds 3 --note "1 m"
```

Repeat with `--note "2 m"` and `--note "3 m"`. Then score all three (replays each through the real caption
backend in real time, so about 1 min per recording):

```bash
~/.venvs/reachy-backend/bin/python scripts/score_captions.py 1=~/reachy-data/<1 m> 2=~/reachy-data/<2 m> 3=~/reachy-data/<3 m> --out ../presentation/poster/data/distance.csv
```

WER = words of the read sentences against the final captions; delay = end of speech → final caption (median).

## Afterwards

```bash
cd ~/Documents/Coding/reachy-mini-meetings/presentation/poster
~/.venvs/reachy-backend/bin/python figures.py
./build.sh
```

`figures.py` prints `(FAKE)` after every plot that still has no data. The recordings in `~/reachy-data/` show
people: they stay outside the repo; only the CSVs in `data/` go in.

## Real app pictures

With the app showing what you want on the poster (`hud off` hides the status text, see the README, *Filming*):

```bash
python3 presentation/poster/measure.py screenshot headset-view
```

Saved as `presentation/poster/img/shots/headset-view.png`. Only people who agreed to be on the poster may be in it.
