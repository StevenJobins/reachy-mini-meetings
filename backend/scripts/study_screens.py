"""The poster study's two screens (docs/study.md) on this laptop: the leaderboard with the QR code and the language
station. Serves this checkout on http://127.0.0.1:8077 (the pages use backend/study/ and the Christmas look in
xr-client/pages/xmas/) and opens both pages in the browser; they talk to the caption backend (reachy-captions or the
Mac app) on ws://localhost:8766 themselves.

    python3 backend/scripts/study_screens.py                 # both pages
    python3 backend/scripts/study_screens.py --no-open       # only serve
    python3 backend/scripts/study_screens.py --languages-ws ws://localhost:8767 --target en
        # the language station on a second backend with its own microphone (docs/study.md, "Language station")

Standard library only, so it runs with any Python 3.
"""

import argparse
import functools
import http.server
import threading
import webbrowser
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[2]   # the checkout: backend/study/ and xr-client/pages/xmas/


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8077)
    ap.add_argument("--ws", default="ws://localhost:8766", help="the caption backend, for the leaderboard")
    ap.add_argument("--languages-ws", help="another backend only for the language station (default: --ws)")
    ap.add_argument("--target", help="translation language for the language station's own backend, e.g. en")
    ap.add_argument("--lang", choices=["de", "en"], help="the pages' own words (default: the browser's language)")
    ap.add_argument("--no-open", action="store_true")
    args = ap.parse_args()

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{args.port}"
    common = {"lang": args.lang} if args.lang else {}
    board = f"{base}/backend/study/board.html?{urlencode({'ws': args.ws, **common})}"
    station = {"ws": args.languages_ws or args.ws, **common}
    if args.target:
        station["target"] = args.target
    languages = f"{base}/backend/study/languages.html?{urlencode(station)}"
    print(f"Leaderboard:       {board}\nLanguage station:  {languages}\nCtrl-C to stop.")
    if not args.no_open:
        webbrowser.open(board)
        webbrowser.open(languages)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
