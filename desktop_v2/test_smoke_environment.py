import unittest
from desktop_v2.smoke import child_environment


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


if __name__ == "__main__":
    unittest.main()
