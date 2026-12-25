"""Starts VitriFit 3 from the installed Windows folder and opens it in the browser. Closing its window ends it.

The service answers only this computer. It writes no files: an analysis is saved where the researcher chooses.
"""
import argparse
import json
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

HOST = "127.0.0.1"


def running(url):
    """True if VitriFit 3 already answers there, for example after a second double-click."""
    try:
        with build_opener(ProxyHandler({})).open(url + "/api/info", timeout=3) as answer:
            return json.load(answer).get("suffix") == ".vitrifit"
    except (OSError, ValueError, AttributeError):
        return False


def busy(port):
    with socket.socket() as probe:
        if sys.platform != "win32":
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((HOST, port))
        except OSError:
            return True
    return False


def open_when_ready(server, url):
    while not server.should_exit:
        if server.started:
            webbrowser.open(url)
            return
        time.sleep(.1)


def main():
    parser = argparse.ArgumentParser(description="VitriFit 3")
    parser.add_argument("--no-browser", action="store_true", help="only start the service")
    args = parser.parse_args()
    print("VitriFit 3 is starting. This can take half a minute the first time.", flush=True)
    import uvicorn

    from vitrifit3 import __version__
    from vitrifit3.api import DIST, PORT, app
    url = f"http://{HOST}:{PORT}"
    if busy(PORT):
        if running(url):
            if not args.no_browser:
                webbrowser.open(url)
            return 0
        print(f"Another program uses port {PORT}. Close it and start VitriFit 3 again.")
        return 2
    if not (DIST / "index.html").is_file():
        print("Files of VitriFit 3 are missing. Install it again.")
        return 3
    print(f"\nVitriFit {__version__}, test build. It opens in your browser: {url}\n\n"
          "Keep this window open while you work. Close it to stop VitriFit 3.\nYour data stay on this computer.", flush=True)
    server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=PORT, loop="asyncio", http="h11", ws="none", log_level="warning"))
    if not args.no_browser:
        threading.Thread(target=open_when_ready, args=(server, url), daemon=True).start()
    server.run()
    return 0 if server.started else 4


if __name__ == "__main__":
    code = main()
    if code and sys.stdin and sys.stdin.isatty():
        input("Press Enter to close this window.")
    raise SystemExit(code)
