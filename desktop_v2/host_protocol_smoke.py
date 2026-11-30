"""Portable real process lifecycle gate (no GUI or browser).
Run after web build:
    python -m desktop_v2.host_protocol_smoke -- /absolute/python /absolute/launcher.py
"""
import argparse
import os
from pathlib import Path
import queue
import secrets
import socket
import subprocess
import tempfile
import threading
import time

import httpx
from desktop_v2.smoke import child_environment


def test(command):
    token = secrets.token_hex(16)
    marker = "VITRIFIT_DESKTOP_READY:" + token
    with tempfile.TemporaryDirectory(prefix="vitrifit-host-") as tmp:
        root = Path(tmp)
        data = root / "explicit library"
        env = child_environment(os.environ, os.name == "nt")
        env["VITRIFIT2_DATA_DIR"] = str(root / "ignored library")
        args = [*command, "--no-browser", "--desktop-host-token", token, "--data-dir", str(data)]
        proc = subprocess.Popen(args, cwd=root, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, errors="replace", bufsize=1)
        messages = queue.Queue()
        def read():
            for line in proc.stdout:
                messages.put(line.rstrip())
            messages.put(None)
        thread = threading.Thread(target=read, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 100
            while time.monotonic() < deadline:
                line = messages.get(timeout=max(.1, deadline-time.monotonic()))
                if line is None:
                    raise RuntimeError(f"Backend exited before readiness: {proc.poll()}")
                if line == marker:
                    break
            else:
                raise RuntimeError("Readiness marker missing")
            with httpx.Client(base_url="http://127.0.0.1:8000",trust_env=False,timeout=5) as client:
                assert client.get("/api/health").raise_for_status().json()["application"] == "VitriFit 2.0"
                client.post("/api/projects",json={"name":"Synthetic native lifecycle"}).raise_for_status()
            proc.stdin.close()  # simulate host closing or crashing
            assert proc.wait(timeout=35) == 0
            assert data.joinpath("vitrifit.sqlite3").is_file()
            assert not (root/"ignored library").exists()
            with socket.socket() as check:
                check.settimeout(1)
                assert check.connect_ex(("127.0.0.1",8000)) != 0
            # A different listener must not produce the readiness marker.
            with socket.socket() as busy:
                if os.name != "nt":
                    busy.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
                busy.bind(("127.0.0.1",8000))
                busy.listen()
                refused=subprocess.run(args,cwd=root,env=env,input="",capture_output=True,
                                       text=True,errors="replace",timeout=30)
                assert refused.returncode==2 and marker not in refused.stdout
            print("PASS host lifecycle: own readiness, local service, explicit library, stdin EOF shutdown, occupied-port refusal")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=10)
            thread.join(timeout=3)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("command",nargs=argparse.REMAINDER)
    args=p.parse_args()
    command=args.command[1:] if args.command[:1]==["--"] else args.command
    if not command:
        p.error("Specify backend command")
    test(command)
