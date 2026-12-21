"""Smoke check for the built full-profile VitriFit app at localhost:8000.

Use a disposable data directory. This smoke loads synthetic demo specimens only.
Requires Python Playwright and installed Chromium (CHROMIUM env override).
"""
import os
from playwright.sync_api import sync_playwright, expect

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM", "/usr/bin/chromium"),
                                args=["--no-sandbox"])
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
