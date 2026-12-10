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
