"""The stand's switch (docs/demo-2026-12-14.md): tells the headsets what to show, through the caption backend on this
computer, and prints what they answer. ./demo.sh runs it.

    demo_switch.py challenge      # the Reachy challenge (the poster study)
    demo_switch.py with           # the meeting app with reprojection (world-locked view, room panorama)
    demo_switch.py without        # the meeting app without it (picture fixed to the head, no panorama)
    demo_switch.py status         # only ask

Exit code 0: every headset that answered shows what was asked for; 1: no headset answered; 2: no backend.
"""

import argparse
import asyncio
import json
import sys

import websockets

SHOWS = {
    "challenge": "the Reachy challenge (two rounds: one with, one without reprojection)",
    "with": "the meeting app WITH reprojection (picture stays in the room)",
    "without": "the meeting app WITHOUT reprojection (picture fixed to the head)",
}


async def ask(url: str, mode: str | None, wait_s: float) -> list[str]:
    """Sends the mode (None = only ask) and collects the headsets' answers: until wait_s is over, or 0.5 s after the
    first answer (a second headset answers within that)."""
    answers: list[str] = []
    async with websockets.connect(url, max_size=None) as ws:
        await ws.send(json.dumps({"type": "demo", "mode": mode}))
        loop = asyncio.get_running_loop()
        until = loop.time() + wait_s
        while (left := until - loop.time()) > 0:
            try:
                raw = await asyncio.wait_for(ws.recv(), left)
            except asyncio.TimeoutError:
                break
            if isinstance(raw, bytes):   # room sound
                continue
            msg = json.loads(raw)
            if msg.get("type") == "demo_state" and msg.get("mode") in SHOWS:
                answers.append(msg["mode"])
                until = min(until, loop.time() + 0.5)
    return answers


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=[*SHOWS, "status"])
    ap.add_argument("--ws", default="ws://127.0.0.1:8766", help="the caption backend")
    ap.add_argument("--wait", type=float, default=3, help="seconds to wait for a headset's answer")
    args = ap.parse_args()
    mode = None if args.mode == "status" else args.mode
    try:
        answers = asyncio.run(ask(args.ws, mode, args.wait))
    except (OSError, websockets.WebSocketException) as e:
        print(f"The caption backend does not answer on {args.ws} ({e}).\n"
              "Is ./start_meeting.sh running? Nothing was changed.")
        return 2
    if not answers:
        print("No headset answered: nothing was changed.\n"
              "The app must be open in the headset and connected to this laptop (Headset connected: ok in\n"
              "./start_meeting.sh), and be the build of the stand.\n"
              f"App closed? Open it in the headset, or from here over adb:  ./demo.sh start {mode or ''}".rstrip())
        return 1
    for a in answers:
        print(f"Headset shows: {SHOWS[a]}")
    if mode and any(a != mode for a in answers):
        print(f"That is not what was asked for ({mode}). Is the headset's app the build of the stand (DemoSwitch.cs)?")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
