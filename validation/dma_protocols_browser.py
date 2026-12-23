"""Chromium end-to-end check of the DMA Studio protocol workflows on synthetic data only.

Run: python -m validation.dma_protocols_browser   (CHROMIUM_EXECUTABLE selects the browser binary)
Starts the standalone studio server on a free loopback port with an empty workspace. Covers the
isothermal hold, cycle, multifrequency and batch workflows, invalid inputs, stale results, CSV/JSON
export and .vdma save/open.
"""
import json
import os
import re
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from vitrifit_dma.server import make_server


def fill(page, sel, value):
    page.locator(sel).fill(str(value))


def choose(page, sel, value):
    page.locator(sel).select_option(value)


def run(base, out_dir):
    results = []
    with sync_playwright() as p:
        opts = {"args": ["--no-sandbox"]}
        exe = os.environ.get("CHROMIUM_EXECUTABLE")
        if exe:
            opts["executable_path"] = exe
        browser = p.chromium.launch(**opts)
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        names = iter(["Hold A", "Cycles A", "Multi A", "Batch A"] + ["extra"] * 10)
        page.on("dialog", lambda d: d.accept(next(names)))
        status = page.locator("#status")
        page.goto(base + "/", wait_until="networkidle")

        # studio demo, then protocol demo
        page.get_by_role("button", name="Load synthetic demo").click()
        expect(page.locator("#topTag")).to_be_visible(timeout=20000)
        page.get_by_role("tab", name="Protocols", exact=True).click()
        page.locator("#protoDemo").click()
        expect(page.get_by_text("Protocol datasets (2)")).to_be_visible(timeout=20000)
        results.append("protocol tab reachable; demo datasets listed")

        # ---------------- CP1 hold
        choose(page, "#holdDataset", "Hold 150 _C")
        choose(page, "#holdSignal", "storage")
        page.locator("#holdPreview").click()
        expect(status).to_have_text(re.compile("Choose the hold start"), timeout=10000)
        results.append("hold: missing choice refused with its name")
        for sel, v in (("#holdStart", 0), ("#holdDuration", 3600), ("#holdRef", 0), ("#holdStep", 130),
                       ("#holdEval", "600, 1800"), ("#holdSlopeFrom", 0), ("#holdSlopeTo", 3600), ("#holdSet", 150),
                       ("#holdDrift", 0.2)):
            fill(page, sel, v)
        choose(page, "#holdMethod", "linear_consecutive")
        page.locator("#holdPreview").click()
        expect(page.get_by_text(re.compile(r"retention 98\.8 %"))).to_be_visible(timeout=10000)
        expect(page.get_by_text(re.compile("Thermal drift: deviation"))).to_be_visible()
        expect(page.get_by_text(re.compile("without storage: line-10"))).to_be_visible()
        fill(page, "#holdRef", 600)
        expect(page.get_by_role("alert")).to_contain_text("out of date")
        expect(page.locator("#holdSave")).to_be_disabled()
        page.locator("#holdPreview").click()
        expect(page.locator(".proto-stale")).to_have_count(0, timeout=10000)
        page.locator("#holdSave").click()
        expect(status).to_have_text(re.compile("Saved P1"), timeout=10000)
        results.append("hold: retention, drift and missing-row warnings shown; edited settings mark result stale; saved")

        # ---------------- CP2 cycles
        page.locator('[data-sub="cycles"]').click()
        fill(page, "#cycThr", 2)
        page.locator("#cycPropose").click()
        expect(page.get_by_role("checkbox", name="Use Cycles H2")).to_be_visible(timeout=20000)
        for cyc in ("H1", "C1", "H2"):
            page.get_by_role("checkbox", name=f"Use Cycles {cyc}").check()
        page.get_by_role("textbox", name="Role of Cycles H1").fill("before hold")
        page.get_by_role("textbox", name="Role of Cycles H2").fill("after hold")
        page.get_by_role("radio", name="Reference heating: Cycles H1").check()
        fill(page, "#cycCommon", "60")
        choose(page, "#cycMethod", "linear_consecutive")
        fill(page, "#cycTaLo", 80)
        fill(page, "#cycTaHi", 130)
        page.locator("#cycCompare").click()
        expect(status).to_have_text(re.compile("Declare the largest temperature step"), timeout=10000)
        fill(page, "#cycStep", 2)
        page.locator("#cycCompare").click()
        expect(page.get_by_text(re.compile("No cooling reference chosen"))).to_be_visible(timeout=20000)
        expect(page.locator(".proto-results")).to_contain_text("after hold")
        expect(page.get_by_role("img", name=re.compile("E′ \\(MPa\\) versus temperature"))).to_be_visible()
        page.locator("#cycSave").click()
        expect(status).to_have_text(re.compile("Saved P2"), timeout=10000)
        results.append("cycles: H1/C1/H2 proposed, missing step refused, same-direction comparison, overlay, saved")

        # ---------------- CP3 multifrequency
        page.locator('[data-sub="multi"]').click()
        choose(page, "#mfSource", "dataset:Multifrequency ramp")
        fill(page, "#mfThr", 2)
        fill(page, "#mfSeg", 0)
        fill(page, "#mfTaLo", 60)
        fill(page, "#mfTaHi", 160)
        for f in ("0.1 Hz", "1 Hz", "10 Hz"):
            page.get_by_role("checkbox", name=f"Fit point {f}").check()
        page.locator("#mfCompare").click()
        expect(page.locator(".proto-results").first).to_contain_text("98 °C", timeout=20000)
        expect(page.get_by_text("Arrhenius-style result")).to_have_count(0)      # no model chosen: nothing fitted
        choose(page, "#mfModel", "arrhenius_ln_f_inverse_t")
        choose(page, "#mfDef", "Tα")
        page.locator("#mfCompare").click()
        expect(page.get_by_text(re.compile(r"307\.2 kJ/mol"))).to_be_visible(timeout=20000)
        expect(page.get_by_text(re.compile("Three points: one degree of freedom"))).to_be_visible()
        page.get_by_role("checkbox", name="Exclude 1 Hz").check()
        page.locator("#mfCompare").click()
        expect(page.locator(".proto-deferred")).to_contain_text("excluded by the researcher", timeout=20000)
        page.get_by_role("checkbox", name="Exclude 1 Hz").uncheck()
        page.locator("#mfCompare").click()
        expect(page.get_by_text(re.compile(r"307\.2 kJ/mol"))).to_be_visible(timeout=20000)
        page.locator("#mfSave").click()
        expect(status).to_have_text(re.compile("Saved P3"), timeout=10000)
        results.append("multifrequency: per-frequency Tα; fit only after model/definition chosen; exclusion defers fit")

        # ---------------- CP4 batch
        page.locator('[data-sub="batch"]').click()
        choose(page, "#batchFrom", "Film A-1")
        for s in ("Film A-1", "Film A-2", "Film A-3", "Blend B", "Cycles"):
            page.get_by_role("checkbox", name=f"Include {s} in the batch").check()
        page.locator("#batchPreview").click()
        expect(status).to_have_text(re.compile("expected segment direction"), timeout=10000)
        choose(page, "#batchDir", "heating")
        page.get_by_role("checkbox", name="Exclude Blend B").check()
        page.get_by_role("textbox", name="Exclusion reason for Blend B").fill("two-peak blend")
        page.locator("#batchPreview").click()
        expect(status).to_have_text(re.compile("4 valid, 0 invalid, 1 excluded"), timeout=20000)
        expect(page.locator(".proto-results").last).to_contain_text("Film A-1:")
        # change a sample's recipe behind the preview: apply must refuse
        page.evaluate("""async () => { const r = await fetch('api/sample/Film%20A-2/recipe', {method: 'POST',
            headers: {'Content-Type': 'application/json'}, body: JSON.stringify({recipe: {segment: 0, reversal_threshold_c: 3}})});
            if (!r.ok) throw Error('recipe change failed'); }""")
        page.locator("#batchApply").click()
        expect(status).to_have_text(re.compile("preview is out of date"), timeout=10000)
        page.locator("#batchPreview").click()
        expect(status).to_have_text(re.compile("4 valid"), timeout=20000)
        page.locator("#batchApply").click()
        expect(status).to_have_text(re.compile(r"Applied to 4 sample\(s\)"), timeout=20000)
        results.append("batch: direction required, exclusion with reason, stale preview refused, applied to valid samples")

        # ---------------- saved, export, stale, project round trip
        page.locator('[data-sub="saved"]').click()
        expect(page.get_by_role("button", name="Export P4 CSV")).to_be_enabled(timeout=10000)
        for aid in ("P1", "P2", "P3", "P4"):
            for kind in ("CSV", "JSON"):
                with page.expect_download() as dl:
                    page.get_by_role("button", name=f"Export {aid} {kind}").click()
                path = Path(out_dir) / dl.value.suggested_filename
                dl.value.save_as(path)
                text = path.read_text(encoding="utf-8-sig")
                if kind == "JSON":
                    json.loads(text)
                else:
                    assert "# settings" in text and "# sources" in text, aid
        results.append("saved: CSV and JSON exports of hold, cycles, multifrequency and batch with settings and sources")
        with page.expect_download() as dl:
            page.locator("#saveBtn").click()
        proj = Path(out_dir) / dl.value.suggested_filename
        dl.value.save_as(proj)
        saved = json.loads(proj.read_text())
        assert len(saved["protocols"]["analyses"]) == 4 and len(saved["protocols"]["datasets"]) == 2
        page.evaluate("async () => { const r = await fetch('api/sample/Cycles', {method: 'DELETE'}); if (!r.ok) throw Error('delete failed'); }")
        page.reload(wait_until="networkidle")
        page.get_by_role("tab", name="Protocols", exact=True).click()
        page.locator('[data-sub="saved"]').click()
        expect(page.get_by_text(re.compile("stale: Source Cycles was removed")).first).to_be_visible(timeout=10000)
        expect(page.get_by_role("button", name="Export P2 CSV")).to_be_disabled()
        page.get_by_role("button", name="Confirm P2").click()
        expect(status).to_have_text(re.compile("not in the project"), timeout=10000)
        results.append("stale: removed source withholds results and export; confirm refused")
        page.locator("#openFile").set_input_files(str(proj))
        expect(status).to_have_text(re.compile("all analyses recomputed"), timeout=20000)
        page.get_by_role("tab", name="Protocols", exact=True).click()
        page.locator('[data-sub="saved"]').click()
        try:
            expect(page.get_by_text("current", exact=True)).to_have_count(4, timeout=10000)
        except AssertionError:
            print(page.locator("#protoBody").inner_text()); print(status.inner_text()); raise
        page.get_by_role("button", name="Open P3").click()
        expect(page.locator(".proto-summary")).to_contain_text("Apparent Ea 307.2 kJ/mol", timeout=10000)
        results.append("project: .vdma reopened, all four analyses current and recomputed")

        # ---------------- invalid import
        bad = Path(out_dir) / "bad_units.csv"
        bad.write_text("Time (s),Storage modulus E' (MPa)\n0,1\n1,2\n2,3\n3,4\n", encoding="utf-8")
        page.locator("#protoImport").click()
        page.locator("#protoFile").set_input_files(str(bad))
        page.get_by_role("combobox", name="Elapsed time column").select_option("0")
        page.get_by_role("combobox", name="Elapsed time unit").select_option("s")
        page.get_by_role("combobox", name="Storage modulus column").select_option("1")
        page.get_by_role("combobox", name="Storage modulus unit").select_option("kPa")
        page.locator("#protoKind").select_option("tensile")
        page.locator("#protoImportConfirm").click()
        expect(page.locator("#dialog .error")).to_contain_text("declares MPa", timeout=10000)
        page.get_by_role("combobox", name="Storage modulus unit").select_option("MPa")
        page.locator("#protoImportConfirm").click()
        expect(status).to_have_text(re.compile("Imported bad_units"), timeout=10000)
        results.append("import: header/declared unit conflict refused; corrected import accepted")
        page.screenshot(path=str(Path(out_dir) / "protocols.png"), full_page=True)
        assert not errors, errors
        browser.close()
    return results


def main():
    httpd = make_server(0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    out = os.environ.get("PROTOCOL_BROWSER_OUT") or tempfile.mkdtemp()
    try:
        for line in run(f"http://127.0.0.1:{httpd.server_address[1]}", out):
            print("PASS:", line)
    finally:
        httpd.shutdown()
        httpd.server_close()
    print("artifacts:", out)


if __name__ == "__main__":
    sys.exit(main())
