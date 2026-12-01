"""Portable regressions for the Windows smoke harness, not a GUI substitute."""
from contextlib import closing
import json
import os
import sqlite3
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock
from zipfile import ZipFile

from desktop_v2 import native_smoke as smoke
from vitrifit2.persistence import VitriFitStore


class NativeSmokeHarnessTests(unittest.TestCase):
    def test_profile_lock_is_retried_but_persistent_lock_fails(self):
        with tempfile.TemporaryDirectory() as root:
            profile = Path(root) / "webview-test-profile"
            profile.mkdir()
            with patch.object(smoke.shutil, "rmtree", side_effect=[PermissionError("locked"), None]) as rm, patch.object(smoke.time, "sleep"):
                smoke.remove_test_profile(profile)
                self.assertEqual(rm.call_count, 2)
            with patch.object(smoke.shutil, "rmtree", side_effect=PermissionError("locked")):
                with self.assertRaises(PermissionError):
                    smoke.remove_test_profile(profile, timeout=0)

    def test_missing_profile_ok(self):
        with tempfile.TemporaryDirectory() as root:
            smoke.remove_test_profile(Path(root) / "missing")

    def test_backend_stop_is_checked_and_persistent_listener_fails(self):
        sock = Mock()
        sock.__enter__ = Mock(return_value=sock)
        sock.__exit__ = Mock(return_value=False)
        with patch.object(smoke.socket, "socket", return_value=sock), patch.object(smoke.time, "sleep"):
            sock.connect_ex.side_effect = [0, 10061]
            smoke.wait_backend_stopped()
            self.assertEqual(sock.connect_ex.call_count, 2)
            sock.connect_ex.side_effect = None
            sock.connect_ex.return_value = 0
            with self.assertRaisesRegex(RuntimeError, "still listening"):
                smoke.wait_backend_stopped(timeout=0)

    def test_renderer_failure_still_checks_backend_and_retains_original_diagnostic(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "disposable"
            root.mkdir()
            report = Path(tmp) / "report.json"
            proc = Mock()
            proc.wait.return_value = 1
            proc.poll.return_value = 1

            def launch(*args, **kwargs):
                (root / "renderer.json").write_text(json.dumps({"ok": False, "stage": "download-blob", "error": "No DownloadStarting event"}))
                return proc

            with patch.object(smoke, "assert_port_free"), patch.object(smoke, "child_environment", return_value={}), patch.object(smoke.tempfile, "mkdtemp", return_value=str(root)), patch.object(smoke.subprocess, "Popen", side_effect=launch), patch.object(smoke, "wait_backend_stopped", side_effect=RuntimeError("still listening")) as stopped:
                with self.assertRaisesRegex(RuntimeError, "Native desktop smoke failed"):
                    smoke._run_test("app.exe", report)
                stopped.assert_called_once()
            failure = json.loads(report.read_text())
            self.assertFalse(failure["ok"])
            self.assertEqual(failure["renderer"]["stage"], "download-blob")
            self.assertTrue(any("backend shutdown" in error for error in failure["errors"]))
            self.assertFalse(root.exists())
            self.assertIn("verify_renderer", failure["verification_traceback"])
            self.assertTrue(failure["test_files"]["renderer.json"]["exists"])

    def test_trusted_download_evidence_required_in_order(self):
        backup = "trusted click: desktop-backup.zip"
        blob = "trusted click: desktop-probe.json"
        smoke.verify_trusted_download_clicks({"events": ["stage: download-backup", backup, "stage: download-blob", blob]})
        for bad in ([backup], [blob, backup], [backup, backup, blob],
                    [backup, "permission denied: MultipleAutomaticDownloads", blob]):
            with self.subTest(events=bad), self.assertRaises(AssertionError):
                smoke.verify_trusted_download_clicks({"events": bad})

    def _fixture(self, root):
        root = root.resolve(strict=True)
        (root / "foreign cwd").mkdir()
        store = VitriFitStore(root / "new library")
        store.create_project("Synthetic desktop smoke")
        (root / "desktop-backup.zip").write_bytes(store.export_backup_bytes())
        (root / "desktop-probe.json").write_text('{"synthetic": true}', encoding="utf-8")
        evidence = {"ok": True, "mounted": True, "project": True, "runtime": "synthetic-test-version",
                    "navigationRefused": True,
                    "backup": str(root / "foreign cwd" / ".." / "desktop-backup.zip"),
                    "blob": str(root / "foreign cwd" / ".." / "desktop-probe.json"),
                    "events": ["trusted click: desktop-backup.zip", "trusted click: desktop-probe.json"]}
        (root / "renderer.json").write_text(json.dumps(evidence), encoding="utf-8")
        return root, evidence

    def test_real_store_backup_and_live_db_verify_with_canonical_aliases(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, evidence = self._fixture(Path(tmp))
            self.assertEqual(smoke.verify_renderer(root, 0), evidence)
            files = smoke.disposable_file_evidence(root)
            self.assertTrue(files["snapshot.sqlite3"]["exists"])
            self.assertGreater(files["desktop-backup.zip"]["size_bytes"], 0)

    @unittest.skipUnless(os.name == "nt", "Windows 8.3 path alias")
    def test_windows_short_path_alias_if_available(self):
        import ctypes
        with tempfile.TemporaryDirectory(prefix="vitrifit long folder ") as tmp:
            root, evidence = self._fixture(Path(tmp))
            path = root / "desktop-probe.json"
            buffer = ctypes.create_unicode_buffer(32768)
            length = ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, len(buffer))
            if not length or length >= len(buffer) or buffer.value.lower() == str(path).lower():
                self.skipTest("Short path aliases are not available on this volume")
            smoke.verify_download_path(buffer.value, path, "Blob JSON")

    def test_wrong_reported_path_is_rejected_even_for_identical_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, evidence = self._fixture(Path(tmp))
            wrong = root / "wrong.json"
            wrong.write_bytes((root / "desktop-probe.json").read_bytes())
            evidence["blob"] = str(wrong)
            (root / "renderer.json").write_text(json.dumps(evidence), encoding="utf-8")
            with self.assertRaisesRegex(AssertionError, "Blob JSON path mismatch"):
                smoke.verify_renderer(root, 0)

    def test_blob_content_and_missing_file_have_distinct_diagnostics(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, _ = self._fixture(Path(tmp))
            blob = root / "desktop-probe.json"
            for bad in ('{"synthetic": false}', '{"synthetic": 1}', '{"synthetic":true,"extra":0}'):
                blob.write_text(bad, encoding="utf-8")
                with self.subTest(payload=bad), self.assertRaisesRegex(AssertionError, "Blob JSON content mismatch"):
                    smoke.verify_renderer(root, 0)
            blob.unlink()
            with self.assertRaisesRegex(AssertionError, "Blob JSON missing at expected path"):
                smoke.verify_renderer(root, 0)

    def test_zip_members_and_snapshot_project_mismatch_are_distinguished(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, _ = self._fixture(Path(tmp))
            backup = root / "desktop-backup.zip"
            with ZipFile(backup, "w") as archive:
                archive.writestr("manifest.json", "{}")
            with self.assertRaisesRegex(AssertionError, "Backup ZIP missing members"):
                smoke.verify_renderer(root, 0)
            wrong = VitriFitStore(root / "wrong library")
            wrong.create_project("Different synthetic project")
            backup.write_bytes(wrong.export_backup_bytes())
            with self.assertRaisesRegex(AssertionError, "backup snapshot projects mismatch"):
                smoke.verify_renderer(root, 0)

    def test_live_project_mismatch_and_inherited_data_dir_are_diagnosed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, _ = self._fixture(Path(tmp))
            db = root / "new library" / "vitrifit.sqlite3"
            with closing(sqlite3.connect(db)) as conn:
                conn.execute("UPDATE projects SET name='Different synthetic project'")
                conn.commit()
            with self.assertRaisesRegex(AssertionError, "live library projects mismatch"):
                smoke.verify_renderer(root, 0)
            with closing(sqlite3.connect(db)) as conn:
                conn.execute("UPDATE projects SET name='Synthetic desktop smoke'")
                conn.commit()
            (root / "must-not-be-used").mkdir()
            with self.assertRaisesRegex(AssertionError, "Inherited VITRIFIT2_DATA_DIR"):
                smoke.verify_renderer(root, 0)

    def test_evidence_reader_does_not_mask_malformed_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.json"
            self.assertIsNone(smoke.read_evidence(report))
            for bad in ("{", "[]"):
                report.write_text(bad)
                self.assertIn("read_error", smoke.read_evidence(report))


if __name__ == "__main__":
    unittest.main()
