#!/bin/zsh
# A meeting with the Reachy 2, its pictures through this laptop as with the Mini (robot/scripts/r2_video.py):
#
#   ./start_r2.sh 192.168.0.71            # the robot's address on the network cable; more arguments go on to
#                                         # start_meeting.sh (and from there to the backend)
#
# Starts r2_daemon.py (the head, at most $speed degrees a second, following softly) and r2_video.py, then ./start_meeting.sh, which
# finds the daemon running and adds gateway and backend. Ctrl+C stops all of it; the robot's head stays as it was.
# ./start_meeting.sh --r2 <address> is the same without r2_video.py: the pictures then go straight from the robot to
# the headset over the robot's Wi-Fi, which gave no picture on 2026-12-09.

cd ${0:A:h}
speed=200
smooth=0.06           # seconds: how softly the head follows (0: straight to the target, at once at full speed)
smooth_timed=0.02     # the same for an app that stamps its targets: r2_daemon.py plays them evenly by that time
eyes=--mono           # the left camera for both eyes; empty for both cameras, one to each eye
host=$1
[[ -n $host ]] || { echo "Which robot? ./start_r2.sh <the Reachy 2's address on the cable>"; exit 1 }
shift
logs=~/Library/Logs/reachy-meetings
mkdir -p $logs
r2py=~/.venvs/reachy-r2/bin/python
gstpy="$HOME/Library/Application Support/com.pollen-robotics.reachy-mini/.venv/bin/python"
[[ -x $r2py ]] || { echo "No $r2py. Once: uv venv ~/.venvs/reachy-r2 --python 3.12 && uv pip install -p $r2py reachy2-sdk aiohttp"; exit 1 }
[[ -x $gstpy ]] || { echo "r2_video.py needs the Python of the Reachy Mini Control app (GStreamer): install the app."; exit 1 }
[[ -n "$(curl -s -m 2 localhost:8000/api/daemon/status)" ]] && { echo "Port 8000 answers already: quit Reachy Mini Control (or an older r2_daemon.py) first."; exit 1 }

setopt NO_BG_NICE     # zsh runs background jobs at a lower priority, and the video is the first to suffer
echo "Connecting to the Reachy 2 at $host ..."
$r2py -u robot/scripts/r2_daemon.py --host $host --max-speed $speed --smooth $smooth --smooth-timed $smooth_timed --signalling-port 0 > $logs/r2.log 2>&1 &
robot=$!
# again after 3 s when it ends: the robot's video service restarts now and then, and takes 20 s for it
while true; do
  "$gstpy" -u robot/scripts/r2_video.py --host $host $eyes 2>&1 | grep --line-buffered -v gst_plugin_webrtc_signalling >> $logs/r2-video.log
  sleep 3
done &
video=$!
trap 'kill $robot $video 2>/dev/null; pkill -f "robot/scripts/r2_video.py --host $host"' EXIT
trap 'exit' INT TERM
for i in {1..15}; do [[ -n "$(curl -s -m 2 localhost:8000/api/daemon/status)" ]] && break; sleep 1; done
[[ -n "$(curl -s -m 2 localhost:8000/api/daemon/status)" ]] || { echo "r2_daemon.py does not answer. Last lines of $logs/r2.log:"; tail -5 $logs/r2.log | cut -c1-160; exit 1 }
echo "Pictures: $logs/r2-video.log"

./start_meeting.sh --vision-camera http://127.0.0.1:8000/api/r2/camera.mjpg --vision-pieces 6x4 --vision-confidence 0.4 --voice-live "$@"
