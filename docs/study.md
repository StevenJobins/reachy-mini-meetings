# Poster study, 14.12.2026: the Reachy challenge

At the poster presentation we run the technical user study ourselves, with the visitors, in a hall. Most visitors
have little time and little wish to "try it and give feedback". So the measurement is a game, the questions are three
buttons in the headset, and what can be measured without asking is measured without asking.

Decided on 2026-12-01 (Dominic, after the meeting with Zuria and Rene on 2026-11-25):

- three things at the poster: the **Reachy challenge** in the headset, the **language station** for people without
  time, and a **QR code** with each player's result. No thumbs feedback.
- **own router plus a fixed artificial delay** instead of the ETH Wi-Fi: in the hall the latency would change over the
  afternoon, and the measurement after Christmas would not be comparable.
- **2026-12-12 (Dominic): no artificial delay any more, in either round.** With the Reachy 2 the head and the
  picture are about 0.45 s late by themselves over our Wi-Fi, and that should be the only limit; 100 ms on top made
  the round without reprojection harder to bear. Both rounds always had the same delay, so the comparison within a
  visitor is as fair as before. Every session records its `lag_ms` and each round its video delay; the January
  measurement has to run with 0 as well.

## What the challenge measures

One question: **does the latency hiding (world-locked view + room panorama) make looking at something faster and more
precise?** Pointing at a target is where latency hurts most: you overshoot, correct, or move and wait.

- **Task:** seven Christmas balls hang around Reachy. Every round starts at the white one straight ahead; then a
  coloured ball is shown at the top of the view, the visitor looks at it, and it counts once **Reachy's measured head
  pose** has stayed within 6° of it for 0.4 s (so passing through does not count). Then the next one. Six balls per
  round, timeout 15 s per ball.
- **Hits are judged on the measured head pose, not on the camera picture.** The pose is what the room sees, it needs no
  detector that a dark hall could break, and it matches the picture: the calibrated 88° field of view is right and the
  camera is not tilted against the head axes ([measurements/head-motion.md](measurements/head-motion.md)). The ball's
  place is the measured pose when Reachy looks straight at it (taught once, see *Setup*).
- **Two rounds per visitor, one per view:** world-locked (the normal app) and head-locked (the picture fixed in front
  of the eyes, no panorama: a plain video headset app). The order alternates per visitor (#1, #3, … world-locked first;
  #2, #4, … head-locked first), so learning is spread over both views. Each round visits the five balls in its own random
  order (since 2026-12-14; before, round 2 was round 1 backwards), recorded as `rounds[].sequence`. A practice of two balls comes before round 1.
- **The zone (6°) is wider than the head's mechanical play** (±3° yaw, ±2° pitch, `HeadModel` in `ViewLogic.cs`):
  small head movements do not reach the robot, so a tighter zone could not be hit on purpose. Tune it in the pilot.
- **Fixed extra delay**, 0 since 2026-12-12 (was 100 ms; `-e studylag <ms>`, the same in both rounds), on every
  target before it goes to the daemon (`RobotControl.ExtraLagS`): a stand-in for a real remote connection. The world-locked window takes it into account by itself, since the
  commanded path is recorded when a target is really sent.
- **Logged per ball:** time from cue to hit, time to first entry, entries into the zone (more than one = overshoot and
  correction), largest distance after first reaching it, robot and head path, how far the head had to turn
  (amplitude). Per round: median video delay and VR frame rate. Per frame (30/s): where the user looked, the command,
  the measured pose.
- **Questions in the headset** (big buttons, nearly everyone answers while still wearing it). Right after each
  round: the Fast Motion Sickness Scale (0 = no sickness at all … 20 = frank sickness; Keshavarz & Hecht 2011,
  *Human Factors* 53(4), validated as a single fast rating; here in steps of 2), so each view has its own rating
  (since 2026-12-12; before, it was asked once after round 2, which could not say which view caused it). The second
  rating carries what the first round left; the alternating order spreads that over both views. After round 2 also:
  which round felt more direct (1 / 2), and VR experience (never / a few times / often).
- **Nobody has to sit it out** (2026-12-12, after the first sessions: the round without reprojection made people
  sick). The card before the start says that a round takes 90 s at most (six balls, 15 s each) and how to stop.
  Whoever rates round 1 at 12 or more is asked whether to stop there or play round 2 (`StopOfferFms` in
  `StudyGame.cs`). A session stopped there goes to the laptop as incomplete: it is in `sessions.jsonl` with its
  rating, not on the leaderboard and not in `analyze_study.py`'s comparison.
- **Leaderboard:** the sum of both rounds, so it stays fair (everyone plays both views).

## What is where

| Part | Files |
|---|---|
| Game rules, pure logic, tested | `xr-client/unity/Assets/Scripts/Pose/Study.cs`, `Assets/Tests/StudyTests.cs` |
| The game in the headset | `xr-client/unity/Assets/Scripts/Robot/StudyGame.cs` (creates itself at start when switched on; no scene change) |
| Hooks in the app | `RobotControl.cs` (`ExtraLagS`, `StudyMode`, pinches to the study), `VideoWindow.cs` (`HeadLocked`), `CaptionView.cs` (`Other`: backend messages the subtitles do not use) |
| Results, leaderboard, language ratings, room loudness | `backend/src/reachy_meetings_backend/study.py`, wired in `captions.py`; `backend/tests/test_study.py` |
| Leaderboard with QR, language station | `backend/study/board.html`, `backend/study/languages.html`, served by `backend/scripts/study_screens.py` |
| The visitor's result on their phone | `xr-client/pages/study/index.html` (GitHub Pages, after a merge to `main`; the result is in the address after `#`, nothing is stored) |
| Numbers and figures for the report | `backend/scripts/analyze_study.py` |
| The Christmas look of all of it | `xr-client/pages/xmas/xmas.css` (colours), `xmas.js` (the string of balls, snow); the headset draws the same in `StudyGame.cs` |

## One Christmas look

Everything the visitors see has the same look (decided 2026-12-01): the headset game, the leaderboard, the language
station, the result card on the phone and the project website. Night blue, snow-white text, gold for what can be
pressed, a little snow, and as the one thing that stands out: the seven balls of the challenge on a string, in the
game's colours (white, red, blue, yellow, purple, green, orange), along the top of every card and page. The colours are
in `xr-client/pages/xmas/xmas.css`; `StudyGame.cs` uses the same values. The website shows it only in the season,
1 December to 6 January, and is its normal self again by itself after that (`?xmas=0` / `?xmas=1` to see it without
/ with it), with two balls on Reachy's antennas and gold instead of blue; the study's pages always. **To change it:**
the two lines `SEASON` and `FORCE` at the top of `xr-client/pages/xmas/xmas.js` (other dates, or `FORCE = "off"` /
`"on"`), then push to `main`. Reachy itself in Christmas clothes: the robot's own skins, not software.

## Setup at the poster

**Network:** Reachy's laptop **by cable** to our own travel router, the headset on its **5 GHz** network, both paired
as usual. Not the ETH Wi-Fi (many campus networks also block devices from reaching each other; for the ETH Wi-Fi this
is not checked).

**Balls:** seven Christmas balls, white, red, blue, yellow, purple, green, orange, hung so Reachy can see each one. A
suggested arc 1.5 m from Reachy's camera (three short and three long moves, alternating: 25°, 75°, 32°, 83°, 30°, 80°;
backwards 20°, 80°, 30°, 83°, 32°, 75°). Short moves stay within the live picture (half of the 88° width), long ones do
not, which the analysis compares:

| Ball | yaw (+ left) | pitch (+ down) | to the side | in front | height vs. camera |
|---|---|---|---|---|---|
| white | 0° | 0° | 0 | 150 cm | 0 |
| red | +25° | 0° | 63 cm left | 136 cm | 0 |
| blue | −50° | −10° | 113 cm right | 95 cm | +26 cm |
| yellow | −25° | +10° | 62 cm right | 134 cm | −26 cm |
| purple | +55° | −15° | 119 cm left | 83 cm | +39 cm |
| green | +60° | +15° | 125 cm left | 72 cm | −39 cm |
| orange | −20° | 0° | 51 cm right | 141 cm | 0 |

The head's meeting limits are 35° up and 20° down; Reachy turns up to 100° each way. Photograph the setup and measure
it, so it can be built the same way in January.

**Switch the headset to the study** (remembered; `-e study off` switches back to the meeting app):

```bash
$ADB shell am start -n ch.ethz.reachymeetings/com.unity3d.player.UnityPlayerGameActivity -e study on -e studylag 0
```

Do the guided tour once before (or skip it): the study waits while it is open.

While the app runs, the laptop switches it without adb: `./demo.sh challenge`, and `./demo.sh with` / `without` for
the meeting app with or without reprojection ([demo-2026-12-14.md](demo-2026-12-14.md), the runbook for the stand).

**Teach the balls** (once, and again whenever something moved): on the start card, *Setup*. A golden ring marks
Reachy's camera centre on the video. Look at a ball until it sits in the ring, hold still, pinch its tile: the measured head
pose is stored (refused with *Hold still* while the head moves more than 1° in 0.5 s). The places are on the headset
and go with every result to the laptop.

**The two screens** on the laptop (or a second one), with the caption backend running (Mac app or `./start_meeting.sh`):

```bash
python3 backend/scripts/study_screens.py
```

(It serves this checkout on 127.0.0.1 only, so the pages find the Christmas files in `xr-client/pages/xmas/`.)

- **Leaderboard** (`board.html`): today's top 10, the last player's time, place and a QR code to their result. Click a
  row to type a name (first names or nicknames only).
- **Language station** (`languages.html`): "say a sentence to Reachy in your language" in turn in twelve languages;
  what Reachy heard, the translation, and two big buttons (also keys Y / N) for whether it was right; a wall of the
  day's languages; the hall's noise floor. *Start* and *Stop* (one button, or space), so it is clear when Reachy
  listens: what is said between the two presses is the sentence, shown when it is finished (no live text; long
  ones in smaller letters). It stops by itself after 30 s. The page's words are English unless `?lang=de`. The button says what Reachy does: *listening*, *hears you* (the room is
  8 dB over its noise floor, or live text came), *thinking* (quiet again, the sentence not written yet).
  - With Reachy's own microphone (simplest): start the backend with `--langs any` (it detects only German and English
    otherwise). The translation then goes into the headset's language.
  - With a separate microphone, better in a loud hall and independent from the headset: a second backend on another
    port, e.g. `reachy-captions --mic "<USB mic name>" --port 8767 --langs any --target en --speakers none --summary none --vision-camera none --daemon "" --voice-out none --no-focus-mic`,
    then `python3 backend/scripts/study_screens.py --languages-ws ws://localhost:8767 --target en`.
    The ratings then go to that second backend, which writes them into the same default folder
    (`languages.jsonl`); not tried.
- The noise level is dBFS of the microphone signal, not calibrated dB(A). Hold a phone sound meter next to Reachy once
  and note both numbers.

## Per visitor (about 2 minutes)

1. Put the headset on them; they pinch **Start**, read one card, pinch **Go**. Where they look then is straight ahead.
2. White ball, two practice balls, countdown, round 1. The sickness question and a short break card, then round 2
   with the other view.
3. Three questions (sickness again, which round felt more direct, VR experience), then their time. They take the headset off; the leaderboard shows their place and the QR code.
4. Someone gives up: **both hands pinched for 1.5 s** in a round ends the session (nothing is sent). After a high
   sickness rating for round 1 the headset offers to stop by itself.

The result is saved on the headset first (the app closes about 2 s after the headset is taken off) and sent again
until the laptop confirms it; the laptop keeps each one once. Results on the headset: `files/study/<id>.json` in the
app's data folder.

## Data and analysis

The backend writes to `~/Documents/Reachy Study` (`--study-dir`; `none` = off): `sessions.jsonl` (one line per
visitor), `traces/<id>.csv`, `languages.jsonl`, `names.json`.

```bash
python3 backend/scripts/analyze_study.py --day 2026-12-14
python3 backend/scripts/analyze_study.py --day 2026-12-14 --day 2027-01-20 --out report/study   # before / after
```

`summary.md` with the tables (Wilcoxon signed-rank per visitor, rank-biserial r, binomial test for the preference),
`items.csv`, `people.csv`, and with matplotlib `paired.png`, `amplitude.png`, `days.png`, `languages.png`.

**For the January comparison** the conditions must be the same: the same balls at the same places (compare `targets`
in `sessions.jsonl`), the same `lag_ms`, zone and hold time, the same router. Otherwise the before / after plot shows
the setup, not our fixes.

## Not tried yet (2026-12-01)

- **Nothing of it has run in Unity or in the headset.** The C# compiles against the Unity 2021.3 reference assemblies
  (with stand-ins for WebRTC, Input System and XR Hands), and all 96 EditMode tests pass under .NET 8, including the 9
  new ones; the APK is not built. To do: build, then a pilot with 3 to 4 people this week to tune zone, hold time,
  extra delay and the cards' size and place.
- The head-locked view and the panorama switching off, the sounds, the arrow and the cards: not seen.
- The backend part is tested (7 tests, plus once through the real WebSocket server); the screens were looked at as
  pictures in Chrome with a fake backend, and the QR code decoded from that picture. Not tried with a real backend,
  not on a phone, and the result page only goes live after a merge to `main`.
- The language station with Reachy's microphone in a loud room, and the second-backend setup.
