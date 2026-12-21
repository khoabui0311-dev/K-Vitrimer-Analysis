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
import csv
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
from validation.workspace_nav import choose_sample, open_explorer_details  # CL-67: the tree is the one navigator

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
                    page.get_by_role("button", name="Research Workspace", exact=True).click()
                    page.get_by_role("combobox", name="Project").select_option(label="Synthetic project")
                    choose_sample(page, name="Synthetic sample")
                    page.get_by_role("button", name="DMA · DSC · Rheology · Tensile", exact=True).click()
                    assert page.get_by_role("heading", level=1).inner_text()=="DMA · DSC · Rheology · Tensile"
                    assert page.get_by_role("combobox", name="Experiment", exact=True).count()==0
                    assert page.get_by_role("combobox", name="Relaxation run", exact=True).count()==0
                    assert page.get_by_role("combobox", name="Curve", exact=True).count()==0
                    page.get_by_role("combobox", name="Specimen").select_option(label="Synthetic specimen")
                    page.get_by_role("button", name=label).click()
                    ws().wait_for(timeout=15000)

                def expand(label):
                    summary=page.locator("summary",has_text=label).first
                    summary.wait_for(state="attached")
                    if not summary.evaluate("el=>el.parentElement.open"):
                        summary.click()

                def confirm():
                    ws().get_by_role("checkbox",name="I confirm temperature").check()

                def plotted():
                    expand("Original file and parsing details")
                    ws().get_by_text("Original file SHA-256", exact=False).wait_for(timeout=20000)

                def save_heating(expect_lines):
                    ws().get_by_role("button", name="Segment 1: heating", exact=False).first.click()
                    assert ws().get_by_role("checkbox",name="I confirm temperature").is_checked(), ws().inner_text()
                    assert ws().get_by_role("button", name="Save analysis (new immutable record)").is_enabled(), ws().inner_text()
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
                expand("Edit file settings")
                enc.wait_for(timeout=5000)
                assert enc.input_value() == "windows-1252", enc.input_value()
                ws().get_by_role("combobox", name="Separator").select_option(";")
                ws().get_by_role("combobox", name="Decimal mark").select_option(",")
                ws().get_by_role("button", name="Preview rows").click()
                ws().get_by_text("Last physical row: 105", exact=False).wait_for(timeout=15000)
                preview = " ".join(ws().locator(".preview-table tbody tr").all_inner_texts()[:5])
                assert "Équipement DMA" in preview and "Température °C" in preview, preview
                ws().get_by_role("button", name="First data row 5", exact=True).click()
                expand("Browse original rows")
                ws().get_by_role("button", name="Preview last rows", exact=True).click()
                ws().get_by_role("button", name="Last data row 105", exact=True).click()
                ws().get_by_role("button", name="Preview first rows", exact=True).click()
                ws().get_by_role("button", name="First data row 5", exact=True).wait_for(timeout=15000)
                assert ws().get_by_label("First data row", exact=True).input_value()=="5"
                assert ws().get_by_label("Last data row", exact=True).input_value()=="105"
                ws().get_by_role("button", name="Next 12 rows").click()
                ws().get_by_role("button", name="First data row 13", exact=True).wait_for(timeout=15000)
                ws().get_by_role("button", name="Previous 12 rows").click()
                ws().get_by_role("button", name="First data row 5", exact=True).wait_for(timeout=15000)
                # No default mapping or unit confirmation triggered by navigation.
                assert ws().get_by_role("button", name="Store file and plot").is_disabled()
                for name, v in (("Temperature column number", "1"), ("E′ column number", "2"), ("E″ column number", "3")):
                    ws().get_by_role("combobox", name=name).select_option(v)
                ws().get_by_role("combobox", name="Modulus unit").select_option("MPa")
                confirm()
                ws().get_by_role("button", name="Store file and plot").click()
                plotted()
                expand("Review column mapping")
                bound = ws().locator("pre").inner_text()
                assert '"first_row": 5' in bound and '"last_row": 105' in bound and "MPa" in bound, bound
                expand("Review column mapping")
                ws().get_by_role("button", name="Preview last rows").click()
                ws().get_by_role("button", name="Last data row 105", exact=True).wait_for(timeout=15000)
                assert ws().get_by_text("Source settings", exact=False).count()==0
                assert ws().get_by_role("combobox", name="Modulus unit").input_value()=="MPa"
                assert ws().get_by_role("combobox", name="E′ column number").input_value()=="2"
                ws().get_by_role("button", name="Preview around selected start").click()
                ws().get_by_role("button", name="First data row 5", exact=True).wait_for(timeout=15000)
                assert ws().get_by_text("Source settings", exact=False).count()==0
                save_heating("CSV lines 5–105")
                # The default reflects the declared source unit. Exercise a genuine change.
                ws().locator(".axis-editor").nth(1).locator("summary").click()
                unit=ws().get_by_role("combobox",name="Y1 display unit")
                assert unit.input_value()=="MPa"
                with page.expect_download() as downloaded:
                    ws().get_by_role("button",name="Export saved observations CSV").click()
                original_csv=downloaded.value.path().read_bytes()
                unit.select_option("GPa")
                assert unit.input_value()=="GPa"
                ws().get_by_role("combobox",name="Y1 scale").select_option("linear")
                ws().get_by_role("checkbox",name="Y1 E″").uncheck()
                ws().get_by_role("button",name="Apply display settings").click()
                with page.expect_download() as downloaded:
                    ws().get_by_role("button",name="Export saved observations CSV").click()
                assert downloaded.value.path().read_bytes()==original_csv
                with downloaded.value.path().open(newline="",encoding="utf-8") as f:
                    exported=list(csv.DictReader(f))
                assert [int(r["observation_index_0based"]) for r in exported]==list(range(101))
                assert len(exported)==101 and exported[0]["source_physical_row_1based"]=="5"
                assert exported[-1]["source_physical_row_1based"]=="105"
                assert float(exported[0]["storage_modulus_pa"])==1e9
                assert len(exported[0]["source_sha256"])==64
                # B
                ws().get_by_role("button",name="Return to mapping and raw plot").click()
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
                ws().get_by_role("button",name="Return to mapping and raw plot").click()
                expand("Edit file settings")
                expand("Review column mapping")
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
                expand("Edit file settings")
                sheet.wait_for(timeout=15000)
                assert sheet.input_value() == "Heating" and ws().get_by_role("combobox", name="Text encoding").count() == 0
                ws().get_by_role("button", name="Preview rows").click()
                ws().get_by_text("Last physical row:", exact=False).wait_for(timeout=15000)
                ws().get_by_label("First data row", exact=True).fill("3")
                ws().get_by_label("Last data row", exact=True).fill("103")
                ws().get_by_role("combobox", name="Temperature column number").select_option("1")
                ws().get_by_role("combobox", name="Heat-flow column number").select_option("2")
                ws().get_by_role("combobox", name="Heat-flow unit").select_option("mW")
                confirm()
                ws().get_by_role("button", name="Store file and plot").click()
                plotted()
                save_heating("CSV lines 3–103")
                with page.expect_download() as downloaded:
                    ws().get_by_role("button",name="Export saved observations CSV").click()
                with downloaded.value.path().open(newline="",encoding="utf-8") as f:
                    exported=list(csv.DictReader(f))
                assert len(exported)==101 and exported[0]["source_physical_row_1based"]=="3"
                assert exported[-1]["source_physical_row_1based"]=="103"
                assert all(row["heat_flow_unit"]=="mW" for row in exported)
                # Confirm the saved DSC figure's toolbar downloads actual SVG.
                from validation.axis_controls_browser import dsc_axes, plot_zoom
                dsc_axes(page, ws())
                plot_zoom(page, ws())
                saved_plot=ws().locator(".profile-analysis .js-plotly-plot")
                saved_plot.hover()
                with page.expect_download() as downloaded:
                    saved_plot.locator('.modebar-btn[data-title="Download plot"]').click()
                assert downloaded.value.suggested_filename.startswith("vitrifit-dsc-")
                assert downloaded.value.suggested_filename.endswith(".svg")
                svg=downloaded.value.path().read_text(encoding="utf-8")
                assert "<svg" in svg and "Heat flow (mW)" in svg and "Temperature" in svg
                # E
                open_measurement("DMA · temperature_ramp")
                # Maximum-sized raw DMA preview, two 50,000-point marker traces.
                large_legacy=('T,Ep,Epp\n'+''.join(f'{20+i/500},{1000+i%997},{100+i%71}\n' for i in range(50000))).encode()
                ws().get_by_label("CSV file / Excel workbook").set_input_files(
                    {"name": "legacy.csv", "mimeType": "text/csv", "buffer": large_legacy})
                ws().get_by_role("button", name="Use legacy CSV header mapping").click()
                for name, v in (("Temperature column", "T"), ("E′ column", "Ep"), ("E″ column", "Epp")):
                    ws().get_by_label(name, exact=True).fill(v)
                ws().get_by_role("combobox", name="Modulus unit").select_option("MPa")
                confirm()
                large_started=time.perf_counter()
                ws().get_by_role("button", name="Store file and plot").click()
                plotted()
                from validation.axis_controls_browser import large_plot_draft
                large_plot_draft(page,ws(),50000,large_started,'raw DMA')
                # BOM-only UTF-16 preselects encoding, never columns or scientific units.
                open_measurement("DMA · temperature_ramp")
                utf16 = b"\xff\xfe" + cp1252.decode("cp1252").encode("utf-16-le")
                ws().get_by_label("CSV file / Excel workbook").set_input_files(
                    {"name": "dma_utf16.txt", "mimeType": "text/plain", "buffer": utf16})
                ws().get_by_role("button", name="Inspect & map file (Excel / text)").click()
                enc = ws().get_by_role("combobox", name="Text encoding")
                expand("Edit file settings")
                enc.wait_for(timeout=15000)
                assert enc.input_value() == "utf-16"
                assert ws().get_by_role("combobox", name="Modulus unit").input_value() == ""
                ws().get_by_role("combobox", name="Separator").select_option(";")
                ws().get_by_role("combobox", name="Decimal mark").select_option(",")
                ws().get_by_role("button", name="Preview rows").click()
                ws().get_by_text("Last physical row: 105", exact=False).wait_for(timeout=15000)
                assert "Équipement DMA" in ws().locator(".preview-table").inner_text()
                ws().get_by_label("First data row", exact=True).fill("5")
                ws().get_by_label("Last data row", exact=True).fill("105")
                for name, value in (("Temperature column number", "1"), ("E′ column number", "2"), ("E″ column number", "3")):
                    ws().get_by_role("combobox", name=name).select_option(value)
                assert ws().get_by_role("button", name="Store file and plot").is_disabled()
                ws().get_by_role("combobox", name="Modulus unit").select_option("MPa")
                confirm()
                ws().get_by_role("button", name="Store file and plot").click()
                plotted()
                save_heating("CSV lines 5–105")
                # F  quick creation opens the correct fresh workspace and never assumes conditions.
                def profile_measurements():
                    with urlopen(BASE + f"/api/v2/samples/{sid}/profile", timeout=10) as response:
                        profile = json.loads(response.read())
                    return {m["measurement_id"]: m for m in profile["specimens"][0]["measurements"]}
                open_measurement("DMA · temperature_ramp")
                initial = profile_measurements()
                for tech, method, button in (
                    ("DMA", "temperature_ramp", "New DMA measurement (temperature ramp)"),
                    ("DSC", "calorimetry", "New DSC measurement (calorimetry)"),
                ):
                    prior = profile_measurements()
                    expand("Measurements and specimen")
                    page.get_by_role("button", name=button, exact=True).click()
                    page.get_by_text(f"{tech} measurement created", exact=False).wait_for(timeout=15000)
                    after = profile_measurements()
                    created_ids = set(after) - set(prior)
                    assert len(created_ids)==1 and set(prior).issubset(after)
                    created=after[created_ids.pop()]
                    assert (created["technique"],created["method"],created["conditions"])==(tech,method,{})
                    newest = page.locator("button.profile-measurement.selected")
                    assert f"{tech} · {method}" in newest.inner_text()
                    assert "Temperature not supplied" in newest.inner_text()
                    crumb = page.get_by_label("Location")
                    assert f"Synthetic sample › Synthetic specimen › {tech} · {method}" in crumb.inner_text()
                    ws().get_by_role("button", name="Inspect & map file (Excel / text)").wait_for(timeout=10000)
                    assert ws().locator("summary", has_text="saved workspace record").count()==0
                    backup = page.locator("summary", has_text="Verify backup integrity").bounding_box()
                    assert backup["y"] > ws().bounding_box()["y"], "backup card should be below the workspace"
                # G  generic creation: default empty, explicitly entered conditions preserved, then reset.
                expand("Measurements and specimen")
                technique=page.get_by_role("combobox",name="Technique",exact=True)
                create=page.get_by_role("button",name="Create measurement",exact=True)
                fields=page.get_by_label("Conditions JSON")
                technique.select_option("Rheology")
                page.locator("summary",has_text="Measurement conditions (advanced)").click()
                assert fields.input_value()=="{}"
                # Reject malformed or non-object input without creating a measurement.
                prior=profile_measurements()
                fields.fill("[]")
                create.click()
                page.get_by_text("Conditions must be an object",exact=True).wait_for()
                assert profile_measurements()==prior
                explicit={"temperature_c":80,"frequency_hz":1,"geometry_id":"plate-8mm"}
                fields.fill(json.dumps(explicit))
                create.click()
                page.get_by_text("Measurement created.",exact=True).wait_for(timeout=15000)
                after=profile_measurements()
                new_ids=set(after)-set(prior)
                assert len(new_ids)==1
                created=after[new_ids.pop()]
                assert created["conditions"]==explicit and created["technique"]=="Rheology"
                assert fields.input_value()=="{}"
                # Switching context also empties the draft. Generic DSC has no fabricated metadata.
                expand("Measurements and specimen")
                fields.fill('{"temperature_c":999}')
                technique.select_option("DSC")
                assert fields.input_value()=="{}"
                prior=profile_measurements()
                create.click()
                page.get_by_text("Measurement created.",exact=True).wait_for(timeout=15000)
                after=profile_measurements()
                new_ids=set(after)-set(prior)
                assert len(new_ids)==1
                created=after[new_ids.pop()]
                assert (created["technique"],created["method"],created["conditions"])==("DSC","calorimetry",{})
                # No existing measurement metadata or original-file references were modified.
                assert all(after[k]==v for k,v in initial.items())
                browser.close()
        finally:
            proc.terminate(); proc.wait(timeout=10)
    print("PASS browser: thermal workspace CP1252 guided import, stale/decode refusal, verify + revision restore, DSC xlsx, legacy CSV, BOM UTF-16 with explicit units, one-click DMA/DSC entry, explicit/default metadata")


if __name__ == "__main__":
    main()
