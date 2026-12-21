"""CL-59 browser check: Material › Batch › Sample tree in the Data Explorer.

Covers creation (materials, batches with date and notes, empty batches), navigation, explicit
assignment and reassignment, legacy samples, the existing specimen workflow and narrow windows.
Synthetic data in a temporary library. Requires a built UI (vitrifit2/web/dist).
Set CHROMIUM_EXECUTABLE if Chromium is not on the default Playwright path.
Set CL59_SCREENSHOTS to a directory to save screenshots.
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
LONG = "Long material name " + "x" * 90


def seed(data_dir):
    os.environ["VITRIFIT2_DATA_DIR"] = str(data_dir)
    sys.path.insert(0, str(ROOT))
    from fastapi.testclient import TestClient
    from vitrifit2.api import app
    c = TestClient(app)
    pid = c.post("/api/projects", json={"name": "CL-59 QA"}).json()["id"]
    s1 = c.post(f"/api/projects/{pid}/samples", json={"name": "Legacy 1"}).json()["id"]
    s2 = c.post(f"/api/projects/{pid}/samples", json={"name": "Legacy 2"}).json()["id"]
    spec = c.post(f"/api/v2/samples/{s1}/specimens", json={"label": "L1-bar"}).json()["id"]
    c.post(f"/api/v2/specimens/{spec}/measurements", json={"technique": "DMA", "method": "temperature_ramp", "conditions": {}})
    return c, pid, s1, s2, spec


def main():
    from playwright.sync_api import expect, sync_playwright
    shots = Path(os.environ["CL59_SCREENSHOTS"]) if os.environ.get("CL59_SCREENSHOTS") else None
    with tempfile.TemporaryDirectory() as tmp:
        c, pid, s1, s2, spec = seed(Path(tmp) / "ws")
        profile_before = c.get(f"/api/v2/samples/{s1}/profile").json()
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
                tree = page.get_by_role("navigation", name="Materials and synthesis batches")
                crumb = page.get_by_label("Research context").locator(".studio-breadcrumb")
                ctx = page.get_by_label("Research context")
                summary = lambda text: tree.locator("summary", has_text=text).first
                status = lambda: tree.get_by_role("status")

                # Legacy samples: listed as unassigned before any material exists.
                expect(tree).to_contain_text("No materials yet")
                summary("Unassigned (legacy sample)").click()
                expect(tree.get_by_role("button", name="Legacy 1", exact=True)).to_be_visible()
                expect(tree.get_by_role("button", name="Legacy 2", exact=True)).to_be_visible()

                # Create materials and batches (date, notes, an empty batch).
                def material(name, description=""):
                    tree.get_by_role("button", name="+ Add material").click()
                    tree.get_by_label("Material name").fill(name)
                    tree.get_by_label("Description").fill(description)
                    tree.get_by_role("button", name="Create material").click()
                    expect(status()).to_have_text("Material created.")

                def batch(material_name, label, date="", notes=""):
                    tree.get_by_role("button", name=f"+ Add batch to {material_name}").click()
                    tree.get_by_label("Batch label").fill(label)
                    if date:
                        tree.get_by_label("Synthesis date").fill(date)
                    tree.get_by_label("Batch notes").fill(notes)
                    tree.get_by_role("button", name="Create batch").click()
                    expect(status()).to_have_text("Synthesis batch created.")

                material("System A", "epoxy-anhydride vitrimer")
                expect(tree.get_by_role("button", name="Create material")).to_have_count(0)
                batch("System A", "A-1", "2026-03-02", "cured 4 h at 150 °C")
                batch("System A", "A-2")
                material("System B")
                batch("System B", "B-1")
                expect(summary("System A")).to_contain_text("2 batches")
                expect(tree).to_contain_text("Synthesised 2026-03-02")
                expect(tree).to_contain_text("cured 4 h at 150 °C")
                expect(summary("A-2")).to_contain_text("0")
                expect(tree).to_contain_text("Synthesised date not recorded")
                expect(tree.get_by_text("No samples assigned.").first).to_be_visible()   # empty batch kept

                # Navigation: selecting a legacy sample from the tree drives the existing Sample selector.
                tree.get_by_role("button", name="Legacy 1", exact=True).click()
                expect(page.locator(f'button.mb-sample[data-sample-id="{s1}"]')).to_have_attribute("aria-current", "true")
                expect(crumb).to_have_text("CL-59 QA / Legacy 1")
                expect(ctx).to_contain_text("Unassigned (legacy sample)")
                open_explorer_details(page)   # CL-67: batch assignment is collapsed by default
                expect(tree.get_by_role("button", name="Assign sample")).to_be_disabled()   # no change chosen yet

                # Explicit assignment.
                open_explorer_details(page)
                tree.get_by_label("Assign to batch").select_option(label="System A › A-1")
                tree.get_by_role("button", name="Assign sample").click()
                expect(status()).to_have_text("Sample assigned (revision 1).")
                expect(summary("A-1")).to_contain_text("1")
                expect(tree.get_by_role("button", name="Legacy 1", exact=True)).to_have_attribute("aria-current", "true")
                expect(crumb).to_have_text("CL-59 QA / System A / A-1 / Legacy 1")
                expect(ctx).not_to_contain_text("Unassigned")
                if shots:
                    shots.mkdir(parents=True, exist_ok=True)
                    page.evaluate("() => { window.scrollTo(0, 0); document.getElementById('data-explorer').scrollTop = 0; }")
                    page.screenshot(path=str(shots / "material-batch-tree-1366x768.png"))

                # Reassignment with a reason appends a revision; the old batch becomes empty again.
                open_explorer_details(page)
                tree.get_by_label("Assign to batch").select_option(label="System B › B-1")
                tree.get_by_label("Reason (optional)").fill("label mix-up corrected")
                tree.get_by_role("button", name="Reassign sample").click()
                expect(status()).to_have_text("Sample assigned (revision 2).")
                expect(crumb).to_have_text("CL-59 QA / System B / B-1 / Legacy 1")
                expect(summary("A-1")).to_contain_text("0")
                expect(tree).to_contain_text("2 recorded changes")
                history = c.get(f"/api/v2/samples/{s1}/batch-link").json()["history"]
                assert [h["revision"] for h in history] == [1, 2] and history[1]["note"] == "label mix-up corrected"

                # The other legacy sample remains accessible and unassigned.
                summary("Unassigned (legacy sample)").scroll_into_view_if_needed()
                tree.get_by_role("button", name="Legacy 2", exact=True).click()
                expect(crumb).to_have_text("CL-59 QA / Legacy 2")
                expect(ctx).to_contain_text("Unassigned (legacy sample)")
                expect(tree).to_contain_text("Selected sample batch: Unassigned")

                # Existing specimen and measurement workflow is unchanged for an assigned sample.
                tree.get_by_role("button", name="Legacy 1", exact=True).click()
                page.get_by_role("button", name="DMA · DSC · Rheology · Tensile", exact=True).click()
                page.get_by_role("combobox", name="Specimen", exact=True).select_option(spec)
                expect(page.get_by_role("button", name="DMA · temperature_ramp", exact=False).first).to_be_visible()
                expect(crumb).to_have_text("CL-59 QA / System B / B-1 / Legacy 1")

                # Keyboard: a material can be collapsed and expanded from its summary.
                summary("System A").focus(); page.keyboard.press("Enter")
                expect(tree.get_by_role("button", name="+ Add batch to System A")).to_be_hidden()
                page.keyboard.press("Enter")
                expect(tree.get_by_role("button", name="+ Add batch to System A")).to_be_visible()

                # Long names are truncated inside the sidebar, never widening it.
                material(LONG)
                name_box = summary(LONG).locator(".mb-name")
                assert name_box.evaluate("e => e.scrollWidth > e.clientWidth"), "long name not truncated"

                # Narrow windows: no horizontal page overflow and the tree stays usable.
                for width, height in ((1100, 700), (1024, 700), (900, 700), (760, 700), (390, 844)):
                    page.set_viewport_size({"width": width, "height": height})
                    page.wait_for_timeout(150)
                    overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
                    assert overflow <= 0, (width, overflow)
                    box = tree.bounding_box()
                    assert box and box["x"] >= 0 and box["x"] + box["width"] <= width + 0.5, (width, box)
                    expect(tree.get_by_role("button", name="Legacy 1", exact=True)).to_be_visible()
                    if shots and width == 390:
                        tree.scroll_into_view_if_needed()
                        page.screenshot(path=str(shots / "material-batch-tree-390x844.png"))
                browser.close()
            assert c.get(f"/api/v2/samples/{s1}/profile").json() == profile_before
        finally:
            proc.terminate(); proc.wait(10)
    print("PASS CL-59 browser: materials and batches created (date, notes, empty batch), tree navigation drives the "
          "Sample selector, explicit assignment and reassignment with history, legacy samples accessible, "
          "research context breadcrumb, specimen workflow unchanged, keyboard toggle, no overflow at 5 widths")


if __name__ == "__main__":
    main()
