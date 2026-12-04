"""CL-62A browser check: audited material and batch metadata corrections in the Data Explorer.

Covers the required reason, unchanged-form refusal, corrected names in the tree, breadcrumb and an
open formulation page, the visible audit history with the original values, a stale-revision
refusal, persistence after reload, unchanged IDs/links, and a narrow window.
Synthetic data in a temporary library. Requires a built UI (vitrifit2/web/dist).
Set CHROMIUM_EXECUTABLE if Chromium is not on the default Playwright path.
Set CL62A_SCREENSHOTS to a directory to save screenshots.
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
BASE = "http://127.0.0.1:8000"


def seed(data_dir):
    os.environ["VITRIFIT2_DATA_DIR"] = str(data_dir)
    sys.path.insert(0, str(ROOT))
    from fastapi.testclient import TestClient
    from vitrifit2.api import app
    c = TestClient(app)
    pid = c.post("/api/projects", json={"name": "CL-62A QA"}).json()["id"]
    sid = c.post(f"/api/projects/{pid}/samples", json={"name": "Bar 1"}).json()["id"]
    mid = c.post(f"/api/v2/projects/{pid}/materials", json={"name": "System A", "description": "epoxy"}).json()["id"]
    bid = c.post(f"/api/v2/materials/{mid}/batches", json={"label": "A-1", "synthesis_date": "2026-03-02", "notes": "cured 4 h"}).json()["id"]
    c.post(f"/api/v2/samples/{sid}/batch-link", json={"batch_id": bid})
    c.post(f"/api/v2/batches/{bid}/formulations", json={"kind": "theoretical", "components": [
        {"name": "DGEBA", "role": "monomer", "amount": 10, "unit": "g"}]})
    return c, pid, sid, mid, bid


def main():
    from playwright.sync_api import expect, sync_playwright
    shots = Path(os.environ["CL62A_SCREENSHOTS"]) if os.environ.get("CL62A_SCREENSHOTS") else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        c, pid, sid, mid, bid = seed(Path(tmp) / "ws")
        link_before = c.get(f"/api/v2/samples/{sid}/batch-link").json()
        formulation_before = c.get(f"/api/v2/batches/{bid}/formulations").json()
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

                def open_tree():
                    page.goto(BASE)
                    page.get_by_role("button", name="Research Workspace", exact=True).click()
                    page.get_by_role("combobox", name="Project", exact=True).select_option(pid)
                    tree = page.get_by_role("navigation", name="Materials and synthesis batches")
                    return tree

                tree = open_tree()
                tree.locator("summary", has_text="System A").first.click()
                tree.locator("summary", has_text="A-1").first.click()
                # Open the formulation page so a correction must refresh its header.
                open_explorer_details(page)
                tree.get_by_role("button", name="Open formulation for System A A-1").click()
                expect(page.get_by_role("heading", name="System A › A-1")).to_be_visible()
                tree.get_by_role("button", name="Bar 1", exact=True).click()
                crumb = page.get_by_label("Research context").locator(".studio-breadcrumb")
                expect(crumb).to_have_text("CL-62A QA / System A / A-1 / Bar 1")

                # --- Material: reason required, unchanged form cannot be saved.
                open_explorer_details(page)
                tree.get_by_role("button", name="Correct details of System A").click()
                form = tree.get_by_role("group", name="Correct System A")
                save = form.get_by_role("button", name="Save correction")
                expect(form.get_by_label("Material name")).to_have_value("System A")
                expect(save).to_be_disabled()
                expect(form).to_contain_text("Change at least one field.")
                form.get_by_label("Material name").fill("")
                expect(form).to_contain_text("Material name cannot be empty.")
                form.get_by_label("Material name").fill("System A (DGEBA/GA)")
                expect(save).to_be_disabled()                                   # no reason yet
                form.get_by_label("Reason for correction (required)").fill("naming convention agreed with group")
                expect(save).to_be_enabled()
                if shots:
                    page.screenshot(path=str(shots / "material-correction-form-1366x768.png"))
                save.click()
                expect(tree.get_by_role("status")).to_have_text("System A corrected (revision 1).")
                expect(tree.locator("summary", has_text="System A (DGEBA/GA)").first).to_be_visible()
                expect(crumb).to_have_text("CL-62A QA / System A (DGEBA/GA) / A-1 / Bar 1")
                expect(page.get_by_role("heading", name="System A (DGEBA/GA) › A-1")).to_be_visible()

                # --- Batch: date and label correction; history shows original values and reasons.
                open_explorer_details(page)
                tree.get_by_role("button", name="Correct details of A-1").click()
                bform = tree.get_by_role("group", name="Correct A-1")
                bform.get_by_label("Batch label").fill("A-1b")
                bform.get_by_label("Synthesis date (empty = not recorded)").fill("2026-03-03")
                bform.get_by_label("Reason for correction (required)").fill("label and date checked against notebook p. 41")
                bform.get_by_role("button", name="Save correction").click()
                expect(tree.get_by_role("status")).to_have_text("A-1 corrected (revision 1).")
                expect(tree).to_contain_text("Synthesised 2026-03-03")
                expect(crumb).to_have_text("CL-62A QA / System A (DGEBA/GA) / A-1b / Bar 1")
                expect(page.get_by_role("heading", name="System A (DGEBA/GA) › A-1b")).to_be_visible()
                open_explorer_details(page)
                history = tree.locator(".mb-history").filter(has=page.locator("summary", has_text="Corrected · 1 revision"))
                expect(history).to_have_count(2)
                for h in range(2):
                    history.nth(h).locator("summary").click()
                hist = tree.get_by_role("list", name="A-1b correction history")
                expect(hist).to_contain_text("label: A-1 → A-1b")
                expect(hist).to_contain_text("synthesis date: 2026-03-02 → 2026-03-03")
                expect(hist).to_contain_text("Reason: label and date checked against notebook p. 41")
                expect(hist).to_contain_text("Original")
                mhist = tree.get_by_role("list", name="System A (DGEBA/GA) correction history")
                expect(mhist).to_contain_text("name: System A → System A (DGEBA/GA)")
                if shots:
                    hist.scroll_into_view_if_needed()
                    page.screenshot(path=str(shots / "batch-correction-history-1366x768.png"))

                # --- Stale revision: another client corrected the batch meanwhile.
                open_explorer_details(page)
                tree.get_by_role("button", name="Correct details of A-1b").click()
                bform = tree.get_by_role("group", name="Correct A-1b")
                bform.get_by_label("Batch notes").fill("cured 4 h at 150 °C")
                bform.get_by_label("Reason for correction (required)").fill("temperature added")
                assert c.post(f"/api/v2/batches/{bid}/corrections", json={"expected_revision": 1, "notes": "other window",
                                                                          "reason": "parallel edit"}).status_code == 201
                bform.get_by_role("button", name="Save correction").click()
                expect(tree.get_by_role("alert")).to_contain_text("corrected meanwhile")
                bform.get_by_role("button", name="Cancel").click()

                # --- Persistence after reload; ids, link and formulation unchanged.
                tree = open_tree()
                tree.locator("summary", has_text="System A (DGEBA/GA)").first.click()
                tree.locator("summary", has_text="A-1b").first.click()
                open_explorer_details(page)   # CL-67: details and history are collapsed by default
                expect(tree.locator("summary", has_text="Corrected · 2 revisions")).to_be_visible()
                expect(tree).to_contain_text("other window")
                assert c.get(f"/api/v2/samples/{sid}/batch-link").json() == link_before
                assert c.get(f"/api/v2/batches/{bid}/formulations").json() == formulation_before
                h = c.get(f"/api/v2/batches/{bid}/history").json()
                assert h["original"]["label"] == "A-1" and [r["reason"] for r in h["corrections"]] == [
                    "label and date checked against notebook p. 41", "parallel edit"]

                # --- Narrow window: the correction form fits without page overflow.
                page.set_viewport_size({"width": 390, "height": 844})
                open_explorer_details(page)
                tree.get_by_role("button", name="Correct details of A-1b").click()
                page.wait_for_timeout(150)
                assert page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth") <= 0
                expect(tree.get_by_role("group", name="Correct A-1b").get_by_label("Batch notes")).to_be_visible()
                browser.close()
        finally:
            proc.terminate(); proc.wait(10)
    print("PASS CL-62A browser: reason required, unchanged form refused, corrected names in tree/breadcrumb/formulation "
          "header, audit history with original values and reasons, stale revision refused, persisted after reload, "
          "ids/links/formulations unchanged, narrow window")


if __name__ == "__main__":
    main()
