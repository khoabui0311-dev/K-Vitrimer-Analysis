"""CX-66 real-browser vertical slice, CL-47 synthetic files, reproducible PNG evidence.

Build the UI, then python -m validation.thermal_import_studio_browser.
CX66_SCREENSHOTS optionally names an output directory. No existing library is used.
"""
import csv
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from playwright.sync_api import sync_playwright
from validation.thermal_workspace_browser import BASE, post

FIXTURES = Path(__file__).resolve().parents[1] / "docs/v2/acceptance/fixtures/cl47"


def main():
    with tempfile.TemporaryDirectory() as library:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 8000))
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--host", "127.0.0.1", "--port", "8000"],
                                env={**os.environ, "VITRIFIT2_DATA_DIR": library}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(120):
                try:
                    urlopen(BASE, timeout=1).close()
                    break
                except OSError:
                    time.sleep(.25)
            pid = post("/projects", {"name": "Synthetic polymer study"})["id"]
            sid = post(f"/projects/{pid}/samples", {"name": "Material A – batch 1"})["id"]
            spec = post(f"/v2/samples/{sid}/specimens", {"label": "P-01"})["id"]
            mid = post(f"/v2/specimens/{spec}/measurements", {"technique": "DMA", "method": "temperature_ramp"})["id"]
            with sync_playwright() as pw:
                options = {"args": ["--no-sandbox"]}
                if os.environ.get("CHROMIUM_EXECUTABLE"):
                    options["executable_path"] = os.environ["CHROMIUM_EXECUTABLE"]
                browser = pw.chromium.launch(**options)
                page = browser.new_page(viewport={"width": 1366, "height": 768})
                page.set_default_timeout(12000)
                ws = page.get_by_role("region", name="Thermal analysis workspace")

                def expand(label):
                    summary = ws.locator("summary", has_text=label).first
                    if not summary.evaluate("el=>el.parentElement.open"):
                        summary.click()

                def capture(name):
                    folder = os.environ.get("CX66_SCREENSHOTS")
                    if folder:
                        Path(folder).mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(Path(folder) / (name + ".png")))

                def viewport_check(name):
                    for width, height in ((1280, 720), (1366, 768)):
                        page.set_viewport_size({"width": width, "height": height})
                        page.evaluate("window.scrollTo(0,0); document.querySelectorAll('.workspace-property-scroll,.workspace-center').forEach(e=>e.scrollTop=0)")
                        page.wait_for_timeout(300)
                        capture(f"{name}-{width}x{height}")
                        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "horizontal overflow"
                        button = ws.locator(".workspace-action .primary").last.bounding_box()
                        assert button and button["y"] >= 0 and button["y"] + button["height"] <= height, button

                page.goto(BASE)
                page.get_by_role("button", name="Research Workspace", exact=True).click()
                page.get_by_role("combobox", name="Project", exact=True).select_option(pid)
                page.get_by_role("combobox", name="Sample", exact=True).select_option(sid)
                page.get_by_role("button", name="DMA · DSC · Rheology · Tensile", exact=True).click()
                page.get_by_role("combobox", name="Specimen", exact=True).select_option(spec)
                page.get_by_role("button", name="DMA · temperature_ramp", exact=False).click()
                ws.get_by_label("CSV file / Excel workbook").set_input_files(FIXTURES / "dma_heat_cool_reheat_utf16.txt")
                ws.get_by_role("button", name="Inspect & map file (Excel / text)").click()
                block = ws.get_by_role("button", name="Block 2 · rows 23–283", exact=False)
                block.wait_for()
                assert ws.get_by_role("combobox", name="Modulus unit", exact=True).input_value() == ""
                assert ws.get_by_label("First data row", exact=True).input_value() == ""
                assert ws.get_by_role("button", name="Store file and plot").is_disabled()
                block.click()
                assert ws.get_by_role("combobox", name="Temperature column number").input_value() == "2"
                assert ws.get_by_role("combobox", name="E′ column number").input_value() == "3"
                assert ws.get_by_role("combobox", name="E″ column number").input_value() == "4"
                assert ws.get_by_role("combobox", name="Modulus unit", exact=True).input_value() == ""
                ws.get_by_role("combobox", name="Modulus unit", exact=True).select_option("MPa")
                assert ws.get_by_role("button", name="Store file and plot").is_disabled()
                ws.get_by_role("checkbox", name="I confirm temperature").check()
                viewport_check("after-import")
                ws.get_by_role("button", name="Store file and plot").click()
                ws.get_by_role("button", name="Segment 1: heating", exact=False).click()
                viewport_check("after-raw-plot")
                ws.get_by_role("button", name="Save analysis (new immutable record)").click()
                ws.get_by_role("heading", name="Analysis · heating rows", exact=False).wait_for()
                assert "70.00 °C" in ws.inner_text()
                assert ws.locator(".js-plotly-plot").count() == 1, "duplicate plots"
                viewport_check("after-results")
                with page.expect_download() as downloaded:
                    ws.get_by_role("button", name="Export saved observations CSV").click()
                with downloaded.value.path().open(encoding="utf-8", newline="") as handle:
                    rows = list(csv.DictReader(handle))
                assert len(rows) == 261
                assert rows[0]["source_physical_row_1based"] == "23"
                assert rows[-1]["source_physical_row_1based"] == "283"
                ws.get_by_role("button", name="Verify against original file").click()
                ws.get_by_text("Recomputed from the original file: identical.").wait_for()
                # Changed mapping/units invalidate confirmation, even when toggled back.
                ws.get_by_role("button", name="Return to mapping and raw plot").click()
                ws.get_by_role("combobox", name="Modulus unit", exact=True).select_option("Pa")
                assert not ws.get_by_role("checkbox", name="I confirm temperature").is_checked()
                assert ws.get_by_role("button", name="Save analysis (new immutable record)").is_disabled()
                expand("Source file")
                expand("Edit file settings")
                ws.get_by_role("combobox", name="Separator").select_option(",")
                assert ws.get_by_role("button", name="Block 2 · rows 23–283", exact=False).is_disabled()
                # Legacy mode starts empty too.
                ws.get_by_role("button", name="Use legacy CSV header mapping").click()
                assert ws.get_by_role("combobox", name="Modulus unit", exact=True).input_value() == ""
                assert ws.get_by_role("button", name="Store file and plot").is_disabled()
                with urlopen(BASE + f"/api/v2/measurements/{mid}/thermal/workspace/analyses") as response:
                    records = json.loads(response.read())
                assert len(records) == 1
                browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=15)
    print("PASS CX-66: suggested blocks, role hints, explicit units, stale refusal, preserved rows, replay, single plot/results and visible actions at 1280x720 / 1366x768")


if __name__ == "__main__":
    main()
