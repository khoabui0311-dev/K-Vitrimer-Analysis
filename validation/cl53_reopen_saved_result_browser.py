"""CL-53 browser check: reopening a DMA measurement shows its most recent saved result (U-2, U-3).

Synthetic data in a temporary library. Requires a built UI (vitrifit2/web/dist).
Set CHROMIUM_EXECUTABLE if the browser is not on the default Playwright path.
Set CL53_SCREENSHOTS to a directory to save the reopened view at 1366x768.
"""
import math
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
COLS = {"temperature_c": "T", "storage_modulus": "Ep", "loss_modulus": "Epp"}


def seed(data_dir):
    os.environ["VITRIFIT2_DATA_DIR"] = str(data_dir)
    sys.path.insert(0, str(ROOT))
    from fastapi.testclient import TestClient
    from vitrifit2.api import app
    c = TestClient(app)
    pid = c.post("/api/projects", json={"name": "CL-53 QA"}).json()["id"]
    sid = c.post(f"/api/projects/{pid}/samples", json={"name": "Batch A"}).json()["id"]
    spec = c.post(f"/api/v2/samples/{sid}/specimens", json={"label": "A-1"}).json()["id"]
    m = c.post(f"/api/v2/specimens/{spec}/measurements", json={"technique": "DMA", "method": "temperature_ramp",
                                                              "conditions": {}}).json()["id"]
    rows = ["T,Ep,Epp"] + [f"{t},{5 + 2000 / (1 + math.exp((t - 60) / 8))},{100 + 400 * math.exp(-((t - 65) / 10) ** 2)}"
                           for t in range(0, 141)]
    fid = c.post(f"/api/v2/measurements/{m}/thermal/workspace/files",
                 files={"file": ("dma.csv", "\n".join(rows).encode(), "text/csv")}).json()["file_id"]
    base = f"/api/v2/measurements/{m}/thermal/workspace/analyses"
    for label, end in (("older window", 100), ("newest window", 140)):
        r = c.post(base, json={"file_id": fid, "columns": COLS, "reversal_threshold_c": 5, "modulus_unit": "MPa",
                               "window": {"row_start": 0, "row_end": end, "direction": "heating"}, "label": label})
        assert r.status_code in (200, 201), r.text
    return pid, sid, spec


def main():
    from playwright.sync_api import sync_playwright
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
                page.get_by_role("button", name="DMA · temperature_ramp", exact=False).first.click()
                ws = page.get_by_role("region", name="Thermal analysis workspace")
                # No clicks: the newest saved result is shown on reopen.
                ws.get_by_role("heading", name="Saved analysis").wait_for(timeout=10000)
                ws.get_by_text("physical rows 2–142", exact=False).first.wait_for(timeout=5000)
                steps = ws.get_by_role("list", name="Analysis progress")
                current = [t.strip() for t in steps.locator("li.current").all_inner_texts()]
                assert current == ["4 Review & export"], current
                # Import remains available and an older record can still be chosen explicitly.
                assert ws.get_by_label("CSV file / Excel workbook").count() == 1
                ws.locator("summary", has_text="saved workspace records").click()
                ws.get_by_role("button", name="older window", exact=False).click()
                ws.get_by_text("physical rows 2–102", exact=False).first.wait_for(timeout=5000)
                if os.environ.get("CL53_SCREENSHOTS"):
                    out = Path(os.environ["CL53_SCREENSHOTS"]); out.mkdir(parents=True, exist_ok=True)
                    page.reload()
                    page.get_by_role("button", name="Research Workspace", exact=True).click()
                    page.get_by_role("combobox", name="Project", exact=True).select_option(pid)
                    choose_sample(page, sample_id=sid)
                    page.get_by_role("button", name="DMA · DSC · Rheology · Tensile", exact=True).click()
                    page.get_by_role("combobox", name="Specimen", exact=True).select_option(spec)
                    page.get_by_role("button", name="DMA · temperature_ramp", exact=False).first.click()
                    ws.get_by_role("heading", name="Saved analysis").wait_for(timeout=10000)
                    page.wait_for_timeout(800)
                    page.screenshot(path=str(out / "reopen-dma-1366x768.png"))
                browser.close()
        finally:
            proc.terminate(); proc.wait(10)
    print("PASS CL-53 reopen: newest saved result shown without clicks, stepper at Review & export, "
          "import and older records still available")


if __name__ == "__main__":
    main()
