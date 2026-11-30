"""Portable checks of the native host/backend protocol without Windows GUI."""
import io
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from desktop_v2.launcher import main, notify_desktop_when_ready, stop_on_host_disconnect


class DesktopHostProtocolTests(unittest.TestCase):
    def test_ready_for_exact_invocation(self):
        server = SimpleNamespace(started=True, should_exit=False)
        out = io.StringIO()
        notify_desktop_when_ready(server, "a"*32, out)
        self.assertEqual(out.getvalue(), "VITRIFIT_DESKTOP_READY:"+"a"*32+"\n")

    def test_never_ready_after_shutdown(self):
        server = SimpleNamespace(started=True, should_exit=True)
        out = io.StringIO()
        notify_desktop_when_ready(server, "a"*32, out)
        self.assertEqual(out.getvalue(), "")

    def test_private_pipe_eof_requests_shutdown(self):
        server = SimpleNamespace(should_exit=False)
        stop_on_host_disconnect(server, io.StringIO("ignored content"))
        self.assertTrue(server.should_exit)

    def test_pipe_error_still_requests_shutdown(self):
        server = SimpleNamespace(should_exit=False)
        with patch("desktop_v2.launcher.sys.stdin") as stream:
            stream.read.side_effect = OSError("pipe broken")
            with self.assertRaises(OSError):
                stop_on_host_disconnect(server)
        self.assertTrue(server.should_exit)

    def test_requires_no_browser_and_well_formed_token(self):
        for args in (["--desktop-host-token","a"*32], ["--no-browser","--desktop-host-token","not-a-token"]):
            with self.subTest(args=args), self.assertRaises(SystemExit) as ex:
                main(args)
            self.assertEqual(ex.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
