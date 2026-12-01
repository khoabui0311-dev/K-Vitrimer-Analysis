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
import traceback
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


def require(condition, message):
    """Acceptance checks remain enabled even when Python runs with -O."""
    if not condition:
        raise AssertionError(message)


def verify_trusted_download_clicks(evidence):
    """Require evidence of both trusted gestures, in order, within the same smoke."""
    events = evidence["events"]
    expected = ["trusted click: desktop-backup.zip", "trusted click: desktop-probe.json"]
    actual = [event for event in events if event.startswith("trusted click: ")]
    require(actual == expected, f"Trusted download clicks differ: {actual!r}")
    require("permission denied: MultipleAutomaticDownloads" not in events,
            "Renderer denied MultipleAutomaticDownloads")


def verify_download_path(reported, expected, label):
    """Compare canonical paths, not Windows 8.3/case or alternate spellings.

    Require the named file to exist at the expected location. Do not look for
    alternative downloads or accept a file with merely matching contents.
    """
    require(expected.is_file(), f"{label} missing at expected path: {expected}")
    reported = Path(reported)
    require(reported.is_absolute(), f"{label} reported a non-absolute path: {reported}")
    require(reported.is_file(), f"{label} missing at reported path: {reported}")
    actual_path = reported.resolve(strict=True)
    expected_path = expected.resolve(strict=True)
    require(actual_path == expected_path,
            f"{label} path mismatch: reported {reported} ({actual_path}), "
            f"expected {expected} ({expected_path})")


def verify_renderer(root, code):
    evidence = read_evidence(root / "renderer.json")
    if code != 0 or evidence is None or evidence.get("ok") is not True:
        raise RuntimeError(f"Native desktop smoke failed (exit {code}): {evidence}")
    for key in ("mounted", "project", "navigationRefused"):
        require(evidence.get(key) is True, f"Renderer did not confirm {key}: {evidence.get(key)!r}")
    require(isinstance(evidence.get("runtime"), str) and bool(evidence["runtime"].strip()),
            "Renderer did not report WebView2 runtime version")
    verify_trusted_download_clicks(evidence)
    blob = root / "desktop-probe.json"
    verify_download_path(evidence["blob"], blob, "Blob JSON")
    try:
        payload = json.loads(blob.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise AssertionError(f"Blob JSON unreadable: {exc}") from exc
    require(isinstance(payload, dict) and set(payload) == {"synthetic"}
            and payload["synthetic"] is True, f"Blob JSON content mismatch: {payload!r}")
    backup = root / "desktop-backup.zip"
    verify_download_path(evidence["backup"], backup, "Backup ZIP")
    with ZipFile(backup) as archive:
        missing = {"manifest.json", "vitrifit.sqlite3"} - set(archive.namelist())
        require(not missing, f"Backup ZIP missing members: {sorted(missing)}")
        snapshot = root / "snapshot.sqlite3"
        snapshot.write_bytes(archive.read("vitrifit.sqlite3"))
    for label, db in (("backup snapshot", snapshot),
                      ("live library", root / "new library" / "vitrifit.sqlite3")):
        require(db.is_file(), f"{label} database missing: {db}")
        # sqlite3's transaction context manager alone does not close the handle.
        with closing(sqlite3.connect(f"{db.resolve(strict=True).as_uri()}?mode=ro", uri=True)) as conn:
            rows = conn.execute("SELECT name FROM projects").fetchall()
            require(rows == [("Synthetic desktop smoke",)],
                    f"{label} projects mismatch: {rows!r}")
            integrity = conn.execute("PRAGMA integrity_check").fetchall()
            require(integrity == [("ok",)], f"{label} integrity check: {integrity!r}")
    require(not (root / "must-not-be-used").exists(),
            "Inherited VITRIFIT2_DATA_DIR was used instead of the explicit test library")
    return evidence


def disposable_file_evidence(root):
    """Record only synthetic test-file metadata before cleanup, never scan real libraries."""
    result = {}
    for name in ("renderer.json", "desktop-probe.json", "desktop-backup.zip",
                 "snapshot.sqlite3", "new library/vitrifit.sqlite3", "must-not-be-used"):
        path = root / name
        try:
            result[name] = {"exists": path.exists(),
                            "size_bytes": path.stat().st_size if path.is_file() else None}
        except OSError as exc:
            result[name] = {"stat_error": str(exc)}
    return result


def test(executable, report):
    if os.name != "nt":
        raise RuntimeError("Run actual native WebView2 smoke on a Windows desktop")
    _run_test(executable, report)


def _run_test(executable, report):
    assert_port_free()
    env = child_environment(os.environ, True)
    # Windows TEMP can use an 8.3 alias (e.g. RUNNER~1), while .NET
    # Path.GetFullPath can return the long spelling of the same directory.
    root = Path(tempfile.mkdtemp(prefix="vitrifit-native-")).resolve(strict=True)
    data = root / "new library"
    work = root / "foreign cwd"
    result = root / "renderer.json"
    env["VITRIFIT2_DATA_DIR"] = str(root / "must-not-be-used")
    evidence = None
    errors = []
    verification_traceback = None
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
        verification_traceback = traceback.format_exc()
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
        files = disposable_file_evidence(root)
        try:
            remove_test_profile(root / "webview-test-profile")
            shutil.rmtree(root)
        except Exception as exc:
            errors.append(f"disposable test directory cleanup: {exc}")
        if errors:
            failure = {"ok": False, "errors": errors, "renderer": renderer,
                       "progress": progress, "verification_traceback": verification_traceback,
                       "test_root": str(root), "test_files": files}
            report.write_text(json.dumps(failure, indent=2), encoding="utf-8")
            print(json.dumps(failure, indent=2), flush=True)
            raise RuntimeError("Native desktop smoke failed: " + "; ".join(errors))
    require(evidence is not None, "Missing verified renderer evidence")
    evidence = {"ok": True, "renderer": "Microsoft WebView2", "runtime": evidence["runtime"],
                "native_window_mounted": True, "library_project_persisted": True,
                "native_download": "verified backup ZIP and blob JSON",
                "trusted_download_clicks": 2,
                "verified_test_files": files,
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
