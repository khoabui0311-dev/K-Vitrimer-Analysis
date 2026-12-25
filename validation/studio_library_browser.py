"""Browser check: a DMA & Tensile project goes to the library, into a backup, through a restore, and opens again.

Everything is done in the page, with synthetic data and disposable folders. Leave port 8000 free.
Run: python -m validation.studio_library_browser   (STUDIO_LIBRARY_SCREENSHOTS: folder for screenshots)
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

BASE = "http://127.0.0.1:8000"
SHOTS = os.environ.get("STUDIO_LIBRARY_SCREENSHOTS")


@contextmanager
def server(folder):
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--host", "127.0.0.1", "--port", "8000"],
                            env={**os.environ, "VITRIFIT2_DATA_DIR": str(folder), "VITRIFIT2_PROFILE": "full"},
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(120):
            if proc.poll() is not None:
                raise RuntimeError("Local API failed to start")
            try:
                urlopen(BASE + "/api/health", timeout=1).close()
                break
            except OSError:
                time.sleep(.25)
        else:
            raise RuntimeError("Local API startup timed out")
        yield
    finally:
        proc.terminate()
        proc.wait(timeout=15)


def shot(page, name):
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"))


def studio(page):
    page.goto(BASE, wait_until="networkidle")
    page.get_by_role("button", name="DMA & Tensile", exact=True).click()
    frame = page.frame_locator('iframe[title="DMA and Tensile Studio"]')
    expect(frame.locator("#libSaveBtn")).to_be_visible(timeout=20000)
    return frame


def project_file(page, frame, folder, name):
    with page.expect_download() as d:
        frame.locator("#saveBtn").click()
    d.value.save_as(folder / name)
    content = json.loads((folder / name).read_text("utf-8"))
    content.pop("saved_at")
    return content


def to_library(frame, name, button, said):
    frame.locator("#libSaveBtn").click()
    if name:
        frame.locator("#libName").fill(name)
    frame.locator("#dialog").get_by_role("button", name=button, exact=True).click()
    expect(frame.locator("#status")).to_contain_text(said, timeout=30000)


def main():
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        tmp = Path(tmp)
        options = {"args": ["--no-sandbox"]}
        executable = os.environ.get("CHROMIUM_EXECUTABLE") or os.environ.get("CHROMIUM")
        if executable:
            options["executable_path"] = executable
        browser = p.chromium.launch(**options)
        page = browser.new_page(viewport={"width": 1366, "height": 768}, accept_downloads=True, device_scale_factor=2)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        with server(tmp / "library"):
            f = studio(page)
            f.get_by_role("button", name="Load synthetic demo").click()
            expect(f.locator("#topTag")).to_be_visible(timeout=20000)
            f.locator("#libSaveBtn").click()
            shot(page, "1-save")
            f.locator("#modalClose").click()
            to_library(f, "Film series", "Save", "version 1. The library backup includes it")
            to_library(f, None, "Save new version", "Nothing changed since")
            # A figure tick changed just before the save belongs to the saved version.
            f.get_by_role("tab", name="Figure", exact=True).click()
            expect(f.get_by_alt_text("Figure preview")).to_be_visible(timeout=30000)
            f.locator("#main label", has_text="Film A-2").get_by_role("checkbox").first.click()
            to_library(f, None, "Save new version", "version 2")
            saved = project_file(page, f, tmp, "saved.vdma")
            assert saved["name"] == "Film series" and "Film A-2" not in (saved["figure"]["samples"] or ["Film A-2"]), saved["figure"]["samples"]

            page.get_by_role("button", name="Research Workspace", exact=True).click()
            with page.expect_download() as d:
                page.locator("a.studio-backup").click()
            d.value.save_as(tmp / "backup.zip")
            panel = page.locator("section", has=page.get_by_role("heading", name="Restore a backup into a new library"))
            panel.get_by_label("Backup ZIP to restore").set_input_files(str(tmp / "backup.zip"))
            panel.get_by_role("button", name="Verify backup").click()
            expect(panel.locator("#restore-verified")).to_contain_text("2 saved DMA & Tensile project versions")
            panel.get_by_label("Destination folder").fill(str(tmp / "restored"))
            panel.get_by_role("checkbox").check()
            panel.get_by_role("button", name="Restore into new library").click()
            expect(panel.locator("#restore-done")).to_contain_text("2 saved DMA & Tensile project versions")
            shot(page, "2-restored")
        with server(tmp / "restored"):
            f = studio(page)
            expect(f.get_by_text("No DMA data yet")).to_be_visible(timeout=20000)
            f.locator("#libOpenBtn").click()
            expect(f.locator("#libTable tbody tr")).to_have_count(2)
            shot(page, "3-open")
            f.get_by_role("button", name="Open Film series version 2").click()
            expect(f.locator("#status")).to_contain_text("all analyses recomputed", timeout=30000)
            assert project_file(page, f, tmp, "reopened.vdma") == saved, "the reopened project differs from the saved one"
            shot(page, "4-reopened")
            f.locator("#compatTag").evaluate("b => { b.hidden = false; }")  # the fullest header
            for width in (1366, 1093, 911):
                page.set_viewport_size({"width": width, "height": 768})
                needed, shown = f.locator(".topbar").evaluate("t => [t.scrollWidth, t.clientWidth]")
                shot(page, f"5-header-{width}")
                assert needed <= shown, f"header buttons out of view at {width}: {needed} > {shown}"
            # The .vdma file still opens by itself and is then a project of its own.
            f.locator("#openFile").set_input_files(str(tmp / "saved.vdma"))
            expect(f.locator("#status")).to_contain_text("Opened saved.vdma", timeout=30000)
            f.locator("#libSaveBtn").click()
            expect(f.locator("#dialog").get_by_role("button", name="Save new version")).to_have_count(0)
        assert not errors, errors
        browser.close()
    print("PASS: saved to the library, backed up, restored, reopened with identical content; .vdma files still open")


if __name__ == "__main__":
    main()
