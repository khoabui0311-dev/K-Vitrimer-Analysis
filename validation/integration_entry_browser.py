"""Open all seven analysis entry points of a built candidate and reopen saved revisions in the interface.

Run after `validation/integration_candidate.py ... DIR`, on the same folder (synthetic data only):
    CHROMIUM_PATH=... python validation/integration_entry_browser.py DIR
"""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

BASE = "http://127.0.0.1:5173"
REGIONS = {"Stress relaxation": "Stress relaxation workspace", "DMA": "DMA workbook analysis", "DSC": "DSC workbook analysis",
           "TGA": "TGA workbook analysis", "FTIR": "FTIR workbook analysis", "Rheology": "Rheology workbook analysis"}
SAVED = {"DMA": "Saved thermal results", "DSC": "Saved thermal results", "TGA": "Saved thermal results",
         "FTIR": "Saved FTIR results", "Rheology": "Saved rheology results"}
DATASET = {"Stress relaxation": "Relaxation"}


def demonstrate(browser, out):
    errors = []
    page = browser.new_page(viewport={"width": 1500, "height": 1000})
    page.set_default_timeout(12000)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("response", lambda r: errors.append(f"{r.status} {r.url}") if r.status >= 400 else None)

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def label(name):
        return page.get_by_label(name, exact=True)

    page.goto(BASE)
    button("Workbook").click()
    button("Library").click()
    label("Library project").select_option(label="Synthetic")
    label("Library sample").select_option(label="Integration")
    for tool, region in REGIONS.items():
        page.get_by_label("Research library").get_by_role("button", name=DATASET.get(tool, tool), exact=True).click()
        page.get_by_label("Workbook actions").get_by_role("button", name=tool, exact=True).click()
        expect(label(region)).to_be_visible()
        if tool in SAVED:
            choice = label(SAVED[tool])
            expect(choice.locator("option")).not_to_have_count(1)
            choice.select_option(index=1)
            expect(label(region).locator(".js-plotly-plot").first).to_be_visible()
            expect(label(region).get_by_role("button", name="Send to Figure Studio").first).to_be_enabled()
        page.wait_for_timeout(300)
        page.screenshot(path=out / (tool.replace(" ", "-") + ".png"))
        assert not errors, (tool, errors)
        print(tool, "opened", "and its saved revision reopened" if tool in SAVED else "with its saved dataset", flush=True)
        button("← Back to workbook").click()
    button("DMA & Tensile").click()
    frame = page.frame_locator('iframe[title="DMA and Tensile Studio"]')
    frame.get_by_role("tab", name="Tensile", exact=True).click()
    expect(frame.get_by_role("tab", name="Tensile", exact=True)).to_have_attribute("aria-selected", "true")
    assert not errors, errors
    print("Tensile opened in DMA & Tensile", flush=True)


def main():
    folder = Path(sys.argv[1])
    out = Path(os.environ.get("OUT", "shots"))
    out.mkdir(parents=True, exist_ok=True)
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(("127.0.0.1", 5173))
    env = dict(os.environ, VITRIFIT2_DATA_DIR=str(folder / "library"), VITRIFIT2_PROFILE="full")
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--host", "127.0.0.1",
                               "--port", "5173", "--no-access-log", "--log-level", "warning"], env=env)
    try:
        for _ in range(60):
            try:
                with urlopen(BASE + "/api/profile", timeout=1):
                    break
            except OSError:
                time.sleep(.5)
        else:
            raise RuntimeError("No response from test server")
        with sync_playwright() as driver:
            browser = driver.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"))
            try:
                demonstrate(browser, out)
            finally:
                browser.close()
    finally:
        server.terminate()
        server.wait(timeout=10)


if __name__ == "__main__":
    main()
