"""Record a test meeting with the robot: camera, room sound, mic direction and head pose, with labels.

For working on "who is talking" offline and for the measurements (speaker attribution, word errors, delay).
Reads only: no motion command is ever sent to the robot.

    python scripts/record_meeting.py --people 3 --note "table, 1.5 m, narrow"

Stop the caption backend first if the camera or the mic is busy. Written to ~/reachy-data/<date_time>/
(outside the repo: the recordings show people):

With the Reachy 2 (started with ./start_r2.sh, sound=robot in it; the meeting may keep running):

    python scripts/record_meeting.py --camera http://127.0.0.1:8000/api/r2/camera.mjpg --mic udp:8450 --mic-raw udp:8452 --people 3 --parts read

Its camera comes as MJPEG from robot/scripts/r2_daemon.py, its microphones as UDP packets from r2_video.py
--audio-port; its camera values go into meta.json for the replay. It has no mic direction ("doa" stays empty).

  video.mp4     robot camera, as delivered (1920x1080)
  frames.csv    frame index, wall clock of each frame
  room.wav      channel 0 of the robot mic, 16 kHz (what the caption backend hears; replay with --file)
  room_all.wav  all channels of the device, if it has more than one
  room_raw.wav  with --mic-raw udp:8452: both of the Reachy 2's microphones as they come, before r2_sound.py
  state.jsonl   {"t", "doa": /api/state/doa, "full": /api/state/full} about 10 times a second
  labels.jsonl  {"kind": "read" | "doa_check" | "free", "person", "lang", "text", "t_start", "t_end", ...}
  meta.json     devices, start time, note

Parts (Enter starts and ends each item, q + Enter ends a part early):
  read       every person reads sentences in English and German: speaker labels and reference text
  doa_check  one person talks from one spot while the head is at 0, +30, -30 degrees (turn it yourself, e.g. with
             the headset): is the mic direction relative to the head or the body?
  free       a few minutes of normal discussion, labelled later from the video
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import urllib.request
import wave
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16000

SENTENCES = {
    "en": [
        "I think we should move the deadline to the end of next week.",
        "Could you send me the slides before the meeting on Thursday?",
        "The second prototype is cheaper, but it takes longer to build.",
        "Let us first agree on the budget and then talk about the schedule.",
        "I did not understand the last point, can you explain it again?",
        "We measured a delay of one hundred and forty milliseconds yesterday.",
        "Who is going to write the summary and share it with the team?",
        "That sounds good to me, as long as the customer agrees.",
        "The train to Zurich was twenty minutes late again this morning.",
        "Please check the numbers in the table before we print the poster.",
        "We need two more people for the test on Friday afternoon.",
        "The battery lasts about three hours when the camera is running.",
        "Can everybody hear me well, or should I speak a little louder?",
        "I will book the small room on the second floor for tomorrow.",
        "The new version starts faster, but it still loses the connection sometimes.",
        "Let us take a short break and continue in ten minutes.",
        "My colleague from Basel will join us after lunch.",
        "Nobody has answered the question about the costs so far.",
    ],
    "de": [
        "Ich finde, wir sollten den Termin auf Ende nächster Woche verschieben.",
        "Kannst du mir die Folien vor der Sitzung am Donnerstag schicken?",
        "Der zweite Prototyp ist günstiger, aber der Bau dauert länger.",
        "Lasst uns zuerst das Budget klären und danach über den Zeitplan reden.",
        "Den letzten Punkt habe ich nicht verstanden, kannst du ihn nochmals erklären?",
        "Gestern haben wir eine Verzögerung von hundertvierzig Millisekunden gemessen.",
        "Wer schreibt die Zusammenfassung und schickt sie an das Team?",
        "Das klingt gut für mich, solange der Kunde einverstanden ist.",
        "Der Zug nach Zürich hatte heute Morgen wieder zwanzig Minuten Verspätung.",
        "Bitte prüft die Zahlen in der Tabelle, bevor wir das Poster drucken.",
        "Wir brauchen noch zwei Leute für den Test am Freitagnachmittag.",
        "Der Akku hält ungefähr drei Stunden, wenn die Kamera läuft.",
        "Hören mich alle gut, oder soll ich etwas lauter sprechen?",
        "Ich reserviere für morgen das kleine Zimmer im zweiten Stock.",
        "Die neue Version startet schneller, verliert aber manchmal noch die Verbindung.",
        "Machen wir eine kurze Pause und fahren in zehn Minuten weiter.",
        "Meine Kollegin aus Basel kommt nach dem Mittagessen dazu.",
        "Die Frage nach den Kosten hat bisher niemand beantwortet.",
    ],
}


def record_video(camera: str, out: Path, stop: threading.Event, info: dict) -> None:
    import cv2

    from reachy_meetings_backend.vision import find_camera

    remote = camera.startswith(("http://", "https://"))   # not plugged into this computer: the Reachy 2's, as MJPEG
    if remote:
        from reachy_meetings_backend.vision import MjpegStream

        try:
            cap = MjpegStream(camera)
        except OSError as e:
            print(f"!! no pictures from {camera} ({e}): no video")
            return
        if "/api/r2/" in camera:   # where a face in the picture is depends on the camera: kept for the replay
            try:
                with urllib.request.urlopen(camera.split("/api/r2/")[0] + "/api/r2/camera", timeout=3) as r:
                    cam = json.loads(r.read())
                info["camera_model"] = {"width": cam["width"], "height": cam["height"], **cam["left"]}
            except (OSError, ValueError, KeyError, TypeError) as e:
                print(f"!! the Reachy 2's camera values are not known ({e}): the replay would place faces with the Mini's")
    else:
        index = find_camera(camera)
        if index is None:
            print(f"!! no camera matching {camera!r}: no video")
            return
        cap = cv2.VideoCapture(index)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)
    ok, frame = cap.read()
    if not ok:
        print("!! camera read failed (busy?): no video")
        return
    h, w = frame.shape[:2]
    if remote:   # the stream does not say how fast it is: counted (only the speed of video.mp4 in a player
        t = time.time()   # depends on it, the time of every frame is in frames.csv)
        for _ in range(20):
            cap.read()
        fps = round(20 / max(time.time() - t, 0.1), 1)
    else:
        fps = cap.get(cv2.CAP_PROP_FPS) or 30
    # mp4v: 17 ms per 1080p frame here, avc1 33 ms (too slow for 30 frames/s in this thread)
    writer = cv2.VideoWriter(str(out / "video.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    info["video"] = {"width": w, "height": h, "nominal_fps": fps}
    n = 0
    with open(out / "frames.csv", "w") as times:
        times.write("frame,t\n")
        while not stop.is_set():
            ok, frame = cap.read()
            if not ok:
                print("!! camera read failed, video ends here")
                break
            times.write(f"{n},{time.time():.4f}\n")
            writer.write(frame)
            n += 1
    writer.release()
    cap.release()
    info["video"]["frames"] = n


GAP_S = 1.0   # sound later than this did not come at all (the robot sends in bursts, but not this far apart)


def record_udp(port: int, out: Path, stop: threading.Event, info: dict, raw: bool = False) -> None:
    """The Reachy 2's microphones as robot/scripts/r2_video.py --audio-port sends them: 16 kHz mono float32 in UDP
    packets on 127.0.0.1. room.wav must stay on the wall clock (labels and frames are): when no sound came for
    over GAP_S (the robot's video service starts again now and then, 20 s), silence of that length is written.
    raw: both microphones as they come (--raw-audio-port, stereo), into room_raw.wav, kept the same way."""
    import socket

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.bind(("127.0.0.1", port))
    except OSError as e:
        print(f"!! udp port {port} is taken ({e}): no sound. The caption backend listens on 8449, a recording on 8450")
        return
    sock.settimeout(0.2)
    ch = 2 if raw else 1
    f = wave.open(str(out / ("room_raw.wav" if raw else "room.wav")), "wb")
    f.setnchannels(ch)
    f.setsampwidth(2)
    f.setframerate(SAMPLE_RATE)
    audio = info["audio_raw" if raw else "audio"] = {
        "device": f"udp:{port} (the robot's microphones{', both, as they come' if raw else ''})", "channels": ch,
        "rate": SAMPLE_RATE, "gaps": []}
    t_open, t0, written, warned = time.time(), None, 0, False
    while not stop.is_set():
        try:
            data = sock.recv(65536)
        except TimeoutError:
            if t0 is None and not warned and time.time() - t_open > 1.5:
                print(f"!! no sound on udp port {port} yet: does r2_video.py run with "
                      f"{'--raw-audio-port' if raw else '--audio-port ...'} {port} (sound=robot in start_r2.sh)?")
                warned = True
            continue
        x = np.frombuffer(data[:len(data) // (4 * ch) * 4 * ch], "<f4")
        now, n = time.time(), len(x) // ch
        if t0 is None:
            t0 = now - n / SAMPLE_RATE
            audio["t_first_block_end"], audio["block"] = now, n
        missing = int((now - t0) * SAMPLE_RATE) - written - n
        if missing > GAP_S * SAMPLE_RATE:
            f.writeframes(bytes(2 * ch * missing))
            written += missing
            audio["gaps"].append({"t": round(now, 3), "s": round(missing / SAMPLE_RATE, 2)})
            if not raw:
                print(f"\n!! {missing / SAMPLE_RATE:.1f} s without sound from the robot (silence in room.wav): read that sentence again")
        f.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
        written += n
    f.close()
    sock.close()
    audio["seconds"] = round(written / SAMPLE_RATE, 2)


def record_audio(mic: str, out: Path, stop: threading.Event, info: dict) -> None:
    if mic.startswith("udp:"):
        return record_udp(int(mic[4:]), out, stop, info)
    import sounddevice as sd

    from reachy_meetings_backend.audio import find_input_device

    device = find_input_device(mic)
    if device is None:
        print(f"!! no input device matching {mic!r}: no sound")
        return
    dev = sd.query_devices(device, "input")
    channels = dev["max_input_channels"]
    files = [wave.open(str(out / "room.wav"), "wb")]
    if channels > 1:
        files.append(wave.open(str(out / "room_all.wav"), "wb"))
    for f, ch in zip(files, (1, channels), strict=False):
        f.setnchannels(ch)
        f.setsampwidth(2)
        f.setframerate(SAMPLE_RATE)
    info["audio"] = {"device": dev["name"], "channels": channels, "rate": SAMPLE_RATE}

    def callback(indata, frames, t, status):
        if "t_first_block_end" not in info["audio"]:
            info["audio"]["t_first_block_end"] = time.time()
            info["audio"]["block"] = frames
        pcm = (np.clip(indata, -1, 1) * 32767).astype("<i2")
        files[0].writeframes(pcm[:, 0].tobytes())
        if channels > 1:
            files[1].writeframes(pcm.tobytes())

    with sd.InputStream(samplerate=SAMPLE_RATE, channels=channels, dtype="float32", blocksize=640,
                        device=device, callback=callback):
        stop.wait()
    for f in files:
        f.close()


def record_state(daemon: str, out: Path, stop: threading.Event, info: dict) -> None:
    def get(path: str):
        with urllib.request.urlopen(daemon.rstrip("/") + path, timeout=1) as r:
            return json.loads(r.read())

    n, warned = 0, False
    with open(out / "state.jsonl", "w") as f:
        while not stop.is_set():
            t = time.time()
            try:
                f.write(json.dumps({"t": round(t, 3), "doa": get("/api/state/doa"), "full": get("/api/state/full")}) + "\n")
                n += 1
            except (OSError, ValueError):
                if not warned:
                    print(f"!! daemon not reachable at {daemon}: no mic direction, no head pose")
                    warned = True
                stop.wait(2)
            stop.wait(max(0.0, 0.1 - (time.time() - t)))
    info["state_samples"] = n


def ask(prompt: str) -> bool:
    """False = quit this part."""
    return input(prompt).strip().lower() != "q"


def item(labels, kind: str, show: str, quiet_s: float = 0.0, **more) -> bool:
    if not ask(f"\n  {show}\n  Enter, THEN read (q = end this part) "):
        return False
    t0 = time.time()
    ok = ask("  ... recording, Enter when done ")
    labels.write(json.dumps({"kind": kind, "t_start": round(t0, 3), "t_end": round(time.time(), 3), **more},
                            ensure_ascii=False) + "\n")
    labels.flush()
    if ok and quiet_s > 0:   # 0.8 s of silence end an utterance: without it two readings become one (2026-12-10)
        print(f"  ... everybody quiet for {quiet_s:g} s", end="", flush=True)
        time.sleep(quiet_s)
        print("\r" + " " * 40, end="\r")
    return ok


def run_parts(args, labels) -> None:
    people = [chr(ord("A") + i) for i in range(args.people)]
    if "read" in args.parts:
        print("\n=== Reading: each person reads the sentence shown, in a normal voice ===")
        todo = [(lang, p) for _ in range(args.rounds) for lang in args.langs for p in people]
        used = dict.fromkeys(args.langs, 0)
        for lang, p in todo:
            s = SENTENCES[lang][used[lang] % len(SENTENCES[lang])]
            used[lang] += 1
            if not item(labels, "read", f"Person {p} [{lang}]:  {s}", quiet_s=args.quiet_s, person=p, lang=lang, text=s):
                break
    if "doa_check" in args.parts:
        print("\n=== Mic direction: ONE person stays at ONE spot and counts aloud; turn the head yourself ===")
        for yaw in (0, 30, -30):
            if not item(labels, "doa_check", f"Head at about {yaw:+d} degrees (+ = left), body still. Person A counts to 15.",
                        person="A", head_yaw_nominal=yaw):
                break
    if "free" in args.parts:
        print(f"\n=== Free discussion, about {args.free_s:.0f} s; talk normally, also across each other ===")
        item(labels, "free", "Start the discussion.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=str(Path.home() / "reachy-data" / time.strftime("%Y-%m-%d_%H%M%S")))
    ap.add_argument("--mic", default="Reachy", help="input device (name substring); udp:<port> = the Reachy 2's "
                                                    "microphones from r2_video.py --audio-port; 'none' = off")
    ap.add_argument("--camera", default="Reachy Mini Camera",
                    help="camera (name substring), or the Reachy 2's as http://127.0.0.1:8000/api/r2/camera.mjpg; 'none' = off")
    ap.add_argument("--daemon", default="http://localhost:8000", help="Reachy Mini daemon; '' = off")
    ap.add_argument("--people", type=int, default=3, help="people in the room (A, B, ...)")
    ap.add_argument("--langs", default="en,de", type=lambda s: s.split(","))
    ap.add_argument("--rounds", type=int, default=2, help="reading rounds (each: one sentence per person and language)")
    ap.add_argument("--parts", default="read,doa_check,free", type=lambda s: s.split(","))
    ap.add_argument("--free-s", type=float, default=180)
    ap.add_argument("--quiet-s", type=float, default=2.0, help="silence after each reading, before the next sentence is shown")
    ap.add_argument("--mic-raw", default="", help="udp:<port>: also both of the Reachy 2's microphones as they come "
                    "(r2_video.py --raw-audio-port), into room_raw.wav")
    ap.add_argument("--note", default="", help="seating, room, distance: anything worth knowing later")
    args = ap.parse_args()

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))   # this checkout, not an installed copy
    out = Path(args.out).expanduser()
    out.mkdir(parents=True, exist_ok=False)
    info = {"t_start": round(time.time(), 3), "people": args.people, "note": args.note,
            "mic": args.mic, "camera": args.camera, "daemon": args.daemon}
    stop = threading.Event()
    threads = []
    for on, fn, arg in ((args.camera != "none", record_video, args.camera), (args.mic != "none", record_audio, args.mic),
                        (bool(args.daemon), record_state, args.daemon)):
        if on:
            threads.append(threading.Thread(target=fn, args=(arg, out, stop, info), daemon=True))
            threads[-1].start()
    if args.mic_raw.startswith("udp:"):
        threads.append(threading.Thread(target=record_udp, args=(int(args.mic_raw[4:]), out, stop, info, True), daemon=True))
        threads[-1].start()
    time.sleep(2.0)   # devices open, warnings printed
    print(f"Recording to {out}")
    try:
        with open(out / "labels.jsonl", "w") as labels:
            run_parts(args, labels)
    except (KeyboardInterrupt, EOFError):
        print("\nstopped")
    stop.set()
    for t in threads:
        t.join(timeout=5)
    info["t_end"] = round(time.time(), 3)
    (out / "meta.json").write_text(json.dumps(info, indent=2, ensure_ascii=False))
    print(f"Done: {out}")
    for f in sorted(out.iterdir()):
        print(f"  {f.name:14s} {f.stat().st_size / 1e6:8.2f} MB")


if __name__ == "__main__":
    main()
