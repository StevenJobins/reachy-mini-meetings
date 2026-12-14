"""Pure-logic tests: no mic, no Whisper model, no network.   pytest -q"""

import asyncio
import json
from itertools import pairwise

import numpy as np

from reachy_meetings_backend.captions import CaptionServer, NoiseGate, echo_of, whole_sentence
from reachy_meetings_backend.doa import DoaTracker, circular_mean_deg, doa_to_head_deg
from reachy_meetings_backend.fusion import Fusion
from reachy_meetings_backend.people import People, image_to_angles, to_base
from reachy_meetings_backend.segmenter import SAMPLE_RATE, Segmenter, SegmenterCfg
from reachy_meetings_backend.speakers import SpeakerClusters
from reachy_meetings_backend.stt import pick_language, plausible
from reachy_meetings_backend.summary import mail_draft, parse_summary

rng = np.random.default_rng(0)


def noise(s: float, level: float = 0.001) -> np.ndarray:
    return (rng.standard_normal(int(s * SAMPLE_RATE)) * level).astype(np.float32)


def tone(s: float, amp: float = 0.2) -> np.ndarray:
    t = np.arange(int(s * SAMPLE_RATE)) / SAMPLE_RATE
    return (amp * np.sin(2 * np.pi * 220 * t)).astype(np.float32) + noise(s)


def feed(seg: Segmenter, audio: np.ndarray, block: int = 1600):
    out = []
    for i in range(0, len(audio), block):
        out += seg.push(audio[i:i + block])
    return out


# ---------------------------------------------------------------- segmenter
def test_silence_gives_nothing():
    assert feed(Segmenter(), noise(3.0)) == []


def test_one_utterance_with_partials_then_final():
    out = feed(Segmenter(), np.concatenate([noise(1.0), tone(2.0), noise(1.0)]))
    finals = [s for s in out if s.final]
    partials = [s for s in out if not s.final]
    assert len(finals) == 1 and len(partials) >= 1
    f = finals[0]
    assert all(p.id == f.id for p in partials)
    assert 0.6 < f.t_start < 1.0                       # starts near the tone, with pre-roll
    assert 1.9 < len(f.audio) / SAMPLE_RATE < 2.6      # trailing silence trimmed


def test_first_partial_comes_early():
    out = feed(Segmenter(), np.concatenate([noise(1.0), tone(2.0), noise(1.0)]), block=480)
    first = next(s for s in out if not s.final)
    assert first.t_end - first.t_start < 1.0    # first_partial_s 0.5 + pre-roll 0.3 + start frames


def test_two_utterances_get_new_ids():
    audio = np.concatenate([noise(1), tone(1), noise(1), tone(1), noise(1)])
    finals = [s for s in feed(Segmenter(), audio) if s.final]
    assert [s.id for s in finals] == [0, 1]


def test_short_click_dropped():
    out = feed(Segmenter(), np.concatenate([noise(1), tone(0.15), noise(1)]))
    assert [s for s in out if s.final] == []


def test_monologue_is_cut_at_max():
    seg = Segmenter(SegmenterCfg(max_s=3.0))
    finals = [s for s in feed(seg, np.concatenate([noise(1), tone(7), noise(1)])) if s.final]
    assert len(finals) >= 2


def test_threshold_adapts_to_noisy_room():
    seg = Segmenter()
    feed(seg, noise(3.0, level=0.02))   # loud room hum
    assert seg.noise_db > -40
    assert not seg.active


# ---------------------------------------------------------------- DoA
def test_doa_mapping():
    assert doa_to_head_deg(np.pi / 2) == 0        # front
    assert doa_to_head_deg(0.0) == 90             # left
    assert doa_to_head_deg(np.pi) == -90          # right


def test_circular_mean_wraps():
    assert abs(abs(circular_mean_deg([170, -170])) - 180) < 1e-6


def test_tracker_window_ignores_chip_speech_flag_and_adds_head_yaw():
    # the chip's speech flag is unreliable (false while people talk), so readings count without it
    tr = DoaTracker("http://unused")
    tr.add({"angle": 0.0, "speech_detected": False}, 30, now=10)   # speaker left, head turned left
    assert tr.direction(0, 100) == (90, 120)
    assert tr.direction(11, 100) == (None, None)
    tr.add({"angle": None, "speech_detected": True}, 0, now=10)   # daemon without a reading yet
    assert len(tr.samples) == 1


# ---------------------------------------------------------------- summary
def test_parse_summary_plain_and_fenced():
    raw = ('{"summary": ["Budget first"], "actions": [{"who": "Lisa", "what": "show prototype", "when": "Friday"}], '
           '"next_steps": ["Decide on the venue"]}')
    want = {"summary": ["Budget first"], "actions": [{"who": "Lisa", "what": "show prototype", "when": "Friday"}],
            "next_steps": ["Decide on the venue"]}
    assert parse_summary(raw) == want
    assert parse_summary("Here you go:\n```json\n" + raw + "\n```") == want


def test_parse_summary_tolerates_shapes_and_rejects_garbage():
    assert parse_summary('{"summary": [], "actions": ["call Bob", ""]}') == {
        "summary": [], "actions": [{"who": "", "what": "call Bob", "when": ""}], "next_steps": []}
    assert parse_summary('{"next_steps": ["pick a date"]}') == {"summary": [], "actions": [], "next_steps": ["pick a date"]}
    assert parse_summary("no json here") is None
    assert parse_summary('{"summary": [') is None
    assert parse_summary('{"summary": [], "actions": []}') is None


# ---------------------------------------------------------------- hallucination filter
def _summarizer(monkeypatch, published):
    from reachy_meetings_backend.summary import Summarizer
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    s = Summarizer("en", "model", gap_s=20 * 60)
    s.publish = published.append
    return s


def test_new_meeting_after_a_long_pause_clears_the_notes(monkeypatch):
    published = []
    s = _summarizer(monkeypatch, published)
    s.add({"text": "Budget first", "t_start": 1000.0, "t_end": 1002.0})
    s.add({"text": "Then the timeline", "t_start": 1600.0, "t_end": 1603.0})   # 10 min: same meeting
    assert len(s.lines) == 2 and published == [] and s.meeting == 0
    s.add({"text": "Good morning", "t_start": 1603.0 + 21 * 60, "t_end": 1605.0 + 21 * 60})
    assert s.meeting == 1 and len(s.lines) == 1 and "Good morning" in s.lines[0]
    assert published == [s.latest] and published[0]["summary"] == [] and published[0]["new_meeting"] is True


def test_new_meeting_on_request_and_old_summary_dropped(monkeypatch):
    import asyncio
    from reachy_meetings_backend import summary as summary_mod
    published = []
    s = _summarizer(monkeypatch, published)
    s.every_s = 0
    s.add({"text": "Budget first", "t_start": 1000.0, "t_end": 1002.0})

    def slow_reply(_transcript):   # the user starts a new meeting while Gemini is still writing
        s.reset("test")
        return '{"summary": ["Budget first"], "actions": [], "next_steps": []}'
    monkeypatch.setattr(s, "_request", slow_reply)

    async def one_round():
        task = asyncio.create_task(s.run(published.append))
        await asyncio.sleep(0.05)
        task.cancel()
    asyncio.run(one_round())
    assert s.meeting == 1 and s.lines == []
    assert all(p["summary"] == [] for p in published)   # only the empty notes, not the old meeting's summary
    assert summary_mod.MAX_LINES > 0


def test_plausible_filters_whisper_hallucinations():
    assert plausible("Wie heißt deine Mutter?", 0.01, -0.3, 1.2)
    assert not plausible("Untertitelung des ZDF, 2020", 0.01, -0.2, 1.1)
    assert not plausible("Vielen Dank.", 0.4, -0.3, 1.0)           # unsure -> fake
    assert plausible("Vielen Dank.", 0.05, -0.2, 1.0)              # clearly spoken -> keep
    assert not plausible("1,0, 1,0, 1,0, 1,0, 1,0, 1,0", 0.1, -0.4, 3.1)
    assert plausible("irgendwas", 0.7, -0.2, 1.0)                  # confident text despite no-speech: keep
    assert not plausible("irgendwas", 0.7, -1.2, 1.0)              # unsure AND likely silence: drop
    assert not plausible("Gemurmel", 0.1, -2.5, 1.0)               # very unsure: drop


def test_segmenter_with_vad_ignores_loud_noise():
    # fake VAD: speech only where the tone is; a loud click burst before it must not start an utterance
    audio = np.concatenate([noise(1), np.ones(1600, np.float32) * 0.5, noise(1), tone(1.5), noise(1.2)])
    marks = np.concatenate([np.zeros(16000 + 1600 + 16000), np.ones(24000), np.zeros(19200)])
    pos = {"i": 0}

    def vad(frame):
        p = marks[pos["i"]:pos["i"] + len(frame)].mean()
        pos["i"] += len(frame)
        return p

    finals = [s for s in feed(Segmenter(vad=vad), audio) if s.final]
    assert len(finals) == 1
    assert finals[0].t_start > 1.7   # tone at 2.1 s minus 0.3 s pre-roll; the click (1.0 s) is ignored


# ---------------------------------------------------------------- noise gate
def test_noise_gate_quiet_in_pauses_full_in_speech_no_jumps():
    g = NoiseGate(-14)
    one = np.ones(640, np.float32)
    quiet = g(one, False, 0.0)
    assert quiet.max() < 0.25                        # -14 dB in a pause
    up = g(one, True, 0.04)
    assert abs(up[-1] - 1.0) < 1e-6 and up[0] < 0.25  # ramps up within the frame, no jump
    tail = g(one, False, 0.2)
    assert tail.min() > 0.99                          # sentence tail kept (hold)
    later = [g(one, False, 0.2 + 0.04 * i)[-1] for i in range(1, 20)]
    assert all(b <= a + 1e-6 for a, b in pairwise(later)) and later[-1] < 0.25   # smooth release


def test_pick_voice_prefers_premium_and_avoids_anna():
    from reachy_meetings_backend.voice import pick_voice

    voices = [("Anna", "de_DE"), ("Flo (Deutsch (Deutschland))", "de_DE"), ("Petra (Premium)", "de_DE"),
              ("Bells", "en_US"), ("Samantha", "en_US"), ("Daniel", "en_GB")]
    assert pick_voice("de", voices, "DE") == "Petra (Premium)"
    assert pick_voice("de", voices[:2], "DE") == "Flo (Deutsch (Deutschland))"
    assert pick_voice("en", voices, "US") == "Samantha"
    assert pick_voice("ja", voices) is None


# ---------------------------------------------------------------- tunnel
def test_tunnel_url_regex_skips_cloudflare_api_host():
    from reachy_meetings_backend.tunnel import URL_RE

    assert URL_RE.search(b"failed to request https://api.trycloudflare.com/tunnel") is None
    assert URL_RE.search(b"|  https://quiet-river-1.trycloudflare.com  |").group() == b"https://quiet-river-1.trycloudflare.com"


def test_tunnel_message_signature_verifies(tmp_path, monkeypatch):
    import base64
    import json

    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

    from reachy_meetings_backend import tunnel

    monkeypatch.setattr(tunnel, "KEY_PATH", tmp_path / "k.pem")
    key = tunnel.signing_key()
    assert tunnel.signing_key().private_numbers() == key.private_numbers()   # reloaded, not regenerated
    m = json.loads(tunnel.signed_message("wss://a-b.trycloudflare.com", key, 123))
    raw = base64.b64decode(m["sig"])
    pub = serialization.load_der_public_key(base64.b64decode(m["key"]))
    sig = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
    pub.verify(sig, b"wss://a-b.trycloudflare.com|123", ec.ECDSA(hashes.SHA256()))   # raises if wrong


# ---------------------------------------------------------------- translate me: early end, order, worker
def test_early_end_comes_before_final_with_the_same_audio():
    cfg = SegmenterCfg(early_s=0.3)
    out = feed(Segmenter(cfg), np.concatenate([noise(1.0), tone(2.0), noise(1.2)]), block=640)
    early = [s for s in out if s.early]
    final = [s for s in out if s.final]
    assert len(early) == 1 and len(final) == 1
    assert [s.early or s.final for s in out if s.early or s.final] == [True, True]
    assert out[-1] is final[0]
    assert early[0].id == final[0].id and len(early[0].audio) == len(final[0].audio)


def test_split_at_an_early_end_makes_the_rest_the_next_utterance():
    seg = Segmenter(SegmenterCfg(early_s=0.3))
    out = feed(seg, np.concatenate([noise(1.0), tone(1.0), noise(0.5), tone(0.5)]), block=640)
    early = next(s for s in out if s.early)
    assert seg.split(early.id, len(early.audio))
    assert not seg.split(early.id, len(early.audio))   # that utterance is over
    final = [s for s in feed(seg, np.concatenate([tone(0.5), noise(1.2)]), block=640) if s.final]
    assert len(final) == 1 and final[0].id == early.id + 1
    assert 1.3 < len(final[0].audio) / SAMPLE_RATE < 1.7   # the 0.5 s pause and the second tone, not the first
    assert final[0].t_start >= early.t_end


def test_split_with_only_silence_after_it_ends_the_utterance():
    seg = Segmenter(SegmenterCfg(early_s=0.3))
    out = feed(seg, np.concatenate([noise(1.0), tone(1.0), noise(0.5)]), block=640)
    early = next(s for s in out if s.early)
    assert seg.split(early.id, len(early.audio)) and not seg.active
    assert feed(seg, noise(1.5), block=640) == []


def test_whole_sentence():
    assert whole_sentence("Ich schicke sie euch gleich per Mail.")
    assert whole_sentence("Können wir das auf morgen verschieben?")
    assert not whole_sentence("Also ich glaube.")                    # a hesitation
    assert not whole_sentence("Ich habe die Folien gestern Abend,")
    assert not whole_sentence("Wir sollten das Budget noch einmal...")


def test_live_text_says_how_long_it_has_been_quiet():
    out = feed(Segmenter(), np.concatenate([noise(1.0), tone(2.0), noise(0.7)]), block=640)
    live = [s for s in out if not s.final]
    assert live[0].quiet == 0 and live[-1].quiet > 0.3


def test_early_end_then_speech_goes_on():
    cfg = SegmenterCfg(early_s=0.3)   # a 0.5 s pause: tentative end, but no final
    out = feed(Segmenter(cfg), np.concatenate([noise(1.0), tone(1.0), noise(0.5), tone(1.0), noise(1.2)]),
               block=640)
    early = [s for s in out if s.early]
    final = [s for s in out if s.final]
    assert len(final) == 1 and len(early) == 2
    assert len(early[0].audio) < len(final[0].audio) == len(early[1].audio)


def test_worker_runs_urgent_jobs_first():
    import threading

    from reachy_meetings_backend.captions import Worker

    w, gate, order = Worker(), threading.Event(), []
    w.submit(gate.wait)   # keeps the thread busy while the others queue up
    futs = [w.submit(lambda n=n: order.append(n), prio) for n, prio in (("room1", 1), ("me", 0), ("room2", 1))]
    gate.set()
    for f in futs:
        f.result(5)
    assert order == ["me", "room1", "room2"]


def test_me_sentences_are_spoken_in_order():
    import asyncio

    from reachy_meetings_backend.captions import Pipeline

    async def main():
        p = Pipeline.__new__(Pipeline)
        p.me_out, said = asyncio.Queue(), []

        async def play(r, t_end):
            said.append(r)
        p._me_play = play

        async def job(name, delay):
            await asyncio.sleep(delay)
            return name
        player = asyncio.create_task(p._me_player())
        for name, delay in (("first", 0.05), ("second", 0.0)):   # the second one is ready first
            p.me_out.put_nowait((asyncio.create_task(job(name, delay)), 0.0))
        await asyncio.sleep(0.1)
        player.cancel()
        return said
    assert asyncio.run(main()) == ["first", "second"]


def test_parse_lang_message():
    from reachy_meetings_backend.captions import parse_lang

    assert parse_lang({"type": "lang", "meeting": "auto", "target": "EN"}) == ("auto", "en")
    assert parse_lang({"type": "lang", "meeting": "fr"}) == ("fr", None)
    assert parse_lang({"type": "lang", "meeting": "deutsch", "target": 3}) == (None, None)
    assert parse_lang({"type": "lang", "target": "../x"}) == (None, None)


def test_meeting_lang_choice_over_cli_over_room():
    import time

    from reachy_meetings_backend.captions import Pipeline

    p = Pipeline.__new__(Pipeline)
    p.args = type("A", (), {"meeting_lang": None, "lang": None})()
    p.room_langs = [(time.time(), "en"), (time.time(), "en"), (time.time(), "de")]
    p.meeting_choice = "auto"
    assert p.meeting_lang() == "en"
    p.args.meeting_lang = "it"
    assert p.meeting_lang() == "it"
    p.meeting_choice = "fr"
    assert p.meeting_lang() == "fr"


def test_voice_gender_maps_per_language():
    from reachy_meetings_backend.voice import VoiceOut

    v = VoiceOut.__new__(VoiceOut)
    v.voices = [("Viktor", "de_DE"), ("Daniel", "en_GB"), ("Samantha", "en_US"), ("Thomas", "fr_FR"),
                ("Amélie", "fr_CA"), ("Alice", "it_IT")]
    v.overrides, v.gender = {}, "male"
    assert [v.voice(lang) for lang in ("de", "en", "fr", "it")] == ["Viktor", "Daniel", "Thomas", "Alice"]
    v.gender = "female"
    assert [v.voice(lang) for lang in ("de", "en", "fr", "it")] == [None, "Samantha", "Amélie", "Alice"]
    v.overrides = {"en": "Daniel"}
    assert v.voice("en") == "Daniel"


def test_read_aiff_plain_and_aifc():
    import struct

    from reachy_meetings_backend.voice import read_aiff

    pcm = np.array([0, 1000, -1000, 32767], ">i2").tobytes()
    rate80 = struct.pack(">HQ", 16383 + 14, 22050 << (63 - 14))   # 22050 as an 80-bit float

    def aiff(kind, comp):
        comm = struct.pack(">hIh", 1, 4, 16) + rate80 + (comp + b"\x00\x00" if kind == b"AIFC" else b"")
        chunks = b"COMM" + struct.pack(">I", len(comm)) + comm
        chunks += b"SSND" + struct.pack(">I", 8 + len(pcm)) + b"\0" * 8 + pcm
        return b"FORM" + struct.pack(">I", 4 + len(chunks)) + kind + chunks
    for data in (aiff(b"AIFF", b""), aiff(b"AIFC", b"twos")):
        x, sr = read_aiff(data)
        assert sr == 22050
        assert np.allclose(x * 32768, [0, 1000, -1000, 32767])


class FakeClient:
    def __init__(self, ip, first_message):
        self.remote_address = (ip, 1234)
        self.first_message = first_message
        self.closed = False

    async def recv(self):
        return self.first_message

    async def close(self, code, reason):
        self.closed = True


def test_lan_secret_keeps_other_machines_out():
    server = CaptionServer("0.0.0.0", 0, "en", lan_secret="s3cret")
    allowed = lambda ws: asyncio.run(server._lan_authorized(ws))
    assert allowed(FakeClient("192.168.1.2", json.dumps({"type": "auth", "secret": "s3cret"})))
    wrong = FakeClient("192.168.1.2", json.dumps({"type": "auth", "secret": "nope"}))
    assert not allowed(wrong) and wrong.closed
    assert not allowed(FakeClient("192.168.1.2", "not json"))
    assert not allowed(FakeClient("192.168.1.2", json.dumps({"type": "lang"})))
    assert allowed(FakeClient("127.0.0.1", ""))   # this machine, nothing to send


def test_no_lan_secret_changes_nothing_for_local_use():
    assert asyncio.run(CaptionServer("127.0.0.1", 0, "en")._lan_authorized(FakeClient("127.0.0.1", "")))


def test_language_detection_only_picks_among_the_meeting_languages():
    probs = {"cs": 0.4, "de": 0.35, "en": 0.2, "pl": 0.05}
    assert pick_language(probs) == "cs"
    assert pick_language(probs, ("de", "en")) == "de"
    assert pick_language({"cs": 0.9, "pl": 0.1}, ("de", "en")) == "cs", "none of them scored: the best one"


def test_an_unsure_language_guess_goes_to_a_language_heard_lately():
    unsure = {"en": 0.45, "de": 0.25, "nn": 0.2, "pt": 0.1}   # German through the robot's microphones
    assert pick_language(unsure) == "en"
    assert pick_language(unsure, likely=("de",)) == "de"
    assert pick_language(unsure, likely=("de", "en")) == "en", "both heard lately: the likelier one"
    assert pick_language({"fr": 0.9, "de": 0.05, "en": 0.05}, likely=("de", "en")) == "fr", "a sure guess stays"
    assert pick_language({"cy": 0.5, "de": 0.3, "en": 0.2}, ("de", "en"), likely=("cy",)) == "de", "--langs still rules"


def test_languages_heard_lately_need_two_sure_utterances():
    import time

    from reachy_meetings_backend.captions import Pipeline

    p = Pipeline.__new__(Pipeline)
    now = time.time()
    p.sure_langs = [(now - 700, "fr"), (now - 650, "fr"), (now - 60, "de"), (now - 30, "cy"), (now - 5, "de")]
    assert p.likely_langs() == ("de",)   # Welsh once is a wrong guess, French was too long ago


def test_final_text_is_in_the_language_of_the_whole_utterance():
    from reachy_meetings_backend.captions import Pipeline

    class Model:
        def __init__(self, probs):
            self.probs = probs

        def language_probs(self, audio):
            return self.probs

        def detect_language(self, audio, likely=()):
            return pick_language(self.probs, (), likely)

        def __call__(self, audio, language=None):
            return f"text in {language}", language

    p = Pipeline.__new__(Pipeline)
    p.args = type("A", (), {"lang": None, "langs": (), "me_model": "large"})()
    # "Mein Name ist Dominik" through the robot's microphones: the fast model hears English, the large one too
    p.stt, p.stt_partial = Model({"en": 0.65, "de": 0.29}), Model({"en": 0.56, "la": 0.1})
    audio = np.zeros(16000, np.float32)
    assert p._final_stt(audio) == ("text in en", "en", False), "an unsure guess: not counted as heard"
    assert p._final_stt(audio, ("de",)) == ("text in de", "de", False), "German was heard here lately"
    assert p._partial_stt(audio, ("de",)) == ("text in en", "en")
    p.stt.probs = {"de": 0.96, "en": 0.04}
    assert p._final_stt(audio) == ("text in de", "de", True)
    assert p._me_stt(audio) == ("text in de", "de")
    p.args.me_model = "fast"
    assert p._me_stt(audio) == ("text in en", "en")
    p.args.lang = "it"                                # --lang: nothing is guessed in the room
    assert p._final_stt(audio) == ("text in it", "it", True) and p._partial_stt(audio) == ("text in it", "it")
    assert p._me_stt(audio) == ("text in en", "en"), "the remote user's language is never forced"


def test_invented_text_in_other_languages_and_faster_than_speech_is_dropped():
    from reachy_meetings_backend.stt import too_fast

    assert not plausible("ご視聴ありがとうございました", 0.0, -0.2, 1.0)        # "thanks for watching", sure of itself
    assert not plausible("Merci.", 0.3, -0.3, 1.0) and plausible("Merci.", 0.05, -0.2, 1.0)
    assert not plausible("ありがとうございました。", 0.1, -0.7, 1.0)
    assert plausible("Merci beaucoup pour votre aide.", 0.3, -0.6, 1.0)
    assert too_fast("On y met des choses on se fait que c'est à la cour de soirée.", 2.0)   # 14 words on 2.0 s of noise
    assert not too_fast("I think we should move the deadline to the end of next week.", 3.3)   # read fast: 13 words
    assert not too_fast("Ja genau.", 0.5)


def test_encoder_runs_once_for_the_same_sound():
    import pytest

    mx = pytest.importorskip("mlx.core")
    from reachy_meetings_backend.stt import EncodeOnce

    enc = EncodeOnce(lambda mel: mel * 2)
    a = mx.ones((1, 4, 2))
    assert enc(a).tolist() == enc(mx.ones((1, 4, 2))).tolist() and enc.runs == 1   # language, then text, retries
    assert enc(mx.zeros((1, 4, 2))).tolist() == mx.zeros((1, 4, 2)).tolist() and enc.runs == 2   # the next utterance
    enc(mx.zeros((1, 3, 2)))
    assert enc.runs == 3


def voice(base: np.ndarray, spread: float = 0.3) -> np.ndarray:
    return base + spread * rng.standard_normal(base.shape)


def test_speaker_clusters_tell_voices_apart_and_learn_them():
    a, b = rng.standard_normal(512), rng.standard_normal(512)
    c = SpeakerClusters(threshold=0.8)
    assert c.match(voice(a)) == (None, 0.0), "nobody known yet"
    assert c.add(voice(a)) == 1
    assert c.add(voice(b)) == 2, "a different voice: a new speaker"
    assert [c.add(voice(a)) for _ in range(5)] == [1] * 5
    assert c.add(voice(b)) == 2
    sid, sim = c.match(voice(a))
    assert sid == 1 and sim > 0.8
    assert c.counts == [6, 2]


def test_speaker_clusters_match_does_not_learn_and_stops_at_the_limit():
    c = SpeakerClusters(threshold=0.8, max_speakers=2)
    voices = [rng.standard_normal(256) for _ in range(3)]
    assert c.match(voices[0])[0] is None and not c.means, "a partial adds nobody"
    assert [c.add(v) for v in voices[:2]] == [1, 2]
    assert c.add(voices[2]) in (1, 2), "full: the closest one"
    assert len(c.means) == 2


def _flat(u, v):   # a simple camera for the tests: 90 x 50 degrees, no distortion
    return (0.5 - u) * 90, (0.5 - v) * 50


def _face(u, mouth=0.0):
    return {"cx": u, "cy": 0.5, "top": 0.4, "w": 0.1, "h": 0.2, "mouth": mouth}


def _watch(people, t0, t1, faces, head_yaw=0.0):
    """faces: u -> mouth opening as a function of the frame number, 20 frames a second."""
    for i in range(int((t1 - t0) * 20)):
        people.update([_face(u, m(i)) for u, m in faces.items()], t0 + i / 20, head_yaw)


def _heard(people, voice, t0, t1):
    """The person a final utterance of `voice` goes to (fusion without voice model and mic)."""
    return Fusion(people=people).attribute(voice, t0, t1).person


def _still(i):
    return 0.01


def _talking(i):
    return 0.3 * (i % 4 < 2)


def test_image_angles_centre_and_signs():
    yaw, pitch = image_to_angles(946.0789 / 1920, 548.5234 / 1080)
    assert abs(yaw) < 0.01 and abs(pitch) < 0.01
    assert image_to_angles(0.2, 0.5)[0] > 20      # left in the image = positive yaw
    assert image_to_angles(0.5, 0.2)[1] > 10      # up in the image = positive pitch


def test_camera_direction_to_the_robot_base_frame():
    assert np.allclose(to_base(10, 5, (0, 0, 30)), (40, 5))            # head turned left: yaw adds up
    assert np.allclose(to_base(0, 0, (0, 20, 0)), (0, -20))            # head looks down (pitch +): straight ahead is lower
    assert np.allclose(to_base(0, 10, (0, 10, 0)), (0, 0))
    yaw, up = to_base(20, 0, (15, 0, 0))                               # head tilted right: its left side is higher
    assert 0 < yaw < 20 and up > 0


def test_people_are_known_by_their_direction_in_the_room():
    people = People(_flat)
    _watch(people, 0, 1, {0.3: _still, 0.7: _still})
    assert [(p.pid, round(p.yaw)) for p in people.people] == [(1, 18), (2, -18)]
    _watch(people, 5, 6, {0.5: _still}, head_yaw=18)      # the head turned to person 1: now in the image centre
    assert len(people.people) == 2 and people.people[0].seen > 5 and people.people[1].seen < 1


def test_a_face_seen_for_a_moment_is_nobody():
    people = People(_flat)
    _watch(people, 0, 0.2, {0.3: _still})                  # 4 sightings, e.g. while the head turns
    _watch(people, 5, 6, {0.7: _still})
    assert [round(p.yaw) for p in people.people] == [-18]


def test_voice_is_tied_to_the_person_whose_mouth_moves():
    people = People(_flat)
    _watch(people, 0, 2, {0.3: _talking, 0.7: _still})
    assert _heard(people, 1, 0, 2).pid == 1                 # seen talking: this caption is theirs
    assert people.owner(1) is None                        # one utterance does not tie the voice yet
    _watch(people, 2, 4, {0.3: _still, 0.7: _talking})
    assert _heard(people, 2, 2, 4).pid == 2
    _watch(people, 4, 6, {0.3: _talking, 0.7: _still})
    assert _heard(people, 1, 4, 6).pid == 1 and people.owner(1).pid == 1
    # The owner in the picture with a still mouth while their voice talks: the voice and the mouth disagree (two
    # people merged into one voice?), so no bubble (fusion.py; it went to the owner before).
    _watch(people, 6, 8, {0.3: _still, 0.7: _still})
    assert _heard(people, 1, 6, 8) is None
    assert _heard(people, 2, 6, 8) is None                  # voice 2 has one vote only
    _watch(people, 8, 10, {0.7: _still}, head_yaw=0)       # person 1 out of the picture
    at = People.place(_heard(people, 1, 8, 10), 10)
    assert at["person"] == 1 and round(at["yaw_deg"]) == 18 and at["seen_s"] >= 2


def test_nobody_stands_out_no_answer():
    people = People(_flat)
    _watch(people, 0, 2, {0.3: _talking, 0.7: _talking})   # both mouths move
    assert _heard(people, 1, 0, 2) is None
    _watch(people, 2, 2.5, {0.3: _talking, 0.7: _still})
    assert _heard(people, None, 2, 2.5) is None             # too short to judge


def test_a_short_clip_does_not_start_a_new_speaker():
    rng = np.random.default_rng(1)
    a, b = rng.normal(size=64), rng.normal(size=64)
    clusters = SpeakerClusters(threshold=0.8)
    assert clusters.add(a, may_create=False) is None and clusters.means == []
    assert clusters.add(a) == 1
    assert clusters.add(a + 0.05 * rng.normal(size=64), may_create=False) == 1    # a known voice: short is enough
    assert clusters.add(b, may_create=False) is None and len(clusters.means) == 1


def test_a_person_seen_a_little_off_is_not_a_second_person():
    people = People(_flat)
    _watch(people, 0, 1, {0.3: _still})                    # at 18 degrees
    _watch(people, 5, 6, {0.3: _still}, head_yaw=14)       # the head yaw lags: seems to be at 32
    assert [(p.pid, round(p.yaw)) for p in people.people] == [(1, 32)]
    _watch(people, 10, 11, {0.3: _still, 0.7: _still})     # two faces at once stay two people
    assert len(people.people) == 2


def test_who_is_seen_talking_now_beats_an_old_tie_and_empty_places_get_no_bubble():
    people = People(_flat)
    for i in range(3):                                     # the voice belongs to person 1 ...
        _watch(people, 2 * i, 2 * i + 2, {0.3: _talking, 0.7: _still})
        _heard(people, 1, 2 * i, 2 * i + 2)
    assert people.owner(1).pid == 1
    _watch(people, 10, 12, {0.3: _still, 0.7: _talking})   # ... but now person 2 is seen saying it
    assert _heard(people, 1, 10, 12).pid == 2
    _watch(people, 12, 14, {0.3: _still, 0.7: _talking})
    assert _heard(people, 1, 12, 14).pid == 2 and people.owner(1).pid == 1, "in between it stays whose it was"
    _watch(people, 14, 16, {0.3: _still, 0.7: _talking})
    assert _heard(people, 1, 14, 16).pid == 2 and people.owner(1).pid == 2, "the old votes fade"
    p1 = next(p for p in people.people if p.pid == 1)
    _watch(people, 20, 26, {0.7: _still})                  # person 1 left; the camera still looks there
    assert People.place(p1, 26, head_yaw_deg=0) is None
    assert People.place(p1, 26, head_yaw_deg=80)["person"] == 1, "not in view: still where they sat"


def test_taking_turns_each_gets_their_own_bubble():
    people = People(_flat)
    _watch(people, 0, 1, {0.3: _still, 0.7: _still})
    for i in range(3):                                     # person 1 talks 2 s, person 2 answers at once, 2 s
        t = 1 + 4 * i
        _watch(people, t, t + 2, {0.3: _talking, 0.7: _still})
        assert _heard(people, 1, t, t + 2).pid == 1
        _watch(people, t + 2, t + 4, {0.3: _still, 0.7: _talking})
        assert _heard(people, 2, t + 2, t + 4).pid == 2
    assert people.owner(1).pid == 1 and people.owner(2).pid == 2
    # with the 0.8 s of silence after the sentence in the window (as it was), the answer counts too: nobody
    assert people.talker(1.8, 3.8) is None


def test_a_face_seen_too_rarely_to_judge_does_not_lose_the_vote_by_default():
    people = People(_flat)
    _watch(people, 0, 1, {0.3: _still, 0.7: _still})
    for i in range(40):                                    # person 2 is found only now and then (far away)
        faces = {0.3: _still} | ({0.7: _talking} if i in (10, 20, 30) else {})
        people.update([_face(u, m(i) if u == 0.7 else 0.01 + 0.05 * (i % 2)) for u, m in faces.items()], 1 + i / 20, 0)
    assert _heard(people, 1, 1, 3) is None                   # person 1's mouth moved a little, person 2's moved too
    _watch(people, 3, 5, {0.3: _talking})                  # person 2 not in the picture at all: person 1 it is
    assert _heard(people, 1, 3, 5).pid == 1


def test_one_person_does_not_own_two_voices():
    people = People(_flat)
    _watch(people, 0, 1, {0.3: _still, 0.7: _still})
    for i in range(4):                                     # voice 1 is person 1's
        _watch(people, 1 + 2 * i, 3 + 2 * i, {0.3: _talking, 0.7: _still})
        _heard(people, 1, 1 + 2 * i, 3 + 2 * i)
    for i in range(2):                                     # two sentences of voice 2 land on person 1 by mistake
        _watch(people, 9 + 2 * i, 11 + 2 * i, {0.3: _talking, 0.7: _still})
        _heard(people, 2, 9 + 2 * i, 11 + 2 * i)
    assert people.owner(1).pid == 1 and people.owner(2) is None
    _watch(people, 13, 15, {0.3: _still, 0.7: _still})     # nobody seen talking: voice 2 gets no bubble at person 1
    assert _heard(people, 2, 13, 15) is None


def test_a_far_face_found_a_few_times_a_second_becomes_a_person():
    people = People(_flat)
    for i in range(12):                                    # 3 sightings a second
        people.update([_face(0.7)], i / 3, 0)
    assert [round(p.yaw) for p in people.people] == [-18]


def test_two_faces_close_together_stay_two_people():
    people = People(_flat)
    _watch(people, 0, 1, {0.5: _still})                    # person 1 at 0 degrees
    _watch(people, 1, 2, {0.34: _still, 0.5: _still})      # a second face 14 degrees to the left, listed first
    assert {p.pid: round(p.yaw) for p in people.people} == {1: 0, 2: 14}   # person 1 stays who and where they were


def test_early_and_final_segments_say_how_long_ago_the_speech_ended():
    cfg = SegmenterCfg(early_s=0.3)
    out = feed(Segmenter(cfg), np.concatenate([noise(1.0), tone(2.0), noise(1.2)]), block=640)
    early, final = next(s for s in out if s.early), next(s for s in out if s.final)
    assert 0.25 < early.age < 0.4 and 0.75 < final.age < 0.9


def test_notes_as_a_mail_draft():
    link = mail_draft({"summary": ["Budget geklärt & Termin offen"], "next_steps": ["Folien bis Donnerstag"], "t": 0,
                       "actions": [{"who": "Anna", "what": "Offerte schicken", "when": "Freitag"}]}, german=True)
    from urllib.parse import parse_qs, urlsplit
    q = parse_qs(urlsplit(link).query)
    assert link.startswith("mailto:?") and q["subject"][0].startswith("Meeting-Notizen ")
    assert q["body"][0] == ("Zusammenfassung\n- Budget geklärt & Termin offen\n\nAufgaben\n- Anna: Offerte schicken (Freitag)"
                            "\n\nNächste Schritte\n- Folien bis Donnerstag")


# ---------------------------------------------------------------- Reachy's own sentence back through the headset mic
def test_echo_of_reachys_own_sentence_is_recognised():
    said = [(100.0, 103.0, "Could you move the camera a bit to the left?")]
    # heard while Reachy spoke or shortly after, the same words (Whisper drops or changes one): an echo
    assert echo_of("could you move the camera a bit to the left", 100.5, 103.5, said)
    assert echo_of("Move the camera a bit to the left.", 101.0, 103.2, said)        # only the end of it
    assert echo_of("Could you move the camera a little to the left?", 100.5, 104.0, said)


def test_echo_of_leaves_the_users_own_sentences_alone():
    said = [(100.0, 103.0, "Could you move the camera a bit to the left?")]
    assert echo_of("Thanks, now I can read everything.", 100.5, 103.5, said) is None   # other words, same time
    assert echo_of("Could you move the camera a bit to the left?", 110.0, 113.0, said) is None   # said again later
    assert echo_of("Could you move the camera a bit to the left?", 95.0, 99.0, said) is None     # before Reachy spoke
    assert echo_of("", 100.5, 103.5, said) is None
    assert echo_of("Left.", 101.0, 102.0, said) is None           # one word inside a sentence of Reachy's
    assert echo_of("Danke!", 101.0, 102.0, [(100.0, 101.0, "Danke.")])   # one word that is all Reachy said
