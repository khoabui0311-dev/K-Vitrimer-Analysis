"""Production-build browser smoke with a disposable full-profile library.
Run: python -m validation.mechanical_studio_browser
"""
import os
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen
from playwright.sync_api import sync_playwright, expect

BASE = "http://127.0.0.1:8000"


def exercise():
    with sync_playwright() as p:
        options = {"args": ["--no-sandbox"]}
        executable = os.environ.get("CHROMIUM_EXECUTABLE") or os.environ.get("CHROMIUM")
        if executable:
            options["executable_path"] = executable
        browser = p.chromium.launch(**options)
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto("http://127.0.0.1:8000/", wait_until="networkidle")
        page.get_by_role("button", name="DMA & Tensile", exact=True).click()
        frame = page.frame_locator('iframe[title="DMA and Tensile Studio"]')
        expect(frame.get_by_text("No DMA data yet")).to_be_visible(timeout=20000)
        frame.get_by_role("button", name="Load synthetic demo").click()
        expect(frame.locator("#topTag")).to_be_visible(timeout=20000)
        frame.get_by_role("tab", name="Tensile", exact=True).click()
        expect(frame.get_by_role("region", name="Tensile results")).to_be_visible(timeout=20000)
        frame.get_by_role("tab", name="Figure", exact=True).click()
        expect(frame.get_by_alt_text("Figure preview")).to_be_visible(timeout=30000)
        with page.expect_download() as downloaded:
            frame.get_by_role("button", name="Save project").click()
        assert downloaded.value.suggested_filename.endswith(".vdma")
        assert not errors, errors
        browser.close()
        print("PASS: built React entry, embedded studio, demo, Tensile results, Figure preview and project download")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--host", "127.0.0.1", "--port", "8000"],
            env={**os.environ, "VITRIFIT2_DATA_DIR": tmp, "VITRIFIT2_PROFILE": "full"},
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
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
            exercise()
        finally:
            proc.terminate()
            proc.wait(timeout=15)


if __name__ == "__main__":
    main()
