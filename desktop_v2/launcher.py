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


def notify_desktop_when_ready(server, token, output=None):
    """Report readiness only after this Uvicorn instance owns its listening socket."""
    output = output if output is not None else sys.stdout
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline and not server.should_exit:
        if server.started:
            print("VITRIFIT_DESKTOP_READY:" + token, file=output, flush=True)
            return
        time.sleep(.1)


def stop_on_host_disconnect(server, stream=None):
    """The native host owns the stdin pipe. EOF (including host crash) stops us."""
    stream = stream if stream is not None else sys.stdin
    try:
        # Only the host holds the write end. No command language or remote API.
        while stream.read(1024):
            pass
    finally:
        server.should_exit = True


def prepare_library(root):
    """Complete cold SQLite initialization before declaring the backend ready.

    Reuse the normal store initialization and project query. Do not retain a
    connection, modify the schema contract, or print project records.
    """
    from vitrifit2.persistence import VitriFitStore

    started = time.monotonic()
    print("Preparing local library...", flush=True)
    VitriFitStore(root).list_projects()
    elapsed_ms = round((time.monotonic() - started) * 1000)
    print(f"VITRIFIT_LIBRARY_READY elapsed_ms={elapsed_ms}", flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description="VitriFit 2.0 Preview")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--data-dir", type=Path, help="Explicit alternate library (e.g. disposable test)")
    parser.add_argument("--desktop-host-token", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.desktop_host_token is not None:
        import re
        if not args.no_browser or not re.fullmatch(r"[a-f0-9]{32}", args.desktop_host_token):
            parser.error("Desktop host requires --no-browser and a valid readiness token")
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
    try:
        # First-run CREATE TABLE/INDEX and the first read may be slow. The
        # HTTP and native-host readiness signals must not precede this work.
        prepare_library(root)
    except Exception:
        import traceback
        print("Local library initialization failed; server not started.", file=sys.stderr, flush=True)
        traceback.print_exc()
        return 5
    print(f"VitriFit 2.0 Preview | {root}\nhttp://{HOST}:{PORT}\nCtrl+C or close this window to stop.", flush=True)
    server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=PORT, loop="asyncio",
                                          http="h11", ws="none", lifespan="on"))
    if args.desktop_host_token:
        threading.Thread(target=stop_on_host_disconnect, args=(server,), daemon=True).start()
        threading.Thread(target=notify_desktop_when_ready, args=(server,args.desktop_host_token), daemon=True).start()
    elif not args.no_browser:
        threading.Thread(target=open_when_ready, args=(server,), daemon=True).start()
    server.run()
    return 0 if server.started else 4


if __name__ == "__main__":
    raise SystemExit(main())
