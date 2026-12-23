"""CP15 in the built app: renamed imports, a library written by #45, network estimates and Figure Studio.

Usage: python -m validation.cp15_unit_evidence_browser LIBRARY
LIBRARY is written by running validation/cp15_library.py with the #45 checkout on PYTHONPATH. It is copied, not changed.
Requires a built UI (vitrifit2/web/dist). CP15_SCREENSHOTS saves screenshots to a directory.
"""
import html
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
ROWS = "1,1000,100\n2,1005,100\n4,1010,100\n8,1015,100\n"
# header rows of the file, whether the sweep may be analysed as Hz once the column is renamed Frequency
IMPORTS = [("f (pHz),Gp,Gpp", False), ("f,Gp,Gpp\npHz,Pa,Pa", False), ("Frequency (krpm),Gp,Gpp", False),
           ("f (Hz × 2),Gp,Gpp", False), ("f [Hz] scaled by 1000,Gp,Gpp", False), ("f (10⁻³ s⁻¹),Gp,Gpp", False),
           ("f (s⁻¹ × 60),Gp,Gpp", False), ("f (kilocycles per second),Gp,Gpp", False),
           ("Frequency,Gp,Gpp\npHz,,", False), ("Frequency,Gp,Gpp\npHz,1,1", False), ("Frequency,Gp,Gpp\nHz,,", True),
           ("f (Hz),Gp,Gpp", True), ("Frequency,Gp,Gpp", True), ("Frequency,Gp,Gpp\nHz,Pa,Pa", True)]


def main():
    from playwright.sync_api import expect, sync_playwright
    shots = Path(os.environ["CP15_SCREENSHOTS"]) if os.environ.get("CP15_SCREENSHOTS") else None
    with tempfile.TemporaryDirectory() as tmp:
        library = Path(tmp) / "library"
        shutil.copytree(sys.argv[1], library)
        ids = json.loads((library / "ids.json").read_text())
        port = 8000  # the app trusts no other local origin
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("127.0.0.1", port))
        base = f"http://127.0.0.1:{port}"
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--port", str(port)], cwd=ROOT,
                                env={**os.environ, "VITRIFIT2_DATA_DIR": str(library)},
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(120):
                try:
                    urlopen(base, timeout=1).close()
                    break
                except OSError:
                    time.sleep(.25)
            with sync_playwright() as p:
                path = os.environ.get("CHROMIUM_EXECUTABLE")
                browser = p.chromium.launch(args=["--no-sandbox"], **({"executable_path": path} if path else {}))
                print("Chromium", browser.version)

                def shot(page, name):
                    if shots:
                        shots.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(shots / f"{name}.png"), full_page=True)

                def quick():
                    page = browser.new_context(viewport={"width": 1366, "height": 900}, device_scale_factor=2 if shots else 1).new_page()
                    page.set_default_timeout(8000)
                    page.on("dialog", lambda d: d.accept())
                    page.goto(base)
                    page.get_by_role("button", name="Workbook", exact=True).first.click()
                    return page

                def history():
                    page = quick()
                    page.get_by_role("button", name="Library", exact=True).click()
                    page.get_by_label("Library project").select_option(label="Synthetic")
                    page.get_by_label("Library sample").select_option(label="A")
                    page.get_by_role("button", name="Rheology", exact=True).click()
                    return page

                for number, (head, valid) in enumerate(IMPORTS):
                    page = quick()
                    page.locator("input[aria-label='Open data file']").set_input_files(
                        {"name": "s.csv", "mimeType": "text/csv", "buffer": (head + "\n" + ROWS).encode()})
                    page.get_by_role("button", name="Create dataset and plot").click()
                    page.get_by_label("Name column A", exact=True).fill("Frequency")
                    page.get_by_role("button", name="Rheology", exact=True).click()
                    page.get_by_label("Rheology method").select_option("frequency")
                    for label, column, unit in (("Frequency", 1, "Hz"), ("Storage modulus G′", 2, "Pa"), ("Loss modulus G″", 3, "Pa")):
                        page.locator(".th-condition").nth(column - 1).locator("select").first.select_option(index=column)
                        page.get_by_label(label + " source unit").select_option(unit)
                    analyze = page.get_by_role("button", name="Analyze sweep")
                    if valid:
                        analyze.click()
                        page.get_by_role("heading", name="Sweep result").wait_for()
                        expect(page.get_by_text(re.compile("states Hz|states no unit")).first).to_be_visible()
                    else:
                        expect(analyze).to_be_disabled()
                        expect(page.get_by_text("Original header: " + head.split(",")[0], exact=False).first).to_be_visible()
                        expect(page.locator(".th-placeholder")).to_contain_text("Unsupported source unit")
                    if number == 0:
                        shot(page, "renamed-import-refused")
                    page.context.close()
                    print("import", repr(head), "analysed" if valid else "refused")

                page = history()
                for key, verified, text in (("renamed_pHz", False, "f (pHz)"), ("split_pHz", False, "pHz"),
                                            ("no_source", True, "No original column header is recorded"), ("good", True, "states Hz"),
                                            ("twin_generic", False, "Several columns or tables"), ("twin_reversed", False, "Several columns or tables"),
                                            ("sparse_pHz", False, "Frequency (pHz)"), ("sparse_Hz", True, "states Hz"),
                                            ("twin_same", True, "states Hz"), ("one_generic", True, "states no unit"),
                                            ("rad_s", True, "states rad/s"), ("review_no_source", True, "No original column header is recorded")):
                    page.get_by_label("Saved rheology results").select_option(ids["wb"][key])
                    page.get_by_role("heading", name="Saved revision", exact=False).wait_for()
                    expect(page.locator(".th-panel").get_by_text(text, exact=False).first).to_be_visible()
                    page.locator("label.field", has_text="Amplitude evidence").locator("select").select_option(ids["wb"]["amp" if key in ("renamed_pHz", "split_pHz", "no_source", "good") else "review_amp"])
                    page.get_by_role("button", name="Check compatibility").click()
                    cell = page.get_by_role("cell", name="Verified oscillatory LVR")
                    page.get_by_role("cell", name=re.compile("Not directly verified")).first.wait_for()
                    expect(cell).to_have_count(1 if verified else 0)
                    if key in ("renamed_pHz", "no_source", "twin_generic", "sparse_pHz"):
                        shot(page, "history-" + key)
                    print("saved workbook", key, "verified at 1 Hz" if verified else "withheld")
                page.context.close()

                for key, text in (("renamed_pHz", "'f (pHz)'"), ("twin_generic", "several possible columns"), ("sparse_pHz", "'Frequency (pHz)'"),
                                  ("sparse_Hz", None)):
                    page = history()
                    page.get_by_label("Saved rheology results").select_option(ids["wb"][key])
                    page.get_by_role("heading", name="Saved revision", exact=False).wait_for()
                    page.get_by_role("button", name="Send to Figure Studio").click()
                    export = page.get_by_role("button", name="Export figure")
                    expect(export).to_be_enabled(timeout=30000)
                    expect(page.locator(".fs-gap").filter(has_text="cannot be verified" if key == "twin_generic" else "not supported")).to_have_count(1 if text else 0)
                    for kind in ("svg", "png"):
                        page.get_by_label("Export format").select_option(kind)
                        with page.expect_download() as download:
                            export.click()
                        data = Path(download.value.path()).read_bytes()
                        if kind == "svg":
                            art = " ".join(re.findall(r">([^<>]+)<", data.decode()))
                            assert ("Frequency scale not verified" in html.unescape(art)) is bool(text) and (text or "") in html.unescape(art), art
                        elif shots:
                            (shots / f"export-{key}.png").write_bytes(data)
                    shot(page, "figure-" + key)
                    print("exported figure", key, "marked" if text else "not marked")
                    page.context.close()

                page = quick()
                page.get_by_role("button", name="Research Workspace", exact=True).click()
                page.get_by_text("Advanced", exact=False).first.click()
                page.get_by_role("button", name=re.compile("network density", re.I)).first.click()
                for key, valid in (("pHz", False), ("good", True)):
                    page.locator("label.field", has_text=re.compile("^Source")).locator("select").select_option(ids["csv"][key])
                    expect(page.get_by_text(re.compile(r"cannot support a new estimate" if not valid else "states Hz")).first).to_be_visible()
                    page.get_by_label("Lower Frequency (Hz)").fill("1")
                    page.get_by_label("Upper Frequency (Hz)").fill("8")
                    button = page.get_by_role("button", name="Preview numerical screen")
                    if valid:
                        button.click()
                        page.get_by_role("heading", name="Conditional estimate").wait_for()
                    else:
                        expect(button).to_be_disabled()
                        shot(page, "network-withheld")
                    print("network estimate", key, "previewed" if valid else "withheld")
                browser.close()
        finally:
            proc.terminate()
            proc.wait(10)
    print("PASS CP15 browser")


if __name__ == "__main__":
    main()
