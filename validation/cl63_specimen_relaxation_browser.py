"""CL-63 browser check: specimen-scoped stress relaxation (CL-51 G6, WG-3).

A relaxation run starts unassigned; nothing is pre-selected; linking two curves to one specimen
needs an explicit confirmation; the specimen, sample and batch context appears in Relaxation
source; the link history is shown; the specimen lists its relaxation curves in Sample Profile;
links persist after reload; no overflow at 390 px.
Synthetic data in a temporary library. Requires a built UI (vitrifit2/web/dist).
Set CHROMIUM_EXECUTABLE if Chromium is not on the default Playwright path.
Set CL63_SCREENSHOTS to a directory to save screenshots.
"""
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

import numpy as np
from validation.workspace_nav import choose_sample, open_explorer_details  # CL-67: the tree is the one navigator

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8000"


def csv(temps):
    cols, data = [], []
    for tc in temps:
        tau = float(np.exp(-20 + 12000 / (tc + 273.15)))
        t = np.geomspace(tau / 100, tau * 20, 30)
        cols += [f"Temp_{tc}C", f"Time_{tc}C", f"Modulus_{tc}C"]
        data.append([(tc, float(x), float(2 * np.exp(-x / tau))) for x in t])
    return (",".join(cols) + "\n" + "\n".join(",".join(repr(v) for tr in row for v in tr) for row in zip(*data)) + "\n").encode()


def seed(data_dir):
    os.environ["VITRIFIT2_DATA_DIR"] = str(data_dir)
    sys.path.insert(0, str(ROOT))
    from fastapi.testclient import TestClient
    from vitrifit2.api import app
    c = TestClient(app)
    pid = c.post("/api/projects", json={"name": "CL-63 QA"}).json()["id"]
    sid = c.post(f"/api/projects/{pid}/samples", json={"name": "A-1 bars"}).json()["id"]
    mid = c.post(f"/api/v2/projects/{pid}/materials", json={"name": "System A"}).json()["id"]
    bid = c.post(f"/api/v2/materials/{mid}/batches", json={"label": "A-1"}).json()["id"]
    c.post(f"/api/v2/samples/{sid}/batch-link", json={"batch_id": bid})
    specs = {l: c.post(f"/api/v2/samples/{sid}/specimens", json={"label": l}).json()["id"] for l in ("bar-1", "bar-2")}
    # The file is deliberately named after bar-2: the link must still be chosen by the user.
    eid = c.post(f"/api/samples/{sid}/experiments", files={"file": ("bar-2_relaxation.csv", csv((120, 140)), "text/csv")},
                 data={"metadata": '{"review_warnings_acknowledged": true}'}).json()["experiment_id"]
    return c, pid, sid, specs, eid


def main():
    from playwright.sync_api import expect, sync_playwright
    shots = Path(os.environ["CL63_SCREENSHOTS"]) if os.environ.get("CL63_SCREENSHOTS") else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        c, pid, sid, specs, eid = seed(Path(tmp) / "ws")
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

                def open_source():
                    page.goto(BASE)
                    page.get_by_role("button", name="Research Workspace", exact=True).click()
                    page.get_by_role("combobox", name="Project", exact=True).select_option(pid)
                    choose_sample(page, sample_id=sid)
                    page.get_by_role("button", name="Prepare relaxation curves", exact=True).click()
                    page.get_by_role("combobox", name="Relaxation run").select_option(eid)
                    curve = page.get_by_role("combobox", name="Curve")
                    expect(curve.locator("option")).to_have_count(3)
                    curve.select_option(index=1)
                    return page.get_by_role("region", name="Relaxation source")

                source = open_source()
                ctx = source.get_by_label("Relaxation context")
                expect(ctx).to_contain_text("Specimen: Unassigned (sample-level relaxation)")
                expect(ctx).to_contain_text("Sample: A-1 bars")
                expect(ctx).to_contain_text("Batch: System A › A-1")

                source.locator("summary", has_text="Link curves to a specimen").click()
                spec_select = source.get_by_role("combobox", name="Link to specimen")
                assert spec_select.input_value() == ""                       # nothing inferred from the file name
                save = source.get_by_role("button", name="Save specimen link")
                expect(save).to_be_disabled()
                spec_select.select_option(label="bar-1")
                boxes = source.locator(".relaxation-curve input")
                expect(boxes.nth(0)).to_be_checked()                          # only the open curve is preselected
                expect(boxes.nth(1)).not_to_be_checked()
                boxes.nth(1).check()
                confirm = source.get_by_label("I confirm these 2 relaxation curves were all measured on the one specimen bar-1")
                expect(confirm).to_be_visible()
                expect(save).to_be_disabled()
                confirm.check()
                source.get_by_label("Note (optional)").fill("both temperatures on bar-1")
                expect(save).to_be_enabled()
                if shots:
                    source.scroll_into_view_if_needed()
                    page.screenshot(path=str(shots / "link-two-curves-confirmation-1366x768.png"))
                save.click()
                expect(source.get_by_role("status")).to_have_text("2 curves linked to specimen bar-1.")
                expect(ctx).to_contain_text("Specimen: bar-1")
                source.locator("summary", has_text="Link history").click()
                hist = source.get_by_role("list", name="Specimen link history")
                expect(hist.locator("li")).to_have_count(2)
                expect(hist).to_contain_text("revision 1 · bar-1 · multiple curves confirmed · both temperatures on bar-1")

                # Reload: links persist; Sample Profile lists the specimen's relaxation curves.
                source = open_source()
                expect(source.get_by_label("Relaxation context")).to_contain_text("Specimen: bar-1")
                page.get_by_role("button", name="DMA · DSC · Rheology · Tensile", exact=True).click()
                page.get_by_role("combobox", name="Specimen", exact=True).select_option(specs["bar-1"])
                panel = page.get_by_label("Stress relaxation for this specimen")
                expect(panel).to_contain_text("Stress relaxation (2)")
                expect(panel).to_contain_text("bar-2_relaxation.csv · 120 °C")
                if shots:
                    panel.scroll_into_view_if_needed()
                    page.screenshot(path=str(shots / "specimen-relaxation-in-sample-profile-1366x768.png"))
                page.get_by_role("combobox", name="Specimen", exact=True).select_option(specs["bar-2"])
                expect(page.get_by_label("Stress relaxation for this specimen")).to_contain_text("Stress relaxation (0)")

                page.set_viewport_size({"width": 390, "height": 844})
                source = open_source()
                source.locator("summary", has_text="Link curves to a specimen").click()
                page.wait_for_timeout(200)
                assert page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth") <= 0
                browser.close()
        finally:
            proc.terminate(); proc.wait(10)
        links = c.get(f"/api/v2/experiments/{eid}/specimen-links").json()
        assert [cv["current"]["specimen_label"] for cv in links["curves"]] == ["bar-1", "bar-1"]
    print("PASS CL-63 browser: unassigned by default, nothing inferred from the file name, two curves on one specimen "
          "need explicit confirmation, specimen/sample/batch context, link history, specimen lists its relaxation "
          "curves in Sample Profile, persisted after reload, no overflow at 390 px")


if __name__ == "__main__":
    main()
