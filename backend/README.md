# backend

Streaming, speech-to-text, translation, text-to-speech and meeting copilot (notes, summary, action items).

## Live captions for the speech bubbles (`reachy-captions`)

Python package `reachy_meetings_backend`. The pipeline:

```
room mic ──► Segmenter (VAD) ──► Whisper ──► DeepL translation ──► ws://127.0.0.1:8766 ──► headset
                                                ▲
             robot bridge state (DoA) ──────────┘ speaker direction per utterance
```

- **Where it runs:** once, on the laptop the robot is plugged into (Mac, Windows or Linux). The headsets only open the web page and receive finished captions, so they need nothing installed.
- **Mic:** the Reachy Mini Lite shows up on the laptop as a USB audio device, so the captions read the room audio directly. The robot process doesn't have to forward it. If no device matches `--mic` (default `Reachy`), the default mic is used, which is handy for testing on a laptop.
- **Segmenter:** neural voice activity detection (**Silero VAD**, ONNX, ~2 MB, downloaded once into `~/.cache/reachy-meetings/`), so motor noise, clicks and the robot's own sounds don't start an utterance. Fallback without `onnxruntime`: loudness threshold over the room noise. First *partial* 0.5 s after someone starts talking, then every 0.6 s; *final* after 0.7 s without speech.
- **Hallucination filter:** Whisper invents text on noise ("Vielen Dank.", "Untertitelung des ZDF", "1,0, 1,0, …"). Segments with high no-speech probability, low confidence or heavy repetition are dropped, and so are these classic phrases (`stt.plausible`).
- **Live translation:** partials are translated too (DeepL, throttled: ≥ 15 new characters and ≥ 1.2 s apart), so the bubble is readable while the person still talks. This roughly doubles the DeepL character use.
- **Whisper:** the engine and models are picked from the hardware (override with `--engine`, `--model`, `--partial-model`):

  | Laptop | Engine | Final text | Live partials |
  |---|---|---|---|
  | Mac with Apple Silicon | `mlx-whisper` (GPU) | `large-v3-turbo` | `small` |
  | NVIDIA GPU (Windows/Linux) | `faster-whisper` (CUDA) | `large-v3-turbo` | `small` |
  | CPU only (Intel Mac, most Windows laptops) | `faster-whisper` (CPU) | `small` | off (too slow) |

- **Translation:** DeepL translates each final utterance. It gets the last 3 utterances as context. If an utterance is already in the target language, it isn't translated. Claude is an optional, paid alternative (`--translator claude`, install with `pip install -e ".[claude]"`), and it also fixes ASR errors like "Büdree" → "Budget" from context.
- **Direction:** reads `speaker_doa_rad` from the robot bridge (`ws://localhost:8765`). This only works when the robot runs *with* media, so not with `--no-media`.

Measured on an M1 Pro with a 4.5 s German sentence: the final text arrives about 1.6 s after the speaker stops (with `--lang de`). Auto language detection adds about 1 s. CPU-only path, measured on the same Mac: `small` takes ~3 s per sentence and makes more mistakes ("Budget" → "Büderey").

### Setup

Keep the venv **outside OneDrive**. Inside the synced folder, OneDrive blocks reading freshly installed files, and imports hang for minutes.

```bash
cd backend
uv venv ~/.venvs/reachy-backend --python 3.12
VIRTUAL_ENV=~/.venvs/reachy-backend uv pip install -e ".[dev]"
source ~/.venvs/reachy-backend/bin/activate
```

On the first start, the Whisper models are downloaded into the HF cache (~1.6 GB on Mac/GPU, ~0.5 GB on CPU).

**DeepL key:**

1. Sign up for the free *Developer* plan at deepl.com/pro-api. Our key reports a limit of 500,000 characters (check yours with `deepl.Translator(key).get_usage()`). A meeting hour is roughly 50,000 characters, so that's about 10 meeting hours. Measured: ~0.4 s per sentence. Once the credit is used up, you need the paid *Growth* plan (from 23.80 € per month, as of 2026-10).
2. Copy the key from deepl.com/your-account/keys.
3. Set it in your shell:
   - macOS / Linux: `echo 'export DEEPL_AUTH_KEY="..."' >> ~/.zshrc` (or `~/.bashrc`), then open a new terminal
   - Windows (PowerShell): `setx DEEPL_AUTH_KEY "..."`, then open a new terminal

Without a key, `reachy-captions` still runs, but shows untranslated captions.

### Run

```bash
reachy-captions --target en                    # any spoken language, bubbles in English
reachy-captions --lang de --target en          # force German
reachy-captions                                # auto-detect the spoken language per utterance
reachy-captions --file test.wav --translator none --robot ""   # without room/robot/DeepL key
python scripts/print_captions.py               # shows what the headset receives
```

Make a test file: `say -v Anna -o t.aiff "Guten Morgen zusammen." && afconvert -f WAVE -d LEI16@16000 -c 1 t.aiff test.wav`

Headset over USB: `adb reverse tcp:8766 tcp:8766`

Unity app: nothing to set here. Since 2026-11-13 it reaches this server through the gateway (`robot/scripts/gateway.py`, started by the *Reachy Meetings* app on the laptop or by `./start_meeting.sh`), which checks the headset's token and forwards to `127.0.0.1:8766`; the server keeps its default `--host 127.0.0.1`. `scripts/start_for_headset.sh` and `--host 0.0.0.0 --lan-secret` are the earlier way and no longer used by the app. A network host without a secret is refused, because anyone on the Wi-Fi could listen to the room.

### Wireless headset (`--tunnel`)

The page is served from GitHub Pages over https, so the headset can only reach this server over `wss` with a valid certificate; `ws://localhost` only works on the Mac itself or over USB. `reachy-captions --tunnel` opens a Cloudflare quick tunnel (`brew install cloudflared`, no account) and posts its address (random, new on every start) to the ntfy.sh topic `reachy-meetings-xr-captions`; the page looks it up there (`tunnel.py`, `captions.js`). Nothing to enter on the headset.

Access: the address is public, so clients through the tunnel must first send their Hugging Face sign-in (`{"type": "auth", "hf_token": ...}`, the page does it automatically); the server checks the account with Hugging Face and closes the connection (code 4001) unless it is allowed. Default: the account this Mac is signed in with (`huggingface-cli login`); teammates: `--allow-hf name1,name2`. Local and LAN clients are not checked (as before). Tested: no sign-in → nothing sent, closed after 10 s; wrong token → 4001; the Mac's account → hello, captions, audio.

Signed address (code review 2026-10-08): the ntfy topic is public, so anyone could post their own address and collect the HF sign-in token the page sends there. The backend therefore signs the address with an ECDSA P-256 key kept in `~/.config/reachy-meetings/tunnel_key.pem` (created on first start, never in the repo) and posts `{"url", "ts", "sig", "key"}`; the page only connects to `wss://<name>.trycloudflare.com` addresses with a valid signature (WebCrypto) from a trusted key, not older than 13 h. Dominic's Mac key is built into `captions.js`; the key of another laptop is logged when its backend starts (`Tunnel signing key ...`) and can be pasted into Settings → *Trusted backend keys*. Tests: signature roundtrip (Python) and verification with WebCrypto in node (valid: true, tampered address: false).

Other hardening from the same review: the server listens on `127.0.0.1` by default (0.0.0.0 gave anyone on the Wi-Fi the room audio without sign-in; the https page cannot reach a LAN address anyway); an HF check that fails because of the network is no longer cached as "rejected"; `api.trycloudflare.com` (in cloudflared's error lines) is no longer mistaken for the tunnel address.

Unplugging and re-plugging the robot: the mic callback just stops (no exception) and PortAudio keeps its old device list, so captions, speech detection and room audio stopped for good. `MicSource` now reopens when no audio arrived for 2 s (re-initializing PortAudio for a fresh device list, waiting while the device is missing); a failed playback in `voice.py` asks for the same and retries once.

`--require-mic` exits at once when the Reachy mic is missing (instead of falling back to the Mac mic), for running it as a background service that is restarted until the robot is plugged in.

Tests, without models, mic or network: `pytest -q`

### Recording a test meeting

`python scripts/record_meeting.py --people 3 --note "table, 1.5 m"` records the robot camera (1080p), the room sound (channel 0 as the backend hears it, plus all channels), and the daemon's mic direction and head pose about 10 times a second, into `~/reachy-data/<date_time>/` (never into the repo: the recordings show people). It only reads, the robot is not moved. It leads through three parts and writes the labels: everyone reads sentences in English and German (who spoke when, and the reference text for word errors), one person talks from one spot with the head at 0°, +30°, −30° (is the mic direction relative to the head or the body?), then free discussion. Stop the caption backend first if the camera is busy. Checked on the robot on 2026-11-10: 56 frames/s, 2 audio channels, 9 state readings/s.

Two scores from such recordings (for the poster, `presentation/poster/MEASUREMENTS.md`):
- `scripts/replay_meeting.py ablation DIR --out FILE`: the speaker labels with only some cues (voice, mouth, voice + mouth, mouth + mic, all three; `run --cues` for one set). The cues left out are removed from the input, as if that sensor gave nothing. Checked on a synthetic recording only (2026-12-04).
- `scripts/score_captions.py 1=DIR 2=DIR ...`: word error rate and caption delay per recording (e.g. per distance). Replays `room.wav` through this backend in real time (`--file`, translation, notes, camera and robot off) and scores the finals against the read sentences. Checked on sentences spoken by macOS `say` (2026-12-04): 0 % WER, 0.80 s from end of speech to final.

### Your voice in the meeting language ("Translate" button)

With 🌐 *Translate* on, the headset sends your voice to this server (binary frames, int16 PCM, 16 kHz mono) instead of straight to the robot. A second VAD cuts it into sentences; Whisper transcribes each one (your language is detected per sentence, `--lang` does not apply to your voice), DeepL translates it into the **meeting language**, and macOS speech synthesis speaks it on the Reachy speaker, played straight to the USB audio device (`voice.py`). Sentences are spoken strictly in the order you said them. The page shows what Reachy said above the dock (`me` message). While Reachy speaks, the room mic is ignored for captions and speech detection (+0.4 s echo), so its own voice neither becomes a bubble nor turns the head. **The room sound to the headset goes on** (since 2026-11-18; before, it was silent meanwhile, and in a headset test whoever talked in the room at the same time was not heard). Against a loop (Reachy's voice out of the headset's speakers, into the headset mic, translated again), a sentence of yours that repeats what Reachy is saying or has just said is not said again (`echo_of` in `captions.py`, logged as `[me] not said again …`). `--half-duplex` brings the silence back, for the case that you hear your own voice back from the room. When the page stops sending (Translate off, muted: `voice_end`, or 1 s without frames), the sentence you were saying ends there instead of being glued in front of the next one.

**Transcribe only** (the Unity app with *Translate me* off; with it on the app sends `"speak": true`): `{"type": "me_mode", "speak": false}` keeps the same path but stops after Whisper: no translation, no synthesis, just the `me` message for the "You" subtitles. The app plays your real voice on Reachy over WebRTC itself, so while you speak (+0.6 s after your last word, `ECHO_S`) the room mic is ignored for captions; the room sound to the headset goes on, as when Reachy speaks. Only speech counts (the VAD on your voice), not every frame the headset sends: until 2026-11-18 it was 0.8 s after the last frame, and since the headset's gate stays open 0.6 s after the last word, the room was deaf for 1.4 s after everything you said, also after a noise that opened the gate.

#### Who is who, and who said it (2026-11-18, second pass)

The headset shows a name tag above every face all the time ("Speaker A", "Speaker B", ... or the name the person gave), and everything said stands in the subtitles under the same name and colour. For that the backend keeps **participants** (`roster.py`): everyone the camera has seen, plus voices nobody has been seen speaking with yet.

**What was wrong** (backend log of the headset test on 2026-11-18, 14:52–15:06, two people): (1) *one face became five people* (at −45°, −29°, 0°, 27°, 33°): a person was only a direction in the room, and while Reachy's head moves the head angle lags the picture, so votes and labels split over the copies; (2) *two voices nearly as alike as one voice to itself* (WavLM: `similarity 0.83 0.84`, `0.86 0.85`; the same person 0.84–0.98, two people up to 0.85); (3) nothing but the voice when nobody was in the picture (the robot was asleep with its head down from 14:59 on).

**What is used now, per utterance** (`fusion.py`):

| Measurement | From | Used for |
|---|---|---|
| The face itself | SFace embedding of each followed face (`vision.py` `FaceId`, OpenCV, 37 MB) | a person stays that person when the head turns, they change seats, or the track is lost (`people.py`) |
| Face track | `vision.py` follows a face from frame to frame | the same person without a break, also while the head turns |
| Direction of the face | head angle at the time of the camera frame (`doa.py` `pose_at`, read 10×/s) + place in the picture | where the tag goes; who it is only when the face is not known yet. While the head turns faster than 20°/s nobody new is taken in and places are not moved |
| Mouth | jaw opening, 20×/s | who talks among the people in the picture; and, new, *not them* when seen with a still mouth: votes against a voice being theirs |
| Voice | CAM++ embedding (`speakers.py`, ONNX, 28 MB, 35 ms per 3 s) | who talks when not in the picture; tied to a person by the mouth votes |
| Mic direction | XVF3800, head-relative | calibrated against the faces as before; new: each voice remembers where the mic hears it from, which breaks ties between similar voices (±0.05 on the similarity) and marks an utterance "heard from elsewhere" (not learnt) |
| What is said | `names.py` | "My name is Anna", "Hallo zusammen, ich bin Kevin": the participant's name |

**A new voice is founded** when an utterance is unlike every known voice (< 0.25) or when *two* doubtful utterances sound like each other and less like any known voice (the earlier one is relabelled). One odd-sounding sentence therefore founds no "Speaker C", and a voice similar to a known one is still found by its second sentence. A voice learns only from clear matches (≥ 0.60).

**Measured, not guessed.** Three tools, all in `scripts/`:

- `eval_voices.py bench`: voice models on LibriSpeech test-clean (40 speakers) as a far microphone hears them (simulated reverb RT60 0.5 s + noise; the robot's own mic chain is *not* in it). CAM++, room, 3 s clips: equal error rate 2.7 %; the same speaker 0.52–0.68 (5th percentile–median) to their mean voice, the most similar other speaker 0.40–0.51 (median–95th); 1.5 s clips are much worse (9.3 %), 6 s better (1.2 %). ResNet34 (3.3 %) and WeSpeaker's CAM++ (2.5 %) are no better and 1.2–3× slower.
- `eval_faces.py`: 1000 LFW photo pairs through the same steps as the camera, shrunk to robot sizes: about 3 % wrong from 60 down to 18 px between the eyes (5.8 % at 18 px in dim light); two people at most 0.45 alike, the same person 0.46–0.49 at the 5th percentile, which is where `FACE_SAME` 0.42 / `FACE_OTHER` 0.15 come from.
- `eval_scenarios.py` (`tests/sim.py`): whole meetings through `people.py` + `fusion.py` + `roster.py` with **real voice embeddings** and a simulated camera and mic (numbers from the robot's logs). Label right / wrong / none, 10 meetings of 60 utterances each, 2026-11-18:

  | Situation | right | wrong | none |
  |---|---|---|---|
  | two at the table, in view | 99 % | 0 % | 1 % |
  | two with similar voices (the most similar pair of the 40), in view | 99 % | 0 % | 0 % |
  | two 8° apart, in view | 99 % | 0 % | 0 % |
  | similar voices and 8° apart | 98 % | 1 % | 0 % |
  | one in view, one never in the picture | 95 % | 3 % | 2 % |
  | nobody in the picture | 94 % | 2 % | 4 % |
  | nobody in the picture, similar voices | 91 % | 7 % | 2 % |
  | ... and the mic points the same way for everyone | 92 % | 6 % | 2 % |
  | three, Reachy's head follows the talker | 99 % | 0 % | 1 % |
  | three, head follows, similar voices | 98 % | 1 % | 0 % |
  | far faces, found in 15 % of the frames | 98 % | 0 % | 2 % |
  | four, two of them never in the picture | 92 % | 5 % | 3 % |

  The same meetings run in `tests/test_scenarios.py` with floors a little under these numbers. In every scenario with faces the tag above a head was that person's speech label ≥ 99 % of the time (90 % with four people, two unseen), and one person never became two.
- Also run once: the real backend on a recording of two LibriSpeech speakers taking turns (`--file`): 10 of 10 utterances labelled right, similarities 0.76–0.88 to the own voice and 0.09–0.18 to the other. And `vision.py` + `people.py` on LFW photos pasted into 1080p frames: two people stay two through a head turn and are the right ones after swapping seats with other photos of them.

**Third pass (2026-11-23, branch `speaker-recognition`), after the headset test of that morning** (backend log, two people, one of them wearing the headset in the picture, a very dark picture: brightness 31-44 of 255). What went wrong: the two became **7 people** (copies of one face at the same place, places jumping by up to 60°, one person kept 13 min after last seen); **22 of 33 utterances went to voice 1**, which never got an owner because its mouth votes were spread over the copies; a mouth clearly talked in 11 utterances and a person was chosen in 4 (the rest blocked by copies "seen too rarely to judge"); 16 utterances were under 2.5 s, and a doubtful short sentence of the second speaker went to the only known voice (0.46). The voice model itself told the two apart (long utterances 0.61-0.77 to voice 1, the other person 0.15-0.26). Changes:

- `people.py`: two detections whose boxes overlap in one frame are one face (not two people "seen side by side", which forbade merging them); two people at the same place seen in turns within 3 s are one; a face is not matched by its looks to someone seen > 30° away a second ago; people seen only briefly (< 100 frames) are forgotten after 20 s; the headset gets tags only for people seen in the last 10 s (2 s for the brief ones), `People.shown`.
- `people.py` `talker` / `fusion.py`: someone seen too rarely to judge blocks a decision only if what was seen of their mouth moved.
- `fusion.py`: a doubtful voice match (0.40-0.60) no longer goes to the only known voice below 0.50, nor to the closest of several unless it is 0.15 ahead: no name, and no mouth vote for it.
- Live text and the "speaking" mark: the mouth that moves most over the last 1.5 s (`People.liveliest`), as in the web app of October, instead of waiting for a clear lead.

Measured in `tests/sim.py` `field_scenarios` (the troubles of that test, alone and together; 6 meetings each, before → after): a face that comes twice now and then 94 % → 99 % right, tags 4.0 → 2.0 for 2 people; things taken for faces: tags 5.6 → 2.5 for 2 people; all of it together: right 68 % → 76 %, labels above heads right 33 % → 83-87 %, 21 → 7 people, tags 8.4 → 2.6 for 1.4 in view. The 13 scenarios of 2026-11-18 stay at 84-100 %. Floors in `tests/test_scenarios.py` (`FIELD_FLOORS`); the code before fails three of them. What is left in "all of it": utterances under 1 s get no name (no voice, mouth not judged), and the person whose face cannot be known (headset on) is now and then taken in twice. **Not yet tried on the robot.**

**Fourth pass (2026-11-23, same branch), on a recording** (`scripts/record_meeting.py`: two people in front of Reachy without the headset, reading 8 sentences in turns, then 2 minutes of free talk; replayed as if live with `scripts/replay_meeting.py`, which runs `people` / `fusion` / `roster` of any git revision on the recorded faces and voices). Faces were fine (2 people, 2 tags), but **every sentence went to one speaker** (main and the third pass alike: 4 of 8 read sentences right). The reason was the mouth: one reader hardly moves the jaw (jawOpen 0.006-0.011 while reading aloud), the other smiled and nodded while listening (0.026-0.033), so the first sentence tied the voice to the listener and the owner rule carried that on. Changes:

- `vision.py`: each face also carries `lips`, the gap between the lips (three points of the inner lips) over the face height, from the landmarks.
- `people.py`: the mouth reading is `lips` (× 2, to read like jawOpen in the thresholds) when there, and its movement is the standard deviation of its *fast* part (minus a running mean over 9 readings, ~0.5 s): a smile or a nod is slow, syllables are fast. Per 1.5 s window during the read sentences the moving mouth was the reader's in 71 of 77 windows (jawOpen with the plain standard deviation: 51 of 77).
- `tests/sim.py` `recorded_scenarios`: a reader with a still jaw, a listener who smiles, glasses with twice the landmark noise; faces carry `lips`. Labels above heads right 50 % with jawOpen alone, 100 % with the lip gap (`test_a_still_jaw_and_a_smiling_listener_are_told_apart_by_the_lips`).

Replay of the recording: **read sentences 4 right, 4 wrong → 7 right, 0 wrong, 1 without a name**, 2 participants (before 1). The other simulated scenarios are unchanged (95 % overall). Tried and left out, for lack of evidence: raising the owner rule's voice threshold (LOW 0.30 → 0.40) and not using it when another voice is clearly closer changed nothing in the simulation or on the recording; splitting 15 s pieces where the voice changes (3 s windows) would have split one piece of the free talk, and that piece was one person (laughing?); the other person's 2-4 s interjections are shorter than the windows. On this recording the same person's sentences were 0.53-0.76 alike, two people's 0.20-0.59: one sentence alone often cannot tell them apart, the mouth has to. Two people and 8 sentences are little: **a longer recording with more people is needed before the thresholds are moved**.

**Not measured yet, needs the robot and people** (`python scripts/record_meeting.py --people 3`, then read the `who:` lines): the voice model through the robot's mic chain (beam forming and noise suppression change a voice); faces turned far to the side (the test photos are mostly frontal; such faces are not embedded, `EMB_FRONTAL`); how often a listener's mouth moves in a real meeting (simulated: 15 % of the utterances); whether the mic direction separates people in your room (in the log of 2026-11-18 one voice came from −14° ± 6.5°, the other from about −2°).

**Protocol:** `caption.speaker` is now the participant (not the voice), with `"name"`; a final comes again when its speaker or name turns out later. New message `people` (5×/s): everyone seen, with participant number, name, place and `speaking`. `faces` gained `track`. Face embeddings never leave the backend.

**Names** (`names.py`): only what people say of themselves, in de/en/fr/it/es; "I'm X" / "ich bin X" count only in an introduction (a greeting in the sentence, or nothing but the name) and never for words like *Student*, *Schweizer*, *sorry* (54 test sentences). A name said about someone else ("thanks, Anna") is not used: a wrong name above a head is worse than "Speaker A". The meeting notes get the same labels (`Anna: ...` in the transcript), so action items can say who.

**Who is talking** (`speakers.py`): every utterance gets a voice embedding (CAM++ from 3D-Speaker, ONNX with `onnxruntime`, no torch; the mel filterbank is computed in numpy and checked against Kaldi's) and is matched against the voices heard so far (cosine similarity to each voice's mean, up to 8 voices). `--speakers none` turns it off. Utterances of 6 s or more are embedded in ~3 s windows, so a second voice inside one utterance is noticed. Until 2026-11-18 it was WavLM (`microsoft/wavlm-base-plus-sv`, 380 MB, torch).

**Finding the faces** (`vision.py`, `FaceFinder`, 2026-11-11): the detector inside MediaPipe's landmarker looks at the whole picture shrunk to its small input, so a face that is small in the wide-angle image (someone 2 m away, a face on a phone) was not found, whatever the resolution; in a dim room the same test with a face in view gave 0.0 faces per frame. Now one piece of the picture is searched per frame (the whole, then six overlapping parts), and a face once found is followed in a close crop around it: the same face in the same seconds, 168 of 170 frames, 25 ms per frame. Dark crops (mean under 90/255) are brightened first (gamma 0.5).

**Where the speaker is** (`people.py`, first version 2026-11-10, thresholds not yet set from recordings): the faces from `vision.py` become people by their direction in the room (head yaw + angle in the image, re-identified within 12°). Every final utterance of a voice is a vote for the person whose mouth clearly moved most meanwhile; a voice belongs to a person after 2 votes with a clear lead. Captions then carry `"at"` (direction of that person's face in the robot base frame), also when the mouth was not seen this time or the person is out of the picture; `null` when not known, and the headset falls back to the subtitle panel.

#### Who said it: voice + mouths + mic direction (`fusion.py`, 2026-11-18, first pass; numbers and thresholds above replace the ones here)

**Why it failed before** (log of the headset test on 2026-11-18, two or more people in the room): (1) *the voice merged people*: every final updated the matched speaker's mean voice, including 12–15 s utterances that may hold two people (turn-taking without a 0.8 s pause stays one utterance), so speaker 1's mean drifted towards everyone and nearly every utterance matched it at 0.82–0.98, while the clearly different ones came at 0.69–0.79; (2) *one face became several people*: two of `FaceFinder`'s tracks could follow the same face, so one face came three times per frame (3.8 faces per frame; three "people" with identical mouth readings), no mouth could stand out, and the votes for the voice split between the copies; (3) *the voice and the mouth were used one after the other*, never weighed against each other, and (4) *the mic direction was not used at all* for who it was (in an earlier test it pointed at 40–53° for everyone).

**Design.** Per final utterance, every person `people.py` knows (in the picture or not) gets a score from three cues; the caption goes to the best one if the score is ≥ 1 and 1.5 ahead of the next, otherwise to nobody (subtitle panel: a bubble at the wrong face is worse than none).

| Cue | Evidence | Score |
|---|---|---|
| Mouth (camera) | moves clearly most during the utterance (≥ 0.02 and 1.5× everyone else) / moves, not clearly most / seen with a still mouth (< 0.008) / in the picture but seen too rarely to judge | +2 / +1 / −1 / +1 ("may have been them") |
| Voice (WavLM) | this voice belongs to the person (earlier mouth votes, as before) / the person owns another voice | +1.5 / −1 |
| Mic direction (XVF3800 DoA) | how far the person's direction is from where the mic points, after the learnt offset; only once calibrated | −1.5 … +1.5 |

- **The mic direction calibrates itself in each meeting.** Whenever the mouth alone clearly shows the talker and the mic direction was steady during the utterance (spread < 30°), the error *mic − face direction* is kept (last 30). The mic counts only once there are ≥ 4 such errors, from at least two people ≥ 25° apart, with a robust spread ≤ 20°; their mean is subtracted as an offset (so a mic relative to the body instead of the head, or a constant bias, still works). A mic that points the same way for everyone never passes this, and then counts nothing. Once it does, it places people who are out of the picture and breaks ties the camera cannot.
- **The voice id is decided with the other cues.** Similarity ≥ 0.88: that voice. 0.70–0.88: if the mouth/mic point clearly at a person who owns a voice that is ≥ 0.70 similar, it is theirs; if that person owns no voice yet and the closest voice is someone else's, a new voice (≥ 2.5 s); otherwise the closest voice above `--speaker-threshold` or a new one, as before. **Only clear or confirmed utterances teach a voice's mean**, so it cannot drift over everyone.
- **Mixed utterances**: when some 3 s windows sound like someone else (< 0.70 to the main voice), only the main voice's windows count for the voice, and the utterance casts no mouth vote (its mouth window holds two people).
- **No feedback loop**: votes (voice ↔ person) and mic calibration come only from the mouth (`People.talker`), never from the fused answer.
- **One behaviour changed**: a voice's owner who is in the picture with a still mouth while their voice talks no longer gets the bubble (the voice and the mouth disagree; maybe two people share one voice id).
- **Duplicate faces**: `FaceFinder` drops a track that follows the same face as another one.
- Protocol unchanged (`speaker`, `at`). Each final logs its decision: `[12] who: voice 1 (clear, 6.4 s, similarity 0.93 0.71, windows [0.97, 0.95]); person 3; p1 -1.0 (still -1.0) | p3 +3.5 (talks +2.0 voice +1.5); mic 12.0`.
- Tests: `tests/test_fusion.py` (no models): the mic with an offset is calibrated and then finds people out of the picture; a mic stuck at one direction, or checked against one person only, never counts; the mic breaks a tie with a face seen too rarely; a doubtful voice goes to the person seen saying it; doubtful matches no longer drag a voice over everyone (and did before); the camera splits a similar voice into a new one; mixed utterances cast no vote; windows notice a second voice; one face followed twice is reported once.

**Still to try in a real meeting** (2–3 people around the table, `record_meeting.py` for a labelled recording, then read the `who:` lines in `~/Library/Logs/reachy-meetings/backend.log`):
- [ ] The weights and thresholds (`fusion.py`: `QUIET_STD`, `HIGH`/`LOW`, `ACCEPT`/`MARGIN`; `speakers.py`: `WIN_SAME`) are first guesses from one log; set them from a labelled recording.
- [ ] Does the mic calibration ever pass? Look for `mic` terms in the `who:` lines. If not: is the DoA relative to the head or the body, and does the adaptive beam (`micarray.py`) hide the direction? Reading the raw DoA per utterance against who spoke settles it.
- [ ] Mixed utterances: how often does a 15 s utterance hold two people, and is 0.70 between windows the right line (the `windows` in the log)? If often, cut utterances at a voice change instead of only marking them.
- [ ] One person still splits into two people when Reachy's head turns (2026-11-18: people at −23°, −34°, −42° that were probably one or two faces); `REID_DEG` / `MERGE_DEG` in `people.py`.
- [ ] The headset user in the same room as Reachy is captioned as a room speaker (known, see COORDINATION 2026-11-13); it will get a voice id of its own.
- [ ] A stronger voice model (ECAPA-TDNN from SpeechBrain) if WavLM's far-field similarities stay this close (0.69–0.79 between people); new dependency, not tried.

**Spoken languages:** auto-detection only picks among `--langs` (default `de,en`; `any` = all). Without it, short far-away clips came out as Czech or Polish. A final's language is the large model's guess on the whole utterance (since 2026-12-12; before, the fast model's guess on the first seconds of live text, and German through the Reachy 2's microphones came out as English, which Whisper then translates). It costs no time: the encoder's result is kept for the text (`stt.EncodeOnce`), and for the retries on unclear sound, which held up every caption behind them for 5 to 30 s. A language guessed surely (0.8) in two utterances of the last 10 min counts three times in an unsure guess. Measured on the Reachy 2's microphones: 36 read sentences, wrong language in 1 before and 0 after; of 17 utterances at the stand, three German ones were Chinese or English before and German after. The live text keeps the fast model's guess and is in another language than its final more than half of the time there, so the language station shows finals only.

**Languages** (page Settings, and in VR ⋯ → 🤖 *Reachy: …* / 💭 *Bubbles: …*; remembered in the page, resent on every reconnect as `{"type": "lang"}`): what Reachy speaks for you is *auto*, de, en, fr, it or es. *auto* = `--meeting-lang` if given, else the language most spoken in the room over the last 10 minutes, before anyone has spoken `--lang`, then `de`. The bubbles (and the meeting notes) are translated into de, en, fr, it or es, default `--target`. The choice applies to everyone connected (there is one remote user).

Voice: chosen by ear on 2026-10-08, switchable in VR (⋯ → 🗣 Viktor / Siri): **Viktor** (German, male; English: Daniel; French: Thomas) or **Siri** (female; German: the macOS system voice, which must be set to the Siri voice in Spoken Content, because `say -v` cannot name Siri voices: an unknown name silently falls back to "Anna (Premium)", verified by comparing the output files; English: Samantha; French: Amélie; Italian: Alice; Spanish: Mónica). Other languages and male Italian/Spanish (no male voice installed apart from the Eloquence ones): the best installed voice (Premium > Enhanced > compact; Eloquence voices like Eddy/Flo after that; Anna last, the team found her grating). macOS only ships compact voices; for natural speech, download e.g. a German and an English *Premium* voice under System Settings → Accessibility → Spoken Content → System voice → Manage Voices; they are picked up on the next start. Override: `--voice de=Markus,en=Ava`; off: `--voice-out none`.

#### Latency (end of your speech → Reachy starts speaking)

The log line `me timing (s)` shows every sentence: when the work started (after the end of speech), Whisper (and how long it waited behind room captions), DeepL, synthesis, playback start. Benchmark, reproducible and silent (test sentences synthesized to files, sent in real time in 40 ms frames like the headset does, playback replaced by a sleep): `scripts/bench_translate_me.py` (`make`, `serve`, `run`, see its docstring). Eight German sentences (0.9–9.7 s, two with a 0.5 s hesitation), meeting language English, DeepL on.

Where the time went (2026-10-08, M-series Mac, measured per stage):

| Stage | Before | After | How |
|---|---|---|---|
| Waiting for the end of the sentence | 0.8 s of silence, then everything else | work starts after 0.3 s of silence (`--me-early`); kept if the sentence really ends at 0.8 s (`--me-silence`), redone if you go on | tentative end in the segmenter |
| Whisper large-v3-turbo, 8 sentences | 1.48–1.52 s (language auto-detected: a second encoder pass) | 0.89–0.91 s | language found by the small model (0.13 s, one encoder pass), turbo told the language |
| Model swap | mlx-whisper caches one model, so a final after a partial reloaded turbo: +0.1–0.4 s | 0 | each Transcriber keeps its own model |
| Waiting behind room captions (busy room) | up to 2.5 s (median 0.2) | up to one running room job | priority queue: your sentence goes first |
| Synthesis | `say` process: 0.9 s (Daniel), 1.6 s (Viktor), 2.1 s (system voice), independent of length | 0.03–0.15 s | NSSpeechSynthesizer in-process, voices kept loaded and warmed at start; identical sound (sample-exact) |
| DeepL | 0.2 s | 0.2 s | unchanged |

End to end (A/B interleaved, 2 rounds × 8 sentences per row; this Mac was also running the live backend and another backend with depth estimation on the GPU, so absolute numbers are high and noisy: a standalone baseline run earlier gave 3.7 s median in both rooms):

| Version | Room | Median | 90 % | Max | Word errors |
|---|---|---|---|---|---|
| before (main) | silent | 7.08 s | 10.88 s | 11.03 s | 0/188 |
| before (main) | busy (someone talks ~80 % of the time) | 10.60 s | 15.60 s | 16.58 s | 0/188 |
| faster stages, no early start (`--me-early 0`) | silent | 3.56 s | 5.09 s | 7.72 s | 0/188 |
| faster stages, no early start | busy | 3.04 s | 4.36 s | 5.28 s | 0/188 |
| **+ early start (default)** | silent | **2.12 s** | 2.92 s | 3.04 s | 0/188 |
| **+ early start (default)** | busy | **2.71 s** | 5.69 s | 7.11 s | 0/188 |
| + end of sentence after 0.6 s instead of 0.8 s | silent | 2.67 s | 3.50 s | 3.67 s | 0/188 |
| + end of sentence after 0.6 s | busy | 2.88 s | 4.70 s | 6.97 s | 0/188 |

What did **not** help (kept out):

- **Shorter end-of-sentence silence (0.6 s)**: no gain once the work starts early (table above), and more risk of cutting a sentence at a hesitation. Kept 0.8 s.
- **Whisper `small` for your voice**: 0.21 s instead of 0.8 s, but 1 word error in 94 on these clean synthetic sentences (turbo: 0); real speech is harder, and a wrong word spoken aloud by Reachy is worse than 0.6 s. Kept turbo.
- **A second Whisper thread for your voice** (both models on the GPU at once, mlx did not crash in this test): your sentence took 2.3–2.6 s instead of 1.3 s while the other thread transcribed the room, about what the priority queue costs anyway, with the thread-safety risk on top.
- **Synthesis per sentence / streaming**: synthesis is 0.05 s now, nothing left to hide.

The biggest remaining factor is the GPU: with other models running (the depth estimation of another backend instance during these measurements), Whisper took 2–4× longer, before and after these changes.

### Faces for speaker following (`vision.py`)

The page decides who is talking from mouth movement (jaw opening over 1.5 s) plus the mic direction. On the headset the face detector reached only ~3 frames/s, too few for that. Now the backend reads the robot camera itself (found by name, `--vision-camera "Reachy Mini Camera"`; macOS, Windows and Linux allow a second reader next to the daemon), runs MediaPipe's FaceLandmarker and sends `{"type": "faces"}` to the page. The page uses them instead of its own detector, which pauses while they arrive.

Measured 2026-10-08 (M-series Mac): detector 54 frames/s at 960x540 (8 ms per frame); sent at `--vision-hz 20`, arriving at 18.6/s, 15 ms after capture. The camera is read in its own thread keeping only the newest frame (reading at the detection rate would let OpenCV queue old frames). `--vision-camera none` turns it off. Needs `mediapipe`, `opencv-python`, `cv2-enumerate-cameras` (in the dependencies).

### Room audio stream

The robot's own WebRTC audio drops ~55 % of the sound (measured on the page: 0 packets lost, low jitter, but more than half of the audio concealed, with and without this backend running, so it is the daemon's sender). This backend already reads the same microphone cleanly, so it also streams it to the page: binary WebSocket frames, int16 PCM, 16 kHz mono, 40 ms each (~32 KB/s per client). The page plays it with a small jitter buffer and mutes the WebRTC audio while the stream arrives. Between utterances the stream is turned down by 14 dB (`--pause-db`, noise gate driven by the neural VAD; 0 = off), so hum and fans stay out of the headset; voices of other people in the room count as speech and stay audible.

### Mic array tuning

On start the backend sets the robot's mic array (XMOS XVF3800) over USB to **stronger noise suppression** (`PP_MIN_NS` 0.15 → 0.05, `PP_MIN_NN` 0.51 → 0.30); the chip's adaptive beam keeps steering to whoever speaks. On exit (Ctrl-C or `kill`) the chip goes back to its defaults. `--no-focus-mic` leaves it alone. Measured: room background −8 dB.

A **fixed beam straight ahead** was tried and dropped: in an A/B test with a fixed sound source beside the robot, the fixed beam damped side voices so much that the VAD no longer detected speech, so Reachy never turned to a new speaker (with the adaptive beam it turned within ~5 s). The mic array only reports a horizontal direction; up/down comes from the camera (the page tilts up when someone speaks in front but no face is visible).

Direct USB (`micarray.py`, `pyusb` + `libusb-package`) because the daemon's `/api/audio/config/apply` cannot write integer parameters: values arrive as floats and `struct.pack("i", 1.0)` fails (reachy_mini 1.11). On Windows USB access may need a driver; then a warning and the defaults stay.

### Room-scan depth (WP2 extension)

The page sends each room-scan frame (JPEG) over the caption WebSocket; `depth.py` runs **Depth Anything V2, metric indoor small** on the laptop GPU (Apple `mps`, CUDA, else CPU) and returns metric depth at the page's 49×28 mesh grid, so the scanned room becomes 3D in the headset. Optional: `pip install -e ".[depth]"` (torch, transformers, pillow; the model, ~100 MB, downloads on first use). Without it the page shows the flat panorama. Tested: ~1.2 s per frame on an Intel Mac CPU (first call ~10 s with the model load); much faster on an M1.

### Meeting notes (summary, action items, next steps)

Every 45–60 s (`--summary-every`), if something new was said, the transcript goes to **Google Gemini** (free tier, `gemini-flash-lite-latest`; `gemini-flash-latest` ran out of free quota) and comes back as summary bullets, action items (who, what, by when) and next steps (open questions, decisions still to take), in the target language. It takes ~10 s and runs in the background.

**One meeting at a time:** after 20 min without speech (`--meeting-gap`, minutes) the next utterance starts a new meeting, and a client can start one with `{"type": "new_meeting"}` (the headset's *New meeting* button). The transcript is dropped, a summary still being written for the old meeting is thrown away, and the clients get empty notes with `"new_meeting": true`. Tests: `test_new_meeting_*` in `tests/test_logic.py`.

Key from https://aistudio.google.com/apikey → `export GEMINI_API_KEY="..."` (macOS/Linux, e.g. in `~/.zshrc`) or `setx GEMINI_API_KEY "..."` (Windows). Without a key the captions run as before, just without notes. Note: on the free tier Google may use the content to improve its products — fine for the course project, not for confidential meetings.

**Speaker direction:** read from the daemon (`--daemon http://localhost:8000`, `GET /api/state/doa` + head yaw), no robot bridge needed.

### Protocol (port 8766, server → headset, one JSON per message)

```jsonc
{"type": "hello", "version": "0.1", "target": "en"}
{"type": "caption", "id": 7, "final": true,
 "text": "Guten Morgen zusammen.", "lang": "de",
 "translation": "Good morning, everyone.", "target": "en",
 "azimuth_deg": 25.0,          // speaker direction, robot base frame, + = left, null = unknown
 "t_start": 1759326000.1, "t_end": 1759326002.4}   // wall clock
```

Headset → server (JSON; the full list with `me`, `vad`, `faces`, `summary` is at the top of `captions.py`):

```jsonc
{"type": "auth", "hf_token": "..."}                 // first message; only checked through the tunnel
{"type": "voice", "gender": "male"}                 // Reachy's voice for Translate me: "male" | "female"
{"type": "lang", "meeting": "auto", "target": "en"} // Reachy's language ("auto" | ISO code), bubble language; both optional
{"type": "voice_end"}                               // Translate me stopped (off / muted): end the sentence now
{"type": "log", "lines": ["..."]}                   // page log -> ~/Library/Logs/reachy-headset.log
// binary: your voice while Translate me is on, int16 PCM 16 kHz mono (the page sends 640 samples = 40 ms each)
```

The same `id` arrives several times:

1. **Partials** (`final: false`) arrive while the person talks.
2. The **final** text follows.
3. The final arrives once more with `translation` filled in.

The client **upserts by `id`**. A final with empty `text` means nothing was said, so the bubble should be removed. New clients get the last 20 finals replayed.

For the bubbles in the headset: place each bubble at `azimuth_deg` around the robot, in the same frame as the video window. If `azimuth_deg` is `null`, fall back to a fixed spot, for example just above the video.

### Poster study (`study.py`)

For the poster session on 2026-12-14 ([docs/study.md](../docs/study.md)). The headset's challenge sends
`{"type": "study_result"}` (until the backend answers `study_saved`), the screens ask for `study_board`, the language
station sends `lang_rating`. Everything is kept as files in `--study-dir` (default `~/Documents/Reachy Study`; `none`
= off) and read again at the start. Once a second every client also gets `{"type": "level", "db", "floor_db", "t"}`:
the room's loudness before the noise gate, in dBFS (not calibrated). Messages: the docstring of `study.py`.

### Layout

```
src/reachy_meetings_backend/
├── captions.py   pipeline + caption WebSocket server + CLI
├── segmenter.py  VAD: mic stream -> partial/final utterances (pure logic, tested)
├── audio.py      mic (sounddevice) and WAV file sources
├── stt.py        Whisper: mlx (Apple GPU) or faster-whisper (CUDA/CPU)
├── translate.py  DeepL (default) or Claude translation, with context
├── doa.py        speaker direction from the robot daemon (DoA + head pose)
├── speakers.py   voice embeddings (CAM++), known voices
├── people.py     faces -> people in the room (by face, track, direction), mouth movement, voice <-> person votes
├── fusion.py     who said it: voice + mouths + mic direction (pure logic, tested)
├── roster.py     participants: Speaker A, B, ... and their names (pure logic, tested)
├── names.py      "I'm Anna": names people give of themselves
└── study.py      the poster study: results, leaderboard, language ratings, room loudness (docs/study.md)
study/board.html, languages.html   the poster study's screens (scripts/study_screens.py serves them)
scripts/print_captions.py
scripts/study_screens.py, analyze_study.py   the poster study's screens and its numbers for the report
scripts/eval_voices.py, eval_faces.py, eval_scenarios.py   the measurements behind the thresholds
tests/test_logic.py, test_fusion.py, test_identity.py, test_study.py (+ data/study_result.json, made by the headset's Study.cs)
tests/test_scenarios.py + sim.py + data/voices.npz   simulated meetings with real voices
```

### Open TODOs

- [ ] DoA on the real robot: is it relative to the head or the body, and is there front/back ambiguity? (`doa.py`)
- [ ] Tune the VAD in a real room (`SegmenterCfg`: `margin_db`, `silence_s`)
- [x] Bubble rendering in the xr-client (`xr-client/pages/captions.js`)
- [ ] Windows/Linux: not tested on real hardware yet (the CPU path was tested on the Mac with `--engine faster-whisper`)
