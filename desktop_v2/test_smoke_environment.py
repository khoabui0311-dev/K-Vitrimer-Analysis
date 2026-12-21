import json
from pathlib import Path
import tempfile
import unittest

import httpx
from desktop_v2.smoke import (child_environment, SmokeTrace, TimedClient,
                              preserve_diagnostics, require_library_ready)


class CleanPathTests(unittest.TestCase):
    def test_windows_uppercase_and_mixed_case(self):
        for key in ("SYSTEMROOT", "SystemRoot", "systemroot"):
            src = {key: r"C:\Windows", "Path": r"C:\Python315;C:\Node",
                   "pythonpath": "wrong", "PYTHONHOME": "wrong",
                   "Virtual_Env": "wrong", "VITRIFIT2_DATA_DIR": "wrong",
                   "TEMP": r"C:\Temp"}
            out = child_environment(src, True)
            self.assertEqual(out, {key: r"C:\Windows", "TEMP": r"C:\Temp",
                                   "PATH": r"C:\Windows\System32;C:\Windows"})
            self.assertIn("Path", src)  # original mapping unchanged
    def test_missing_systemroot(self):
        with self.assertRaisesRegex(RuntimeError, "SystemRoot"):
            child_environment({"PATH": "wrong"}, True)
    def test_linux_preserves_path(self):
        self.assertEqual(child_environment({"PATH": "/usr/bin", "PYTHONPATH": "wrong"}, False),
                         {"PATH": "/usr/bin"})


class SmokeDiagnosticsTests(unittest.TestCase):
    def test_request_status_timing_and_timeout_preserve_failure(self):
        trace = SmokeTrace()
        trace.phase = "first_start_checks"

        def transport(request):
            if request.url.path == "/api/projects":
                raise httpx.ReadTimeout("synthetic read timeout", request=request)
            return httpx.Response(200, json={"status": "ok"})

        with TimedClient(trace, transport=httpx.MockTransport(transport),
                         base_url="http://127.0.0.1:8000", timeout=5) as client:
            self.assertEqual(client.get("/api/health").status_code, 200)
            with tempfile.TemporaryDirectory() as output:
                report = Path(output) / "failure.json"
                with self.assertRaises(httpx.ReadTimeout):
                    with tempfile.TemporaryDirectory() as tmp:
                        root = Path(tmp)
                        (root / "server.log").write_text("synthetic log")
                        with preserve_diagnostics(root, report, trace):
                            client.get("/api/projects")
                evidence = json.loads(report.read_text())
                self.assertIs(evidence["ok"], False)
                self.assertEqual(evidence["error"], "ReadTimeout")
                self.assertEqual(evidence["server_log_tail"], "synthetic log")
                self.assertIn("ReadTimeout", evidence["traceback"])
                self.assertEqual(evidence["phase"], "first_start_checks")
                self.assertEqual(evidence["requests"][0]["status"], 200)
                failure = evidence["requests"][1]
                self.assertEqual((failure["method"], failure["path"], failure["error"]),
                                 ("GET", "/api/projects", "ReadTimeout"))
                self.assertGreaterEqual(failure["elapsed_ms"], 0)

    def test_readiness_evidence_must_match_each_launch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log = root / "server.log"
            log.write_text("VITRIFIT_LIBRARY_READY elapsed_ms=10\n", encoding="utf-8")
            with self.assertRaisesRegex(AssertionError, "before initializing"):
                require_library_ready(root, log)
            (root / "vitrifit.sqlite3").touch()
            require_library_ready(root, log)
            with self.assertRaisesRegex(AssertionError, "Expected 2"):
                require_library_ready(root, log, expected_count=2)
            log.write_text(log.read_text()+"VITRIFIT_LIBRARY_READY elapsed_ms=1\n", encoding="utf-8")
            require_library_ready(root, log, expected_count=2)


if __name__ == "__main__":
    unittest.main()
