"""The Reachy 2's two microphones made into one sound for the headset and the captions (used by r2_video.py).

The microphones sit in the head, a few centimetres from its motors. Measured 2026-12-10 with a person counting 1 m
in front of the robot: the voice is 11 dB above the room and 4 dB below the head's motors. A voice from the front
reaches both microphones at the same moment, the room and most of the motors' sound do not. So each frequency is
kept as far as the two microphones agree on it (their coherence, to the 4th power), nothing below 200 Hz, then a
ceiling at a loud voice's peaks (something dropped in the hall came out 30 dB above a voice) and 6 times louder.
On that recording: voice over room 10 -> 14.5 dB, voice over motors -2.2 -> -0.8 dB, and Whisper wrote as many of
the numbers as from the raw sound. WebRTC's noise suppression gave 2 dB and lost the numbers while the motors ran.
"""

import numpy as np

RATE = 16000


class FrontVoice:
    N, HOP = 512, 128            # 32 ms windows, a quarter apart: the sound is 32 ms late

    def __init__(self, power: float = 4.0, floor: float = 0.05, smooth: float = 0.6,
                 ceiling: float = 0.05, gain: float = 6.0) -> None:
        self.power, self.floor, self.smooth, self.ceiling, self.gain = power, floor, smooth, ceiling, gain
        self.window = np.hanning(self.N + 1)[:-1]
        self.low = np.fft.rfftfreq(self.N, 1 / RATE) < 200
        self.waiting = np.zeros((0, 2))
        self.out = np.zeros(self.N)
        self.left = self.right = self.both = None

    def __call__(self, stereo: np.ndarray) -> np.ndarray:
        """Samples of both microphones, shape (n, 2), float -> the samples that are ready, float32 mono."""
        self.waiting = np.concatenate([self.waiting, stereo])
        ready = []
        while len(self.waiting) >= self.N:
            a = np.fft.rfft(self.waiting[:self.N, 0] * self.window)
            b = np.fft.rfft(self.waiting[:self.N, 1] * self.window)
            self.waiting = self.waiting[self.HOP:]
            now = np.abs(a) ** 2, np.abs(b) ** 2, a * np.conj(b)
            if self.both is None:
                self.left, self.right, self.both = now
            else:
                s = self.smooth
                self.left, self.right, self.both = (s * old + (1 - s) * new for old, new in zip((self.left, self.right, self.both), now))
            agree = np.clip(np.real(self.both) / (np.sqrt(self.left * self.right) + 1e-12), 0, 1)
            keep = np.maximum(agree ** self.power, self.floor)
            keep[self.low] = 0
            self.out += np.fft.irfft(keep * (a + b) / 2) * self.window
            ready.append(self.out[:self.HOP] / 1.5)       # the windows overlap to 1.5
            self.out = np.concatenate([self.out[self.HOP:], np.zeros(self.HOP)])
        if not ready:
            return np.zeros(0, np.float32)
        x = np.concatenate(ready)
        over = np.abs(x) > self.ceiling
        x[over] = np.sign(x[over]) * (self.ceiling + (np.abs(x[over]) - self.ceiling) * 0.03)
        return np.clip(x * self.gain, -1, 1).astype(np.float32)
