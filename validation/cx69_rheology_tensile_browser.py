"""CX-69 browser check: rheology and tensile imports need explicit units and measured geometry.

Synthetic CL-50 fixtures in a temporary library. Requires a built UI (vitrifit2/web/dist).
Set CHROMIUM_EXECUTABLE if Chromium is not on the default Playwright path.
Set CX69_SCREENSHOTS to a directory to save the import forms at 1366x768.
"""
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen
from validation.workspace_nav import choose_sample, open_explorer_details  # CL-67: the tree is the one navigator

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "docs" / "v2" / "acceptance" / "fixtures" / "cl50"
BASE = "http://127.0.0.1:8000"


def seed(data_dir):
    os.environ["VITRIFIT2_DATA_DIR"] = str(data_dir)
    sys.path.insert(0, str(ROOT))
    from fastapi.testclient import TestClient
    from vitrifit2.api import app
    c = TestClient(app)
    pid = c.post("/api/projects", json={"name": "CX-69 QA"}).json()["id"]
    sid = c.post(f"/api/projects/{pid}/samples", json={"name": "Batch A"}).json()["id"]
    spec = c.post(f"/api/v2/samples/{sid}/specimens", json={"label": "A-1"}).json()["id"]
    for technique, method in (("Rheology", "frequency_sweep"), ("Rheology", "amplitude_sweep"), ("Tensile", "tensile_test")):
        c.post(f"/api/v2/specimens/{spec}/measurements", json={"technique": technique, "method": method, "conditions": {}})
    return pid, sid, spec


def main():
    from playwright.sync_api import sync_playwright
    shots = Path(os.environ["CX69_SCREENSHOTS"]) if os.environ.get("CX69_SCREENSHOTS") else None
    with tempfile.TemporaryDirectory() as tmp:
        pid, sid, spec = seed(Path(tmp) / "ws")
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("127.0.0.1", 8000))
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--host", "127.0.0.1", "--port", "8000"],
                                cwd=ROOT, env={**os.environ, "VITRIFIT2_DATA_DIR": str(Path(tmp) / "ws")},
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(120):
                try:
                    urlopen(BASE, timeout=1).close(); break
                except OSError:
                    time.sleep(.25)
            with sync_playwright() as p:
                opts = {"args": ["--no-sandbox"]}
                if os.environ.get("CHROMIUM_EXECUTABLE"):
                    opts["executable_path"] = os.environ["CHROMIUM_EXECUTABLE"]
                browser = p.chromium.launch(**opts)
                page = browser.new_page(viewport={"width": 1366, "height": 768})
                page.goto(BASE)
                page.get_by_role("button", name="Research Workspace", exact=True).click()
                page.get_by_role("combobox", name="Project", exact=True).select_option(pid)
                choose_sample(page, sample_id=sid)
                page.get_by_role("button", name="DMA · DSC · Rheology · Tensile", exact=True).click()
                page.get_by_role("combobox", name="Specimen", exact=True).select_option(spec)
                importer = lambda: page.get_by_role("button", name="Import, analyze and save")

                def open_measurement(label):
                    button = page.get_by_role("button", name=label, exact=False).first
                    if not button.is_visible():      # the list folds into its summary once a measurement is open
                        page.locator("summary", has_text="Measurements and specimen").first.click()
                    button.click()
                    page.wait_for_timeout(300)

                def columns(**values):
                    for label, value in values.items():
                        page.get_by_label(label, exact=True).fill(value)

                # Frequency sweep: both units start unselected; Import stays disabled until chosen.
                open_measurement("Rheology · frequency_sweep")
                page.locator("input[type=file][accept='.csv,text/csv']").set_input_files(str(FIX / "freq_maxwell_rad_s.csv"))
                assert page.get_by_role("combobox", name="Frequency unit").input_value() == ""
                assert page.get_by_role("combobox", name="Modulus unit").input_value() == ""
                assert importer().is_disabled()
                columns(**{"Frequency": "omega_rad_s", "Storage modulus G′": "Gp", "Loss modulus G″": "Gpp"})
                page.get_by_role("combobox", name="Modulus unit").select_option("Pa")
                assert importer().is_disabled()
                # A contradicting choice is refused by the server with a message naming the column.
                page.get_by_role("combobox", name="Frequency unit").select_option("Hz")
                if shots:
                    shots.mkdir(parents=True, exist_ok=True)
                    page.get_by_role("combobox", name="Frequency unit").scroll_into_view_if_needed()
                    page.screenshot(path=str(shots / "rheology-frequency-units-1366x768.png"))
                importer().click()
                page.get_by_text("declares rad/s", exact=False).first.wait_for(timeout=10000)
                page.get_by_role("combobox", name="Frequency unit").select_option("rad/s")
                importer().click()
                page.get_by_text("Raw CSV and analysis saved", exact=False).first.wait_for(timeout=10000)

                # Amplitude sweep: strain unit must be chosen.
                open_measurement("Rheology · amplitude_sweep")
                page.locator("input[type=file][accept='.csv,text/csv']").set_input_files(str(FIX / "amp_lvr_fraction.csv"))
                columns(**{"Strain amplitude": "strain_fraction", "Storage modulus G′": "Gp"})
                page.get_by_role("combobox", name="Modulus unit").select_option("Pa")
                assert page.get_by_role("combobox", name="Strain unit").input_value() == "" and importer().is_disabled()
                page.get_by_role("combobox", name="Strain unit").select_option("fraction")
                importer().click()
                page.get_by_text("Raw CSV and analysis saved", exact=False).first.wait_for(timeout=10000)

                # Tensile: geometry starts empty, units unselected; Import enabled only when all are entered.
                open_measurement("Tensile · tensile_test")
                for label in ("Gauge length (mm)", "Width (mm)", "Thickness (mm)"):
                    assert page.get_by_label(label, exact=True).input_value() == "", label
                assert page.get_by_role("combobox", name="Force unit").input_value() == ""
                page.locator("input[type=file][accept='.csv,text/csv']").set_input_files(str(FIX / "tensile_linear_kn_mm.csv"))
                columns(**{"Displacement": "extension_mm", "Force": "load_kN"})
                page.get_by_role("combobox", name="Force unit").select_option("kN")
                page.get_by_role("combobox", name="Displacement unit").select_option("mm")
                assert importer().is_disabled()
                page.get_by_label("Gauge length (mm)", exact=True).fill("20")
                page.get_by_label("Width (mm)", exact=True).fill("4")
                assert importer().is_disabled()
                page.get_by_label("Thickness (mm)", exact=True).fill("2")
                assert importer().is_enabled()
                if shots:
                    page.get_by_label("Thickness (mm)", exact=True).scroll_into_view_if_needed()
                    page.screenshot(path=str(shots / "tensile-units-geometry-1366x768.png"))
                importer().click()
                page.get_by_text("Raw CSV and analysis saved", exact=False).first.wait_for(timeout=10000)
                browser.close()
            # Saved values: kN converted exactly (E = 1000 MPa, max stress 10 MPa); fraction strain stored as percent.
            from fastapi.testclient import TestClient
            from vitrifit2.api import app
            c = TestClient(app)
            profile = c.get(f"/api/v2/samples/{sid}/profile").json()
            by = {m["method"]: m["measurement_id"] for sp in profile["specimens"] for m in sp["measurements"]}
            (t,) = c.get(f"/api/v2/measurements/{by['tensile_test']}/tensile/analyses").json()
            assert abs(t["results"]["youngs_modulus_mpa"] - 1000) < 1e-6 and t["config"]["force_unit"] == "kN"
            (a,) = c.get(f"/api/v2/measurements/{by['amplitude_sweep']}/rheology/analyses").json()
            assert a["config"]["strain_unit"] == "fraction"
            (f,) = c.get(f"/api/v2/measurements/{by['frequency_sweep']}/rheology/analyses").json()
            assert abs(f["results"]["crossover_angular_frequency_rad_s"][0] - 10) < 1e-9 and len(f["results"]["source_rows"]) > 0
        finally:
            proc.terminate(); proc.wait(10)
    print("PASS CX-69 browser: units unselected and geometry empty by default, Import gated, header contradiction "
          "refused with message, rad/s crossover 10 rad/s, fraction strain, kN tensile E = 1000 MPa")


if __name__ == "__main__":
    main()
