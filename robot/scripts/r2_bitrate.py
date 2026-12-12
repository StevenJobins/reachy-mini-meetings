"""How many kbit/s the picture may have, from what the headset reports back (r2_video.py --encode hw).

The headset's WebRTC reports, about once a second, the share of the packets it lost (RTCP receiver report), asks
for every lost packet again (NACK) and measures the round trip. From those, like a video call:

- a lot lost (more than 10 %): down at once, by half the share lost (GCC's rule), and no rise for the next 3 s;
- some lost (2-10 %): stay;
- the round trip 100 ms above the lowest of the last 30 s while it grows (queues filling up somewhere, the step
  before packets get lost): down by 15 %;
- clean: up by 8 % a second, but only 3 s after the last step down.

Always between `least` and `most`; a change smaller than 3 % is not passed on. Pure Python, no GStreamer: tests in
robot/tests/test_r2_bitrate.py.
"""

from __future__ import annotations

from collections import deque

LOSS_HIGH = 0.10
LOSS_LOW = 0.02
RTT_RISE_S = 0.10
RTT_WINDOW_S = 30.0
UP_PER_S = 0.08
DOWN_ON_DELAY = 0.15
HOLD_S = 3.0
MIN_CHANGE = 0.03


class BitrateAdapt:
    def __init__(self, start: float, least: float, most: float) -> None:
        self.least, self.most = float(least), float(most)
        self.rate = max(self.least, min(self.most, float(start)))
        self.rtts: deque[tuple[float, float]] = deque()
        self.last_rtt = None
        self.down_at = -1e9
        self.last = None
        self.why = "start"

    def update(self, now: float, lost: float | None, rtt_s: float | None) -> float | None:
        """lost: share of packets lost since the last report (0..1), None if no new report; rtt_s: the round trip,
        None if unknown. Returns the new kbit/s when it should change, else None."""
        dt = 1.0 if self.last is None else max(0.0, min(5.0, now - self.last))
        self.last = now
        rising = False
        if rtt_s is not None and rtt_s > 0:
            self.rtts.append((now, rtt_s))
            while self.rtts[0][0] < now - RTT_WINDOW_S:
                self.rtts.popleft()
            lowest = min(r for _, r in self.rtts)
            rising = rtt_s > lowest + RTT_RISE_S and self.last_rtt is not None and rtt_s > self.last_rtt
            self.last_rtt = rtt_s
        rate = self.rate
        if lost is not None and lost > LOSS_HIGH:
            rate, self.down_at, self.why = rate * (1 - 0.5 * lost), now, f"{100 * lost:.0f} % lost"
        elif lost is not None and lost > LOSS_LOW:
            self.why = f"{100 * lost:.0f} % lost: stays"
        elif rising:
            rate, self.down_at, self.why = rate * (1 - DOWN_ON_DELAY), now, f"round trip {1000 * rtt_s:.0f} ms and growing"
        elif now - self.down_at >= HOLD_S:
            rate, self.why = rate * (1 + UP_PER_S) ** dt, "clean"
        rate = max(self.least, min(self.most, rate))
        if abs(rate - self.rate) < MIN_CHANGE * self.rate and rate not in (self.least, self.most):
            return None
        if rate == self.rate:
            return None
        self.rate = rate
        return rate


class LinkReport:
    """webrtcsink's stats for one headset -> (share lost since the last call, round trip in s). The receiver
    report's own share counts only when a new report came; the NACKs (the headset asks for every lost packet again)
    count every call, against the packets sent meanwhile, and the larger of the two is taken."""

    def __init__(self) -> None:
        self.seq = None
        self.nacks = None
        self.sent = None

    def read(self, fraction_lost: float | None, highest_seq: int | None, nack_count: int | None,
             packets_sent: int | None, rtt_s: float | None) -> tuple[float | None, float | None]:
        lost = None
        if highest_seq is not None and highest_seq != self.seq and fraction_lost is not None:
            if self.seq is not None:
                lost = float(fraction_lost)
            self.seq = highest_seq
        if nack_count is not None and packets_sent is not None:
            if self.nacks is not None and packets_sent > self.sent:
                by_nack = max(0, nack_count - self.nacks) / (packets_sent - self.sent)
                lost = by_nack if lost is None else max(lost, by_nack)
            self.nacks, self.sent = nack_count, packets_sent
        return lost, rtt_s
