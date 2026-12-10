"""The stand's switch (scripts/demo_switch.py, docs/demo-2026-12-14.md) through the real caption server, with a
stand-in for the headset (DemoSwitch.cs: takes the mode, answers what it shows).   pytest -q"""

import asyncio
import json
import socket
import sys
from pathlib import Path

import websockets

from reachy_meetings_backend.captions import CaptionServer

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
from demo_switch import ask


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def headset(url: str, shows: list[str], obeys: bool = True) -> None:
    async with websockets.connect(url) as ws:
        async for raw in ws:
            msg = json.loads(raw)
            if msg.get("type") != "demo":
                continue
            if obeys and msg.get("mode"):
                shows[0] = msg["mode"]
            await ws.send(json.dumps({"type": "demo_state", "mode": shows[0]}))


def run(mode, headsets: int = 1, obeys: bool = True, wait_s: float = 1):
    async def go():
        port = free_port()
        url = f"ws://127.0.0.1:{port}"
        server = asyncio.create_task(CaptionServer("127.0.0.1", port, "en").run())
        await asyncio.sleep(0.1)
        shows = [["with"] for _ in range(headsets)]
        tasks = [asyncio.create_task(headset(url, s, obeys)) for s in shows]
        await asyncio.sleep(0.1)
        try:
            return await ask(url, mode, wait_s), [s[0] for s in shows]
        finally:
            for t in [*tasks, server]:
                t.cancel()

    return asyncio.run(go())


def test_the_mode_reaches_the_headset_and_its_answer_comes_back():
    assert run("without") == (["without"], ["without"])
    assert run("challenge") == (["challenge"], ["challenge"])


def test_status_asks_without_changing_anything():
    assert run(None) == (["with"], ["with"])


def test_every_headset_answers():
    assert run("without", headsets=2) == (["without", "without"], ["without", "without"])


def test_no_headset_no_answer():
    assert run("without", headsets=0, wait_s=0.3) == ([], [])


def test_an_old_app_that_does_not_switch_is_seen():
    assert run("without", obeys=False) == (["with"], ["with"])


def test_an_unknown_mode_is_passed_on_as_a_question():
    async def go():
        port = free_port()
        url = f"ws://127.0.0.1:{port}"
        server = asyncio.create_task(CaptionServer("127.0.0.1", port, "en").run())
        await asyncio.sleep(0.1)
        try:
            async with websockets.connect(url) as ws:
                await ws.send(json.dumps({"type": "demo", "mode": "upside-down", "more": 1}))
                while True:
                    msg = json.loads(await asyncio.wait_for(ws.recv(), 1))
                    if msg["type"] == "demo":
                        return msg
        finally:
            server.cancel()

    assert asyncio.run(go()) == {"type": "demo", "mode": None}
