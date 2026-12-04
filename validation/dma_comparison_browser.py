"""Synthetic DMA comparison checks, included by the existing publication gate."""
import json
import math
import os
from pathlib import Path

from vitrifit2.sample_profile import create_measurement, create_specimen
from vitrifit2.thermal_workflow import attach_thermal_workspace_file, create_thermal_workspace_analysis
from vitrifit2.material_publication import WORKSPACE_SOURCE_PREFIX
from validation.workspace_nav import choose_sample, open_explorer_details  # CL-67: the tree is the one navigator


def seed_comparison(store):
    sample = store.create_sample(store.create_project("DMA comparison QA"), "Batch A")
    specimens = {s: create_specimen(store, sample, s) for s in ("P-01", "P-02", "P-03")}
    records = []
    for spec, label, peak, cond in [
        ("P-01", "Heating A", 70, {"frequency_hz": 1}),
        ("P-02", "Heating B", 72, {"frequency_hz": 1}),
        ("P-01", "Repeat A", 71, {"frequency_hz": 1}),
        ("P-03", "Unknown frequency", 74, {}),
        ("P-03", "Frequency mismatch", 76, {"frequency_hz": 10}),
    ]:
        mid = create_measurement(store, specimens[spec], "DMA", "temperature_ramp",
            {**cond, "deformation_mode": "tension", "heating_rate_c_min": 3, "strain_amplitude_percent": .1})
        rows = ["T,Ep,Epp"]
        for i in range(261):
            t = 20+i/2
            ep = 1800/(1+math.exp((t-peak-5)/6))+5
            tan = .05+.8*math.exp(-((t-peak)/8)**2)
            rows.append(f"{t},{ep},{ep*tan}")
        file = attach_thermal_workspace_file(store, mid, label+".csv", ("\n".join(rows)+"\n").encode())
        rec = create_thermal_workspace_analysis(store, mid, file["file_id"],
            columns={"temperature_c": "T", "storage_modulus": "Ep", "loss_modulus": "Epp"},
            modulus_unit="MPa", reversal_threshold_c=5, label=label,
            window={"row_start": 0, "row_end": 260, "direction": "heating"})
        records.append(WORKSPACE_SOURCE_PREFIX+rec["analysis_id"])
    return records


def exercise_comparison(page, base):
    from playwright.sync_api import expect
    page.get_by_role("button", name="Research Workspace", exact=True).click()
    page.get_by_role("button", name="Compare", exact=True).click()
    page.get_by_label("Comparison workspace", exact=True).select_option("dma")
    box = page.locator(".dma-comparison")
    for label in ("P-01 · Heating A", "P-02 · Heating B"):
        box.get_by_role("checkbox", name=label, exact=True).check()
    expect(box.locator(".dma-results tbody tr")).to_have_count(2)
    expect(box.get_by_role("button", name="Calculate mean", exact=True)).to_be_disabled()
    assert box.locator(".dma-results").inner_text().count("Source line 12") == 2
    expect(box.locator(".dma-results")).to_contain_text("70 / 0.85")
    page.wait_for_function("document.querySelector('.dma-comparison .js-plotly-plot')?.data?.length===4")
    with page.expect_download() as dl:
        box.get_by_role("button", name="Export comparison observations").click()
    original = json.loads(Path(dl.value.path()).read_text())
    assert original["peak"]["summary"] is None and original["modulus"]["summary"] is None
    assert len(original["sources"][0]["physical_rows"]) == 261
    assert original["sources"][0]["results"]["row_index"] == list(range(261))
    box.get_by_label("E′ target temperature (°C)", exact=True).fill("25.25")
    expect(box.locator(".dma-results")).to_contain_text("ambiguous nearest")
    box.get_by_label("E′ target temperature (°C)", exact=True).fill("25")
    expect(box.locator(".dma-results")).to_contain_text("Source line 12")
    box.get_by_role("checkbox", name="P-01 · Repeat A", exact=True).check()
    expect(box.locator(".dma-results tbody tr")).to_have_count(3)
    expect(box.locator(".dma-compatibility")).to_contain_text("Repeated measurements of P-01")
    box.get_by_role("checkbox", name="P-01 · Repeat A", exact=True).uncheck()
    box.get_by_role("checkbox", name="P-03 · Unknown frequency", exact=True).check()
    expect(box.locator(".dma-compatibility")).to_contain_text("not recorded: frequency hz")
    box.get_by_role("checkbox", name="P-03 · Unknown frequency", exact=True).uncheck()
    box.get_by_role("checkbox", name="P-03 · Frequency mismatch", exact=True).check()
    expect(box.locator(".dma-compatibility")).to_contain_text("mismatch: frequency hz")
    box.get_by_role("checkbox", name="P-03 · Frequency mismatch", exact=True).uncheck()
    expect(box.locator(".dma-results tbody tr")).to_have_count(2)
    # Axis display changes must leave every exported scientific value unchanged.
    box.locator("summary").filter(has_text="Y1 ·").click()
    box.get_by_label("Y1 display unit").select_option("GPa")
    box.get_by_role("button", name="Apply display settings", exact=True).click()
    with page.expect_download() as dl:
        box.get_by_role("button", name="Export comparison observations").click()
    assert json.loads(Path(dl.value.path()).read_text()) == original
    box.get_by_label("Y1 display unit").select_option("MPa")
    box.get_by_role("button", name="Apply display settings", exact=True).click()
    box.locator("summary").filter(has_text="Y1 ·").click()
    shots = os.environ.get("CX68_SCREENSHOTS")
    for width, height in ((1440,900), (1366,768), (1280,720), (685,499)):
        page.set_viewport_size({"width": width, "height": height})
        page.evaluate("window.scrollTo(0,0); document.querySelectorAll('.workspace-property-scroll,.workspace-center,.workspace-explorer').forEach(el=>el.scrollTop=0)")
        if width < 760:
            box.locator(".source-drawer").evaluate("el=>el.open=false")
            box.locator(".workspace-center").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        assert box.get_by_role("button", name="Export comparison observations").bounding_box()["y"] < height
        if shots:
            Path(shots).mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(Path(shots)/f"dma-comparison-{width}x{height}.png"))
    print("PASS DMA comparison: guided catalog, overlays, physical rows, tied nearest refusal, repeats, unknown/mismatched conditions, display-only axes, disabled aggregation, export and compact layouts")
    page.set_viewport_size({"width": 1366, "height": 768})
    page.get_by_role("button", name="Research Workspace", exact=True).click()
    if page.get_by_role("button", name="Show Data Explorer", exact=True).is_visible():
        page.get_by_role("button", name="Show Data Explorer", exact=True).click()
    page.get_by_label("Project", exact=True).select_option(label="DMA comparison QA")
    choose_sample(page, name="Batch A")
    page.get_by_role("button", name="DMA · DSC · Rheology · Tensile", exact=True).click()
    page.get_by_role("combobox", name="Specimen", exact=True).select_option(label="P-02")
    page.get_by_label("Technique", exact=True).select_option("DMA")
    form = page.locator(".dma-conditions")
    for label in ("Frequency (Hz)", "Strain amplitude (%)", "Heating / cooling rate magnitude (°C/min)"):
        expect(form.get_by_label(label, exact=True)).to_have_value("")
    form.get_by_label("Frequency (Hz)", exact=True).fill("2")
    form.get_by_label("Strain amplitude (%)", exact=True).fill("0.1")
    form.get_by_label("Heating / cooling rate magnitude (°C/min)", exact=True).fill("3")
    form.get_by_role("combobox", name="Deformation mode", exact=True).select_option("tension")
    with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/measurements")) as response:
        page.get_by_role("button", name="Create measurement", exact=True).click()
    assert response.value.status == 201
    body = response.value.request.post_data_json
    assert body["conditions"] == {"frequency_hz": 2, "strain_amplitude_percent": .1,
                                  "heating_rate_c_min": 3, "deformation_mode": "tension"}
    print("PASS DMA structured conditions: no defaults; typed frequency, strain, mode and rate in the existing conditions object")


def main():
    """Focused iteration runner; optional exact-base checkout for before capture."""
    import subprocess
    import sys
    import tempfile
    import time
    import socket
    from urllib.request import urlopen
    from playwright.sync_api import sync_playwright
    from vitrifit2.persistence import VitriFitStore
    base = "http://127.0.0.1:8000"
    with socket.socket() as check:
        check.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        check.bind(("127.0.0.1", 8000))
    before = os.environ.get("CX68_BEFORE_ROOT")
    with tempfile.TemporaryDirectory() as tmp:
        store = VitriFitStore(Path(tmp)/"store")
        seed_comparison(store)
        with open(Path(tmp)/"server.log", "w+") as log:
            process = subprocess.Popen([sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--host", "127.0.0.1", "--port", "8000"],
                cwd=before or None, env={**os.environ, "VITRIFIT2_DATA_DIR": str(store.root)}, stdout=log, stderr=log)
            try:
                for _ in range(120):
                    if process.poll() is not None:
                        log.seek(0)
                        raise RuntimeError(log.read())
                    try:
                        urlopen(base, timeout=1).close()
                        break
                    except OSError:
                        time.sleep(.25)
                else:
                    raise RuntimeError("Local API startup timed out")
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(args=["--no-sandbox"], **({"executable_path": os.environ["CHROMIUM_EXECUTABLE"]} if os.environ.get("CHROMIUM_EXECUTABLE") else {}))
                    page = browser.new_page(viewport={"width": 1366, "height": 768}, accept_downloads=True)
                    page.goto(base)
                    try:
                        if before:
                            page.get_by_role("button", name="Research Workspace", exact=True).click()
                            page.get_by_role("button", name="Compare", exact=True).click()
                            assert page.get_by_text("No saved analyses yet.", exact=True).is_visible()
                            assert page.get_by_label("Comparison workspace", exact=True).count() == 0
                            dest = Path(os.environ["CX68_SCREENSHOTS"])
                            dest.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(dest/"before-cx67-comparison-1366x768.png"))
                        else:
                            exercise_comparison(page, base)
                    except Exception:
                        print(page.locator("body").inner_text()[-6000:])
                        raise
                    finally:
                        browser.close()
            finally:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


if __name__ == "__main__":
    main()
