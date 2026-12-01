"""Portable regressions for the Windows smoke harness, not a GUI substitute."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

from desktop_v2 import native_smoke as smoke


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

    def test_trusted_download_evidence_required_in_order(self):
        backup = "trusted click: desktop-backup.zip"
        blob = "trusted click: desktop-probe.json"
        smoke.verify_trusted_download_clicks({"events": ["stage: download-backup", backup, "stage: download-blob", blob]})
        for bad in ([backup], [blob, backup], [backup, backup, blob],
                    [backup, "permission denied: MultipleAutomaticDownloads", blob]):
            with self.subTest(events=bad), self.assertRaises(AssertionError):
                smoke.verify_trusted_download_clicks({"events": bad})

    def test_evidence_reader_does_not_mask_malformed_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.json"
            self.assertIsNone(smoke.read_evidence(report))
            for bad in ("{", "[]"):
                report.write_text(bad)
                self.assertIn("read_error", smoke.read_evidence(report))


if __name__ == "__main__":
    unittest.main()
