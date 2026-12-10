"""Stand-in for the Reachy 2's camera stream: two test pictures as H.264, one for each eye, a key picture every second.

Like the robot's own: a producer named "robot", the left picture first (a bouncing ball; the right one is colour
bars), 960x720, 60 pictures a second, each with a running clock. For trying r2_video.py and the headset's two-eye
view without the robot. Run it with the Python of the Reachy Mini Control app (GStreamer with webrtcsink):

    PY="$HOME/Library/Application Support/com.pollen-robotics.reachy-mini/.venv/bin/python"
    "$PY" robot/scripts/fake_r2_camera.py --port 8452                             # the "robot"
    "$PY" robot/scripts/r2_video.py --host 127.0.0.1 --robot-port 8452            # its pictures on 127.0.0.1:8443
    ~/.venvs/reachy-r2/bin/python robot/scripts/r2_daemon.py --fake --signalling-port 0
"""

import argparse
import signal

import gi

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8452, help="signalling, on 127.0.0.1")
    args = ap.parse_args()
    Gst.init(None)
    eye = ("videotestsrc is-live=true pattern={pattern} ! video/x-raw,width=960,height=720,framerate=60/1 "
           "! timeoverlay font-desc=\"Sans 40\" ! x264enc tune=zerolatency speed-preset=ultrafast bitrate=3000 "
           "key-int-max=60 ! video/x-h264,profile=baseline ! h264parse ! ws.video_{i} ")
    pipeline = Gst.parse_launch(
        f"webrtcsink name=ws run-signalling-server=true signalling-server-host=127.0.0.1 "
        f"signalling-server-port={args.port} video-caps=video/x-h264 congestion-control=disabled "
        + eye.format(pattern="ball", i=0) + eye.format(pattern="smpte", i=1))
    pipeline.get_by_name("ws").set_property("meta", Gst.Structure.new_from_string("meta,name=robot"))
    loop = GLib.MainLoop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, loop.quit)
    pipeline.set_state(Gst.State.PLAYING)
    print(f"two test pictures as the Reachy 2's stream on 127.0.0.1:{args.port}", flush=True)
    loop.run()
    pipeline.set_state(Gst.State.NULL)


if __name__ == "__main__":
    main()
