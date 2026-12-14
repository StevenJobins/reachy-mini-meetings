#!/bin/zsh
# The stand on 2026-12-14 (docs/demo-2026-12-14.md): what the headset shows, with one command.
#
#   ./demo.sh challenge      # the Reachy challenge (poster study): two rounds, one with and one without reprojection
#   ./demo.sh with           # the meeting app, free look, with reprojection (world-locked view + room panorama)
#   ./demo.sh without        # the same without reprojection (picture fixed to the head, no panorama)
#   ./demo.sh status         # what the headset shows now
#
# These four go through the caption backend to the app that is open in the headset: no cable, no adb, at once, also
# while somebody wears it. ./start_meeting.sh must be running. The headset remembers the choice.
#
#   ./demo.sh start [challenge|with|without]   # open the app in the headset over adb (closes it first), in that mode
#                                              # (none given: as it was). Reachy wakes up and its head moves.
#   ./demo.sh install [apk]                    # put the app on the headset (default: xr-client/unity/Builds/ReachyMeetings.apk)
#   ./demo.sh screens                          # leaderboard and language station in the browser (study_screens.py)
#
# adb: by USB cable, or wireless debugging (found by itself; the headset must be awake). With more than one device:
# HEADSET=<serial> ./demo.sh start

apk=${2:+${2:A}}
self=${0:A}
cd ${0:A:h}
py=~/.venvs/reachy-backend/bin/python
ADB=${ADB:-/Applications/Unity/Hub/Editor/6000.6.7f1/PlaybackEngines/AndroidPlayer/SDK/platform-tools/adb}
app=ch.ethz.reachymeetings

# What the app gets at every start over adb besides the mode, e.g. the Reachy 2's measured delays (docs/reachy2.md):
#   always=(-e lagms 150 -e capturems 60)
# The app does not remember lagms, capturems, eyes and stereo: opened from the headset's own launcher it runs without.
# studylag 0: the challenge without its extra delay (docs/study.md); this one the headset remembers.
always=(-e studylag 0 -e hud off)

usage() { sed -n '2,18p' $self | cut -c3-; exit 1 }

devices() { $ADB devices 2>/dev/null | awk 'NR > 1 && $2 == "device" { print $1 }' }

# The headset's adb serial. The adb server forgets a wireless headset whenever it restarts, and the port of wireless
# debugging changes: mDNS knows it, up to a minute after the server came up.
headset() {
  [[ $HEADSET == *:* ]] && $ADB connect $HEADSET >/dev/null 2>&1
  [[ -n $HEADSET ]] && { print -r -- $HEADSET; return }
  local found=($(devices)) addr
  if (( ! $#found )); then
    print -u2 -n "Looking for the headset (wireless debugging) "
    for i in {1..30}; do
      addr=$($ADB mdns services 2>/dev/null | awk '/_adb-tls-connect/ { print $NF; exit }')
      [[ -n $addr ]] && { $ADB connect $addr >/dev/null 2>&1; found=($(devices)); (( $#found )) && break }
      print -u2 -n "."; sleep 2
    done
    print -u2
  fi
  if (( ! $#found )); then
    print -u2 "No headset on adb. Is it awake (somebody wears it)? Wireless debugging on (Settings, Developer options),"
    print -u2 "same Wi-Fi as this Mac? Or plug the USB cable into the port on its right side."
    return 1
  fi
  (( $#found > 1 )) && print -u2 "More than one device on adb, taking $found[1] (another one: HEADSET=<serial> ./demo.sh ...)."
  print -r -- $found[1]
}

case $1 in
  challenge|with|without|status)
    exec $py backend/scripts/demo_switch.py $@ ;;
  start)
    case $2 in
      challenge) extras=(-e study on -e view world) ;;
      with)      extras=(-e study off -e view world) ;;
      without)   extras=(-e study off -e view head) ;;
      "")        extras=() ;;
      *)         usage ;;
    esac
    serial=$(headset) || exit 1
    echo "Opening the app in the headset ($serial)${2:+, $2}. Reachy wakes up and its head moves."
    echo "Keep the headset on: the app closes 2 s after the headset falls asleep."
    $ADB -s $serial shell am force-stop $app
    out=$($ADB -s $serial shell am start -n $app/com.unity3d.player.UnityPlayerGameActivity $extras $always 2>&1)
    print -r -- $out
    if [[ $out == *Error* || $out == *error:* ]]; then exit 1; fi
    ;;
  install)
    apk=${apk:-xr-client/unity/Builds/ReachyMeetings.apk}
    [[ -f $apk ]] || { echo "No $apk. Build it first (xr-client/unity/README.md)."; exit 1 }
    serial=$(headset) || exit 1
    echo "Installing $apk on $serial (about a minute over Wi-Fi) ..."
    # push + pm install: a plain "adb install" hung over Wi-Fi
    $ADB -s $serial push $apk /data/local/tmp/reachy-meetings.apk || exit 1
    $ADB -s $serial shell pm install -r /data/local/tmp/reachy-meetings.apk
    ok=$?
    $ADB -s $serial shell rm -f /data/local/tmp/reachy-meetings.apk
    exit $ok
    ;;
  screens)
    exec python3 backend/scripts/study_screens.py ${@:2} ;;
  *)
    usage ;;
esac
