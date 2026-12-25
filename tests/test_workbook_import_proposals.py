"""Runs the JavaScript checks of import proposals and kept relaxation settings, so that CI covers them."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_import_proposals_and_kept_settings():
    node = shutil.which("node")
    if not node or tuple(int(n) for n in subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip().lstrip("v").split(".")[:2]) < (22, 6):
        pytest.skip("Node >= 22.6 required for --experimental-strip-types")
    r = subprocess.run([node, "--experimental-strip-types", "--no-warnings", "--test", "--test-reporter=tap", "tests/js/workbook_import_proposals.test.mjs"],
                       capture_output=True, text=True, encoding="utf-8", cwd=ROOT, timeout=120)
    assert r.returncode == 0 and "# fail 0" in r.stdout, r.stdout[-4000:] + r.stderr[-2000:]
