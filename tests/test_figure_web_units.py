"""Runs the unit tests of the web interface with the usual verification: figure workspace, drafts, selection, plots."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "vitrifit2/web"
# These import an npm package. The browser workflow installs it and runs every file (npm run test:ftir).
PACKAGED = {"figurePick", "figureStudio", "relaxationPick", "rheologyPlot", "timeDisplay"}
FILES = [f for f in sorted((WEB / "tests").glob("*.test.mjs")) if (WEB / "node_modules").is_dir() or f.name.split(".")[0] not in PACKAGED]


def test_web_unit_tests():
    node = shutil.which("node")
    version = re.match(r"v(\d+)\.(\d+)", subprocess.run([node, "--version"], capture_output=True, text=True).stdout) if node else None
    if not version or tuple(map(int, version.groups())) < (22, 6):
        pytest.skip("Node >= 22.6 required for --experimental-strip-types")
    assert "figureWorkspace.test.mjs" in [f.name for f in FILES]
    run = subprocess.run([node, "--experimental-strip-types", "--no-warnings", "--test", "--test-reporter=tap", *map(str, FILES)],
                         capture_output=True, text=True, encoding="utf-8", cwd=ROOT, timeout=120)
    assert run.returncode == 0, run.stdout[-4000:] + run.stderr[-2000:]
    assert "# fail 0" in run.stdout and int(re.search(r"^# pass (\d+)", run.stdout, re.M)[1]) >= len(FILES)
