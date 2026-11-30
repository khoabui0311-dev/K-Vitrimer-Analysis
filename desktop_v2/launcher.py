"""Standalone local React/FastAPI launcher, separate from the legacy desktop app."""
import argparse
import os
from pathlib import Path
import socket
import sys
import threading
import time
import webbrowser

HOST, PORT = "127.0.0.1", 8000


def data_root():
    # New preview location, never the main VitriFit or old source-beta library.
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share")
    return base / "VitriFit2-Preview" / "library"


def open_when_ready(server):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline and not server.should_exit:
        if server.started:
            webbrowser.open(f"http://{HOST}:{PORT}")
            return
        time.sleep(.1)


def main(argv=None):
    parser = argparse.ArgumentParser(description="VitriFit 2.0 Preview")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--data-dir", type=Path, help="Explicit alternate library (e.g. disposable test)")
    args = parser.parse_args(argv)
    # Ignore inherited VITRIFIT2_DATA_DIR unless the operator explicitly selects it here.
    root = (args.data_dir or data_root()).resolve()
    os.environ["VITRIFIT2_DATA_DIR"] = str(root)
    # Fail early on a busy port; do not open the browser to an unrelated service.
    try:
        with socket.socket() as probe:
            if os.name != "nt":
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind((HOST, PORT))
    except OSError:
        print("Port 8000 is occupied. Close the other local server and retry.", file=sys.stderr)
        return 2
    if not getattr(sys, "frozen", False):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from vitrifit2.api import app, UI_DIST
    import uvicorn
    if not (UI_DIST / "index.html").is_file():
        print("Missing bundled web interface. Reinstall/extract the complete preview.", file=sys.stderr)
        return 3
    root.mkdir(parents=True, exist_ok=True)
    print(f"VitriFit 2.0 Preview | {root}\nhttp://{HOST}:{PORT}\nCtrl+C or close this window to stop.", flush=True)
    server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=PORT, loop="asyncio",
                                          http="h11", ws="none", lifespan="on"))
    if not args.no_browser:
        threading.Thread(target=open_when_ready, args=(server,), daemon=True).start()
    server.run()
    return 0 if server.started else 4


if __name__ == "__main__":
    raise SystemExit(main())
