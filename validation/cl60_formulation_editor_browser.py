"""CL-60 browser check: theoretical and actual synthesis formulation editor.

Covers separate tabs, row add/remove, validation messages, actual entered without copying,
unsaved-change protection (tabs, navigation, window close), corrections as new revisions,
stale-revision conflicts, persistence after restarting the server and reopening, and narrow windows.
Synthetic data in a temporary library. Requires a built UI (vitrifit2/web/dist).
Set CHROMIUM_EXECUTABLE if Chromium is not on the default Playwright path.
Set CL60_SCREENSHOTS to a directory to save screenshots.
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
    pid = c.post("/api/projects", json={"name": "CL-60 QA"}).json()["id"]
    c.post(f"/api/projects/{pid}/samples", json={"name": "Sample 1"})
    mid = c.post(f"/api/v2/projects/{pid}/materials", json={"name": "System A"}).json()["id"]
    a1 = c.post(f"/api/v2/materials/{mid}/batches", json={"label": "A-1", "synthesis_date": "2026-03-02"}).json()["id"]
    a2 = c.post(f"/api/v2/materials/{mid}/batches", json={"label": "A-2"}).json()["id"]
    return c, pid, a1, a2


def serve(data_dir):
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", 8000))
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--host", "127.0.0.1", "--port", "8000"],
                            cwd=ROOT, env={**os.environ, "VITRIFIT2_DATA_DIR": str(data_dir)},
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(120):
        try:
            urlopen(BASE, timeout=1).close(); return proc
        except OSError:
            time.sleep(.25)
    raise RuntimeError("server did not start")


def main():
    from playwright.sync_api import expect, sync_playwright
    shots = Path(os.environ["CL60_SCREENSHOTS"]) if os.environ.get("CL60_SCREENSHOTS") else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp) / "ws"
        c, pid, a1, a2 = seed(ws)
        history = lambda bid, kind: c.get(f"/api/v2/batches/{bid}/formulations").json()[kind]["history"]
        proc = serve(ws)
        try:
            with sync_playwright() as p:
                opts = {"args": ["--no-sandbox"]}
                if os.environ.get("CHROMIUM_EXECUTABLE"):
                    opts["executable_path"] = os.environ["CHROMIUM_EXECUTABLE"]
                browser = p.chromium.launch(**opts)
                page = browser.new_page(viewport={"width": 1366, "height": 768})
                dialogs = []
                answer = {"accept": False}

                def on_dialog(d):
                    dialogs.append((d.type, d.message))
                    d.accept() if answer["accept"] else d.dismiss()
                page.on("dialog", on_dialog)

                def open_batch(label):
                    page.goto(BASE)
                    page.get_by_role("button", name="Research Workspace", exact=True).click()
                    page.get_by_role("combobox", name="Project", exact=True).select_option(pid)
                    tree = page.get_by_role("navigation", name="Materials and synthesis batches")
                    tree.locator("summary", has_text="System A").first.click()
                    tree.locator("summary", has_text=label).first.click()
                    open_explorer_details(page)
                    tree.get_by_role("button", name=f"Open formulation for System A {label}").click()
                    expect(page.get_by_role("heading", level=1, name="Synthesis formulation")).to_be_visible()
                    expect(page.get_by_role("heading", name=f"System A › {label}")).to_be_visible()
                    expect(page.get_by_text("Record planned and as-made synthesis quantities", exact=False)).to_be_visible()

                tab = lambda name: page.get_by_role("tab", name=name)
                cell = lambda row, field: page.get_by_label(f"Row {row} {field}", exact=True)
                status = lambda: page.locator("#formulation-panel").get_by_role("status").filter(has_text="Saved")
                alert = lambda: page.locator("#formulation-panel").get_by_role("alert")

                def fill(row, name, role, amount, unit, basis=None):
                    cell(row, "chemical name").fill(name)
                    cell(row, "role").select_option(role)
                    cell(row, "quantity").fill(amount)
                    cell(row, "unit").select_option(unit)
                    if basis is not None:
                        cell(row, "calculation basis").fill(basis)

                # --- Theoretical: add/remove rows, validation, save.
                open_batch("A-1")
                expect(tab("Theoretical formulation")).to_have_attribute("aria-selected", "true")
                expect(page.get_by_text("No theoretical formulation recorded yet.")).to_be_visible()
                page.get_by_role("button", name="Enter theoretical formulation").click()
                fill(1, "DGEBA", "monomer", "10", "g")
                expect(cell(1, "calculation basis")).to_be_disabled()           # basis not applicable to g
                page.get_by_role("button", name="+ Add component").click()
                fill(2, "Glutaric anhydride", "hardener", "0.9", "eq")
                page.get_by_role("button", name="+ Add component").click()
                cell(3, "chemical name").fill("row to remove")
                page.get_by_role("button", name="Remove row 3").click()
                expect(cell(3, "chemical name")).to_have_count(0)
                page.get_by_role("button", name="Save theoretical revision 1").click()
                expect(alert()).to_contain_text("Not saved")
                expect(alert()).to_contain_text("Row 2 (Glutaric anhydride): eq needs a calculation basis")
                assert history(a1, "theoretical") == []
                if shots:
                    page.screenshot(path=str(shots / "formulation-validation-1366x768.png"))
                cell(2, "calculation basis").fill("relative to epoxide groups")
                cell(2, "quantity").fill("-1")
                page.get_by_role("button", name="Save theoretical revision 1").click()
                expect(alert()).to_contain_text("quantity must be positive")
                cell(2, "quantity").fill("0.9")
                page.get_by_role("button", name="Save theoretical revision 1").click()
                expect(status()).to_have_text("Saved theoretical revision 1.")
                saved = page.get_by_role("table", name="Theoretical formulation revision 1")
                expect(saved).to_contain_text("Glutaric anhydride")
                expect(saved).to_contain_text("relative to epoxide groups")
                (t1,) = history(a1, "theoretical")
                assert [x["amount"] for x in t1["components"]] == [10, 0.9]

                # --- Actual: empty, never copied from theoretical.
                tab("Actual formulation").click()
                expect(page.get_by_text("theoretical values are not copied", exact=False)).to_be_visible()
                assert history(a1, "actual") == []
                page.get_by_role("button", name="Enter actual formulation").click()
                expect(page.get_by_label("Row 2 chemical name", exact=True)).to_have_count(0)
                for field in ("chemical name", "quantity"):
                    expect(cell(1, field)).to_have_value("")
                for field in ("role", "unit"):
                    expect(cell(1, field)).to_have_value("")

                # --- Unsaved-change protection: tab switch, toolbar navigation and window close are guarded.
                cell(1, "chemical name").fill("DGEBA")
                expect(page.get_by_text("Unsaved changes")).to_be_visible()
                answer["accept"] = False
                tab("Theoretical formulation").click()
                expect(tab("Actual formulation")).to_have_attribute("aria-selected", "true")
                page.get_by_role("button", name="Overview", exact=True).click()
                expect(page.get_by_role("heading", level=1, name="Synthesis formulation")).to_be_visible()
                page.get_by_role("navigation", name="Materials and synthesis batches").locator("summary", has_text="A-2").first.click()
                open_explorer_details(page)
                page.get_by_role("button", name="Open formulation for System A A-2").click()   # another batch
                expect(page.get_by_role("heading", name="System A › A-1")).to_be_visible()
                assert [t for t, _ in dialogs].count("confirm") == 3, dialogs
                # Window close/reload: headless Chromium shows no beforeunload dialog, so assert the guard
                # cancels the event while edits are unsaved (and not once they are saved, below).
                unload_blocked = "() => { const e = new Event('beforeunload', {cancelable: true}); window.dispatchEvent(e); return e.defaultPrevented; }"
                assert page.evaluate(unload_blocked) is True
                expect(cell(1, "chemical name")).to_have_value("DGEBA")               # draft kept

                fill(1, "DGEBA", "monomer", "10.03", "g")
                page.get_by_role("button", name="+ Add component").click()
                fill(2, "Glutaric anhydride", "hardener", "3.212", "g")
                page.get_by_role("button", name="Save actual revision 1").click()
                expect(status()).to_have_text("Saved actual revision 1.")
                expect(page.get_by_text("Unsaved changes")).to_have_count(0)
                assert page.evaluate(unload_blocked) is False

                # --- Correction as a new immutable revision, starting from the actual's own values.
                page.get_by_role("button", name="Correct as new revision").click()
                expect(cell(1, "quantity")).to_have_value("10.03")
                cell(1, "quantity").fill("10.30")
                page.get_by_label("Reason for correction (optional)").fill("transcription error corrected")
                page.get_by_role("button", name="Save actual revision 2").click()
                expect(status()).to_have_text("Saved actual revision 2.")
                page.get_by_role("button", name="Revision 1 ·", exact=False).click()
                expect(page.get_by_text("Earlier revision (read-only)", exact=False)).to_be_visible()
                expect(page.get_by_role("table", name="Actual formulation revision 1")).to_contain_text("10.03")
                if shots:
                    page.get_by_role("heading", name="System A › A-1").scroll_into_view_if_needed()
                    page.screenshot(path=str(shots / "formulation-actual-history-1366x768.png"))
                page.get_by_role("button", name="Show current revision").click()
                expect(page.get_by_role("table", name="Actual formulation revision 2")).to_contain_text("10.3")
                hist = history(a1, "actual")
                assert [(h["revision"], h["components"][0]["amount"]) for h in hist] == [(1, 10.03), (2, 10.3)]
                assert hist[1]["parent_id"] == hist[0]["formulation_id"] and hist[1]["note"] == "transcription error corrected"
                assert len(history(a1, "theoretical")) == 1                      # theoretical untouched

                # --- A stale correction is refused with a clear message; nothing is overwritten.
                page.get_by_role("button", name="Correct as new revision").click()
                cell(1, "quantity").fill("10.31")
                c.post(f"/api/v2/batches/{a1}/formulations", json={"kind": "actual", "components": hist[1]["components"],
                                                                   "parent_id": hist[1]["formulation_id"], "note": "other window"})
                page.get_by_role("button", name="Save actual revision 3").click()
                expect(alert()).to_contain_text("A newer actual revision exists")
                assert [h["note"] for h in history(a1, "actual")] == ["", "transcription error corrected", "other window"]
                answer["accept"] = True
                page.get_by_role("button", name="Cancel").click()
                expect(page.get_by_role("button", name="Correct as new revision")).to_be_visible()
                page.close()

                # --- Persistence after restarting the server and reopening the app.
                proc.terminate(); proc.wait(10)
                proc = serve(ws)
                page = browser.new_page(viewport={"width": 1366, "height": 768})
                page.on("dialog", on_dialog)
                open_batch("A-1")
                expect(page.get_by_role("table", name="Theoretical formulation revision 1")).to_contain_text("Glutaric anhydride")
                expect(tab("Actual formulation")).to_contain_text("3")
                tab("Actual formulation").click()
                expect(page.get_by_role("table", name="Actual formulation revision 3")).to_be_visible()
                expect(page.locator(".formulation-history li")).to_have_count(3)
                if shots:
                    page.screenshot(path=str(shots / "formulation-reopened-1366x768.png"))

                # --- Another batch is independent (and empty).
                open_explorer_details(page)
                a2_button = page.get_by_role("button", name="Open formulation for System A A-2")
                if not a2_button.is_visible():
                    page.get_by_role("navigation", name="Materials and synthesis batches").locator("summary", has_text="A-2").first.click()
                a2_button.click()
                expect(page.get_by_role("heading", name="System A › A-2")).to_be_visible()
                expect(page.get_by_text("No theoretical formulation recorded yet.")).to_be_visible()

                # --- Narrow windows: no page overflow; the component table scrolls inside its own box.
                page.get_by_role("button", name="Enter theoretical formulation").click()
                for width, height in ((1024, 700), (760, 700), (390, 844)):
                    page.set_viewport_size({"width": width, "height": height})
                    page.wait_for_timeout(150)
                    overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
                    assert overflow <= 0, (width, overflow)
                    for name in ("Theoretical formulation", "Actual formulation"):
                        box = tab(name).bounding_box()
                        assert box and box["x"] >= 0 and box["x"] + box["width"] <= width + 0.5, (width, name, box)
                    cell(1, "chemical name").scroll_into_view_if_needed()
                    expect(cell(1, "chemical name")).to_be_visible()
                    if shots and width == 390:
                        page.screenshot(path=str(shots / "formulation-editor-390x844.png"))
                browser.close()
            assert history(a2, "actual") == [] and history(a2, "theoretical") == []
        finally:
            proc.terminate(); proc.wait(10)
    print("PASS CL-60 browser: separate tabs, add/remove rows, validation messages, actual entered blank (never copied), "
          "unsaved-change guards (tab, navigation, batch, beforeunload), correction revisions with history, stale "
          "revision refused, persistence after server restart and reopen, batch isolation, narrow windows")


if __name__ == "__main__":
    main()
