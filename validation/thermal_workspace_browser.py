"""Optional real-browser gate for the DMA/DSC thermal workspace (synthetic only).

    python -m validation.thermal_workspace_browser

Needs a built UI (vitrifit2/web/dist), Playwright with Chromium and a free port 8000;
set CHROMIUM_EXECUTABLE if the browser is not on the default path.

It drives the real UI through the real API paths. API-only tests call /api/v2 directly and
missed that the workspace once called /api/measurements/... (BLOCKER on issue #6, fixed in
CX-44). Steps:

A  guided Windows-1252 text with leading blank rows and accented metadata: inspect, encoding
   prefill, preview first/last navigation, explicit rows/columns/unit, plot, save a heating window
B  switching the encoding marks the source stale and a strict UTF-8 decode is refused
C  after a page reload: open the saved record, verify against the original file, and start a
   revision that restores the Windows-1252 layout and row range
D  guided DSC .xlsx: sheet prefilled, no encoding control, save
E  legacy CSV header mapping still stores and plots
"""
import io
import math
import os
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import Request, urlopen
import json

from openpyxl import Workbook
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8000"
T = [20 + i for i in range(101)]


def dma_rows():
    return [(t, 1000 - 8 * (t - 20), 5 + 50 * math.exp(-((t - 70) / 8) ** 2)) for t in T]


def comma(v):
    return f"{v:.4f}".replace(".", ",")


def fixtures():
    cp1252 = ("\r\n\r\nInstrument;Équipement DMA – synthétique\r\nTempérature °C;E' MPa;E'' MPa\r\n"
              + "".join(f"{comma(t)};{comma(a)};{comma(b)}\r\n" for t, a, b in dma_rows())).encode("cp1252")
    legacy = ("T,Ep,Epp\n" + "".join(f"{t},{a:.4f},{b:.4f}\n" for t, a, b in dma_rows())).encode()
    wb = Workbook(); ws = wb.active; ws.title = "Heating"
    ws.append(["T", "Heat flow"]); ws.append(["°C", "mW"])
    for t in T:
        ws.append([t, -0.5 - (0.3 if t > 70 else 0) - 0.002 * t])
    buf = io.BytesIO(); wb.save(buf)
    return cp1252, legacy, buf.getvalue()


def post(path, body):
    req = Request(BASE + "/api" + path, data=json.dumps(body).encode(), method="POST",
                  headers={"Content-Type": "application/json", "Origin": BASE})
    with urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def main():
    cp1252, legacy, xlsx = fixtures()
    with tempfile.TemporaryDirectory() as tmp:
        with socket.socket() as s:      # fails if something is LISTENING; tolerates TIME_WAIT from a previous run
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("127.0.0.1", 8000))
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--host", "127.0.0.1", "--port", "8000"],
                                env={**os.environ, "VITRIFIT2_DATA_DIR": tmp}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(120):
                try:
                    urlopen(BASE, timeout=1).close(); break
                except OSError:
                    time.sleep(.25)
            pid = post("/projects", {"name": "Synthetic project"})["id"]
            sid = post(f"/projects/{pid}/samples", {"name": "Synthetic sample"})["id"]
            spec = post(f"/v2/samples/{sid}/specimens", {"label": "Synthetic specimen"})["id"]
            for tech, meth in (("DMA", "temperature_ramp"), ("DSC", "calorimetry")):
                post(f"/v2/specimens/{spec}/measurements", {"technique": tech, "method": meth})
            with sync_playwright() as p:
                opts = {"args": ["--no-sandbox"]}
                if os.environ.get("CHROMIUM_EXECUTABLE"):
                    opts["executable_path"] = os.environ["CHROMIUM_EXECUTABLE"]
                browser = p.chromium.launch(**opts)
                page = browser.new_page(viewport={"width": 1500, "height": 1400})
                ws = lambda: page.get_by_role("region", name="Thermal analysis workspace")
                alerts = lambda: ws().get_by_role("alert").all_inner_texts()

                def open_measurement(label):
                    page.goto(BASE)
                    page.get_by_role("combobox", name="Project").select_option(label="Synthetic project")
                    page.get_by_role("combobox", name="Sample").select_option(label="Synthetic sample")
                    page.get_by_role("button", name="DMA · DSC · Rheology · Tensile", exact=True).click()
                    page.get_by_role("combobox", name="Specimen").select_option(label="Synthetic specimen")
                    page.get_by_role("button", name=label).click()
                    ws().wait_for(timeout=15000)

                def plotted():
                    ws().get_by_text("Original file SHA-256", exact=False).wait_for(timeout=20000)

                def save_heating(expect_lines):
                    ws().get_by_role("button", name="heating", exact=False).first.click()
                    ws().get_by_role("button", name="Save analysis (new immutable record)").click()
                    head = ws().get_by_role("heading", name="heating rows", exact=False).first
                    head.wait_for(timeout=20000)
                    assert expect_lines in head.inner_text(), head.inner_text()

                # A
                open_measurement("DMA · temperature_ramp")
                ws().get_by_label("CSV file / Excel workbook").set_input_files(
                    {"name": "dma_cp1252.txt", "mimeType": "text/plain", "buffer": cp1252})
                ws().get_by_role("button", name="Inspect & map file (Excel / text)").click()
                enc = ws().get_by_role("combobox", name="Text encoding")
                for _ in range(150):                       # either the controls render or an error is shown
                    if enc.count() or alerts():
                        break
                    page.wait_for_timeout(100)
                assert not alerts(), f"inspect failed in the UI (wrong API path?): {alerts()}"
                enc.wait_for(timeout=5000)
                assert enc.input_value() == "windows-1252", enc.input_value()
                ws().get_by_role("combobox", name="Separator").select_option(";")
                ws().get_by_role("combobox", name="Decimal mark").select_option(",")
                ws().get_by_role("button", name="Preview rows").click()
                ws().get_by_text("Last physical row: 105", exact=False).wait_for(timeout=15000)
                preview = " ".join(ws().locator(".preview-table tbody tr").all_inner_texts()[:5])
                assert "Équipement DMA" in preview and "Température °C" in preview, preview
                ws().get_by_role("button", name="First data row 5", exact=True).click()
                ws().get_by_role("button", name="Preview last rows", exact=True).click()
                ws().get_by_role("button", name="Last data row 105", exact=True).click()
                ws().get_by_role("button", name="Preview first rows", exact=True).click()
                ws().get_by_role("button", name="First data row 5", exact=True).wait_for(timeout=15000)
                assert ws().get_by_label("First data row", exact=True).input_value()=="5"
                assert ws().get_by_label("Last data row", exact=True).input_value()=="105"
                # No default mapping or unit confirmation triggered by navigation.
                assert ws().get_by_role("button", name="Store file and plot").is_disabled()
                for name, v in (("Temperature column number", "1"), ("E′ column number", "2"), ("E″ column number", "3")):
                    ws().get_by_role("combobox", name=name).select_option(v)
                ws().get_by_role("combobox", name="Modulus unit").select_option("MPa")
                ws().get_by_role("button", name="Store file and plot").click()
                plotted()
                bound = ws().get_by_text("This plot and any record you save use", exact=False).inner_text()
                assert "physical rows 5–105" in bound and "MPa" in bound, bound
                save_heating("CSV lines 5–105")
                # B
                enc.select_option("utf-8-sig")
                assert ws().get_by_text("Source settings", exact=False).count() == 1
                ws().get_by_role("button", name="Preview rows").click()
                page.wait_for_timeout(1500)
                assert any("Cannot decode thermal text as utf-8-sig" in a for a in alerts()), alerts()
                # C
                open_measurement("DMA · temperature_ramp")
                ws().locator("summary", has_text="saved workspace record").click()
                ws().get_by_role("button", name="heating", exact=False).last.click()
                ws().get_by_role("button", name="Verify against original file").click()
                ws().get_by_text("Recomputed from the original file: identical.").wait_for(timeout=15000)
                ws().get_by_role("button", name="Start a revision from this record").click()
                plotted()
                assert enc.input_value() == "windows-1252"
                assert (ws().get_by_label("First data row", exact=True).input_value(),
                        ws().get_by_label("Last data row", exact=True).input_value()) == ("5", "105")
                assert ws().get_by_role("button", name="Save as new revision of the selected record").count() == 1
                # D
                open_measurement("DSC · calorimetry")
                ws().get_by_label("CSV file / Excel workbook").set_input_files(
                    {"name": "dsc.xlsx", "mimeType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "buffer": xlsx})
                ws().get_by_role("button", name="Inspect & map file (Excel / text)").click()
                sheet = ws().get_by_role("combobox", name="Workbook sheet")
                sheet.wait_for(timeout=15000)
                assert sheet.input_value() == "Heating" and ws().get_by_role("combobox", name="Text encoding").count() == 0
                ws().get_by_role("button", name="Preview rows").click()
                ws().get_by_text("Last physical row:", exact=False).wait_for(timeout=15000)
                ws().get_by_label("First data row", exact=True).fill("3")
                ws().get_by_label("Last data row", exact=True).fill("103")
                ws().get_by_role("combobox", name="Temperature column number").select_option("1")
                ws().get_by_role("combobox", name="Heat-flow column number").select_option("2")
                ws().get_by_role("combobox", name="Heat-flow unit").select_option("mW")
                ws().get_by_role("button", name="Store file and plot").click()
                plotted()
                save_heating("CSV lines 3–103")
                # E
                open_measurement("DMA · temperature_ramp")
                ws().get_by_label("CSV file / Excel workbook").set_input_files(
                    {"name": "legacy.csv", "mimeType": "text/csv", "buffer": legacy})
                ws().get_by_role("button", name="Use legacy CSV header mapping").click()
                for name, v in (("Temperature column", "T"), ("E′ column", "Ep"), ("E″ column", "Epp")):
                    ws().get_by_label(name, exact=True).fill(v)
                ws().get_by_role("combobox", name="Modulus unit").select_option("MPa")
                ws().get_by_role("button", name="Store file and plot").click()
                plotted()
                # F  one-click DMA entry: workspace opens directly, breadcrumb shown, no assumed conditions
                open_measurement("DMA · temperature_ramp")
                before = page.get_by_role("button", name="DMA · temperature_ramp").count()
                page.get_by_role("button", name="New DMA measurement (temperature ramp)").click()
                page.get_by_text("DMA measurement created", exact=False).wait_for(timeout=15000)
                assert page.get_by_role("button", name="DMA · temperature_ramp").count() == before + 1
                newest = page.locator("button.profile-measurement.selected")
                assert "DMA · temperature_ramp" in newest.inner_text() and "Temperature not supplied" in newest.inner_text(), newest.inner_text()
                crumb = page.get_by_label("Location")
                assert "Synthetic sample › Synthetic specimen › DMA · temperature_ramp" in crumb.inner_text(), crumb.inner_text()
                ws().get_by_role("button", name="Inspect & map file (Excel / text)").wait_for(timeout=10000)
                assert ws().locator("summary", has_text="saved workspace record").count() == 0     # a fresh measurement
                backup = page.locator("summary", has_text="Verify backup integrity").bounding_box()
                assert backup["y"] > ws().bounding_box()["y"], "backup card should be below the workspace"
                browser.close()
        finally:
            proc.terminate(); proc.wait(timeout=10)
    print("PASS browser: thermal workspace CP1252 guided import, stale/decode refusal, verify + revision restore, DSC xlsx, legacy CSV, one-click DMA entry")


if __name__ == "__main__":
    main()
