# Poster measurements: run sheet

Three measurements replace the orange placeholder plots (D is skipped for now). Each one writes a file into `presentation/poster/data/`;
then `figures.py` + `build.sh` redraw the poster and the orange frame goes away by itself.

## Status, 10 Dec: the poster is now about the Reachy 2

The Mini's head motors are broken, so the poster (`poster-a1.pdf`) shows the Reachy 2 and **all three measurements
are still open**; nothing was recorded on the Mini either. Everything in an orange dashed frame on the poster is fake.

| # | On the poster | What to measure on the Reachy 2 | Ready? |
|---|---|---|---|
| A | column 2: the big error number (now a fake 0.20°) and the sweep plot | head sweep ±30° | script ready; needs the `reachy-r2` branch running |
| B | column 1: "— ms" and the latency plot | camera → headset delay on 3 networks | script ready; needs the `reachy-r2` branch running |
| C | column 3: the big % (now a fake 87 %) and the stacked bars | who said what with voice, mouth, voice + mouth | **not yet:** `record_meeting.py` cannot read the Reachy 2's camera |
| – | column 1/hero: the view in the headset (now a drawing) | a screenshot, see *Real app pictures* | needs the `reachy-r2` branch running |

Not to be redone: translation times (column 4) and the voice mix-up plot (column 3) are real and do not involve the robot.

Before A and B (all on branch `reachy-r2`, which has never been compiled in Unity or run on the robot):

1. Build the headset app from `reachy-r2` and install it.
2. Start with `./start_meeting.sh --r2 <robot address>` and check that video and head following work.
3. Somebody keeps a hand at the robot's emergency stop while the head turns.
4. For B the video goes robot → headset directly: robot, laptop **and** headset must be on the measured network
   (*phone hotspot* means the robot joins the hotspot too). `flash_clock.py` runs with
   `~/.venvs/reachy-backend/bin/python robot/scripts/flash_clock.py`, its screen in front of the robot's **left** head camera.

For C the poster no longer shows the microphone direction (the Reachy 2 has no microphone array): only the rows
*voice*, *mouth* and *voice + mouth* of `ablation.csv` are drawn. The people sit or stand 1–1.5 m in front of the
robot; no table is needed.

The commands below are unchanged.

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

## A. Head sweep

```bash
python3 presentation/poster/measure.py sweep
```

Restarts the app with `-e sweep 1`: Reachy turns ±30° by itself for 24 s while the app records where it puts the
video. Wear the headset (it sleeps otherwise; eyes closed is fine) and keep your head still. The script waits, pulls
both files and prints how far Reachy turned; if it hardly turned, run it again.

## B. Latency on three networks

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
