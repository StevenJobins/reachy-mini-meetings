"""Stand-in for the Reachy 2's camera stream: two test pictures as H.264, one for each eye, a key picture every second.

Like the robot's own: a producer named "robot", the left picture first (a bouncing ball; the right one is colour
bars), 960x720, 60 pictures a second, each with a running clock. For trying r2_video.py and the headset's two-eye
view without the robot. Run it with the Python of the Reachy Mini Control app (GStreamer with webrtcsink):

    PY="$HOME/Library/Application Support/com.pollen-robotics.reachy-mini/.venv/bin/python"
    "$PY" robot/scripts/fake_r2_camera.py --port 8452                             # the "robot"
    "$PY" robot/scripts/r2_video.py --host 127.0.0.1 --robot-port 8452            # its pictures on 127.0.0.1:8443
    ~/.venvs/reachy-r2/bin/python robot/scripts/r2_daemon.py --fake --signalling-port 0

With --sound the stream also carries a sound (a tick every second, Opus, stereo), as the robot's carries its
microphones: for r2_video.py --audio-port.
--burst-ms 150 holds the pictures back and lets them go in bursts, every 150 ms, with their own times, as the
robot's own stream reached the laptop (for trying r2_video.py's --pace).
"""

import argparse
import signal
import time

import gi

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8452, help="signalling, on 127.0.0.1")
    ap.add_argument("--sound", action="store_true", help="also a sound, like the robot's microphones: a tick every second")
    ap.add_argument("--burst-ms", type=int, default=0, help="send the pictures in bursts, every so many ms")
    args = ap.parse_args()
    Gst.init(None)
    eye = ("videotestsrc is-live=true pattern={pattern} ! video/x-raw,width=960,height=720,framerate=60/1 "
           "! timeoverlay font-desc=\"Sans 40\" ! x264enc tune=zerolatency speed-preset=ultrafast bitrate=3000 "
           "key-int-max=60 ! video/x-h264,profile=baseline ! h264parse "
           "! queue name=hold{i} max-size-buffers=0 max-size-time=0 max-size-bytes=0 ! ws.video_{i} ")
    pipeline = Gst.parse_launch(
        f"webrtcsink name=ws run-signalling-server=true signalling-server-host=127.0.0.1 "
        f"signalling-server-port={args.port} video-caps=video/x-h264 congestion-control=disabled "
        + eye.format(pattern="ball", i=0) + eye.format(pattern="smpte", i=1)
        + ("audiotestsrc is-live=true wave=ticks ! audio/x-raw,rate=48000,channels=2 ! opusenc ! ws.audio_0" if args.sound else ""))
    pipeline.get_by_name("ws").set_property("meta", Gst.Structure.new_from_string("meta,name=robot"))
    if args.burst_ms:
        every = args.burst_ms * 1_000_000

        def hold(_pad, info):
            # each picture waits for the next multiple of burst-ms of the pipeline's running time
            buf = info.get_buffer()
            event = _pad.get_sticky_event(Gst.EventType.SEGMENT, 0)
            at = event.parse_segment().to_running_time(Gst.Format.TIME, buf.pts) if event else buf.pts
            release = -(-at // every) * every
            clock = pipeline.get_clock()
            if clock is not None:
                wait = release - (clock.get_time() - pipeline.get_base_time())
                if wait > 0:
                    time.sleep(wait / 1e9)
            return Gst.PadProbeReturn.OK
        for i in (0, 1):
            pipeline.get_by_name(f"hold{i}").get_static_pad("src").add_probe(Gst.PadProbeType.BUFFER, hold)
    loop = GLib.MainLoop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, loop.quit)
    pipeline.set_state(Gst.State.PLAYING)
    print(f"two test pictures as the Reachy 2's stream on 127.0.0.1:{args.port}", flush=True)
    loop.run()
    pipeline.set_state(Gst.State.NULL)


if __name__ == "__main__":
    main()
