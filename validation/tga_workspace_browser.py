"""Optional real-browser gate for the TGA workspace (synthetic only).

    python -m validation.tga_workspace_browser

Needs a built UI (vitrifit2/web/dist), Playwright with Chromium and a free port 8000;
set CHROMIUM_EXECUTABLE if the browser is not on the default path. It drives the real UI
through the real API paths (API-only tests cannot see a wrong UI path):

A  CL-04-style mg/°C file with a gas column: three mass-loss windows -> exact 2 / 334/5 / 20 %
B  mapped 5-column K/% export (time;gas;temperature;weight;note, decimal comma, trailing blank
   lines): conservative preselection, explicit blank refused, then exact onset 55 °C,
   DTG -2 percent per C at 70 °C, DTG plot shown, exact JSON download
C  changing a source setting after loading clears the preview (no stale result)
D  explicit Windows-1252 accented metadata and gas labels; exact loss and byte provenance;
   changing encoding invalidates the trace; undefined byte and wrong encoding refused
"""
import hashlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from playwright.sync_api import sync_playwright
from validation.workspace_nav import open_older_viewer

BASE = "http://127.0.0.1:8000"
MAIN = [(30, "10.000", "N2"), (60, "9.950", "N2"), (90, "9.860", "N2"), (120, "9.800", "N2"), (150, "9.800", "N2"),
        (200, "9.795", "N2"), (250, "9.780", "N2"), (275, "9.600", "N2"), (300, "9.200", "N2"), (325, "8.400", "N2"),
        (350, "7.000", "N2"), (375, "5.400", "N2"), (400, "4.200", "N2"), (425, "3.400", "N2"), (450, "3.100", "N2"),
        (500, "3.020", "N2"), (550, "3.005", "N2"), (600, "3.000", "N2"), (600, "3.000", "air"), (650, "2.400", "air"),
        (700, "1.500", "air"), (750, "1.050", "air"), (800, "1.000", "air")]
MASSES = [100, 100, 100, 100, 100, 99, 95, 70, 55, 52, 51]


def main():
    main_raw = ("T,m,gas\n" + "".join(f"{t},{m},{g}\n" for t, m, g in MAIN)).encode()
    mapped_raw = ("time;gas;temperature;weight;note\n" + "".join(
        f"{i};N2;{273 + i * 10},15;{m};ignored\n" for i, m in enumerate(MASSES)) + " \n\n").encode()
    with tempfile.TemporaryDirectory() as tmp:
        with socket.socket() as s:      # fails if something is LISTENING; tolerates TIME_WAIT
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
                page = browser.new_page(viewport={"width": 1440, "height": 1300}, accept_downloads=True)
                page.goto(BASE)
                open_older_viewer(page, "TGA")
                choose = lambda name, value: page.get_by_role("combobox", name=name, exact=True).select_option(value)
                warnings = lambda: page.locator("p.warning").all_inner_texts()

                def load(name, raw, settings, gas=None, mapping=None):
                    page.get_by_label("TGA file").set_input_files({"name": name, "mimeType": "text/csv", "buffer": raw})
                    for label, value in settings:
                        choose(label, value)
                    if gas is not None:
                        page.get_by_label("Declared gas").fill(gas)
                    box = page.get_by_label("Explicit column mapping", exact=False)
                    if mapping:
                        box.check()
                        for label, value in mapping:
                            page.get_by_label(label, exact=True).fill(value)
                    elif box.is_checked():
                        box.uncheck()
                    page.get_by_role("button", name="Load TGA trace").click()

                def analyze():
                    page.get_by_role("button", name="Analyze selected window(s)").click()
                    page.wait_for_timeout(600)

                # A
                page.get_by_label("Header rows").fill("1")
                page.get_by_label("Declared reference mass (mg)").fill("10.000")
                load("main.csv", main_raw, [("Encoding", "utf-8"), ("Delimiter", ","), ("Decimal mark", "."),
                                            ("Temperature unit", "C"), ("Mass unit", "mg"), ("Gas source", "column")])
                page.get_by_text("23 observations", exact=False).wait_for(timeout=15000)
                page.get_by_label("Windows (first,last; one per line)").fill("0,4\n6,14\n18,22")
                analyze()
                rows = page.get_by_role("table").get_by_role("row").all_inner_texts()
                assert len(rows) == 4 and "2.000000" in rows[1] and "334/5" in rows[2] and "20.00000" in rows[3] and "air" in rows[3], rows
                # B
                load("mapped.txt", mapped_raw, [("Delimiter", ";"), ("Decimal mark", ","), ("Temperature unit", "K"),
                                                ("Mass unit", "percent"), ("Gas source", "column")],
                     mapping=[("Total columns", "5"), ("temperature column", "3"), ("mass column", "4"), ("gas column", "2")])
                page.get_by_label("Declared reference mass (mg)").fill("10")
                page.get_by_role("button", name="Load TGA trace").click()
                page.get_by_text("11 observations", exact=False).wait_for(timeout=15000)
                choose("Method", "max_dtg_onset")
                policy = page.get_by_role("combobox", name="Onset bounds policy", exact=True)
                assert policy.input_value() == "after_baseline_end_before_peak"
                page.get_by_label("Baseline rows (first,last)").fill("0,3")
                page.get_by_label("DTG window rows").fill("4,10")
                page.get_by_label("Relative tie tolerance").fill("0")
                choose("Onset bounds policy", "")
                analyze()
                assert any("Invalid" in w or "policy" in w.lower() for w in warnings()), warnings()   # no silent default policy
                choose("Onset bounds policy", "after_baseline_end_before_peak")
                analyze()
                page.get_by_text("Extrapolated onset:", exact=False).wait_for(timeout=15000)
                onset = page.get_by_text("Extrapolated onset:", exact=False).inner_text()
                dtg = page.get_by_text("DTG minimum at", exact=False).inner_text()
                assert onset.startswith("Extrapolated onset: 55") and "after_baseline_end_before_peak" in onset, onset
                assert "70" in dtg and "-2" in dtg and "percent per C" in dtg, dtg
                assert page.locator(".js-plotly-plot").count() >= 2                                  # TGA + DTG plots
                with page.expect_download() as d:
                    page.get_by_role("button", name="Download exact result JSON").click()
                payload = json.loads(open(d.value.path(), encoding="utf-8").read())
                assert payload["result"]["onset_temperature_c"] == "55" and payload["result"]["peak_row"] == 7, payload["result"]
                assert payload["selection"]["bounds_policy"] == "after_baseline_end_before_peak"
                choose("Onset bounds policy", "baseline_start_before_peak")
                assert page.get_by_text("Extrapolated onset:", exact=False).count() == 0
                analyze()
                page.get_by_text("Extrapolated onset:", exact=False).wait_for(timeout=15000)
                assert "baseline_start_before_peak" in page.get_by_text("Extrapolated onset:", exact=False).inner_text()
                choose("Method", "onset")
                assert policy.input_value() == "after_baseline_end_to_loss_end"
                choose("Onset bounds policy", "legacy_baseline_start_to_loss_end")
                choose("Method", "max_dtg_onset")
                assert policy.input_value() == "after_baseline_end_before_peak"
                choose("Onset bounds policy", "baseline_start_before_peak")
                page.get_by_role("button", name="Load TGA trace").click()
                page.get_by_text("11 observations", exact=False).wait_for(timeout=15000)
                assert policy.input_value() == "after_baseline_end_before_peak"
                # C
                choose("Temperature unit", "C")
                assert page.get_by_text("Extrapolated onset:", exact=False).count() == 0
                assert page.get_by_text("observations ·", exact=False).count() == 0
                # D: explicit Windows-1252, no default encoding or replacement characters.
                cp_text = ("Échantillon – opérateur\r\nT;masse;gaz\r\n"
                           "30;10,0;azoté\r\n40;9,5;azoté\r\n50;9,0;azoté\r\n"
                           "60;8,5;azoté\r\n70;8,0;azoté\r\n")
                cp_raw = cp_text.encode("cp1252")
                page.get_by_label("Header rows").fill("2")
                load("legacy.txt", cp_raw, [("Encoding","windows-1252"),("Delimiter",";"),
                     ("Decimal mark",","),("Temperature unit","C"),("Mass unit","mg"),("Gas source","column")])
                page.get_by_text("5 observations",exact=False).wait_for(timeout=15000)
                choose("Method","steps")
                page.get_by_label("Windows (first,last; one per line)").fill("0,4")
                analyze()
                page.get_by_role("table").get_by_text("azoté").wait_for(timeout=15000)
                with page.expect_download() as d:
                    page.get_by_role("button", name="Download exact result JSON").click()
                cp_payload=json.loads(d.value.path().read_text(encoding="utf-8"))
                assert cp_payload["settings"]["encoding"]=="windows-1252"
                assert cp_payload["raw_sha256"]==hashlib.sha256(cp_raw).hexdigest()
                assert cp_payload["selected_physical_line_bounds"]==[[3,7]]
                step=cp_payload["result"]["steps"][0]
                assert step["loss_mg"]=="2" and step["loss_percent_of_reference"]=="20" and step["gas"]=="azoté"
                choose("Encoding","utf-8")
                assert page.get_by_text("5 observations",exact=False).count()==0
                assert page.get_by_role("button",name="Download exact result JSON").count()==0
                page.get_by_role("button",name="Load TGA trace").click()
                page.get_by_text("Cannot decode under the declared encoding",exact=False).wait_for(timeout=15000)
                load("undefined-byte.txt", b"\x81"+cp_raw, [("Encoding","windows-1252")])
                page.get_by_text("Cannot decode under the declared encoding",exact=False).wait_for(timeout=15000)
                assert page.get_by_text("5 observations",exact=False).count()==0
                # BOM-marked UTF-16 keeps exact calculations and original-byte evidence.
                utf16 = b"\xfe\xff" + cp_text.encode("utf-16-be")
                load("utf16.txt", utf16, [("Encoding", "utf-16")])
                page.get_by_text("5 observations", exact=False).wait_for(timeout=15000)
                page.get_by_label("Windows (first,last; one per line)").fill("0,4")
                analyze()
                page.get_by_role("table").get_by_text("azoté").wait_for(timeout=15000)
                with page.expect_download() as d:
                    page.get_by_role("button", name="Download exact result JSON").click()
                utf_payload = json.loads(d.value.path().read_text(encoding="utf-8"))
                assert utf_payload["raw_sha256"] == hashlib.sha256(utf16).hexdigest()
                assert utf_payload["settings"]["encoding"] == "utf-16"
                assert utf_payload["result"] == cp_payload["result"]
                choose("Encoding", "windows-1252")
                assert page.get_by_text("5 observations", exact=False).count() == 0
                page.get_by_role("button", name="Load TGA trace").click()
                page.get_by_text("UTF-16/NUL bytes found", exact=False).wait_for(timeout=15000)
                browser.close()
        finally:
            proc.terminate(); proc.wait(timeout=10)
    print("PASS browser: TGA mass-loss windows, mapped K/% max-DTG onset with explicit policy, DTG plot, exact JSON, stale reset, CP1252, BOM UTF-16 exact equality and refusal")


if __name__ == "__main__":
    main()
