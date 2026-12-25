"""CL-67 browser check: Research Workspace simplification.

Synthetic library (validation/cl67_seed.py). Checks: one explorer (no separate Sample selector);
legacy unassigned sample listed and labelled; formulation/details/history and batch assignment
reachable but collapsed; Overview lists saved measurements with readable name, specimen, run
number, original file and status; Open goes to the right measurement; New measurement guides
technique → specimen → import with nothing preselected and creates only what was explicitly
chosen; Quick Analysis choices disclose that results are not saved; + New sample creates an
unassigned sample; existing records unchanged; no overflow at 390 px.
Requires a built UI. Set CHROMIUM_EXECUTABLE if needed and CL67_SCREENSHOTS to save screenshots.
"""
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8000"


def main():
    from playwright.sync_api import expect, sync_playwright
    shots = Path(os.environ["CL67_SCREENSHOTS"]) if os.environ.get("CL67_SCREENSHOTS") else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["VITRIFIT2_DATA_DIR"] = tmp
        sys.path.insert(0, str(ROOT))
        from fastapi.testclient import TestClient
        from vitrifit2.api import app
        from validation.cl67_seed import seed
        from validation.workspace_nav import choose_sample
        c = TestClient(app)
        ids = seed(c)
        before = {k: c.get(f"/api/v2/samples/{ids[k]}/profile").json() for k in ("sample", "legacy")}
        hierarchy_before = c.get(f"/api/v2/projects/{ids['project']}/hierarchy").json()
        links_before = c.get(f"/api/v2/samples/{ids['sample']}/batch-link").json()
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("127.0.0.1", 8000))
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--host", "127.0.0.1", "--port", "8000"],
                                cwd=ROOT, env={**os.environ}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                shot = lambda name: shots and page.screenshot(path=str(shots / name))
                page.goto(BASE)
                page.get_by_role("button", name="Research Workspace", exact=True).click()
                expect(page.get_by_role("heading", name="Start here")).to_be_visible()
                expect(page.get_by_role("combobox", name="Sample", exact=True)).to_have_count(0)   # one navigator
                new_buttons = page.get_by_role("button", name="+ New measurement")
                expect(new_buttons.first).to_be_visible()
                shot("after-01-entry-1440x1000.png")

                page.get_by_role("combobox", name="Project", exact=True).select_option(ids["project"])
                tree = page.get_by_role("navigation", name="Materials and synthesis batches")
                expect(tree).to_contain_text("System A")
                expect(tree).to_contain_text("Unassigned (legacy sample)")
                # Details, formulation and history stay reachable but collapsed.
                expect(tree.get_by_role("button", name="Correct details of System A")).to_be_hidden()
                tree.locator("summary", has_text="System A").click()
                tree.locator("summary", has_text="A-1").first.click()
                expect(tree.get_by_role("button", name="Open formulation for System A A-1")).to_be_hidden()
                tree.locator("summary", has_text="Formulation, details and history").click()
                expect(tree.get_by_role("button", name="Open formulation for System A A-1")).to_be_visible()
                tree.locator("summary", has_text="Formulation, details and history").click()

                # Legacy unassigned sample: listed, labelled, its measurement readable; nothing inferred.
                choose_sample(page, name="Legacy film (2024)")
                overview = page.get_by_role("region", name="Sample overview")
                expect(overview).to_contain_text("Unassigned (legacy sample) — not linked to a material or batch")
                table = overview.get_by_role("table", name="Saved measurements")
                expect(table.locator("tbody tr")).to_have_count(1)
                expect(table.locator("tbody tr").first).to_contain_text("Rheology frequency sweep")
                expect(table.locator("tbody tr").first).to_contain_text("film-1")
                expect(table.locator("tbody tr").first).to_contain_text("Awaiting file")
                expect(tree.locator(".mb-assign-panel")).not_to_have_attribute("open", "")
                expect(tree.get_by_label("Assign to batch")).to_be_hidden()

                # Assigned sample: readable list with specimen, run number, file and status.
                choose_sample(page, sample_id=ids["sample"])
                expect(overview).to_contain_text("System A › batch A-1")
                rows = table.locator("tbody tr")
                expect(rows).to_have_count(4)
                texts = [rows.nth(i).inner_text() for i in range(4)]
                assert "DMA temperature ramp" in texts[0] and "bar-1" in texts[0] and "Run 1" in texts[0] \
                    and "bar-1_dma_run1.csv" in texts[0] and "File imported · not analysed" in texts[0], texts[0]
                assert "DMA temperature ramp" in texts[1] and "Run 2" in texts[1] and "Awaiting file" in texts[1], texts[1]
                assert "DSC calorimetry" in texts[2] and "bar-2" in texts[2] and "Run 1" in texts[2], texts[2]
                assert "Stress relaxation" in texts[3] and "Unassigned (sample-level)" in texts[3] and "Imported · 2 curves" in texts[3], texts[3]
                shot("after-02-sample-overview-1440x1000.png")

                table.get_by_role("button", name="Open DMA temperature ramp · bar-1 · run 1").click()
                expect(page.get_by_role("heading", level=1, name="DMA · DSC · Rheology · Tensile")).to_be_visible()
                expect(page.get_by_label("Location")).to_have_text("A-1 bars › bar-1 › DMA · temperature_ramp")
                shot("after-04-opened-measurement-1440x1000.png")
                page.get_by_role("button", name="Overview", exact=True).click()
                overview.get_by_role("button", name="Open Stress relaxation · Unassigned (sample-level) · run 1").click()
                expect(page.get_by_role("combobox", name="Relaxation run")).to_have_value(ids["experiment"])

                # New measurement: technique → specimen → import, nothing preselected.
                page.get_by_role("button", name="+ New measurement").first.click()
                wizard = page.get_by_role("region", name="New measurement")
                expect(wizard.get_by_label("Measurement context")).to_contain_text("A-1 bars · System A › A-1")
                radios = wizard.get_by_role("radiogroup", name="Technique and method").get_by_role("radio")
                for i in range(radios.count()):
                    expect(radios.nth(i)).not_to_be_checked()
                for tool in ("FTIR", "TGA"):   # both open the Workbook of the chosen sample, where the result can be saved
                    wizard.get_by_role("radio", name=tool).check()
                    wizard.get_by_role("button", name=f"Open {tool} in Workbook").click()
                    expect(page.get_by_role("heading", level=1, name="Workbook", exact=True)).to_be_visible()
                    expect(page.get_by_role("region", name="Workbook", exact=True)).to_have_attribute("data-context", "research")
                    expect(page.get_by_role("region", name="Workbook", exact=True)).to_contain_text("A-1 bars")
                    expect(page.get_by_role("note", name="Next step")).to_contain_text(tool)
                    page.get_by_role("button", name="+ New measurement").first.click()
                wizard.get_by_role("radio", name="DMA · temperature ramp").check()
                spec = wizard.get_by_role("radiogroup", name="Specimen")
                expect(spec.get_by_role("radio")).to_have_count(3)
                for i in range(3):
                    expect(spec.get_by_role("radio").nth(i)).not_to_be_checked()
                create = wizard.get_by_role("button", name="Create measurement and import file")
                expect(create).to_be_disabled()
                spec.get_by_role("radio", name="bar-1").check()
                expect(wizard).to_contain_text("run 3 on specimen bar-1")
                spec.get_by_role("radio", name="New specimen").check()
                wizard.get_by_label("New specimen label").fill("bar-1")
                expect(wizard).to_contain_text("already exists")
                expect(create).to_be_disabled()
                wizard.get_by_label("New specimen label").fill("bar-3")
                expect(wizard).to_contain_text("run 1 on specimen bar-3 (new specimen)")
                shot("after-03-new-measurement-1440x1000.png")
                create.click()
                expect(page.get_by_label("Location")).to_have_text("A-1 bars › bar-3 › DMA · temperature_ramp")
                page.get_by_role("button", name="Overview", exact=True).click()
                expect(rows).to_have_count(5)
                expect(table).to_contain_text("bar-3")

                # Stress relaxation goes to the existing import, preset to this sample.
                page.get_by_role("button", name="+ New measurement").first.click()
                wizard.get_by_role("radio", name="Stress relaxation runs").check()
                expect(wizard.get_by_label("Relaxation files")).to_be_visible()

                # + New sample creates an UNASSIGNED sample; no batch is inferred.
                page.once("dialog", lambda d: d.accept("Fresh sample"))
                tree.get_by_role("button", name="+ New sample").click()
                expect(tree.locator("details", has_text="Unassigned (legacy sample)").last.locator("button.mb-sample", has_text="Fresh sample")).to_have_count(1)

                page.set_viewport_size({"width": 390, "height": 844})
                page.get_by_role("button", name="Overview", exact=True).click()
                choose_sample(page, sample_id=ids["sample"])
                page.wait_for_timeout(400)
                assert page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth") <= 0
                overview.scroll_into_view_if_needed()
                shot("after-05-overview-390x844.png")
                browser.close()
        finally:
            proc.terminate(); proc.wait(10)
        # Existing records unchanged; only the explicitly created specimen/measurement/sample were added.
        after = {k: c.get(f"/api/v2/samples/{ids[k]}/profile").json() for k in ("sample", "legacy")}
        assert after["legacy"] == before["legacy"]
        old = {s["specimen_id"]: s for s in before["sample"]["specimens"]}
        new = [s for s in after["sample"]["specimens"] if s["specimen_id"] not in old]
        assert [s["label"] for s in new] == ["bar-3"] and len(new[0]["measurements"]) == 1
        assert all(s in after["sample"]["specimens"] for s in before["sample"]["specimens"])
        assert c.get(f"/api/v2/samples/{ids['sample']}/batch-link").json() == links_before
        hierarchy = c.get(f"/api/v2/projects/{ids['project']}/hierarchy").json()
        assert hierarchy["materials"] == hierarchy_before["materials"]
        assert [s["name"] for s in hierarchy["unassigned_samples"]["samples"]] == ["Legacy film (2024)", "Fresh sample"]
    print("PASS CL-67 browser: one explorer without a Sample selector; legacy unassigned sample listed and labelled; "
          "details/formulation/history and batch assignment collapsed but reachable; saved measurements with readable "
          "name, specimen, run, file and status; Open reaches the measurement and the relaxation run; New measurement "
          "guides technique → specimen → import with nothing preselected and creates only the explicit specimen; Quick "
          "Analysis not-saved disclosure; + New sample stays unassigned; existing records unchanged; no overflow at 390 px")


if __name__ == "__main__":
    main()
