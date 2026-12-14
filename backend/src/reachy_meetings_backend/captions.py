"""Live captions for the speech bubbles: room audio -> Whisper -> translation -> WebSocket.

    reachy-captions                              # Mac mic / Reachy mic, captions on ws://127.0.0.1:8766
    reachy-captions --target en                  # any spoken language (detected per utterance)
    reachy-captions --lang de --target en         # force one spoken language
    reachy-captions --translator none            # captions only, no DeepL key needed
    reachy-captions --file meeting.wav           # test without a room

Protocol (server -> headset, one JSON per message; keep in sync with xr-client):
  hello    {"version": str, "target": str, "session": str, "t": s}   session changes on every backend start
           (caption ids restart then); t = server clock, for mapping backend times onto the page's clock
  caption  {"id": int, "final": bool, "text": str, "lang": str, "translation": str | null,
            "target": str, "translating": bool, "doa_deg": float | null, "azimuth_deg": float | null, "speaker": int | null,
            "name": str | null, "t_start": s, "t_end": s}   speaker = 1, 2, ... the participant who said it
            (roster.py: the same number as in "people"; shown as Speaker A, B, ... or by "name", the name they
            gave of themselves, names.py), decided from the voice, the mouths and the mic direction (fusion.py);
            null = not known (short utterance, no model). A final comes again with another speaker or a name when
            that turns out later (a voice found its face, someone said their name).
            "at": {"person": int, "yaw_deg", "pitch_deg", "top_deg", "h_deg", "seen_s"} | null   where the
            speaker's face is, in the robot base frame (people.py: yaw + = left, pitch + = up, top_deg = top of
            the face, h_deg = its height, seen_s = how long ago the camera saw it); null = not known who
  summary  {"summary": [str], "actions": [{"who": str, "what": str, "when": str}], "next_steps": [str], "t": s}
           all lists empty and "new_meeting": true when a new meeting began (clear the notes)
  faces    {"people": [{"cx", "cy", "top", "w", "h", "mouth", "track"}], "t": s}   faces in the robot camera
           found here (vision.py, ~20/s): the page uses them instead of its own, much slower detector
  people   {"people": [{"id": int, "name": str, "yaw_deg", "pitch_deg", "top_deg", "h_deg", "seen_s",
            "speaking": bool}], "t": s}   everyone the camera has seen, 5 times a second, for the label above each
           head, also while nobody talks: id = the participant ("speaker" of their captions), name = "" until
           they said it, the place of the face as in "at", speaking = seen or heard talking right now
  me       {"text": str, "lang": str, "translation": str | null, "target": str, "t": s}   what the remote
           user said (their headset mic, see below) and what Reachy said for them in the meeting language
           (translation null in transcribe-only mode)
  me_vad   {"speaking": bool, "t": s}   the remote user starts / stops speaking (their headset mic, neural VAD); for
           the laptop app, which lights up their tile; headsets ignore it
  vad      {"speaking": bool, "doa_deg": float | null, "azimuth_deg": float | null, "t": s}   instantly from
           the neural VAD (~0.1 s), long before any text: sent when speech starts/ends and every 0.25 s while it
           lasts; directions = the mic over the last second (headset: "someone is speaking over there")
  study_saved, study_board, lang_board, level   the poster study (study.py): a result was kept, the leaderboard,
           the language station's counts, and the room loudness once a second; headsets other than the study ignore them
  demo, demo_state   {"mode": "challenge" | "with" | "without" | null}   the stand's switch, passed on from a
           client (see below)
  binary   the room audio itself: int16 little-endian PCM, 16 kHz mono, ~40 ms per frame. The robot's own
           WebRTC audio drops ~55 % of the sound (daemon bug, 0 packets lost); the page plays this instead.
           Between utterances it is turned down by --pause-db (noise gate driven by the neural VAD).

Client -> server: {"type": "auth", "hf_token": str} first (checked through the tunnel only);
{"type": "auth", "secret": str} first from another machine when the server runs with --lan-secret;
{"type": "voice", "gender": "male" | "female"} picks Reachy's voice (voice.py GENDER_VOICES, per language);
{"type": "mail_notes"} opens the current notes as a mail draft on this computer;
{"type": "me_mode", "speak": false} = the remote user's voice is only transcribed (subtitles), not spoken by
Reachy: the Unity app sends its own voice to Reachy over WebRTC and this copy only for "You" lines. Room
captions then pause while the user speaks (+ ECHO_S), or Reachy's speaker would caption it again; the room sound
to the headset goes on (see --half-duplex);
default true (the web page's "Translate me"), applies to everyone connected;
{"type": "lang", "meeting": "auto" | "de" | "en" | ..., "target": "en" | ...} (both optional, ISO 639-1):
the language Reachy speaks for the remote user ("auto" = --meeting-lang, else the one most spoken in the
room lately) and the bubble language (caption translations, notes; default --target); sent by the page on
every (re)connect, applies to everyone connected;
{"type": "log", "lines": [str]} appends the page's log to ~/Library/Logs/reachy-headset.log;
{"type": "new_meeting"} drops the transcript and the notes (summary.py; also after 20 min without speech);
{"type": "study_result" | "study_board_request" | "study_name" | "lang_rating", ...} = the poster study (study.py);
{"type": "demo", "mode": "challenge" | "with" | "without"} from demo.sh on this computer = what the headsets show at
the stand (docs/demo-2026-12-14.md; without a mode it only asks); a headset answers {"type": "demo_state", "mode"}.
Both go to every client (type and mode only), so demo.sh sees the answer;
{"type": "time", "id": any} -> {"type": "time", "id", "t": server wall clock in ms}, answered at once: clock sync
for the latency test across devices (QR shown on one computer, decoded in the headset, xr-client/pages/qr.html);
{"type": "depth", "id": str, "w": int, "h": int, "jpeg": base64} = a room-scan frame: answered (to that client
only) with {"type": "depth", "id", "w", "h", "depth": [metres, w*h row-major]} or {"type": "depth", "id", "error"}
(Depth Anything V2 metric indoor, depth.py; needs the [depth] extra); binary frames
(int16 PCM, 16 kHz mono) = the remote user's voice while "translate me" is on: transcribed (language
detected, never forced by --lang), translated into the meeting language and spoken by Reachy, sentences in
order; {"type": "voice_end"} = the page stopped sending them (translate off, muted): the sentence ends now
(also after 1 s without frames).

The same `id` is sent several times: partials (final=false) while the person talks, then the
final text, then once more with the translation. Clients upsert by `id`. A final with empty
text means "nothing was said" -> remove the bubble. Times are wall clock (time.time()).
Speaker direction (+ = left): doa_deg relative to the head/camera (to pick the face in the video),
azimuth_deg in the robot base frame. A new client gets the latest summary right after hello.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import difflib
import hmac
import itertools
import json
import logging
import os
import queue
import re
import signal
import subprocess
import threading
import time
import urllib.request
import uuid
from collections import deque
from concurrent.futures import Future
from pathlib import Path

import numpy as np
import websockets

from .depth import DepthEstimator
from .segmenter import Segment, Segmenter, SegmenterCfg
from .stt import SURE, pick_language
from .study import DEFAULT_DIR as DEFAULT_STUDY_DIR

log = logging.getLogger("reachy_captions")

PROTOCOL_VERSION = "0.3"
# Live text is translated again once this much new text came in and this much time passed. It was 15 characters
# and 1.2 s (DeepL quota); the headset shows only the translation while one is on its way, so that wait is seen.
PARTIAL_TR_CHARS, PARTIAL_TR_S = 6, 0.5
RESHOW_S = 12  # finals younger than this are still on show in the headset (it keeps a line 10 s)
# Room: the final model starts on an utterance after this much silence, not only when it is known to be over
# (silence_s = 0.8 s). The whole sentence and its translation stood in the bubble 1.9 s after the last word
# before and 1.4 s with it (median of 8 German sentences, 2026-11-16). Shorter fires inside sentences, and each
# time the large model keeps Whisper busy for 0.7 s.
EARLY_S = 0.3
LIKELY_S, LIKELY_N = 600, 2   # a language sure in this many utterances in this long is "heard lately" (likely_langs)
SENTENCE_END = re.compile(r"[.!?][\"'»”)]*$")
SPLIT_WORDS = 4   # Translate me: a sentence this long is said at once; "Also ich glaube." was a hesitation
ECHO_S = 0.6   # the remote user's voice from Reachy's speaker: room captions pause this long after their last
               # spoken frame. Until 2026-11-18: 0.8 s after the last frame of any kind, and the headset keeps
               # sending 0.6 s after the last word, so the room was deaf for 1.4 s and lost the start of every answer.
SAID_TAIL_S = 2.0   # Reachy's own sentence may come back through the headset mic until this long after it ended
SAID_MATCH = 0.7    # share of the words heard that are, in this order, in what Reachy just said
HEADSET_LOG = Path.home() / "Library/Logs/reachy-headset.log"   # the page's log lines ({"type": "log"})
DEMO_MODES = ("challenge", "with", "without")   # the stand's switch ({"type": "demo"}, DemoSwitch.cs in the Unity app)


class NoiseGate:
    """Turns the room sound down while nobody speaks (the background hum stays out of the headset), back up
    within one frame when speech starts. Gain ramps across each chunk, so there are no clicks."""

    def __init__(self, pause_db: float, hold_s: float = 0.35, release_s: float = 0.25) -> None:
        self.floor = 10 ** (pause_db / 20)
        self.hold_s, self.release_s = hold_s, release_s
        self.gain = self.floor
        self.last_speech = -1e9

    def __call__(self, chunk: np.ndarray, speaking: bool, now: float) -> np.ndarray:
        if speaking:
            self.last_speech = now
            target = 1.0
        else:
            quiet = now - self.last_speech - self.hold_s   # keep the tail of a sentence
            target = 1.0 if quiet < 0 else max(self.floor, 1.0 - (1.0 - self.floor) * quiet / self.release_s)
        ramp = np.linspace(self.gain, target, len(chunk), dtype=np.float32)
        self.gain = target
        return chunk * ramp


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def echo_of(text: str, t_start: float, t_end: float, said) -> str | None:
    """The sentence of Reachy's that `text` (heard from t_start to t_end) repeats, or None. said: (start, end, text)
    of what Reachy spoke lately. Since the room sound goes on while Reachy speaks, the headset's speakers can carry
    Reachy's voice into the headset mic, and Translate me would say it again, in a loop. One word only counts if it is
    all Reachy said ("Danke."): a "ja" inside a sentence of Reachy's is no echo."""
    heard = _words(text)
    if not heard:
        return None
    for start, end, spoken in said:
        if t_end < start or t_start > end + SAID_TAIL_S:
            continue
        ref = _words(spoken)
        if len(heard) == 1:
            if heard == ref:
                return spoken
            continue
        common = sum(b.size for b in difflib.SequenceMatcher(None, heard, ref, autojunk=False).get_matching_blocks())
        if common / len(heard) >= SAID_MATCH:
            return spoken
    return None


def hf_username(token: str) -> str | None:
    """Hugging Face account of a sign-in token (the page's OAuth token), or None if invalid."""
    for url, key in (("https://huggingface.co/oauth/userinfo", "preferred_username"),
                     ("https://huggingface.co/api/whoami-v2", "name")):
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return json.load(r).get(key)
        except (OSError, ValueError):
            continue
    return None


LANG_RE = re.compile(r"[a-z]{2}")


def parse_lang(msg: dict) -> tuple[str | None, str | None]:
    """{"type": "lang", "meeting": "auto" | "de" | ..., "target": "en" | ...} -> (meeting, target); None = not
    given or invalid (ISO 639-1 codes only)."""
    meeting, target = msg.get("meeting"), msg.get("target")
    meeting = meeting.lower() if isinstance(meeting, str) else None
    target = target.lower() if isinstance(target, str) else None
    return (meeting if meeting == "auto" or (meeting and LANG_RE.fullmatch(meeting)) else None,
            target if target and LANG_RE.fullmatch(target) else None)


def whole_sentence(text: str) -> bool:
    """A sentence that can be said before the speaker is known to have finished (Translate me)."""
    return len(text.split()) >= SPLIT_WORDS and bool(SENTENCE_END.search(text)) and not text.endswith("...")


class Worker:
    """One thread for all Whisper jobs (the models are not thread-safe); a lower `prio` runs first, so the
    remote user's sentence doesn't wait behind queued room captions (measured: up to 2.5 s in a busy room)."""

    def __init__(self) -> None:
        self.jobs: queue.PriorityQueue = queue.PriorityQueue()
        self.seq = itertools.count()   # FIFO within one priority
        threading.Thread(target=self._run, daemon=True).start()

    def submit(self, fn, prio: int = 1) -> Future:
        fut: Future = Future()
        self.jobs.put((prio, next(self.seq), fn, fut))
        return fut

    def _run(self) -> None:
        while True:
            _, _, fn, fut = self.jobs.get()
            if not fut.set_running_or_notify_cancel():   # cancelled while waiting
                continue
            try:
                fut.set_result(fn())
            except BaseException as e:
                fut.set_exception(e)


class CaptionServer:
    def __init__(self, host: str, port: int, target: str, allow_hf: set[str] | None = None,
                 lan_secret: str = "") -> None:
        self.host, self.port, self.target = host, port, target
        self.lan_secret = lan_secret   # clients on other machines must send it first (the Unity app on the Wi-Fi)
        # Clients through the tunnel (Cloudflare adds a cf-ray header) must first send
        # {"type": "auth", "hf_token": ...} of one of these accounts. Local / LAN clients need nothing.
        self.allow_hf = {u.lower() for u in allow_hf or ()}
        self.token_users: dict[str, str | None] = {}
        self.clients: set = set()
        self.on_voice = None   # binary frames from a client: the remote user's voice
        self.session = uuid.uuid4().hex[:8]   # caption ids restart with every backend start
        self.on_message = None   # JSON from a client (e.g. {"type": "voice", "gender": "female"})
        self.on_depth = None     # (jpeg bytes, w, h) -> [metres]: room-scan depth (depth.py), blocking
        self.gpu_worker = None   # the pipeline's Whisper Worker: depth runs on the same thread (one GPU user)
        self.recent: deque[str] = deque(maxlen=20)  # last finals, replayed to new clients
        self.summary: str | None = None

    async def run(self) -> None:
        async with websockets.serve(self._handle, self.host, self.port):
            log.info("Captions on ws://%s:%d", self.host, self.port)
            await asyncio.Future()

    async def _lan_authorized(self, ws) -> bool:
        if not self.lan_secret or ws.remote_address[0] in ("127.0.0.1", "::1"):
            return True
        try:
            msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
            secret = msg.get("secret") if msg.get("type") == "auth" else None
        except (asyncio.TimeoutError, ValueError, AttributeError, websockets.ConnectionClosed):
            secret = None
        if isinstance(secret, str) and hmac.compare_digest(secret, self.lan_secret):
            return True
        log.warning("LAN client %s rejected: wrong secret", ws.remote_address[0])
        await ws.close(4001, "wrong secret")
        return False

    async def _authorized(self, ws) -> bool:
        if "cf-ray" not in ws.request.headers:
            return await self._lan_authorized(ws)
        try:
            msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
            token = msg.get("hf_token") if msg.get("type") == "auth" else None
        except (asyncio.TimeoutError, ValueError, AttributeError, websockets.ConnectionClosed):
            token = None
        user = self.token_users.get(token) if token else None
        if token and user is None:
            user = await asyncio.to_thread(hf_username, token)
            if user:   # only cache answers: a network hiccup must not lock a valid account out until restart
                self.token_users[token] = user
        if user and user.lower() in self.allow_hf:
            log.info("Tunnel client signed in as %s", user)
            return True
        log.warning("Tunnel client rejected (HF account %s)", user or "none")
        await ws.close(4001, "sign in with an allowed Hugging Face account")
        return False

    async def _handle(self, ws) -> None:
        if not await self._authorized(ws):
            return
        self.clients.add(ws)
        try:
            await ws.send(json.dumps({"type": "hello", "version": PROTOCOL_VERSION, "target": self.target,
                                      "session": self.session, "t": round(time.time(), 3)}))
            for msg in list(self.recent):
                await ws.send(msg)
            if self.summary:
                await ws.send(self.summary)
            async for msg in ws:
                if isinstance(msg, bytes):
                    if self.on_voice:
                        self.on_voice(msg)
                else:
                    try:
                        data = json.loads(msg)
                    except ValueError:
                        continue
                    if data.get("type") == "time":   # clock sync for the latency test (answered at once)
                        await ws.send(json.dumps({"type": "time", "id": data.get("id"), "t": time.time() * 1000}))
                    elif data.get("type") == "depth":
                        asyncio.create_task(self._depth(ws, data))   # don't block this client's audio
                    elif data.get("type") in ("demo", "demo_state"):
                        # the stand's switch (demo.sh, docs/demo-2026-12-14.md): on to the headsets, their answer back
                        mode = data.get("mode")
                        self.broadcast({"type": data["type"], "mode": mode if mode in DEMO_MODES else None})
                    elif self.on_message:
                        self.on_message(data)
        finally:
            self.clients.discard(ws)

    async def _depth(self, ws, msg: dict) -> None:
        reply = {"type": "depth", "id": msg.get("id"), "w": msg.get("w"), "h": msg.get("h")}
        try:
            if not self.on_depth:
                raise RuntimeError("depth disabled")
            jpeg = base64.b64decode(msg["jpeg"])
            # through the Whisper worker (lowest priority): Whisper (MLX) and depth (torch MPS) running on the GPU at
            # the same time made macOS abort MLX's command buffers ("[METAL] ... Impacting Interactivity"), which
            # killed the whole backend, several times during room scans (2026-10-08)
            job = lambda: self.on_depth(jpeg, int(msg["w"]), int(msg["h"]))
            reply["depth"] = await asyncio.wrap_future(self.gpu_worker.submit(job, 2) if self.gpu_worker
                                                       else asyncio.get_running_loop().run_in_executor(None, job))
        except Exception as e:
            reply["error"] = str(e)
        try:
            await ws.send(json.dumps(reply))
        except websockets.ConnectionClosed:
            pass

    def send(self, caption: dict) -> None:
        msg = json.dumps({"type": "caption", **caption})
        if caption["final"]:
            self.recent.append(msg)
        websockets.broadcast(self.clients, msg)

    def send_audio(self, chunk) -> None:
        if self.clients:
            pcm = (np.clip(chunk, -1, 1) * 32767).astype("<i2").tobytes()
            websockets.broadcast(self.clients, pcm)

    def send_vad(self, speaking: bool, doa_deg: float | None, azimuth_deg: float | None) -> None:
        websockets.broadcast(self.clients, json.dumps({"type": "vad", "speaking": speaking, "doa_deg": doa_deg,
                                                       "azimuth_deg": azimuth_deg, "t": round(time.time(), 3)}))

    def send_faces(self, people: list, t: float) -> None:
        if self.clients:
            websockets.broadcast(self.clients, json.dumps({"type": "faces", "people": people, "t": round(t, 3)}))

    def send_people(self, people: list, t: float) -> None:
        if self.clients:
            websockets.broadcast(self.clients, json.dumps({"type": "people", "people": people, "t": round(t, 3)}))

    def broadcast(self, payload: dict) -> None:
        if self.clients:
            websockets.broadcast(self.clients, json.dumps(payload))

    def send_me(self, me: dict) -> None:
        websockets.broadcast(self.clients, json.dumps({"type": "me", **me}))

    def send_me_vad(self, speaking: bool) -> None:
        websockets.broadcast(self.clients, json.dumps({"type": "me_vad", "speaking": speaking, "t": round(time.time(), 3)}))

    def send_summary(self, notes: dict) -> None:
        self.summary = json.dumps({"type": "summary", **notes})
        websockets.broadcast(self.clients, self.summary)


class Pipeline:
    def __init__(self, args) -> None:
        from .stt import Transcriber

        self.args = args
        self.stt = Transcriber(args.model, args.lang, args.engine, args.langs)
        self.stt_partial = (Transcriber(args.partial_model, args.lang, args.engine, args.langs, retry=False)
                            if args.partial_model != "none" else None)
        self.speakers = None
        if args.speakers == "voice":
            from .speakers import VoiceIds

            self.speakers = VoiceIds(*([args.speaker_threshold] if args.speaker_threshold else []))
        from .fusion import Fusion
        from .roster import Roster

        # who said it: voice + mouths + mic direction (fusion.py); gets the people once the camera runs
        self.fusion = Fusion(self.speakers.clusters if self.speakers else None)
        self.roster = Roster()                  # who is shown as Speaker A, B, ... or by name (roster.py)
        self.finals: dict[int, dict] = {}       # the latest finals as sent, to send again under another label
        self.live_speaker: int | None = None    # who the live text is from, for "speaking" in the people message
        self.people_sent = 0.0
        self.worker = Worker()  # Whisper runs one job at a time
        self.pending = 0
        self.finalized: set[int] = set()
        self.shown: deque[dict] = deque(maxlen=4)   # the last finals, to translate again when the language is switched
        self.partial_tr: dict[int, tuple[float, int]] = {}   # id -> (time, text length) of last partial translation
        self.early: dict[int, tuple[int, asyncio.Task]] = {}   # id -> (samples, _early task): final text under way
        self.translated: dict[int, tuple[str, str]] = {}       # id -> (text, its translation) from the live text
        self.server = CaptionServer(args.host, args.port, args.target, args.allow_hf, args.lan_secret)
        try:
            from .vad import SileroVad

            self.segmenter = Segmenter(SegmenterCfg(early_s=EARLY_S), vad=SileroVad())
        except (ImportError, OSError) as e:  # onnxruntime missing / no download: loudness fallback
            log.warning("Silero VAD unavailable (%s), using the loudness threshold", e)
            self.segmenter = Segmenter(SegmenterCfg(early_s=EARLY_S))
        # Languages, switchable from the page ({"type": "lang"}): the bubbles' language, and the one Reachy
        # speaks for the remote user ("auto" = --meeting-lang, else the language most spoken in the room)
        self.target = args.target
        self.meeting_choice = "auto"
        self.translator = self._new_translator(self.target)   # room captions, with context
        self.doa = None
        self.people = None   # faces as people in the room, voices tied to them (people.py)
        if args.daemon:
            from .doa import DoaTracker

            self.doa = DoaTracker(args.daemon)
        self.gate = NoiseGate(args.pause_db) if args.pause_db < 0 else None
        # The poster study (study.py): results from the headset game, the leaderboard, the language station
        from .study import LevelMeter, StudyStore

        study_dir = getattr(args, "study_dir", "none")   # scripts that build their own args have none
        self.study = StudyStore(Path(study_dir)) if study_dir != "none" else None
        self.level = LevelMeter()
        # The remote user's voice -> meeting language -> Reachy's speaker (voice.py)
        self.voice = None
        self.me_segmenter = None
        self.me_queue: asyncio.Queue = asyncio.Queue()   # voice frames, None = the user stopped sending
        self.me_out: asyncio.Queue = asyncio.Queue()     # (prepare task, speech end) in speaking order
        self.me_translators: dict = {}
        self.room_langs: deque[tuple[float, str]] = deque(maxlen=50)   # (time, lang) of room utterances
        self.sure_langs: deque[tuple[float, str]] = deque(maxlen=50)   # those whose language was a sure guess
        self.speaking_until = 0.0   # Reachy talks: its own voice must not become captions or turn the head
        self.me_speak = True        # Reachy speaks the remote user's words ({"type": "me_mode"})
        self.me_until = 0.0         # the remote user talks through Reachy's speaker (transcribe-only mode)
        self.said: deque[tuple[float, float, str]] = deque(maxlen=8)   # (start, end, text) Reachy spoke (echo_of)
        self.live_voice = None
        if args.voice_live and args.voice_out != "none":
            from .voice import LiveVoice

            self.live_voice = LiveVoice(args.voice_out)
        if self.live_voice and args.voice_out.startswith("udp:"):
            from .voice import UdpVoice

            self.live_voice = UdpVoice(int(args.voice_out[4:]))
        # through the Reachy 2's speaker and back through its microphones a sound is 0.4 s late (2026-12-10)
        self.echo_late = 0.4 if args.voice_out.startswith("udp:") else 0.0
        if args.voice_out != "none":
            from .voice import VoiceOut

            try:
                self.voice = VoiceOut(args.voice_out, args.voice)
            except (OSError, subprocess.CalledProcessError) as e:
                log.warning("No voice output: %s", e)
        me_cfg = SegmenterCfg(silence_s=args.me_silence, early_s=args.me_early)
        try:
            from .vad import SileroVad

            self.me_segmenter = Segmenter(me_cfg, vad=SileroVad())   # own VAD state for the second stream
        except (ImportError, OSError):
            self.me_segmenter = Segmenter(me_cfg)
        self.server.on_voice = self._me_voice
        self.server.on_message = self._client_message
        self.depth = DepthEstimator()
        self.server.on_depth = self.depth.estimate
        self.server.gpu_worker = self.worker
        self.summarizer = None
        if args.summary == "gemini":
            from .summary import Summarizer

            try:
                self.summarizer = Summarizer(args.target, args.summary_model, args.summary_every, args.meeting_gap * 60)
            except RuntimeError as e:
                log.warning("No summary: %s", e)

    async def _stt(self, model, audio, language=None, timing: dict | None = None, prio: int = 1) -> tuple:
        self.pending += 1
        queued = time.time()

        def job():
            if timing is not None:
                timing["wait"] = time.time() - queued   # time spent behind other Whisper jobs
            return model(audio, language)
        try:
            return await asyncio.wrap_future(self.worker.submit(job, prio))
        finally:
            self.pending -= 1

    def _caption(self, seg: Segment, wall_end: float, text: str, lang: str,
                 translation: str | None = None, voice=None) -> dict:
        """wall_end = wall clock at the end of the segment's audio (the last word, not the silence waited for
        after it: with that silence in it, the next speaker's mouth counted for this sentence). voice = the
        utterance's speakers.VoiceObs or None. A final teaches the fusion (voices, votes, mic calibration), so
        call this once per final."""
        t_start = wall_end - (seg.t_end - seg.t_start)
        doa_deg, azimuth_deg = self.doa.direction(t_start, wall_end) if self.doa else (None, None)
        if seg.final and text:
            who = self.fusion.final(voice, t_start, wall_end, self.doa.spread(t_start, wall_end) if self.doa else None,
                                    key=seg.id)
            log.info("[%d] who: %s; mic %s", seg.id, who.why(), doa_deg)
        else:
            who = self.fusion.partial(voice, t_start, wall_end)
        self.roster.sync()
        speaker = self.roster.speaker(who.voice, who.person)
        if seg.final and text:
            from .names import said_name

            name = said_name(text)
            if name and self.roster.name(speaker, name):
                log.info("[%d] %s is %s", seg.id, self.roster.label(speaker), name)
                self.roster.changes.append((speaker, speaker))   # their lines on show come again, with the name
            for key, v in who.relabel:   # an earlier utterance was the first of this new voice
                if key in self.finals:
                    self._resend(key, self.roster.speaker(v, None))
            self._relabel()
        elif text:
            self.live_speaker = speaker
        at = None
        if self.people and text:
            at = self.people.place(who.person, time.time(), self.doa.head_yaw_deg if self.doa else None)
        return {
            "id": seg.id, "final": seg.final, "text": text, "lang": lang,
            "translation": translation, "target": self.target,
            # a translation is on its way: the headset shows dots, not the original and then the translation
            "translating": bool(text and self.translator and lang != self.target and translation is None),
            "doa_deg": doa_deg, "azimuth_deg": azimuth_deg, "speaker": speaker, "name": self.roster.name_of(speaker),
            "at": at, "t_start": round(t_start, 3), "t_end": round(wall_end, 3),
        }

    def _send(self, cap: dict) -> None:
        if cap["final"]:
            self.finals[cap["id"]] = cap
            while len(self.finals) > 30:
                del self.finals[next(iter(self.finals))]
        self.server.send(cap)

    def _resend(self, cap_id: int, speaker: int | None) -> None:
        """A final already sent, again with who it is from now."""
        cap = {**self.finals[cap_id], "speaker": speaker, "name": self.roster.name_of(speaker)}
        cap["translating"] = False if cap["translation"] else cap["translating"]
        for c in self.shown:
            if c["id"] == cap_id:
                c.update(speaker=speaker, name=cap["name"])
        self._send(cap)

    def _relabel(self) -> None:
        """Participants that turned out to be someone else, or got a name: the lines still on show come again."""
        changes, self.roster.changes = self.roster.changes, []
        now = time.time()
        for was, now_is in changes:
            log.info("Roster: %s is %s", self.roster.label(was), self.roster.label(now_is, self.roster.name_of(now_is)))
            for cap_id, cap in list(self.finals.items()):
                if cap["speaker"] == was and cap["text"] and now - cap["t_end"] < 2 * RESHOW_S:
                    self._resend(cap_id, now_is)

    def _people_message(self, now: float) -> list[dict]:
        """Everyone the camera has seen and where, for the labels above the heads."""
        talker = self.people.liveliest(now - 1.5, now) if self.segmenter.active else None
        speaking = self.roster.for_person(talker) if talker else self.live_speaker if self.segmenter.active else None
        out = []
        head_yaw = self.doa.head_yaw_deg if self.doa else None
        for p in self.people.shown(now, head_yaw):   # seen lately: no tags left behind at empty places
            at = self.people.place(p, now, head_yaw)
            if at:
                pid = self.roster.for_person(p)
                out.append({"id": pid, "name": self.roster.name_of(pid) or "", **{k: v for k, v in at.items() if k != "person"},
                            "speaking": pid == speaking})
        return out

    def _speaker(self, seg: Segment) -> asyncio.Task | None:
        """Who is talking, next to Whisper (CPU, its own thread)."""
        if not self.speakers:
            return None
        return asyncio.create_task(self.speakers.embed(seg.audio, windows=seg.final))

    async def _partial(self, seg: Segment, wall_end: float) -> None:
        speaker = self._speaker(seg)
        text, lang = await self._stt(self._partial_stt, seg.audio, self.likely_langs())
        speaker = await speaker if speaker else None
        if not text or seg.id in self.finalized:
            return
        cap = self._caption(seg, wall_end, text, lang, voice=speaker)
        self._send(cap)
        # Translate live text too, so the bubble is readable while the person still talks. Throttled
        # (DeepL quota): only when enough new text came in since the last partial translation.
        last_t, last_len = self.partial_tr.get(seg.id, (0.0, 0))
        now = time.time()
        if (self.translator and lang != self.target and len(text) - last_len >= PARTIAL_TR_CHARS
                and now - last_t >= PARTIAL_TR_S):
            self.partial_tr[seg.id] = (now, len(text))
            target = self.target
            translation = await self.translator(text, remember=False)
            if translation and seg.id not in self.finalized and target == self.target:
                self.translated[seg.id] = (text, translation)
                self._send({**cap, "translation": translation, "translating": False})

    def likely_langs(self) -> tuple[str, ...]:
        """Languages heard in the room lately: a sure guess in LIKELY_N utterances or more in the last LIKELY_S.
        An unsure guess goes to one of them (stt.pick_language). Only sure ones count: text invented on noise is
        mostly English and unsure, and with it "heard lately", German of 0.59 became English (2026-12-12)."""
        now = time.time()
        langs = [lang for t, lang in self.sure_langs if now - t < LIKELY_S]
        return tuple(lang for lang in set(langs) if langs.count(lang) >= LIKELY_N)

    def _partial_stt(self, audio: np.ndarray, likely: tuple[str, ...] = ()) -> tuple[str, str]:
        """Live text, in the language the fast model hears in the utterance so far. Through the Reachy 2's
        microphones that was another one than the final's for 30 of 53 live texts (2026-12-12); the final corrects it."""
        return self.stt_partial(audio, self.args.lang or self.stt_partial.detect_language(audio, likely))

    def _final_stt(self, audio: np.ndarray, likely: tuple[str, ...] = ()) -> tuple[str, str, bool]:
        """The final model, in the language it hears in the whole utterance itself (no extra time on the Mac:
        stt.EncodeOnce) -> text, language, whether that was a sure guess. Until 2026-12-12 the language came from
        the live text, guessed by the fast model from the first seconds: German came out as English that way, and
        Whisper told to write English translates."""
        if self.args.lang:
            return *self.stt(audio, self.args.lang), True
        probs = self.stt.language_probs(audio)
        lang = pick_language(probs, self.args.langs, likely)
        return *self.stt(audio, lang), probs[lang] >= SURE

    async def _early(self, seg: Segment, wall_end: float) -> tuple[str, str, bool]:
        """The utterance as it stands after EARLY_S of silence, with the final model: shown as live text at once,
        and the final takes text and translation from here if nothing more was said."""
        me = asyncio.current_task()
        speaker = self._speaker(seg)
        text, lang, sure = await self._stt(self._final_stt, seg.audio, self.likely_langs())
        speaker = await speaker if speaker else None
        target, translator = self.target, self.translator
        if text and self.early.get(seg.id, (0, None))[1] is me:   # not if speech went on or the final took over
            cap = self._caption(seg, wall_end, text, lang, voice=speaker)
            self._send(cap)
        if text and lang != target and translator:
            translation = await translator(text, remember=False)
            if translation and target == self.target:
                self.translated[seg.id] = (text, translation)
                if self.early.get(seg.id, (0, None))[1] is me:
                    self._send({**cap, "translation": translation, "translating": False})
        return text, lang, sure

    async def _final(self, seg: Segment, wall_end: float) -> None:
        speaker = self._speaker(seg)
        n, early = self.early.pop(seg.id, (0, None))
        reused = bool(early and n == len(seg.audio))
        if reused:
            text, lang, sure = await early
        else:
            if early:
                early.cancel()
            text, lang, sure = await self._stt(self._final_stt, seg.audio, self.likely_langs())
        speaker = await speaker if speaker else None
        self.finalized.add(seg.id)
        self.partial_tr.pop(seg.id, None)
        known_text, translation = self.translated.pop(seg.id, ("", None))
        if known_text != text:
            translation = None
        cap = self._caption(seg, wall_end, text, lang, translation, speaker)
        self._send(cap)
        log.info("[%d %s speaker %s] %s  (%.2f s after the last word%s)", seg.id, lang, cap["speaker"] or "?", text,
                 time.time() - wall_end, ", started early" if reused else "")
        if self.people and text:
            t1 = cap["t_end"]
            t0 = cap["t_start"]
            log.info("People: %s; caption at %s; votes %s; mouth (readings, movement) %s",
                     [(p.pid, round(p.yaw), round(time.time() - p.seen, 1)) for p in self.people.people],
                     cap["at"] and cap["at"]["person"], self.people.votes,
                     [(p.pid, sum(t0 <= t <= t1 for t, _ in p.mouth), round(p.activity(t0, t1) or 0, 4))
                      for p in self.people.people])
        if text:
            self.room_langs.append((time.time(), lang))
            if sure:
                self.sure_langs.append((time.time(), lang))
        target, translator = self.target, self.translator
        if translation:   # the live text was already this sentence: no second request
            log.info("[%d %s] %s", seg.id, target, translation)
            if translator:
                translator.history.append(text)
        elif text and lang != target and translator:
            translation = await translator(text)
            if target == self.target:   # not if the bubble language changed meanwhile
                if translation:
                    log.info("[%d %s] %s", seg.id, target, translation)
                # (who said it may have been found out meanwhile: the label as it is now)
                cap = {**self.finals.get(seg.id, cap), "translation": translation, "translating": False}   # none came: the original after all
                self._send(cap)
        if text:
            self.shown.append(cap)
        if self.summarizer:
            self.summarizer.add(cap)

    def _client_message(self, msg: dict) -> None:
        kind = msg.get("type")
        if self.study and isinstance(kind, str) and (kind.startswith("study_") or kind == "lang_rating"):
            for out in self.study.handle(msg):   # the poster study: results, leaderboard, language station
                self.server.broadcast(out)
            return
        if msg.get("type") == "log" and isinstance(msg.get("lines"), list):
            with HEADSET_LOG.open("a") as f:
                f.writelines(f"{line}\n" for line in msg["lines"] if isinstance(line, str))
            return
        if msg.get("type") == "voice" and msg.get("gender") in ("male", "female") and self.voice:
            if self.voice.gender != msg["gender"]:
                self.voice.gender = msg["gender"]
                log.info("Reachy's voice: %s (%s)", msg["gender"], self.voice.voice(self.meeting_lang()) or "system voice")
        if msg.get("type") == "new_meeting" and self.summarizer:   # the headset clears the notes
            self.summarizer.reset("asked by the headset")
        if msg.get("type") == "mail_notes" and self.summarizer and self.summarizer.latest:
            # a draft in this computer's mail program, to check, address and send (no account or password here)
            import webbrowser

            from .summary import mail_draft

            webbrowser.open(mail_draft(self.summarizer.latest, german=self.target == "de"))
            log.info("Notes: mail draft opened")
        if msg.get("type") == "voice_end":   # the page stopped sending the remote user's voice
            self.me_queue.put_nowait(None)
        if msg.get("type") == "me_mode" and isinstance(msg.get("speak"), bool) and msg["speak"] != self.me_speak:
            self.me_speak = msg["speak"]
            log.info("Remote user's voice: %s", "spoken by Reachy" if self.me_speak else "transcribed only")
        if msg.get("type") == "lang":
            meeting, target = parse_lang(msg)
            if meeting and meeting != self.meeting_choice:
                self.meeting_choice = meeting
                log.info("Reachy speaks for the remote user: %s (now %s)", meeting, self.meeting_lang())
            if target and target != self.target:
                self.target = self.server.target = target
                self.translator = self._new_translator(target)
                self.translated.clear()
                asyncio.create_task(self._retranslate())
                if self.summarizer:
                    self.summarizer.set_target(target)
                log.info("Bubbles in: %s", target)

    async def _retranslate(self) -> None:
        """The language was switched: what stands in the headset right now comes again in the new one."""
        target, translator = self.target, self.translator
        for cap in [c for c in self.shown if time.time() - c["t_end"] < RESHOW_S]:
            translation = await translator(cap["text"], remember=False) if translator and cap["lang"] != target else None
            if target != self.target:
                return
            self._send({**cap, "translation": translation, "target": target, "translating": False})

    def meeting_lang(self) -> str:
        """The page's choice, else --meeting-lang, else the language most spoken in the room in the last 10 min."""
        if self.meeting_choice != "auto":
            return self.meeting_choice
        if self.args.meeting_lang:
            return self.args.meeting_lang
        now = time.time()
        langs = [lang for t, lang in self.room_langs if now - t < 600]
        return max(set(langs), key=langs.count) if langs else (self.args.lang or "de")

    def _new_translator(self, target: str):
        try:
            if self.args.translator == "deepl":
                from .translate import DeepLTranslator

                return DeepLTranslator(target)
            if self.args.translator == "claude":
                from .translate import ClaudeTranslator

                return ClaudeTranslator(target, self.args.claude_model)
        except (RuntimeError, ImportError) as e:
            log.warning("No translation into %s: %s", target, e)
        return None

    def _translator_to(self, target: str):
        """Translator for the remote user's voice (no shared context with the room), one per language."""
        if target not in self.me_translators:
            self.me_translators[target] = self._new_translator(target)
        return self.me_translators[target]

    def _me_stt(self, audio: np.ndarray, _language=None) -> tuple[str, str]:
        """The remote user's speech, in whatever language they speak (never --lang); the model that writes the
        text also names the language (no extra time on the Mac: stt.EncodeOnce)."""
        # --me-model fast: the small model, ~0.2 s instead of 0.8-2 s for the large one (measured 2026-10 and in the
        # headset test of 2026-11-11: Reachy started 1.4-4 s after the end of a sentence, most of it this step)
        model = self.stt_partial if self.args.me_model == "fast" and self.stt_partial else self.stt
        return model(audio, model.detect_language(audio))

    async def _me_prepare(self, seg: Segment) -> dict | None:
        """Transcribe, translate and synthesize one sentence of the remote user; played later, in order."""
        t0, timing = time.time(), {}
        text, lang = await self._stt(self._me_stt, seg.audio, timing=timing, prio=0)
        t_stt = time.time()
        if not text:
            return None
        if not (self.me_speak and self.voice):   # subtitles only: Reachy already played the voice itself
            return {"text": text, "lang": lang, "translation": None, "target": lang, "audio": None,
                    "times": (t0, t_stt), "audio_s": len(seg.audio) / 16000}
        echo = echo_of(text, t0 - len(seg.audio) / 16000 - 1.0, t0, self.said)
        if echo:
            log.info("[me] not said again, it is Reachy's own sentence back through the headset mic: %s (was: %s)",
                     text, echo)
            return None
        target = self.meeting_lang()
        tr = self._translator_to(target) if lang != target else None
        translation = await tr(text, remember=False) if tr else None
        t_tr = time.time()
        say, out_lang = (translation, target) if translation else (text, lang)
        audio, sr, voice = await self.voice.synth(say, out_lang)
        return {"text": text, "lang": lang, "translation": translation, "target": target, "say": say,
                "out_lang": out_lang, "audio": audio, "sr": sr, "voice": voice, "audio_s": len(seg.audio) / 16000,
                "times": (t0, t_stt, t_tr, time.time(), timing.get("wait", 0.0))}

    async def _me_play(self, r: dict, t_end: float) -> None:
        self.server.send_me({k: r[k] for k in ("text", "lang", "translation", "target")} | {"t": round(time.time(), 3)})
        if r["audio"] is None:
            t0, t_stt = r["times"]
            log.info("[me %s] %s  (stt %.2f s, %.2f s after speech end)", r["lang"], r["text"], t_stt - t0,
                     time.time() - t_end)
            return
        log.info("[me %s->%s] %s -> %s", r["lang"], r["out_lang"], r["text"], r["say"])
        t0, t_stt, t_tr, t_syn, wait = r["times"]

        def started(dur: float) -> None:
            now = time.time()
            self.speaking_until = now + dur + 0.4   # + room echo
            self.said.append((now, now + dur, r["say"]))
            log.info("me timing (s): start %.2f  stt %.2f (wait %.2f)  translate %.2f  synth %.2f  "
                     "-> playback %.2f after speech end (%.1f s audio, %s, %.1f s)", t0 - t_end, t_stt - t0, wait,
                     t_tr - t_stt, t_syn - t_tr, now - t_end, r["audio_s"], r["voice"] or "system voice", dur)
        await self.voice.play(r["audio"], r["sr"], on_start=started)

    async def _me_player(self) -> None:
        """Speaks the prepared sentences strictly in the order they were said."""
        while True:
            task, t_end = await self.me_out.get()
            try:
                r = await task
                if r:
                    await self._me_play(r, t_end)
            except asyncio.CancelledError:
                if not task.cancelled():
                    raise
            except Exception:
                log.exception("Translate me: sentence failed")

    async def _reachy2_camera(self, daemon: str) -> None:
        """Reachy 2: where a face in the picture is depends on its camera, and every robot has its own calibration.
        Asked from r2_daemon.py until it answers; face directions use the Mini's camera until then."""
        import urllib.request

        from . import people

        def ask() -> dict:
            with urllib.request.urlopen(daemon + "/api/r2/camera", timeout=3) as r:
                return json.loads(r.read())

        while True:
            try:
                cam = await asyncio.to_thread(ask)
                eye = cam["left"]
                people.use_camera(cam["width"], cam["height"], eye["fx"], eye["fy"], eye["cx"], eye["cy"])
                log.info("Vision: Reachy 2 camera %dx%d, fx %.0f", cam["width"], cam["height"], eye["fx"])
                return
            except (OSError, ValueError, KeyError, TypeError) as e:
                log.warning("Vision: Reachy 2 camera not known yet (%s), asking again", e)
                await asyncio.sleep(5)

    async def _me_loop(self) -> None:
        """The remote user's voice -> sentences. Work on a sentence starts at the tentative end (early_s of
        silence) and is kept if the sentence really ends there (silence_s), so Whisper, DeepL and the synthesis
        mostly run while we still wait for the end of the sentence. It is also kept if the text is a whole
        sentence (ends in . ! ?): the utterance is cut there and Reachy says it while the user talks on."""
        cfg = self.me_segmenter.cfg
        prepared: dict[int, tuple[int, asyncio.Task, float]] = {}   # seg id -> (samples, task, speech end)
        speaking = False
        while True:
            timeout = False
            try:
                chunk = await asyncio.wait_for(self.me_queue.get(), 1.0)
            except asyncio.TimeoutError:
                chunk, timeout = None, True
            now = time.time()
            if chunk is None:   # no voice for 1 s (translate off, muted, connection lost) or voice_end
                seg = self.me_segmenter.flush()
                segs, silence = ([seg] if seg else []), (1.0 if timeout else 0.0)
            else:
                segs, silence = self.me_segmenter.push(chunk), cfg.silence_s
                # Own voice through Reachy's speaker: room captions pause while the user speaks. Only speech counts,
                # not every frame: the headset's gate also opens on a noise and stays open 0.6 s after the last word.
                if not self.me_speak and (self.me_segmenter.active or self.me_segmenter.prob > 0.4):
                    self.me_until = now + ECHO_S
            if self.me_segmenter.active != speaking:
                speaking = self.me_segmenter.active
                self.server.send_me_vad(speaking)
            for seg in segs:
                if seg.early:
                    old = prepared.pop(seg.id, None)
                    if old:
                        old[1].cancel()
                    prepared[seg.id] = (len(seg.audio), asyncio.create_task(self._me_prepare(seg)), now - cfg.early_s)
                elif seg.final:
                    n, task, t_end = prepared.pop(seg.id, (0, None, 0.0))
                    if n != len(seg.audio):   # speech went on after the tentative end: start over
                        if task:
                            task.cancel()
                        task, t_end = asyncio.create_task(self._me_prepare(seg)), now - silence
                    self.me_out.put_nowait((task, t_end))
                    for sid in [i for i in prepared if i < seg.id]:   # tentative ends of dropped blips
                        prepared.pop(sid)[1].cancel()
            # A whole sentence before a short pause is spoken now, also while the user talks on. Push to talk:
            # several sentences in one go came out only after the last one (three sentences, 9.3 s: Reachy began
            # 7.8 s after the first one, now 1.0-1.3 s; 2026-11-16).
            for sid, (n, task, t_end) in list(prepared.items()):
                if (task.done() and not task.cancelled() and not task.exception() and task.result()
                        and whole_sentence(task.result()["text"]) and self.me_segmenter.split(sid, n)):
                    del prepared[sid]
                    self.me_out.put_nowait((task, t_end))

    def _me_voice(self, frame: bytes | None) -> None:
        if frame is not None and self.live_voice and not self.me_speak:   # Translate me: the translation is spoken
            self.live_voice.push(frame)
        self.me_queue.put_nowait(None if frame is None else np.frombuffer(frame, "<i2").astype(np.float32) / 32768)

    async def run(self) -> None:
        from .audio import FileSource, MicSource, UdpSource

        source = (FileSource(self.args.file) if self.args.file
                  else UdpSource(int(self.args.mic[4:])) if self.args.mic.startswith("udp:") else MicSource(self.args.mic))
        chunks: asyncio.Queue = asyncio.Queue()
        tasks = [asyncio.create_task(self.server.run())]
        if self.doa:
            tasks.append(asyncio.create_task(self.doa.run()))
        if self.summarizer:
            tasks.append(asyncio.create_task(self.summarizer.run(self.server.send_summary)))
        tasks += [asyncio.create_task(self._me_loop()), asyncio.create_task(self._me_player())]
        if self.args.vision_camera != "none" and not self.args.file:
            from .people import People
            from .vision import FaceStream
            from .vision import pieces as vision_pieces

            self.people = People()
            self.fusion.people = self.roster.people = self.people
            if self.args.vision_camera.startswith("http") and "/api/r2/" in self.args.vision_camera:
                tasks.append(asyncio.create_task(self._reachy2_camera(self.args.vision_camera.split("/api/r2/")[0])))

            def faces(people: list, t: float) -> None:
                yaw, pitch, roll, steady = self.doa.pose_at(t) if self.doa else (0.0, 0.0, 0.0, True)
                self.people.update(people, t, yaw, pitch, roll, steady=steady)
                self.roster.sync()
                self._relabel()
                # what a face looks like ("emb") stays on this computer
                self.server.send_faces([{k: v for k, v in f.items() if k != "emb"} for f in people], t)
                if t - self.people_sent >= 0.2:
                    self.people_sent = t
                    self.server.send_people(self._people_message(time.time()), t)

            loop = asyncio.get_running_loop()
            across, down = (int(n) for n in self.args.vision_pieces.split("x"))
            FaceStream(self.args.vision_camera, self.args.vision_hz, tiles=vision_pieces(across, down),
                       confidence=self.args.vision_confidence).start(
                lambda people, t: loop.call_soon_threadsafe(faces, people, t))
        if self.args.tunnel:
            from . import tunnel

            tasks.append(asyncio.create_task(tunnel.run(self.args.port)))
        src = asyncio.create_task(source.run(chunks))
        jobs: set[asyncio.Task] = set()

        def spawn(coro):
            t = asyncio.create_task(coro)
            jobs.add(t)
            t.add_done_callback(jobs.discard)

        vad_on, vad_sent = False, 0.0
        lag_logged = 0.0
        while not (src.done() and chunks.empty()):
            try:
                chunk = await asyncio.wait_for(chunks.get(), 0.5)
            except asyncio.TimeoutError:
                continue
            level = self.level.push(chunk, time.time())   # before the noise gate: how loud the room really is
            if level:
                self.server.broadcast(level)
            if chunks.qsize() > 25 and time.time() - lag_logged > 5:   # > 1 s of audio waiting
                lag_logged = time.time()
                log.warning("Audio processing %.1f s behind", chunks.qsize() * len(chunk) / 16000)
            # Reachy is talking (the remote user's words, synthesized or their own voice): no room speech
            reachy_talks = time.time() < max(self.speaking_until, self.me_until) + self.echo_late
            if reachy_talks:
                segs = self.segmenter.push(np.zeros_like(chunk))
            else:
                segs = self.segmenter.push(chunk)
            speaking = self.segmenter.active or self.segmenter.prob > 0.4
            if reachy_talks and self.args.half_duplex:
                self.server.send_audio(np.zeros_like(chunk))
            elif reachy_talks:
                # The room stays audible while the remote user or Reachy speaks (until 2026-11-18 it was silent:
                # whoever talked at the same time in the room was not heard, headset test). Reachy's own voice is
                # taken out of the mic signal by the mic chip (echo cancelling); what is left is not captioned
                # (above) and not said again (echo_of). The gate stays open: the VAD hears nothing meanwhile.
                self.server.send_audio(self.gate(chunk, True, time.time()) if self.gate else chunk)
            else:
                self.server.send_audio(self.gate(chunk, speaking, time.time()) if self.gate else chunk)
            now = time.time()
            if not self.segmenter.active:
                self.live_speaker = None
            if self.segmenter.active != vad_on or (vad_on and now - vad_sent > 0.25):
                vad_on, vad_sent = self.segmenter.active, now
                self.server.send_vad(vad_on, *(self.doa.direction(now - 1.0, now) if self.doa else (None, None)))
            for seg in segs:
                if seg.final:
                    spawn(self._final(seg, time.time() - seg.age))
                elif seg.early:
                    old = self.early.pop(seg.id, None)
                    if old:
                        old[1].cancel()
                    self.early[seg.id] = (len(seg.audio),
                                          asyncio.create_task(self._early(seg, time.time() - seg.age)))
                elif seg.id in self.early and seg.quiet >= EARLY_S:
                    pass   # still silent: the final model is on this text already
                else:
                    old = self.early.pop(seg.id, None)   # speech went on
                    if old:
                        old[1].cancel()
                    if self.stt_partial and self.pending == 0:  # skip partials while Whisper is behind
                        spawn(self._partial(seg, time.time()))
        if jobs:
            await asyncio.gather(*jobs)
        src.result()
        for t in tasks:
            t.cancel()


def cli() -> None:
    ap = argparse.ArgumentParser(description="Reachy Mini Meetings – live captions")
    ap.add_argument("--mic", default="Reachy",
                    help="input device name (substring); falls back to the default mic. udp:<port> = the Reachy 2's "
                         "microphones, as robot/scripts/r2_video.py --audio-port <port> sends them")
    ap.add_argument("--file", help="WAV file instead of the mic (played in real time)")
    ap.add_argument("--model",
                    help="Whisper model for final text: tiny/base/small/medium/large-v3/large-v3-turbo"
                         " (default depends on the hardware, see README)")
    ap.add_argument("--partial-model",
                    help="faster model for the live text while someone talks; 'none' = finals only")
    ap.add_argument("--engine", choices=["mlx", "faster-whisper"],
                    help="Whisper engine; default: mlx on Apple Silicon, faster-whisper elsewhere")
    ap.add_argument("--lang", help="spoken language (ISO code); default: auto-detect per utterance")
    ap.add_argument("--langs", default="de,en",
                    help="auto-detection picks only among these (comma-separated ISO codes); 'any' = all")
    ap.add_argument("--speakers", choices=["voice", "none"], default="voice",
                    help="who says what, from the voice (speakers.py), the mouths and the mic direction; none = off")
    ap.add_argument("--speaker-threshold", type=float,
                    help="voice similarity above which an utterance may be a known speaker (default: speakers.py)")
    ap.add_argument("--target", default="en", help="bubble language (ISO code)")
    ap.add_argument("--translator", choices=["deepl", "claude", "none"], default="deepl",
                    help="deepl needs DEEPL_AUTH_KEY, claude needs ANTHROPIC_API_KEY (paid)")
    ap.add_argument("--claude-model", default="claude-opus-5-5")
    ap.add_argument("--daemon", default="http://localhost:8000",
                    help="Reachy Mini daemon for the speaker direction (DoA); '' to disable")
    ap.add_argument("--summary", choices=["gemini", "none"], default="gemini",
                    help="live summary, action items, next steps; gemini needs GEMINI_API_KEY (free tier)")
    ap.add_argument("--summary-model", default="gemini-flash-lite-latest",
                    help="has free quota for new accounts (gemini-flash-latest ran into 429)")
    ap.add_argument("--summary-every", type=float, default=60, help="seconds between summaries")
    ap.add_argument("--meeting-gap", type=float, default=20,
                    help="minutes without speech after which the next utterance starts new meeting notes")
    ap.add_argument("--pause-db", type=float, default=-14,
                    help="room sound level between utterances (noise gate, needs the neural VAD); 0 = off")
    ap.add_argument("--half-duplex", action="store_true",
                    help="silence the room sound to the headset while the remote user or Reachy speaks (as until "
                         "2026-11-18); for the case that the user hears their own voice back from the room")
    ap.add_argument("--no-focus-mic", dest="focus_mic", action="store_false",
                    help="leave the robot's mic array as it is (default: stronger noise suppression, "
                         "restored on exit)")
    ap.add_argument("--voice-out", default="Reachy",
                    help="speaker for the remote user's translated voice (device name substring); 'none' = off; "
                         "udp:<port>: as 16 kHz mono to that port on 127.0.0.1 instead (Reachy 2: "
                         "robot/scripts/r2_speaker.py passes it on to the robot's speaker)")
    ap.add_argument("--voice-live", action="store_true",
                    help="also play the remote user's own voice on --voice-out as it comes in from the headset "
                         "(Reachy 2: the headset cannot send it to the robot's speaker itself)")
    ap.add_argument("--voice", default="", help="macOS voice per language, e.g. de=Markus,en=Ava; 'system' = "
                                                "the system voice (Siri), '*=system' for all languages "
                                                "(default: Viktor for German, else the best installed one)")
    ap.add_argument("--me-silence", type=float, default=0.8,
                    help="Translate me: silence (s) that ends a sentence of the remote user")
    ap.add_argument("--me-model", choices=["fast", "final"], default="fast",
                    help="Whisper model for the remote user's voice: fast = the live-text model (Reachy answers "
                         "about a second sooner, a little less exact), final = the large one")
    ap.add_argument("--me-early", type=float, default=0.2,
                    help="Translate me: start transcribing/translating after this much silence, before the "
                         "sentence is known to be over (0 = off)")
    ap.add_argument("--meeting-lang", help="language Reachy speaks for the remote user (default: the one most "
                                           "spoken in the room lately)")
    ap.add_argument("--vision-camera", default="Reachy Mini Camera",
                    help="camera (name substring) for the face detection sent to the page; 'none' = off; "
                         "Reachy 2: http://127.0.0.1:8000/api/r2/camera.mjpg (robot/scripts/r2_daemon.py)")
    ap.add_argument("--vision-hz", type=float, default=20, help="face detections per second sent to the page")
    ap.add_argument("--vision-pieces", default="3x2",
                    help="the parts of the picture searched for new faces, across x down; Reachy 2 (wider camera): 6x4")
    ap.add_argument("--vision-confidence", type=float, default=0.2,
                    help="how sure the face detector must be; 0.2 finds faces in dim rooms, 0.4 takes fewer things "
                         "for a face (Reachy 2 in the hall, 2026-12-10)")
    ap.add_argument("--tunnel", action="store_true",
                    help="wireless headset: Cloudflare quick tunnel, address published for the page (tunnel.py)")
    ap.add_argument("--allow-hf", default="",
                    help="Hugging Face accounts allowed through the tunnel, comma-separated "
                         "(default: the account this Mac is signed in with)")
    ap.add_argument("--require-mic", action="store_true",
                    help="exit if the --mic device is missing instead of using the default mic (autostart)")
    # localhost by default: 0.0.0.0 without --lan-secret gave anyone on the Wi-Fi the room audio without any sign-in
    ap.add_argument("--study-dir", default=DEFAULT_STUDY_DIR,
                    help="where the poster study keeps its results (study.py, docs/study.md); 'none' = off")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--lan-secret", default=os.environ.get("REACHY_LAN_SECRET", ""),
                    help="clients on other machines must send this first (Unity app); use with --host 0.0.0.0")
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    if args.host not in ("127.0.0.1", "localhost", "::1") and not args.lan_secret:
        ap.error("--host on a network needs --lan-secret: otherwise anyone on the Wi-Fi hears the room")

    from .stt import default_engine, has_cuda

    args.engine = args.engine or default_engine()
    fast = args.engine == "mlx" or has_cuda()
    # CPU-only: large models and live partials are too slow
    args.model = args.model or ("large-v3-turbo" if fast else "small")
    args.partial_model = args.partial_model or ("small" if fast else "none")

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if args.require_mic and not args.file and not args.mic.startswith("udp:"):
        from .audio import find_input_device

        if find_input_device(args.mic) is None:
            log.error("No input device matching %r", args.mic)
            raise SystemExit(1)
    args.allow_hf = {u.strip() for u in args.allow_hf.split(",") if u.strip()}
    args.langs = () if args.langs == "any" else tuple(x.strip() for x in args.langs.split(",") if x.strip())
    if args.tunnel and not args.allow_hf:
        try:
            from huggingface_hub import whoami

            args.allow_hf = {whoami()["name"]}
        except Exception as e:   # not signed in / offline: nobody gets in through the tunnel
            log.warning("No HF account for the tunnel (%s); use --allow-hf", e)
        log.info("Tunnel open for HF accounts: %s", ", ".join(sorted(args.allow_hf)) or "nobody")
    for noisy in ("websockets", "faster_whisper", "httpx", "httpx2", "huggingface_hub", "deepl"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    signal.signal(signal.SIGTERM, signal.default_int_handler)   # pkill / kill = Ctrl-C: still restore the mic array
    restore_mic = None
    if args.focus_mic and not args.file:
        try:
            from .micarray import focus_on

            restore_mic = focus_on()
        except (ImportError, OSError, ValueError) as e:
            log.warning("Directional mic not set (%s)", e)
    try:
        asyncio.run(Pipeline(args).run())
    except KeyboardInterrupt:
        pass
    finally:
        if restore_mic:
            restore_mic()
        logging.shutdown()
        # don't wait for the Whisper worker / audio threads at interpreter exit: a stuck one kept old
        # instances alive (holding the mic) after kill
        os._exit(0)


if __name__ == "__main__":
    cli()
