"""Navigation smoke for the owner-approved Studio shell on the current schema.

Run against the production build: python -m validation.studio_shell_browser
All records are synthetic in a temporary local library.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from urllib.request import Request, urlopen

from playwright.sync_api import expect, sync_playwright
from validation.workspace_nav import choose_sample, open_explorer_details  # CL-67: the tree is the one navigator

BASE = "http://127.0.0.1:8000"


def post(path, payload):
    req = Request(BASE + "/api" + path, data=json.dumps(payload).encode(),
                  headers={"Content-Type": "application/json", "Origin": BASE}, method="POST")
    with urlopen(req, timeout=10) as response:
        return json.load(response)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--host", "127.0.0.1", "--port", "8000"],
            env={**os.environ, "VITRIFIT2_DATA_DIR": tmp},
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        try:
            for _ in range(120):
                if proc.poll() is not None:
                    raise RuntimeError("Local API failed to start")
                try:
                    urlopen(BASE + "/api/health", timeout=1).close()
                    break
                except OSError:
                    time.sleep(.25)
            else:
                raise RuntimeError("Local API startup timed out")
            pid = post("/projects", {"name": "Synthetic project"})["id"]
            sid = post(f"/projects/{pid}/samples", {"name": "Synthetic sample"})["id"]
            with sync_playwright() as pw:
                options = {"args": ["--no-sandbox"]}
                if os.environ.get("CHROMIUM_EXECUTABLE"):
                    options["executable_path"] = os.environ["CHROMIUM_EXECUTABLE"]
                browser = pw.chromium.launch(**options)
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(BASE)
                button = lambda name: page.get_by_role("button", name=name, exact=True)
                heading = lambda name: page.get_by_role("heading", level=1, name=name, exact=True)
                expect(heading("Quick Analysis")).to_be_visible()
                expect(page.locator("#vitrifit-studio")).to_have_attribute("data-workspace", "Quick Analysis")
                expect(page.get_by_text("opens the dedicated studio without a saved sample", exact=False)).to_be_visible()
                expect(page.get_by_label("Project", exact=True)).to_have_count(0)
                expect(button("LCE Actuation")).to_have_count(0)
                for label in ("Workbook", "DMA & Tensile"):
                    button(label).click()
                    expect(heading(label)).to_be_visible()
                    expect(page.get_by_label("Project", exact=True)).to_have_count(0)
                    button("Quick Analysis").click()
                for label in ("IR / FTIR", "TGA"):   # FTIR and TGA start in the Workbook only
                    expect(button(label)).to_have_count(0)
                button("Research Workspace").click()
                expect(heading("Overview")).to_be_visible()
                expect(page.locator("#library-backup-download")).to_be_visible()
                page.get_by_role("navigation", name="Research tools").get_by_role("button", name="+ New measurement").click()   # CL-67: techniques are chosen in New measurement
                page.get_by_role("radio", name="LCE actuation").check()
                expect(page.get_by_role("region", name="New measurement")).to_contain_text("project-linked")
                button("Open LCE actuation").click()
                expect(heading("LCE Actuation")).to_be_visible()
                expect(page.get_by_label("Project", exact=True)).to_be_visible()
                expect(page.get_by_role("group", name="1 · Specimen-linked original data").get_by_text(
                    "Create a specimen with a DMA / other measurement", exact=False)).to_be_visible()
                page.get_by_label("Project", exact=True).select_option(pid)
                choose_sample(page, sample_id=sid)
                expect(page.get_by_text("Synthetic project / Synthetic sample", exact=True)).to_be_visible()
                expect(page.get_by_label("Relaxation run", exact=True)).to_have_count(0)
                button("DMA · DSC · Rheology · Tensile").click()
                expect(heading("DMA · DSC · Rheology · Tensile")).to_be_visible()
                expect(page.get_by_label("Curve", exact=True)).to_have_count(0)
                button("Stress relaxation").click()
                expect(page.get_by_label("Relaxation run", exact=True)).to_be_visible()
                expect(page.get_by_label("Curve", exact=True)).to_be_visible()
                button("Compare").click()
                expect(page.get_by_label("Relaxation run", exact=True)).to_have_count(0)
                advanced = page.locator("summary", has_text="Advanced")
                advanced.focus()
                page.keyboard.press("Enter")
                expect(button("Network Density")).to_be_visible()
                page.keyboard.press("Tab")
                expect(button("Notes")).to_be_focused()
                page.keyboard.press("Enter")
                expect(heading("Notes")).to_be_visible()
                expect(button("Reliability")).to_be_hidden()
                expect(advanced).to_be_focused()
                expect(advanced).to_have_attribute("aria-label", "Advanced, current tool: Notes")
                # Selection, Escape, outside click, and tabbing out dismiss the menu.
                page.keyboard.press("Enter")
                page.keyboard.press("Tab")
                page.keyboard.press("Escape")
                expect(button("Notes")).to_be_hidden()
                expect(advanced).to_be_focused()
                advanced.click()
                heading("Notes").click()
                expect(button("Notes")).to_be_hidden()
                advanced.focus()
                page.keyboard.press("Enter")
                page.keyboard.press("Shift+Tab")
                expect(button("Notes")).to_be_hidden()
                button("Hide Data Explorer").click()
                expect(page.get_by_label("Project", exact=True)).to_have_count(0)
                expect(button("DMA · DSC · Rheology · Tensile")).to_be_visible()
                button("Figure Studio").click()
                expect(heading("Figure Composer")).to_be_visible()
                expect(page.get_by_role("heading", name="Start a figure")).to_be_visible()
                page.get_by_role("navigation", name="Figure tools").get_by_role("button", name="Legacy publication figures").click()
                expect(heading("Legacy publication figures")).to_be_visible()
                button("Figure Composer").click()
                expect(heading("Figure Composer")).to_be_visible()
                button("Research Workspace").click()
                button("Show Data Explorer").click()
                expect(page.locator(f'button.mb-sample[data-sample-id="{sid}"]')).to_have_attribute("aria-current", "true")
                # Plot area remains usable at a small laptop viewport; explorer can collapse.
                page.set_viewport_size({"width": 1024, "height": 768})
                button("Hide Data Explorer").click()
                assert page.locator("main").bounding_box()["width"] >= 980
                button("Quick Analysis").click()
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                # Each advanced destination closes the menu at laptop/mobile widths.
                for width in (1366, 390):
                    page.set_viewport_size({"width": width, "height": 768})
                    button("Research Workspace").click()
                    for tool in ("Notes", "Reliability", "Advanced Relaxation", "Network Density", "Material Matrix"):
                        advanced.click()
                        button(tool).click()
                        expect(heading(tool)).to_be_visible()
                        expect(advanced).to_be_focused()
                        expect(page.locator(".studio-advanced")).not_to_have_attribute("open", "")
                        expect(button(tool)).to_be_hidden()
                    button("Quick Analysis").click()
                    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                # Open menu remains horizontally visible when the toolbar wraps.
                button("Research Workspace").click()
                for explorer in (False, True):
                    if explorer:
                        button("Show Data Explorer").click()
                    for width in (320, 346, 350, 574, 582, 590, 768, 960, 1000, 1024, 1060, 1366, 1600):
                        page.set_viewport_size({"width": width, "height": 900})
                        advanced.click()
                        menu = page.locator(".studio-advanced-menu")
                        expect(menu).to_be_visible()
                        box = menu.bounding_box()
                        assert box["x"] >= 0 and box["x"] + box["width"] <= width, (explorer, width, box)
                        for tool in ("Notes", "Reliability", "Advanced Relaxation", "Network Density", "Material Matrix"):
                            item = button(tool).bounding_box()
                            assert item["x"] >= 0 and item["x"] + item["width"] <= width, (explorer, width, tool, item)
                        page.keyboard.press("Escape")
                        expect(menu).to_be_hidden()
                        expect(advanced).to_be_focused()
                # Navigation does not create, migrate, or attach any record.
                with urlopen(BASE + "/api/projects", timeout=10) as response:
                    assert [p["id"] for p in json.load(response)] == [pid]
                with urlopen(BASE + f"/api/projects/{pid}/samples", timeout=10) as response:
                    assert [s["id"] for s in json.load(response)] == [sid]
                assert not errors, errors
                print("PASS Studio shell: independent Quick Analysis, research context, scoped relaxation selectors, "
                      "advanced keyboard access, figures, open-menu containment at 13 widths and unchanged records")
                browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=15)


if __name__ == "__main__":
    main()
