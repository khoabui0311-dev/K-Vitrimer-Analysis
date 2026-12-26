"""Optional real-browser gate for FTIR guided import (synthetic only).

    python -m validation.ftir_guided_browser

Needs a built UI, Playwright with Chromium and a free port 8000 (CHROMIUM_EXECUTABLE honoured).

A  JASCO-style XYDATA export in Windows-1252 (accented metadata, ';', decimal comma, footer):
   "Suggest" proposes encoding/separator/decimal/header/footer only; "Apply" leaves axis unit and
   signal BLANK and loading is blocked until the user chooses them; the band is exact (3/5)
B  a byte that Windows-1252 does not define is refused by the suggestion (no silent fallback)
"""
import os
import socket
import subprocess
import sys
import tempfile
import time
from decimal import Decimal as D
from urllib.request import urlopen

from playwright.sync_api import sync_playwright
from validation.workspace_nav import open_older_viewer

BASE = "http://127.0.0.1:8000"


def xydata(cp1252=True):
    axis = [4000 - 100 * i for i in range(37)]                    # 4000 .. 400 cm-1
    y = [D("0.05") + (D("0.6") * (1 - abs(D(a - 1700)) / 100) if abs(a - 1700) < 100 else 0) for a in axis]
    head = ["TITLE;Échantillon synthétique", "ORIGIN;Laboratoire – test", "XUNITS;1/CM", "YUNITS;ABSORBANCE",
            "FIRSTX;4000", "LASTX;400", "DELTAX;-100", "NPOINTS;37", "XYDATA;X;Y"]
    lines = head + [f"{a};{str(v).replace('.', ',')}" for a, v in zip(axis, y)] + ["", "##### Extended Information", "Opérateur;anonyme"]
    return ("\r\n".join(lines) + "\r\n").encode("cp1252" if cp1252 else "utf-8")


def main():
    raw = xydata()
    bad = raw.replace("É".encode("cp1252"), b"\x81", 1)
    with tempfile.TemporaryDirectory() as tmp:
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("127.0.0.1", 8000))
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--host", "127.0.0.1", "--port", "8000"],
                                env={**os.environ, "VITRIFIT2_DATA_DIR": tmp}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
                page = browser.new_page(viewport={"width": 1440, "height": 1300})
                page.goto(BASE)
                open_older_viewer(page, "FTIR")
                combo = lambda n: page.get_by_role("combobox", name=n, exact=True)
                # A
                page.get_by_label("Spectrum file").set_input_files({"name": "xy.csv", "mimeType": "text/csv", "buffer": raw})
                page.get_by_role("button", name="Suggest file settings").click()
                proposal = page.get_by_text("Proposed import", exact=False)
                proposal.wait_for(timeout=15000)
                assert "37 points" in proposal.inner_text() and "physical lines 10–46" in proposal.inner_text(), proposal.inner_text()
                page.get_by_role("button", name="Apply proposed settings").click()
                assert (combo("Encoding").input_value(), combo("Delimiter").input_value(), combo("Decimal mark").input_value()) == ("windows-1252", ";", ",")
                assert page.get_by_label("Header rows").input_value() == "9"
                assert combo("Axis unit").input_value() == "" and combo("Signal").input_value() == "", "units must not be suggested"
                page.get_by_role("button", name="Confirm units & preview").click()
                page.wait_for_timeout(600)
                assert any("declare all import settings" in w for w in page.locator("p.warning").all_inner_texts())
                combo("Axis unit").select_option("cm-1"); combo("Signal").select_option("absorbance")
                page.get_by_role("button", name="Confirm units & preview").click()
                page.get_by_text("37 points", exact=False).first.wait_for(timeout=15000)
                page.evaluate("document.querySelectorAll('details.ftir-manual').forEach(d=>d.open=true)")  # CL-66: manual entry is under Advanced
                for name, v in (("Target anchors lower (cm⁻¹)", 1500), ("Target anchors upper (cm⁻¹)", 1900), ("Target band lower (cm⁻¹)", 1600), ("Target band upper (cm⁻¹)", 1800)):
                    page.get_by_label(name, exact=True).fill(str(v))
                page.get_by_label("Relative tie tolerance", exact=False).fill("0")
                page.get_by_role("button", name="Analyze selected band").click()
                height = page.get_by_text("Baseline-corrected height:", exact=False)
                height.wait_for(timeout=15000)
                assert "exact: 3/5" in height.inner_text(), height.inner_text()
                assert "1700" in page.get_by_text("Observed wavenumber:", exact=False).inner_text()
                # B
                page.get_by_label("Spectrum file").set_input_files({"name": "bad.csv", "mimeType": "text/csv", "buffer": bad})
                page.get_by_role("button", name="Suggest file settings").click()
                page.wait_for_timeout(800)
                assert any("Cannot suggest a supported text encoding" in w for w in page.locator("p.warning").all_inner_texts())
                browser.close()
        finally:
            proc.terminate(); proc.wait(timeout=10)
    print("PASS browser: FTIR guided XYDATA (Windows-1252) suggest/apply without units, exact band, undefined-byte refusal")


if __name__ == "__main__":
    main()
