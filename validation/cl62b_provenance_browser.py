"""CL-62B browser check: assumed-unit acknowledgement (D-2) and provenance notices (D-5).

1. Relaxation import of a file without declared units: the assumed units are named beside the
   acknowledgement, saving is blocked until it is ticked, and the saved run records it.
2. A rheology record saved by an earlier version (no explicit unit choice recorded) shows a
   non-blocking provenance notice; its results are shown and it can still be opened.
3. A current record shows no notice. No page overflow at 390 px.
Synthetic data in a temporary library. Requires a built UI (vitrifit2/web/dist).
Set CHROMIUM_EXECUTABLE if Chromium is not on the default Playwright path.
Set CL62B_SCREENSHOTS to a directory to save screenshots.
"""
import json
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
BASE = "http://127.0.0.1:8000"
FIX = ROOT / "docs" / "v2" / "acceptance" / "fixtures" / "cl50"
UNITLESS = b"150.0,\nTime,Modulus\n1,2.0\n2,1.8\n4,1.62\n8,1.458\n16,1.3122\n"
LEGACY_RHEO_KEYS = {"columns", "frequency_unit", "modulus_unit", "plateau_points", "departure_fraction", "max_plateau_cv"}


def seed(data_dir):
    os.environ["VITRIFIT2_DATA_DIR"] = str(data_dir)
    sys.path.insert(0, str(ROOT))
    from fastapi.testclient import TestClient
    from vitrifit2.api import app, get_store
    from vitrifit2.record_immutability import install
    c = TestClient(app)
    pid = c.post("/api/projects", json={"name": "CL-62B QA"}).json()["id"]
    sid = c.post(f"/api/projects/{pid}/samples", json={"name": "Bar 1"}).json()["id"]
    spec = c.post(f"/api/v2/samples/{sid}/specimens", json={"label": "S1"}).json()["id"]
    ids = []
    for _ in range(2):
        mid = c.post(f"/api/v2/specimens/{spec}/measurements", json={
            "technique": "Rheology", "method": "frequency_sweep", "conditions": {"temperature_c": 150}}).json()["id"]
        ids.append(c.post(f"/api/v2/measurements/{mid}/rheology/import",
                          files={"file": ("f.csv", (FIX / "freq_maxwell_hz.csv").read_bytes(), "text/csv")},
                          data={"method": "frequency_sweep", "frequency_unit": "Hz", "modulus_unit": "Pa",
                                "columns_json": json.dumps({"frequency": "f_Hz", "storage_modulus": "Gp",
                                                            "loss_modulus": "Gpp"})}).json()["analysis_id"])
    # The first record is rewritten into the shape an earlier version saved (outside the app,
    # as an older library would hold it): no explicit unit choice is recorded.
    with get_store()._db() as db:
        for op in ("update", "delete"):
            db.execute(f"DROP TRIGGER IF EXISTS v2_measurement_analyses_no_{op}")
        cfg = json.loads(db.execute("SELECT config_json FROM v2_measurement_analyses WHERE id=?", (ids[0],)).fetchone()[0])
        db.execute("UPDATE v2_measurement_analyses SET config_json=? WHERE id=?",
                   (json.dumps({k: cfg[k] for k in LEGACY_RHEO_KEYS}), ids[0]))
        install(db, "v2_measurement_analyses")
    return c, pid, sid, spec, ids


def main():
    from playwright.sync_api import expect, sync_playwright
    shots = Path(os.environ["CL62B_SCREENSHOTS"]) if os.environ.get("CL62B_SCREENSHOTS") else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        c, pid, sid, spec, ids = seed(Path(tmp) / "ws")
        unitless = Path(tmp) / "unitless_run.csv"
        unitless.write_bytes(UNITLESS)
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

                # --- D-2: assumed units named, acknowledgement required, persisted.
                page.locator("details.overview-more", has_text="Import stress-relaxation runs").evaluate("d => d.open = true")   # CL-67: collapsed on Overview
                page.get_by_label("Relaxation files").set_input_files(str(unitless))
                page.get_by_role("button", name="Inspect files").click()
                note = page.get_by_role("note").filter(has_text="Assumed units")
                expect(note).to_contain_text("Time in s, Modulus in MPa")
                save = page.get_by_role("button", name="Save ready files")
                expect(save).to_be_disabled()
                ack = page.get_by_label("I confirm the assumed units above", exact=False)
                ack.check()
                expect(save).to_be_enabled()
                if shots:
                    note.scroll_into_view_if_needed()
                    page.screenshot(path=str(shots / "assumed-units-acknowledgement-1366x768.png"))
                save.click()
                page.wait_for_function("() => !document.querySelector('.import-warnings input:not([disabled])')", timeout=10000)
                (exp,) = c.get(f"/api/samples/{sid}/experiments").json()
                rec = exp["metadata"]["unit_assumptions"]
                assert rec["acknowledged"] is True and list(rec["assumed_units"].values()) == [{"Time": "s", "Modulus": "MPa"}], rec

                # --- D-5: earlier-version rheology record shows a notice; current one does not.
                page.get_by_role("button", name="DMA · DSC · Rheology · Tensile", exact=True).click()
                page.get_by_role("combobox", name="Specimen", exact=True).select_option(spec)

                def open_analysis(n):
                    summary = page.locator("summary", has_text="Measurements and specimen").first
                    buttons = page.locator(".run-list > button.profile-measurement", has_text="frequency_sweep")
                    if not buttons.first.is_visible() and summary.is_visible():
                        summary.click()
                    buttons.nth(n).click()
                    page.wait_for_timeout(300)
                    page.locator(".profile-analysis-row button").first.click()

                open_analysis(0)
                notice = page.get_by_role("note", name="Record provenance")
                expect(notice).to_contain_text("did not require an explicit unit choice")
                expect(notice).to_contain_text("excluded from automatic aggregation")
                expect(page.get_by_role("button", name="Export provenance JSON")).to_be_enabled()   # non-blocking
                if shots:
                    notice.scroll_into_view_if_needed()
                    page.screenshot(path=str(shots / "earlier-version-notice-1366x768.png"))
                page.set_viewport_size({"width": 390, "height": 844})
                page.wait_for_timeout(200)
                assert page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth") <= 0
                page.set_viewport_size({"width": 1366, "height": 768})
                open_analysis(1)
                expect(page.get_by_role("note", name="Record provenance")).to_have_count(0)
                browser.close()
        finally:
            proc.terminate(); proc.wait(10)
    print("PASS CL-62B browser: assumed units named and acknowledged before saving (persisted), earlier-version "
          "rheology record shows a non-blocking provenance notice, current record shows none, no overflow at 390 px")


if __name__ == "__main__":
    main()
