"""The Reachy 2's speaker: sound from this laptop to the robot, which plays it.

The robot's video service plays the sound of a stream named UnityClient at its own signalling server (the name of
Pollen's teleoperation app; `--remote-producer-name UnityClient` in the robot's compose file). This offers such a
stream, sound only, and fills it with what comes in on a UDP port on 127.0.0.1: 16 kHz, 16 bit, mono, as
`captions.py --voice-out udp:<port>` sends it (the remote user's own voice and the translated one). While nothing
comes in, silence goes out, so the robot stays connected and the first word is not cut.

Run it with the Python of the Reachy Mini Control app, as r2_video.py:

    PY="$HOME/Library/Application Support/com.pollen-robotics.reachy-mini/.venv/bin/python"
    "$PY" robot/scripts/r2_speaker.py --host 192.168.0.71            # started by start_r2.sh with sound=robot
    "$PY" robot/scripts/r2_speaker.py --host 192.168.0.71 --test 5   # five beeps instead: is a speaker plugged in?

It ends when the robot's service goes away (it restarts now and then); start_r2.sh starts it again.
"""

import argparse
import array
import logging
import math
import signal
import socket
import threading
import time

import gi

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst  # noqa: E402

log = logging.getLogger("r2speaker")
NAME = "UnityClient"
RATE = 16000
TICK = 320                       # samples that go out at a time: 20 ms
WAIT = RATE                      # bytes that may wait to go out: half a second, older sound is dropped
SILENCE = bytes(2 * TICK)
BEEP = array.array("h", (int(16000 * math.sin(2 * math.pi * 1000 * i / RATE)) for i in range(TICK))).tobytes()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", required=True, help="the Reachy 2's address, best the one on the cable")
    ap.add_argument("--robot-port", type=int, default=8443)
    ap.add_argument("--port", type=int, default=8451, help="UDP port on 127.0.0.1 the sound comes in on")
    ap.add_argument("--test", type=float, default=0, metavar="SECONDS",
                    help="a beep of 0.1 s every second for this long instead of the sound from --port, then end")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s", datefmt="%H:%M:%S")

    Gst.init(None)
    pipeline = Gst.parse_launch(
        f"webrtcsink name=ws signaller::uri=ws://{args.host}:{args.robot_port} congestion-control=disabled "
        f"appsrc name=in is-live=true format=time caps=audio/x-raw,format=S16LE,rate={RATE},channels=1,layout=interleaved "
        "! audioconvert ! audioresample ! audio/x-raw,rate=48000,channels=2 ! queue ! ws.audio_0")
    ws, src = pipeline.get_by_name("ws"), pipeline.get_by_name("in")
    ws.set_property("meta", Gst.Structure.new_from_string(f"meta,name={NAME}"))
    ws.set_property("stun-server", None)       # robot and laptop are on one cable
    loop = GLib.MainLoop()
    taken, code = [0.0], [0]

    def feed():
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        if not args.test:
            sock.bind(("127.0.0.1", args.port))
        sock.setblocking(False)
        pending, sounding, last, n, start = b"", False, 0, 0, time.monotonic()
        clock = pipeline.get_clock()
        first = clock.get_time() - pipeline.get_base_time()
        while True:
            if args.test:
                since = time.monotonic() - taken[0] if taken[0] else -1
                data = BEEP if 0 <= since < args.test and since % 1 < 0.1 else SILENCE
                if since > args.test + 1:
                    GLib.idle_add(loop.quit)
                    return
            else:
                try:
                    while True:
                        pending += sock.recv(65536)
                except BlockingIOError:
                    pass
                pending = pending[-WAIT:]
                data, pending = (pending[:2 * TICK], pending[2 * TICK:]) if len(pending) >= 2 * TICK else (SILENCE, pending)
                if data is not SILENCE:
                    last = n
                if sounding != (data is not SILENCE) and (not sounding or n - last > 100):   # quiet: after 2 s without
                    sounding = not sounding
                    log.info("sound to the robot" if sounding else "quiet again")
            buf = Gst.Buffer.new_wrapped(data)
            buf.pts, buf.duration = first + n * 20 * Gst.MSECOND, 20 * Gst.MSECOND
            src.emit("push-buffer", buf)
            n += 1
            time.sleep(max(0.0, start + n * 0.02 - time.monotonic()))

    def on_consumer(_ws, peer, _bin):
        taken[0] = time.monotonic()
        log.info("the robot (%s) takes the sound%s", peer[:8], f": {args.test:.0f} s of beeps" if args.test else "")

    def nobody():
        if not taken[0]:
            log.error("the robot at %s:%d did not take the sound in 15 s: does its service play a stream named %s?",
                      args.host, args.robot_port, NAME)
            code[0] = 1
            loop.quit()
        return False

    def on_message(_bus, msg):
        if msg.type == Gst.MessageType.ERROR:
            err, detail = msg.parse_error()
            log.error("%s: %s (%s)", msg.src.get_name(), err.message, (detail or "").splitlines()[0][:200])
            code[0] = 1
            loop.quit()

    ws.connect("consumer-added", on_consumer)
    ws.connect("consumer-removed", lambda _ws, peer, _bin: (log.error("the robot (%s) left", peer[:8]), code.__setitem__(0, 1), loop.quit()))
    bus = pipeline.get_bus()
    bus.add_signal_watch()
    bus.connect("message", on_message)
    for sig in (signal.SIGINT, signal.SIGTERM):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, loop.quit)
    pipeline.set_state(Gst.State.PLAYING)
    pipeline.get_state(5 * Gst.SECOND)
    threading.Thread(target=feed, daemon=True).start()
    GLib.timeout_add_seconds(15, nobody)
    log.info("sound for the Reachy 2 at %s, taken in on udp port %d", args.host, args.port)
    loop.run()
    pipeline.set_state(Gst.State.NULL)
    raise SystemExit(code[0])


if __name__ == "__main__":
    main()
