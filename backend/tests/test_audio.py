"""Sound in and out without a sound device.   pytest -q tests/test_audio.py"""

import asyncio
import socket

import numpy as np

from reachy_meetings_backend.audio import UdpSource


def test_udp_source_blocks():
    """Packets of any size come out as 40 ms blocks, nothing lost or reordered."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    sound = np.arange(2000, dtype="<f4") / 2000

    async def one_round():
        out: asyncio.Queue = asyncio.Queue()
        task = asyncio.create_task(UdpSource(port).run(out))
        await asyncio.sleep(0.05)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as send:
            for start in range(0, 2000, 300):   # 300 samples a packet: not a multiple of the block
                send.sendto(sound[start:start + 300].tobytes(), ("127.0.0.1", port))
                await asyncio.sleep(0.005)
        await asyncio.sleep(0.05)
        task.cancel()
        return [out.get_nowait() for _ in range(out.qsize())]

    blocks = asyncio.run(one_round())
    assert [len(b) for b in blocks] == [640, 640, 640]
    assert np.array_equal(np.concatenate(blocks), sound[:1920])


def test_recording_keeps_the_clock_over_a_gap(tmp_path):
    """record_meeting.py --mic udp:<port>: 1.5 s without packets become 1.5 s of silence in room.wav."""
    import sys
    import threading
    import time
    import wave
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
    import record_meeting

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    stop, info = threading.Event(), {}
    thread = threading.Thread(target=record_meeting.record_udp, args=(port, tmp_path, stop, info))
    thread.start()
    time.sleep(0.1)
    block = np.full(320, 0.5, "<f4").tobytes()   # 20 ms
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as send:
        t0 = time.time()
        for t in [k * 0.02 for k in range(20)] + [1.9 + k * 0.02 for k in range(10)]:   # 0.4 s, 1.5 s nothing, 0.2 s
            time.sleep(max(0, t0 + t - time.time()))
            send.sendto(block, ("127.0.0.1", port))
    time.sleep(0.3)
    stop.set()
    thread.join(2)
    with wave.open(str(tmp_path / "room.wav")) as w:
        sound = np.frombuffer(w.readframes(w.getnframes()), "<i2")
    assert len(info["audio"]["gaps"]) == 1 and abs(info["audio"]["gaps"][0]["s"] - 1.5) < 0.15
    assert abs(len(sound) / 16000 - 2.1) < 0.15
    assert not sound[int(0.6 * 16000):int(1.7 * 16000)].any() and sound[:6000].all() and sound[-2000:].all()


def test_voice_over_udp():
    """--voice-out udp:<port>: a sentence leaves as 16 kHz 16 bit mono in 40 ms packets, at the pace it is spoken;
    a frame of the live voice goes through unchanged."""
    import time

    from reachy_meetings_backend.voice import UdpVoice

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as got:
        got.bind(("127.0.0.1", 0))
        got.settimeout(1.0)
        voice = UdpVoice(got.getsockname()[1])
        tone = (0.5 * np.sin(2 * np.pi * 440 * np.arange(11025) / 22050)).astype(np.float32)   # 0.5 s at 22050 Hz
        start = time.monotonic()
        voice.play(tone, 22050)
        took = time.monotonic() - start
        packets = [got.recv(65536) for _ in range(13)]
        voice.push(b"\x01\x02" * 640)
        frame = got.recv(65536)
    assert 0.45 < took < 0.7
    assert [len(p) for p in packets] == [1280] * 12 + [640]
    heard = np.frombuffer(b"".join(packets), "<i2") / 32767
    assert len(heard) == 8000 and 0.45 < np.abs(heard[800:7200]).max() < 0.55
    spectrum = np.abs(np.fft.rfft(heard))
    assert abs(np.argmax(spectrum) * 16000 / len(heard) - 440) < 3
    assert frame == b"\x01\x02" * 640
