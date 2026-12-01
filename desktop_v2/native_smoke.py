"""Windows-only acceptance gate for the actual native WebView2 desktop EXE.

No pre-existing libraries touched; fails if native rendering or download fails.
The host's report is emitted by the actual embedded renderer, not a second browser.
"""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import tempfile
import time
from zipfile import ZipFile

from desktop_v2.smoke import child_environment


def assert_port_free():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 8000))


def wait_backend_stopped(timeout=30):
    """Check even on failure; do not terminate an unrelated process on the port."""
    deadline = time.monotonic() + timeout
    while True:
        with socket.socket() as sock:
            sock.settimeout(1)
            if sock.connect_ex(("127.0.0.1", 8000)) != 0:
                return
        if time.monotonic() >= deadline:
            raise RuntimeError("Backend still listening after native host exit")
        time.sleep(0.25)


def remove_test_profile(profile, timeout=20):
    """WebView2 may release the test-profile lock after the host exits.

    Retry this specific disposable directory, not arbitrary library cleanup.
    A permanently locked profile is still a failure, even after a passed renderer.
    """
    deadline = time.monotonic() + timeout
    while True:
        try:
            shutil.rmtree(profile)
            return
        except FileNotFoundError:
            if not profile.exists():
                return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
        if time.monotonic() >= deadline:
            raise RuntimeError("WebView2 test-profile cleanup timed out")
        time.sleep(0.25)


def read_evidence(path):
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {"read_error": "Expected a JSON object"}
    except (OSError, ValueError) as exc:
        return {"read_error": str(exc)}


def verify_trusted_download_clicks(evidence):
    """Require evidence of both trusted gestures, in order, within the same smoke."""
    events = evidence["events"]
    expected = ["trusted click: desktop-backup.zip", "trusted click: desktop-probe.json"]
    assert [event for event in events if event.startswith("trusted click: ")] == expected
    assert "permission denied: MultipleAutomaticDownloads" not in events


def verify_renderer(root, code):
    evidence = read_evidence(root / "renderer.json")
    if code != 0 or evidence is None or evidence.get("ok") is not True:
        raise RuntimeError(f"Native desktop smoke failed (exit {code}): {evidence}")
    assert evidence["mounted"] and evidence["project"] and evidence["runtime"] and evidence["navigationRefused"]
    verify_trusted_download_clicks(evidence)
    blob = root / "desktop-probe.json"
    assert Path(evidence["blob"]) == blob and json.loads(blob.read_text(encoding="utf-8")) == {"synthetic": True}
    backup = root / "desktop-backup.zip"
    assert Path(evidence["backup"]) == backup and backup.is_file()
    with ZipFile(backup) as archive:
        assert {"manifest.json", "vitrifit.sqlite3"}.issubset(archive.namelist())
        snapshot = root / "snapshot.sqlite3"
        snapshot.write_bytes(archive.read("vitrifit.sqlite3"))
    for db in (snapshot, root / "new library" / "vitrifit.sqlite3"):
        # sqlite3's transaction context manager alone does not close the handle.
        with closing(sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)) as conn:
            assert conn.execute("SELECT name FROM projects").fetchall() == [("Synthetic desktop smoke",)]
            assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert not (root / "must-not-be-used").exists()
    return evidence


def test(executable, report):
    if os.name != "nt":
        raise RuntimeError("Run actual native WebView2 smoke on a Windows desktop")
    _run_test(executable, report)


def _run_test(executable, report):
    assert_port_free()
    env = child_environment(os.environ, True)
    root = Path(tempfile.mkdtemp(prefix="vitrifit-native-"))
    data = root / "new library"
    work = root / "foreign cwd"
    result = root / "renderer.json"
    env["VITRIFIT2_DATA_DIR"] = str(root / "must-not-be-used")
    evidence = None
    errors = []
    proc = None
    report = Path(report)
    try:
        work.mkdir()
        proc = subprocess.Popen([str(Path(executable).resolve()), "--data-dir", str(data),
                                 "--desktop-smoke-report", str(result)], cwd=work, env=env)
        code = proc.wait(timeout=420)
        evidence = verify_renderer(root, code)
    except Exception as exc:
        errors.append(f"{type(exc).__name__}: {exc}")
    finally:
        if proc is not None:
            try:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=15)
            except Exception as exc:
                errors.append(f"host termination: {exc}")
            try:
                wait_backend_stopped()
            except Exception as exc:
                errors.append(f"backend shutdown: {exc}")
        # Preserve evidence before removing the test profile and database.
        renderer = read_evidence(result)
        progress = read_evidence(root / "renderer.json.progress.json")
        try:
            remove_test_profile(root / "webview-test-profile")
            shutil.rmtree(root)
        except Exception as exc:
            errors.append(f"disposable test directory cleanup: {exc}")
        if errors:
            failure = {"ok": False, "errors": errors, "renderer": renderer, "progress": progress}
            report.write_text(json.dumps(failure, indent=2), encoding="utf-8")
            print(json.dumps(failure, indent=2), flush=True)
            raise RuntimeError("Native desktop smoke failed: " + "; ".join(errors))
    assert evidence is not None
    evidence = {"ok": True, "renderer": "Microsoft WebView2", "runtime": evidence["runtime"],
                "native_window_mounted": True, "library_project_persisted": True,
                "native_download": "verified backup ZIP and blob JSON",
                "trusted_download_clicks": 2,
                "unapproved_navigation_refused": True, "backend_stopped": True,
                "test_profile_removed": True, "explicit_data_dir": True, "clean_child_path": True,
                "events": evidence["events"]}
    report.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    print("PASS native WebView2: actual React UI, project persistence, backup and blob download, local service shutdown, test-profile cleanup")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("executable", type=Path)
    args = parser.parse_args()
    test(args.executable, args.report)
