"""Speech-to-text. Not thread-safe: call from one worker thread only.

Each Transcriber keeps its own model in memory. mlx-whisper itself caches only ONE model (ModelHolder), so
alternating the partial model (small) and the final model (large-v3-turbo) reloaded the big one from disk
before every final: +0.4-0.6 s per final (measured 2026-10-08, M-series Mac).

Engines:
  mlx             Apple Silicon GPU (mlx-whisper). M1 Pro, 4.5 s German utterance:
                  large-v3-turbo ~1.5 s, small ~0.35 s. Of the large model's time about 0.85 s is the encoder and
                  0.1-0.3 s the text, so its language guess before the text costs nothing more (EncodeOnce:
                  language + text 1.0 s instead of 2.0 s, unclear sound with retries 1.1 s instead of 3.8 s)
  faster-whisper  everything else: NVIDIA GPU (CUDA) if present, else CPU
                  (CPU on the same Mac: small ~3 s for that clip -> no partials, small model)
"""

from __future__ import annotations

import logging
import time

import numpy as np

log = logging.getLogger(__name__)

AUTO = "auto"   # language argument: detect it, even if the Transcriber has a fixed language (--lang)
SURE = 0.8      # a language guessed at least this likely counts as heard (captions.py likely_langs)
LIKELY = 3.0    # a language heard in the room lately counts this many times when the spoken one is guessed
MAX_WORDS_S = 5.0   # nobody talks faster (the fastest read sentence: 4.0 words a second): more is invented text

# Whisper invents text on noise and silence. Drop segments it is unsure about, and the classic phrases
# it learned from subtitled TV (German: "Untertitelung des ZDF", "Vielen Dank."; English: "Thank you.").
NO_SPEECH = 0.6
MIN_LOGPROB = -1.0
MAX_COMPRESSION = 2.4   # "1,0, 1,0, 1,0, ..." style repetition
ALWAYS_FAKE = ("untertitel", "amara.org", "zdf", "swr ", "copyright", "thanks for watching",
               "fürs zuschauen", "für's zuschauen", "abonnier",
               # with --langs any the same in other languages ("ご視聴..." came on noise at the stand, 2026-12-12)
               "ご視聴ありがとうございました", "谢谢观看", "點贊", "시청해주셔서 감사합니다", "продолжение следует", "субтитры",
               "sous-titr", "sottotitoli", "subtítulos", "ondertitel")
FAKE_IF_UNSURE = {"vielen dank", "danke", "danke schön", "thank you", "thanks", "pff", "tschüss", "bis bald",
                  "ja", "okay", "you", "merci", "gracias", "grazie", "obrigado", "спасибо", "谢谢", "ありがとうございました",
                  "ありがとう", "감사합니다", "bedankt", "dank je", "tack", "takk"}


def plausible(text: str, no_speech: float, logprob: float, compression: float) -> bool:
    t = text.lower().strip().strip(".!?,…。！？ ")
    # like Whisper's own rule: silence only if BOTH no-speech is likely and the text is unsure
    silent = no_speech >= NO_SPEECH and logprob < MIN_LOGPROB
    if not t or silent or logprob < 2 * MIN_LOGPROB or compression > MAX_COMPRESSION:
        return False
    if any(p in t for p in ALWAYS_FAKE):
        return False
    return not (t in FAKE_IF_UNSURE and (no_speech > 0.2 or logprob < -0.5))


def too_fast(text: str, seconds: float) -> bool:
    """More words than anybody says in that time: invented (14 French words on 2.0 s of noise, 2026-12-12)."""
    return len(text.split()) > MAX_WORDS_S * seconds + 2


def pick_language(probs: dict[str, float], langs: tuple[str, ...] = (), likely: tuple[str, ...] = ()) -> str:
    """Most likely language, among `langs` if given. A language in `likely` (heard in the room lately) counts
    LIKELY times: it wins against an unsure guess and loses against a sure one."""
    allowed = [lang for lang in probs if lang in langs] if langs else list(probs)
    return max(allowed or probs, key=lambda lang: probs[lang] * (LIKELY if lang in likely else 1))


def has_cuda() -> bool:
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except ImportError:
        return False


def default_engine() -> str:
    try:
        import mlx_whisper  # noqa: F401
        return "mlx"
    except ImportError:
        return "faster-whisper"


class EncodeOnce:
    """Whisper's encoder, answering from memory when it gets the same sound twice running. mlx-whisper runs it
    again for every retry at a higher temperature (up to five on unclear sound), and the language of an
    utterance is asked before its text."""

    def __init__(self, encoder) -> None:
        self.encoder = encoder
        self.mel = self.out = None
        self.runs = 0

    def __call__(self, mel):
        import mlx.core as mx

        if (self.mel is None or mel.shape != self.mel.shape or mel.dtype != self.mel.dtype
                or not mx.array_equal(mel, self.mel).item()):
            self.mel, self.out = mel, self.encoder(mel)
            self.runs += 1
        return self.out


class Transcriber:
    def __init__(self, model: str, language: str | None = None, engine: str | None = None,
                 langs: tuple[str, ...] = (), retry: bool = True) -> None:
        self.engine = engine or default_engine()
        # retry=False (live text): one pass only. Whisper decodes unclear audio again at up to five higher
        # temperatures; 0.9 s of a sentence start took 1.25 s instead of 0.3 s that way and was dropped anyway,
        # and everything behind it in the queue waited (2026-11-16).
        self.temperature = (0.0, 0.2, 0.4, 0.6, 0.8, 1.0) if retry else 0.0
        self.language = language
        # Auto-detection only picks among these (empty = any). Short far-away clips came out as Czech or
        # Polish in a German/English meeting (robot test 2026-11-06).
        self.langs = langs
        t0 = time.time()
        if self.engine == "mlx":
            import mlx_whisper

            self._mlx = mlx_whisper
            from huggingface_hub import snapshot_download

            if "/" in model:
                repo = model
            elif model == "large-v3-turbo":
                repo = "mlx-community/whisper-large-v3-turbo"
            else:
                repo = f"mlx-community/whisper-{model}-mlx"
            # local path, otherwise mlx-whisper asks the HF hub on every call
            self.repo = snapshot_download(repo)
            import mlx.core as mx
            from mlx_whisper.load_models import load_model
            from mlx_whisper.transcribe import ModelHolder

            self._holder = ModelHolder
            self._model = load_model(self.repo, dtype=mx.float16)
            self._model.encoder = EncodeOnce(self._model.encoder)
            self(np.zeros(16000, np.float32))  # download + load now, not on the first utterance
        else:
            from faster_whisper import WhisperModel

            cuda = has_cuda()
            self._fw = WhisperModel(model, device="cuda" if cuda else "cpu",
                                    compute_type="float16" if cuda else "int8", cpu_threads=4)
        log.info("Whisper %r (%s) ready in %.1fs", model, self.engine, time.time() - t0)

    def __call__(self, audio: np.ndarray, language: str | None = None) -> tuple[str, str]:
        """Returns (text, language). `language` overrides the fixed one (e.g. detected by the partials);
        AUTO detects it in any case."""
        language = None if language == AUTO else language or self.language
        if language is None and self.langs:
            language = self.detect_language(audio)
        if self.engine == "mlx":
            self._holder.model, self._holder.model_path = self._model, self.repo   # no reload (see top)
            r = self._mlx.transcribe(audio, path_or_hf_repo=self.repo, language=language,
                                     condition_on_previous_text=False, verbose=None,
                                     temperature=self.temperature)
            parts = [s["text"] for s in r["segments"]
                     if plausible(s["text"], s["no_speech_prob"], s["avg_logprob"], s["compression_ratio"])]
            lang = r["language"]
        else:
            segments, info = self._fw.transcribe(audio, language=language, beam_size=1,
                                                  condition_on_previous_text=False, temperature=self.temperature)
            parts = [s.text for s in segments
                     if plausible(s.text, s.no_speech_prob, s.avg_logprob, s.compression_ratio)]
            lang = info.language
        text = " ".join(p.strip() for p in parts).strip()
        return ("" if too_fast(text, len(audio) / 16000) else text), lang

    def language_probs(self, audio: np.ndarray) -> dict[str, float]:
        """How likely each language is (one encoder pass, no decoding): ~0.1 s with `small` on the Mac GPU."""
        if self.engine == "mlx":
            import mlx.core as mx
            from mlx_whisper.audio import N_FRAMES, N_SAMPLES, log_mel_spectrogram, pad_or_trim

            # the same picture of the sound as mlx_whisper.transcribe makes for an utterance of up to 30 s, so
            # the text after it needs no second encoder pass (EncodeOnce)
            mel = log_mel_spectrogram(audio, n_mels=self._model.dims.n_mels, padding=N_SAMPLES)
            mel = pad_or_trim(mel[:min(N_FRAMES, mel.shape[-2] - N_FRAMES)], N_FRAMES, axis=-2).astype(mx.float16)
            _, probs = self._model.detect_language(mel)
            return probs
        _, _, ranked = self._fw.detect_language(audio)
        return dict(ranked)

    def detect_language(self, audio: np.ndarray, likely: tuple[str, ...] = ()) -> str:
        """Spoken language only; `likely` = languages heard lately (pick_language)."""
        return pick_language(self.language_probs(audio), self.langs, likely)
