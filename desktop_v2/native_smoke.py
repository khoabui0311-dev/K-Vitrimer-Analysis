"""Windows-only acceptance gate for the actual native WebView2 desktop EXE.

No pre-existing libraries touched; fails if native rendering or download fails.
The host's report is emitted by the actual embedded renderer, not a second browser.
"""
import argparse
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import tempfile
from zipfile import ZipFile

from desktop_v2.smoke import child_environment


def assert_port_free():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 8000))


def test(executable, report):
    if os.name != "nt":
        raise RuntimeError("Run actual native WebView2 smoke on a Windows desktop")
    assert_port_free()
    with tempfile.TemporaryDirectory(prefix="vitrifit-native-") as tmp:
        root = Path(tmp)
        data = root / "new library"
        work = root / "foreign cwd"
        work.mkdir()
        result = root / "renderer.json"
        env = child_environment(os.environ, True)
        env["VITRIFIT2_DATA_DIR"] = str(root / "must-not-be-used")
        proc = subprocess.Popen([str(Path(executable).resolve()), "--data-dir", str(data),
                                 "--desktop-smoke-report", str(result)], cwd=work, env=env)
        try:
            code = proc.wait(timeout=300)
            if not result.is_file():
                raise RuntimeError(f"No native renderer evidence (exit {code})")
            evidence = json.loads(result.read_text(encoding="utf-8"))
            if code != 0 or evidence.get("ok") is not True:
                raise RuntimeError(f"Native desktop smoke failed: {evidence}")
            assert evidence["mounted"] and evidence["project"] and evidence["runtime"] and evidence["navigationRefused"]
            blob = root / "desktop-probe.json"
            assert Path(evidence["blob"]) == blob and json.loads(blob.read_text(encoding="utf-8")) == {"synthetic":True}
            backup = root / "desktop-backup.zip"
            assert Path(evidence["backup"]) == backup and backup.is_file()
            with ZipFile(backup) as archive:
                assert {"manifest.json", "vitrifit.sqlite3"}.issubset(archive.namelist())
                snapshot = root / "snapshot.sqlite3"
                snapshot.write_bytes(archive.read("vitrifit.sqlite3"))
            for db in (snapshot, data / "vitrifit.sqlite3"):
                with sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True) as conn:
                    assert conn.execute("SELECT name FROM projects").fetchall() == [("Synthetic desktop smoke",)]
                    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert not (root / "must-not-be-used").exists()
            # Host exited only after asking the child to shut down.
            with socket.socket() as sock:
                sock.settimeout(1)
                assert sock.connect_ex(("127.0.0.1", 8000)) != 0, "backend still listening"
            evidence = {"ok": True, "renderer": "Microsoft WebView2", "runtime": evidence["runtime"],
                        "native_window_mounted": True, "library_project_persisted": True,
                        "native_download": "verified backup ZIP and blob JSON",
                        "unapproved_navigation_refused": True, "backend_stopped": True,
                        "explicit_data_dir": True, "clean_child_path": True}
            Path(report).write_text(json.dumps(evidence, indent=2), encoding="utf-8")
            print("PASS native WebView2: actual React UI, project persistence, backup download, local service shutdown")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=15)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("executable", type=Path)
    args = parser.parse_args()
    test(args.executable, args.report)
