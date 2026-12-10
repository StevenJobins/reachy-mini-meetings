"""The Reachy 2's two camera pictures through this laptop, as it was with the Mini: robot -> cable -> laptop -> Wi-Fi
-> headset.

The robot's own stream goes straight from the robot to whoever asks, over the robot's Wi-Fi, and it does not send a
lost packet again. Over a weak Wi-Fi the headset then never gets a whole key picture (2026-12-09: 6 % of the packets
lost, no picture at all; the robot's Wi-Fi carried 1.4 Mbit/s, the stream needs 6). Here the laptop takes the stream
over the network cable, where nothing is lost, and offers it again with its own webrtcsink, like the Mini's daemon
did, which sends lost packets again. The robot's H.264 is passed on as it is: about 3 Mbit/s for each eye, a key
picture every second. With --encode the laptop decodes and encodes again (x264, bitrate that follows the Wi-Fi, key
pictures when the headset asks): for a Wi-Fi that cannot carry the 6 Mbit/s, but x264 at that speed gives a coarse,
blocky picture (seen in the headset, 2026-12-09).

The robot's stream is taken in on the laptop's address towards --host only (only_from): give the robot's address
on the cable, or it comes over the Wi-Fi after all.

Timing (--pace, the default): the robot's pictures reach the laptop in bursts, and stamped with the moment they
arrived they left in bursts too: the headset then shows two pictures in one of its frames and none in the next,
and its jitter buffer grows (56-88 ms, 2026-12-10). Each picture now keeps the spacing the robot's receiver gives
it (its RTP time, picture by picture) and is stamped that plus a small delay, as long as the bursts of the last
seconds need (Pacer): the pictures leave evenly, a fixed time after they were taken. Each eye is paced on its own,
because the robot's clocks put the left picture about 0.7 s after the right one (2026-12-09). --no-pace: stamped
with the moment they arrive, as before.

Run it with the Python of the Reachy Mini Control app, which ships GStreamer with webrtcsrc and webrtcsink:

    PY="$HOME/Library/Application Support/com.pollen-robotics.reachy-mini/.venv/bin/python"
    "$PY" robot/scripts/r2_video.py --host 192.168.0.71        # the robot's address on the cable

and r2_daemon.py with --signalling-port 0, so that port 8443 on this laptop is this script's.
The headset sees a producer named "robot", like the robot's own, with the left picture first.

The robot sends the sound of its microphones in the same stream (Opus, stereo). With --audio-port it is decoded
here, made into one sound that favours a voice in front of the robot (r2_sound.py) and sent on to those UDP ports
on 127.0.0.1 as 16 kHz mono float32: one for the caption backend
(captions.py --mic udp:<port>), a second one for a recording at the same time (record_meeting.py --mic udp:<port>).
--raw-audio-port sends both microphones as they come (16 kHz stereo float32) as well: record_meeting.py --mic-raw
keeps them, so another way of making the one sound can be tried on a recording afterwards.
Without, it is thrown away and the backend listens to the laptop's microphone.
"""

import argparse
import asyncio
import ctypes
import json
import logging
import signal
import socket

import gi
import numpy as np

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst  # noqa: E402

from r2_sound import FrontVoice  # noqa: E402

log = logging.getLogger("r2video")
NAME = "robot"
# the robot's microphones for the caption backend (backend/.../audio.py, UdpSource reads exactly this)
SOUND = ("queue ! rtpopusdepay ! opusdec ! audioconvert ! audioresample "
         "! audio/x-raw,format=F32LE,rate=16000,channels=2,layout=interleaved "
         "! appsink name=mics sync=false emit-signals=true max-buffers=100 drop=true")


async def producer_id(host: str, port: int, name: str = NAME) -> str:
    """The robot's stream in its signalling server's list (webrtcsink's protocol, JSON over a WebSocket)."""
    import aiohttp

    async with aiohttp.ClientSession() as session:
        async with session.ws_connect(f"ws://{host}:{port}", timeout=5) as ws:
            await ws.receive()
            await ws.send_json({"type": "list"})
            while True:
                msg = json.loads((await asyncio.wait_for(ws.receive(), 5)).data)
                if msg.get("type") == "list":
                    for p in msg["producers"]:
                        if (p.get("meta") or {}).get("name") == name:
                            return p["id"]
                    return ""


def address_towards(host: str) -> str:
    """This laptop's own address on the network that leads to the robot."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect((host, 9))
        return probe.getsockname()[0]


def only_from(webrtcbin, address: str) -> bool:
    """Let this connection use one of the laptop's addresses only.

    Robot and laptop see each other twice, over the cable and over the Wi-Fi, and WebRTC picks a way by itself: in
    three of four tries the Wi-Fi (2026-12-09), with the lost packets that brings. webrtcbin has no setting for it,
    libnice below it has; through the C functions, because reading the objects from Python frees them once too often.
    """
    c = ctypes.CDLL(None)
    c.g_object_get.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    c.g_object_unref.argtypes = [ctypes.c_void_p]
    c.nice_address_new.restype = ctypes.c_void_p
    c.nice_address_set_from_string.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    c.nice_agent_add_local_address.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    c.nice_address_free.argtypes = [ctypes.c_void_p]
    ice, agent = ctypes.c_void_p(), ctypes.c_void_p()
    c.g_object_get(hash(webrtcbin), b"ice-agent", ctypes.byref(ice), None)
    c.g_object_get(ice, b"agent", ctypes.byref(agent), None)
    addr = c.nice_address_new()
    ok = c.nice_address_set_from_string(addr, address.encode()) and c.nice_agent_add_local_address(agent, addr)
    c.nice_address_free(addr)
    c.g_object_unref(agent)
    c.g_object_unref(ice)
    return bool(ok)


class Pacer:
    """Picture times (the receiver's, nanoseconds of the pipeline's running time) -> times to go out at: the same
    spacing, `delay` later. delay = how late the latest pictures of the last `window` seconds came against their
    time (98th percentile, + 3 ms), between 0 and `most`; it changes by at most 5 % of the time passing, so the
    spacing stays even while it adapts. A picture whose time jumps by more than a second (the robot restarted its
    stream) starts afresh."""

    SLEW = 0.05

    def __init__(self, most_ms: float = 120, window_s: float = 5.0) -> None:
        self.most = int(most_ms * 1e6)
        self.window = int(window_s * 1e9)
        self.late: list[tuple[int, int]] = []       # (now, now - pts)
        self.delay = None
        self.wanted = 0
        self.planned = self.last_now = 0
        self.last_out = -1

    def out(self, pts: int, now: int) -> int:
        lateness = now - pts
        if self.late and abs(lateness - self.late[-1][1]) > 1_000_000_000:
            self.late.clear()
            self.delay = None
        self.late.append((now, lateness))
        while self.late[0][0] < now - self.window:
            self.late.pop(0)
        if self.delay is None or now - self.planned > 500_000_000:
            self.planned = now
            ranked = sorted(x for _, x in self.late)
            self.wanted = max(0, min(self.most, ranked[int(0.98 * (len(ranked) - 1))] + 3_000_000))
        if self.delay is None:
            self.delay = self.wanted
        else:
            step = int(self.SLEW * max(0, now - self.last_now))
            self.delay += max(-step, min(step, self.wanted - self.delay))
        self.last_now = now
        out = max(pts + self.delay, self.last_out + 1_000_000)   # never earlier than the one before
        self.last_out = out
        return out


def out_line(port: int, kbit: int, encode: bool, mono: bool, pace: bool = True) -> str:
    # the pictures leave through an appsink and come back in through an appsrc that stamps them with "now" (see
    # main): webrtcsink never sees the robot's times
    if encode:
        eye = ("queue name=in{i} ! rtph264depay ! h264parse ! avdec_h264 max-threads=1 "
               "! appsink name=got{i} sync=false emit-signals=true max-buffers=2 drop=true "
               "appsrc name=give{i} is-live=true do-timestamp=true format=time max-buffers=2 leaky-type=downstream "
               "! ws.video_{i} ")
        how = (f"enable-mitigation-modes=none start-bitrate={kbit * 500} min-bitrate=500000 "
               f"max-bitrate={kbit * 1000} ")
    else:
        eye = ("queue name=in{i} ! rtph264depay ! h264parse config-interval=-1 "
               "! video/x-h264,stream-format=byte-stream,alignment=au "
               "! appsink name=got{i} sync=false emit-signals=true max-buffers=120 "
               "appsrc name=give{i} is-live=true do-timestamp=" + ("false" if pace else "true") + " format=time ! ws.video_{i} ")
        how = "congestion-control=disabled "
    return (f"webrtcsink name=ws run-signalling-server=true signalling-server-host=127.0.0.1 "
            f"signalling-server-port={port} video-caps=video/x-h264 " + how + eye.format(i=0) + ("" if mono else eye.format(i=1)))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", required=True, help="the Reachy 2's address, best the one on the cable")
    ap.add_argument("--robot-port", type=int, default=8443)
    ap.add_argument("--port", type=int, default=8443, help="signalling for the headset, on 127.0.0.1 (the gateway's /signalling)")
    ap.add_argument("--buffer-ms", type=int, default=20, help="how long to wait for late packets from the robot")
    ap.add_argument("--encode", action="store_true", help="decode and encode again here instead of passing the robot's H.264 on")
    ap.add_argument("--mono", action="store_true", help="pass on the left camera only: the headset then shows it to both eyes")
    ap.add_argument("--pace", action=argparse.BooleanOptionalAction, default=True,
                    help="send the pictures evenly, a little after the robot took them (default); --no-pace: as they come")
    ap.add_argument("--pace-most-ms", type=int, default=120, help="with --pace: at most this much delay for it")
    ap.add_argument("--kbit", type=int, default=3500, help="with --encode: most kbit/s for one picture; starts at half")
    ap.add_argument("--audio-port", type=int, nargs="+", default=[],
                    help="send the robot's microphones to these UDP ports on 127.0.0.1, one for each listener "
                         "(captions.py --mic udp:<port>, record_meeting.py --mic udp:<port>); not given = not")
    ap.add_argument("--raw-audio-port", type=int, nargs="+", default=[],
                    help="with --audio-port: both microphones as they come, 16 kHz stereo float32, to these UDP ports")
    ap.add_argument("--producer", default="", help="the robot stream's id, if it is known (else it is looked up)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s", datefmt="%H:%M:%S")

    producer = args.producer or asyncio.run(producer_id(args.host, args.robot_port))
    if not producer:
        raise SystemExit(f"no stream named '{NAME}' at {args.host}:{args.robot_port}: does the robot's webrtc service run?")

    own = address_towards(args.host)
    Gst.init(None)
    for name in ("vtenc_h264", "vtenc_h264_hw"):      # webrtcsink cannot steer their bitrate: x264enc instead
        feature = Gst.Registry.get().lookup_feature(name)
        if feature:
            feature.set_rank(Gst.Rank.NONE)
    pace = args.pace and not args.encode
    pipeline = Gst.parse_launch(out_line(args.port, args.kbit, args.encode, args.mono, pace))
    ws = pipeline.get_by_name("ws")
    ws.set_property("meta", Gst.Structure.new_from_string(f"meta,name={NAME}"))
    src = Gst.ElementFactory.make("webrtcsrc", "robot")
    signaller = src.get_property("signaller")
    signaller.set_property("uri", f"ws://{args.host}:{args.robot_port}")
    signaller.set_property("producer-peer-id", producer)
    # the robot cannot send a packet again, and asking for one makes the receiver give up on packets that are only
    # late: the robot sends in bursts, and with a short --buffer-ms whole pictures went missing that way
    src.set_property("do-retransmission", False)
    pipeline.add(src)

    buffers = []

    def on_element(_bin, _sub, element):
        factory = element.get_factory()
        if factory and factory.get_name() == "rtpjitterbuffer" and element.has_as_ancestor(src):
            buffers.append(element)
        # the robot's streams say they were taken up to a second apart, and the receiver would hold the earlier
        # ones back by that much to bring them together: each picture goes on as it comes instead
        if factory and factory.get_name() == "rtpbin" and element.has_as_ancestor(src):
            element.set_property("max-ts-offset", 1)
        if factory and factory.get_name() == "webrtcbin" and element.has_as_ancestor(src):
            element.set_property("latency", args.buffer_ms)
            if not only_from(element, own):
                log.warning("could not keep the robot's stream on %s: it may come over the Wi-Fi", own)

    def on_pad(_src, pad):
        name = pad.get_name()                    # video_0 is the first video in the robot's offer: its left camera
        target = pipeline.get_by_name("in" + name[6:]) if name.startswith("video_") else None
        if target is None:
            if name.startswith("audio_") and args.audio_port and not pipeline.get_by_name("sound"):
                sink = Gst.parse_bin_from_description(SOUND, True)
                sink.set_name("sound")
                front, out = FrontVoice(), socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

                def on_sound(mics):
                    buf = mics.emit("pull-sample").get_buffer()
                    both = buf.extract_dup(0, buf.get_size())
                    for port in args.raw_audio_port:
                        out.sendto(both, ("127.0.0.1", port))
                    one = front(np.frombuffer(both, "<f4").reshape(-1, 2)).tobytes()
                    for port in args.audio_port if one else ():
                        out.sendto(one, ("127.0.0.1", port))
                    return Gst.FlowReturn.OK
                sink.get_by_name("mics").connect("new-sample", on_sound)
                log.info("%s from the robot: its microphones go on to udp port %s", name, ", ".join(map(str, args.audio_port)))
            else:                                           # the right picture with --mono, the sound without --audio-port
                sink = Gst.ElementFactory.make("fakesink")
                sink.set_property("sync", False)
            pipeline.add(sink)
            sink.sync_state_with_parent()
            pad.link(sink.get_static_pad("sink"))
            return
        result = pad.link(target.get_static_pad("sink"))
        log.info("%s from the robot: %s", name, result.value_nick)

    pipeline.connect("deep-element-added", on_element)
    src.connect("pad-added", on_pad)
    ws.connect("consumer-added", lambda _ws, peer, _bin: log.info("headset %s takes the pictures", peer[:8]))
    ws.connect("consumer-removed", lambda _ws, peer, _bin: log.info("headset %s left", peer[:8]))

    decoded, keys, said, decoded_any = [0, 0], [0, 0], [""], [False]
    eyes = (0,) if args.mono else (0, 1)

    pacers = [Pacer(args.pace_most_ms), Pacer(args.pace_most_ms)]
    unpaced = [0, 0]

    def pass_on(i):
        give, caps = pipeline.get_by_name(f"give{i}"), [None]

        def on_sample(sink):
            sample = sink.emit("pull-sample")
            if caps[0] is None or not caps[0].is_equal(sample.get_caps()):
                caps[0] = sample.get_caps()
                give.set_property("caps", caps[0])
            buf = sample.get_buffer()        # the copy shares the picture and leaves the times behind
            keep = Gst.BufferCopyFlags.MEMORY | Gst.BufferCopyFlags.META | Gst.BufferCopyFlags.FLAGS
            out = buf.copy_region(keep, 0, buf.get_size())
            if pace:
                clock = pipeline.get_clock()
                now = clock.get_time() - pipeline.get_base_time() if clock else Gst.CLOCK_TIME_NONE
                segment = sample.get_segment()
                pts = segment.to_running_time(Gst.Format.TIME, buf.pts) if buf.pts != Gst.CLOCK_TIME_NONE else Gst.CLOCK_TIME_NONE
                if now == Gst.CLOCK_TIME_NONE or pts in (Gst.CLOCK_TIME_NONE, -1):
                    unpaced[i] += 1
                    out.pts = now if now != Gst.CLOCK_TIME_NONE else Gst.CLOCK_TIME_NONE
                else:
                    out.pts = pacers[i].out(pts, now)
                out.dts = Gst.CLOCK_TIME_NONE
            give.emit("push-buffer", out)
            decoded[i] += 1
            keys[i] += not buf.has_flags(Gst.BufferFlags.DELTA_UNIT)
            return Gst.FlowReturn.OK
        return on_sample

    def report():
        left, right = decoded[0] / 5, decoded[1] / 5
        decoded_any[0] = left + right > 0
        no_key = not args.encode and min(keys[i] for i in eyes) == 0 and left + right > 0     # the headset starts and recovers on these
        decoded[0] = decoded[1] = keys[0] = keys[1] = 0
        line = ("no pictures from the robot" if left + right == 0 else f"from the robot: left {left:.0f} pictures a second" if args.mono
                else f"from the robot: left {left:.0f}, right {right:.0f} pictures a second")
        if no_key:
            line += ", no key picture in 5 s"
        waiting = [pipeline.get_by_name(f"give{i}").get_property("current-level-buffers") for i in eyes]
        held = [pipeline.get_by_name(f"in{i}").get_property("current-level-time") // 1_000_000 for i in eyes]
        shifted = [b.get_property("ts-offset") // 1_000_000 for b in buffers]
        if any(abs(ms) > 30 for ms in shifted):
            line += f", receiver holds streams back by {shifted} ms"
        if max(waiting) > 5 or max(held) > 100:
            line += f", waiting to go out: {waiting} pictures; held before: {held} ms"
        if pace and decoded_any[0]:
            line += ", paced " + " / ".join(f"{round(pacers[i].delay / 5e6) * 5}" for i in eyes if pacers[i].delay is not None) + " ms later"
            if any(unpaced[i] for i in eyes):
                line += f", {sum(unpaced)} without a time (sent as they came)"
            unpaced[0] = unpaced[1] = 0
        if line != said[0]:
            (log.warning if min(left, left if args.mono else right) < 20 or no_key else log.info)(line)
        said[0] = line
        return True

    for i in eyes:
        pipeline.get_by_name(f"got{i}").connect("new-sample", pass_on(i))
    GLib.timeout_add_seconds(5, report)
    loop = GLib.MainLoop()

    def on_message(_bus, msg):
        if msg.type == Gst.MessageType.ERROR:
            err, detail = msg.parse_error()
            log.error("%s: %s (%s)", msg.src.get_name(), err.message, (detail or "").splitlines()[0][:200])
            loop.quit()
        elif msg.type == Gst.MessageType.EOS:
            log.error("the robot's stream ended")
            loop.quit()

    bus = pipeline.get_bus()
    bus.add_signal_watch()
    bus.connect("message", on_message)
    for sig in (signal.SIGINT, signal.SIGTERM):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, loop.quit)
    pipeline.set_state(Gst.State.PLAYING)
    log.info("pictures of the Reachy 2 at %s, taken in on %s, for headsets on 127.0.0.1:%d", args.host, own, args.port)
    loop.run()
    pipeline.set_state(Gst.State.NULL)


if __name__ == "__main__":
    main()
