"""CL-35 optional real-browser gate: FTIR layout opt-ins end to end (synthetic only).

python -m validation.ftir_layout_browser   (needs a built UI, Playwright + Chromium, free port 8000;
set CHROMIUM_EXECUTABLE if the browser is not on the default path)

A quoted, semicolon/comma-decimal, 4-column export with a trailing ';' and a
footer line is loaded with explicit layout options, analysed (band 3/2-ratio
oracle), pinned, saved as a session and re-opened; the legacy refusal without
options is checked first.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from decimal import Decimal as D
from urllib.request import urlopen

from playwright.sync_api import sync_playwright


def export_bytes():
    rows = []
    for i in range(30):
        y = D("0.1") + D("0.0005") * i
        y += {5: 0, 6: D("0.3"), 7: D("0.6"), 8: D("0.3"), 9: 0}.get(i, 0)
        y += {18: 0, 19: D("0.2"), 20: D("0.4"), 21: D("0.2"), 22: 0}.get(i, 0)
        rows.append('"%d";"%d";"%s";"%s";' % (i, 1000 + 2 * i, str(y).replace(".", ","), str(D(100) - y).replace(".", ",")))
    return ('"idx";"cm-1";"A";"T%"\n' + "\n".join(rows) + "\n\n##END=\n").encode()


def main():
    with tempfile.TemporaryDirectory() as tmp:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 8000))
        base = "http://127.0.0.1:8000"
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--host", "127.0.0.1", "--port", "8000"],
                                env={**os.environ, "VITRIFIT2_DATA_DIR": tmp}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(120):
                try:
                    urlopen(base, timeout=1).close(); break
                except OSError:
                    time.sleep(.25)
            with sync_playwright() as p:
                opts = {"args": ["--no-sandbox"]}
                if os.environ.get("CHROMIUM_EXECUTABLE"):
                    opts["executable_path"] = os.environ["CHROMIUM_EXECUTABLE"]
                browser = p.chromium.launch(**opts)
                page = browser.new_page(viewport={"width": 1440, "height": 1200}, accept_downloads=True)
                page.goto(base); page.get_by_role("button", name="FTIR", exact=True).click()
                page.get_by_label("Spectrum file").set_input_files({"name": "export.csv", "mimeType": "text/csv", "buffer": export_bytes()})
                for label, value in (("Encoding", "utf-8"), ("Delimiter", ";"), ("Decimal mark", ","), ("Axis unit", "cm-1"), ("Signal", "absorbance")):
                    page.get_by_role("combobox", name=label, exact=True).select_option(value)
                page.get_by_label("Header rows").fill("1")
                # 1) legacy strict behaviour: refused without layout options
                page.get_by_role("button", name="Load raw spectrum").click()
                page.locator(".warning").first.wait_for(timeout=15000)
                assert "found 5" in page.locator(".warning").first.inner_text()
                # 2) declare the layout explicitly
                page.locator("summary", has_text="File layout options").click()
                page.get_by_role("combobox", name="Trailing delimiter", exact=True).select_option("ignore_one_empty")
                page.get_by_label("Footer lines at end of file").fill("1")
                page.get_by_role("combobox", name="Quoted cells", exact=True).select_option("double")
                page.get_by_label("Map columns", exact=False).check()
                page.get_by_label("Columns per line").fill("4")
                page.get_by_label("Wavenumber/wavelength column (1-based)").fill("2")
                page.get_by_label("Signal column (1-based)").fill("3")
                page.get_by_role("button", name="Load raw spectrum").click()
                page.get_by_text("30 points", exact=False).wait_for(timeout=15000)
                for name, value in (("Anchor first", 4), ("Anchor last", 10), ("Band first", 5), ("Band last", 9)):
                    page.get_by_label(name, exact=True).fill(str(value))
                page.get_by_label("Relative tie tolerance", exact=False).fill("0")
                page.get_by_role("button", name="Analyze selected band").click()
                page.get_by_text("Baseline-corrected height:", exact=False).wait_for(timeout=15000)
                assert "3/5" in page.get_by_text("Baseline-corrected height:", exact=False).inner_text()
                # 3) pin, save session, reload page, reopen session, reanalyse via the restored source
                page.get_by_role("button", name="Pin spectrum for comparison").click()
                with page.expect_download() as d:
                    page.get_by_role("button", name="Save FTIR session").click()
                session = json.loads(open(d.value.path(), encoding="utf-8").read())
                st = session["traces"][0]["settings"]
                assert st["quote"] == "double" and st["footer_rows"] == "1" and st["column_count"] == "4", st
                page.reload(); page.get_by_role("button", name="FTIR", exact=True).click()
                page.get_by_label("Open saved FTIR session", exact=False).set_input_files(
                    {"name": "s.json", "mimeType": "application/json", "buffer": json.dumps(session).encode()})
                page.get_by_text("Spectrum comparison (1/8)").wait_for(timeout=15000)
                page.get_by_role("button", name="Use trace_1 for analysis").click()
                page.get_by_text("30 points", exact=False).wait_for(timeout=15000)
                for name, value in (("Anchor first", 4), ("Anchor last", 10), ("Band first", 5), ("Band last", 9),
                                    ("Reference anchor first", 17), ("Reference anchor last", 23),
                                    ("Reference band first", 18), ("Reference band last", 22)):
                    page.get_by_label(name, exact=True).fill(str(value))
                page.get_by_label("Relative tie tolerance", exact=False).fill("0")
                page.get_by_role("combobox", name="Ratio quantity", exact=True).select_option("area")
                page.get_by_role("button", name="Calculate target/reference ratio").click()
                page.get_by_text("3/2", exact=False).first.wait_for(timeout=15000)
                browser.close()
        finally:
            proc.terminate(); proc.wait(timeout=10)
    print("PASS browser: FTIR layout opt-ins (quotes, 4-column mapping, trailing delimiter, footer), session save/reopen, ratio 3/2")


if __name__ == "__main__":
    main()
