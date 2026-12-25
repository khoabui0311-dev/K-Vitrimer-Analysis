"""The 2.1 owner preview cannot be mistaken for another build, and its manifest states what it holds."""
import hashlib
import json
import re

import pytest

from desktop_v2 import package_manifest as pm

ROOT = pm.ROOT
read = lambda path: (ROOT / path).read_text("utf-8")  # noqa: E731


@pytest.fixture
def dist(tmp_path):
    for name, data in {"VitriFit2/VitriFit2.exe": b"app", "VitriFit2/desktop/VitriFit2Desktop.exe": b"host", pm.SETUP: b"setup",
                       pm.SETUP + ".sha256": f"{hashlib.sha256(b'setup').hexdigest()}  {pm.SETUP}\r\n".encode(), "source-commit.txt": b"a" * 40 + b"\r\n"}.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return tmp_path


def test_manifest_states_source_version_pins_and_files(dist):
    result = pm.manifest(dist)
    assert result["source_commit"] == "a" * 40 and re.fullmatch(r"2\.1\.0-owner-preview\.\d+", result["version"])
    assert result["installer"]["sha256"] == hashlib.sha256(b"setup").hexdigest()
    assert [(f["path"], f["bytes"]) for f in result["bundle_files"]] == [("VitriFit2.exe", 3), ("desktop/VitriFit2Desktop.exe", 4)]
    assert result["library_pins"]["vitrifit2/vendor/pins.json"] == json.loads(read("vitrifit2/vendor/pins.json"))


@pytest.mark.parametrize("name", [pm.SETUP, "VitriFit2/desktop/VitriFit2Desktop.exe"])
def test_another_installer_or_bundle_is_refused(dist, name):
    path = dist / name
    path.write_bytes(b"other") if name == pm.SETUP else path.unlink()
    with pytest.raises(SystemExit):
        pm.manifest(dist)


def test_workflow_and_installer_agree_on_the_name():
    workflow, script = read(".github/workflows/v2-windows-preview.yml"), read("desktop_v2/installer.iss")
    assert "OutputBaseFilename=" + pm.SETUP.removesuffix(".exe") in script and pm.SETUP in workflow
    assert "preview.66" not in workflow and "VitriFit2_Preview_Setup" not in workflow + script
    # Same product and default library as VitriFit 2 Preview (owner decision B-6).
    assert "{D813580A-C48A-4FAF-9F52-13F15B742C32}" in script and r"Programs\VitriFit2-Preview" in script


def test_the_warning_is_shown_before_the_installation():
    assert "InfoBeforeFile=OWNER_PREVIEW_2.1.txt" in read("desktop_v2/installer.iss")
    notice = read("desktop_v2/OWNER_PREVIEW_2.1.txt")
    assert "USE COPIES ONLY" in notice and "Never save a 2.1 project with VitriFit 2.0" in notice
