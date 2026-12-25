"""Chromium end-to-end check of the Tensile Studio extension in the production build (synthetic data only).

Run:  python -m validation.tensile_extension_browser   (needs vitrifit2/web/dist; leaves port 8000 free first)
Optional: CHROMIUM_EXECUTABLE=/path/to/chrome, TENSILE_E2E_SHOTS=<folder> to keep screenshots.

Covers: methods and corrections with plot and history, an explicit refusal, batch preview/apply, comparison with
coverage exclusion and CSV export, stale-result notice, cyclic import through the dialog, proposal/confirmation,
per-cycle and curve CSV, Figure Studio transfer and stale-transfer refusal, project save and reopen, and opening a
.vdma saved by the accepted 2.0 baseline.
"""
import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8000"
OLD = ROOT / "tests" / "fixtures" / "tensile_v45_demo.vdma"


def _download(page, frame_button):
    with page.expect_download() as d:
        frame_button.click()
    path = d.value.path()
    return d.value.suggested_filename, Path(path).read_text(encoding="utf-8-sig")


def studio(page):
    return next(f for f in page.frames if "mechanical-studio" in f.url)


def exercise(tmp):
    from vitrifit_dma.tensile_cyclic import synthetic_cyclic_csv
    shots = os.environ.get("TENSILE_E2E_SHOTS")
    cyc_file = Path(tmp) / "cyclic_upload.csv"
    cyc_file.write_text(synthetic_cyclic_csv(e_mpa=1.6, peaks=[0.4, 0.4, 0.8], softening=0.1, seed=7), encoding="utf-8")
    results = []
    with sync_playwright() as p:
        options = {"args": ["--no-sandbox"]}
        exe = os.environ.get("CHROMIUM_EXECUTABLE") or os.environ.get("CHROMIUM")
        if exe:
            options["executable_path"] = exe
        browser = p.chromium.launch(**options)
        page = browser.new_page(viewport={"width": 1600, "height": 1100}, accept_downloads=True)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(BASE + "/", wait_until="networkidle")
        page.get_by_role("button", name="DMA & Tensile", exact=True).click()
        fl = page.frame_locator('iframe[title="DMA and Tensile Studio"]')
        fl.get_by_role("button", name="Load synthetic demo").click()
        expect(fl.locator("#topTag")).to_be_visible(timeout=20000)
        frame = studio(page)

        def shot(name):
            if shots:
                Path(shots).mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(Path(shots) / f"{name}.png"), full_page=False)

        # --- accepted Tensile tab still works and its numbers are shown
        fl.get_by_role("tab", name="Tensile", exact=True).click()
        expect(fl.get_by_role("region", name="Tensile results")).to_be_visible(timeout=20000)
        accepted_e = frame.evaluate("fetch('api/state').then(r=>r.json()).then(s=>s.tensile.samples[0].items.find(i=>i.quantity==='young_modulus').value)")

        # --- CP2/CP3 methods and corrections
        fl.get_by_role("tab", name="Tensile methods", exact=True).click()
        expect(fl.locator("#tensileExt")).to_be_visible()
        fl.locator("#corrCompliance").check()
        fl.locator("#corrComplianceValue").fill("0.002")
        fl.locator("#corrToe").check()
        fl.locator("#mSecant").check()
        fl.locator("#mSecantA").fill("0")
        fl.locator("#mSecantB").fill("1")
        fl.locator("#mOffset").check()
        fl.locator("#mObserved").check()
        fl.locator("#mObservedDrop").fill("0.05")
        fl.locator("#mApply").click()
        res = fl.locator("#mResults")
        expect(res.get_by_text("Correction history (raw rows unchanged)")).to_be_visible(timeout=20000)
        expect(res.get_by_role("cell", name="compliance", exact=True)).to_be_visible()
        expect(res.get_by_role("cell", name="toe", exact=True)).to_be_visible()
        expect(res.get_by_role("cell", name="σy (offset)", exact=True)).to_be_visible()
        expect(res.get_by_text("no observed yield")).to_be_visible()
        expect(fl.locator("#mPlot svg path").first).to_be_visible(timeout=20000)
        expect(fl.locator("#mPlot svg circle").first).to_be_attached()
        shot("01_methods_corrections")
        after_e = frame.evaluate("fetch('api/state').then(r=>r.json()).then(s=>s.tensile.samples[0].items.find(i=>i.quantity==='young_modulus').value)")
        assert after_e == accepted_e, "accepted raw E changed"
        results.append("methods+corrections: history, offset yield, refused observed yield, plot; accepted E unchanged")
        # refusal: compliance on an extensometer signal
        fl.locator("#corrSignal").select_option("extensometer")
        fl.locator("#mApply").click()
        expect(res.get_by_text("crosshead displacement only")).to_be_visible(timeout=20000)
        fl.locator("#corrSignal").select_option("crosshead")
        fl.locator("#mApply").click()
        expect(res.get_by_text("Correction history (raw rows unchanged)")).to_be_visible(timeout=20000)
        results.append("extensometer compliance refused in the UI")

        # --- CP4 batch recipe
        fl.locator('[data-ext="batch"]').click()
        fl.locator("#batchPreview").click()
        expect(fl.get_by_text("Preview (not applied)")).to_be_visible(timeout=20000)
        fl.locator("#batchApply").click()
        expect(fl.locator("#status")).to_contain_text("Recipe applied", timeout=20000)
        results.append("batch preview then apply")

        # --- CP4 comparison, CSV, stale notice
        fl.locator('[data-ext="compare"]').click()
        fl.locator("#cmpLow").fill("1")
        fl.locator("#cmpHigh").fill("130")
        fl.locator("#cmpAvg").check()
        fl.locator("#cmpRun").click()
        box = fl.locator("#cmpMono")
        expect(box.get_by_text("insufficient coverage").first).to_be_visible(timeout=20000)
        expect(box.get_by_text("Group mean ± SD (opt-in; n = valid values used)")).to_be_visible()
        name, text = _download(page, fl.locator("#cmpCsv"))
        assert name == "tensile_comparison.csv" and "source_sha256" in text and "insufficient coverage" in text
        shot("02_compare")
        fl.locator('[data-ext="methods"]').click()
        fl.locator("#mSecantB").fill("2")
        fl.locator("#mApply").click()
        expect(fl.locator("#status")).to_contain_text("Methods and corrections saved", timeout=20000)
        fl.locator('[data-ext="compare"]').click()
        expect(fl.locator(".stale-note")).to_be_visible(timeout=20000)
        results.append("comparison: coverage exclusion, opt-in groups, CSV with hashes, stale notice after a change")

        # --- CP1 cyclic: import through the dialog, propose, confirm, export
        fl.locator('[data-ext="cyclic"]').click()
        fl.locator("#cycImport").click()
        fl.locator("#importFile").set_input_files(str(cyc_file))
        expect(fl.locator("#srcStress")).to_be_visible(timeout=20000)
        fl.locator("#srcStress").select_option("force")
        fl.locator("#srcStrain").select_option("displacement")
        fl.locator('[data-geom="width_mm"]').fill("4")
        fl.locator('[data-geom="thickness_mm"]').fill("1")
        fl.locator('[data-geom="gauge_length_mm"]').fill("20")
        fl.locator('[data-geom="gauge_length_mm"]').dispatch_event("change")
        fl.locator('[data-geom="width_mm"]').dispatch_event("change")
        fl.locator('[data-geom="thickness_mm"]').dispatch_event("change")
        fl.locator("#importConfirm").click()
        expect(fl.locator("#cycResults")).to_be_visible(timeout=20000)
        expect(fl.locator("#cycResults").get_by_text("No cycles confirmed yet")).to_be_visible()
        fl.locator("#cycAmp").fill("1")
        fl.locator("#cycPropose").click()
        expect(fl.locator(".proposal-note")).to_contain_text("Proposal only (not applied): 3 cycle(s)", timeout=20000)
        fl.locator("#cycRef").fill("0")
        fl.locator("#cycMatched").fill("30")
        fl.locator("#cycPeakTol").fill("0.1")
        fl.locator("#cycConfirm").click()
        expect(fl.locator(".cycles-table tbody tr")).to_have_count(3, timeout=20000)
        expect(fl.locator("#cycPlot svg path").nth(3)).to_be_attached(timeout=20000)
        shot("03_cyclic")
        name, text = _download(page, fl.locator("#cycCsv"))
        rows = list(csv.DictReader(io.StringIO(text)))
        assert name == "cyclic_cycles.csv" and len(rows) == 3 and all(float(r["net_cycle_work_j_m3"]) > 0 for r in rows)
        name, curve = _download(page, fl.locator("#cycCurveCsv"))
        assert curve.splitlines()[1].startswith("row_id,time_s,engineering_strain")
        results.append("cyclic: dialog import, proposal shown not applied, 3 confirmed cycles, per-cycle and curve CSV")

        # --- Figure Studio transfer and stale-transfer refusal
        frame.evaluate("""fetch('api/tensile/cyclic/sample/cyclic_upload/recipe',{method:'POST',headers:{'Content-Type':'application/json'},
            body:JSON.stringify({recipe:{reference_stress:{value:0,unit:'MPa'}}})})""")
        fl.locator("#send-cyclic").click()
        expect(fl.locator("#status")).to_contain_text("changed since it was displayed", timeout=20000)
        results.append("stale cyclic transfer refused")
        fl.get_by_role("tab", name="Tensile", exact=True).click()
        fl.get_by_role("tab", name="Tensile methods", exact=True).click()
        fl.locator('[data-ext="methods"]').click()
        fl.locator("#send-monotonic").click()
        composer = page.get_by_role("region", name="Figure Composer")
        expect(composer).to_be_visible(timeout=30000)
        expect(page.get_by_text("Source not saved in the Research Library").first).to_be_visible(timeout=30000)
        shot("04_figure_studio")
        results.append("monotonic curves arrive in Figure Studio through the existing snapshot contract")
        page.get_by_role("button", name="← Back to source").click()
        fl = page.frame_locator('iframe[title="DMA and Tensile Studio"]')
        expect(fl.locator("#tensileExt, #main").first).to_be_visible(timeout=20000)
        frame = studio(page)

        # --- save and reopen (.vdma), then an accepted-2.0 project
        before = frame.evaluate("fetch('api/state').then(r=>r.json())")
        expect(fl.locator("#saveBtn")).to_be_visible(timeout=20000)
        with page.expect_download() as d:
            fl.locator("#saveBtn").click()
        saved = Path(tmp) / "roundtrip.vdma"
        d.value.save_as(saved)
        project = json.loads(saved.read_text(encoding="utf-8"))
        assert len(project["tensile"]["cyclic"]["samples"]) == 1 and project["tensile"]["samples"][0]["mechanics"]["corrections"]["toe"]
        fl.locator("#newBtn").click()
        fl.get_by_role("button", name="New project").click()
        fl.get_by_role("tab", name="DMA ramp", exact=True).click()  # the studio is kept on the page the plot was sent from
        expect(fl.get_by_text("No DMA data yet")).to_be_visible(timeout=20000)
        fl.locator("#openFile").set_input_files(str(saved))
        expect(fl.locator("#status")).to_contain_text("Opened", timeout=30000)
        after = frame.evaluate("fetch('api/state').then(r=>r.json())")
        key = lambda st: [(s["sample_id"], s["mechanics_result"]["inputs_sha256"], json.dumps(s["items"])) for s in st["tensile"]["samples"]]
        ckey = lambda st: [(s["sample_id"], s["analysis"]["inputs_sha256"], json.dumps(s["analysis"]["cycles"])) for s in st["tensile"]["cyclic"]["samples"]]
        if key(after) != key(before) or ckey(after) != ckey(before):
            for a, b in zip(key(after) + ckey(after), key(before) + ckey(before)):
                if a != b:
                    print("DIFF", a[0], a[1], b[1], a[2] == b[2], a[2][:300], b[2][:300])
            for st in (before, after):
                c = st["tensile"]["cyclic"]["samples"][0]
                print("CYC", c["data_sha256"][:10], json.dumps(c["recipe"]), json.dumps(c["geometry"]), c["analysis"]["inputs_sha256"][:10])
            raise AssertionError("round trip changed results")
        results.append("save/reopen: identical inputs and results for monotonic and cyclic specimens")
        # --- a project of Owner Previews 1 to 4 did not name the rules: the tangent modulus is marked until applied again
        first = project["tensile"]["samples"][0]
        first["mechanics"]["tangent"] = {"strain_center": 0.05, "half_width": 0.02}
        for s in project["tensile"]["samples"]:
            s.pop("mechanics_version", None)
        earlier = Path(tmp) / "earlier.vdma"
        earlier.write_text(json.dumps(project), encoding="utf-8")
        fl.locator("#openFile").set_input_files(str(earlier))
        expect(fl.locator("#outdatedNote")).to_contain_text("E tan", timeout=30000)
        fl.locator("#dialog").get_by_role("button", name="Close").last.click()
        fl.get_by_role("tab", name="Tensile methods", exact=True).click()
        fl.get_by_role("tab", name="Methods & corrections").click()
        fl.locator("#extSpecimen").select_option(first["sample_id"])
        expect(fl.locator(".outdated-note")).to_contain_text("E tan", timeout=20000)
        expect(fl.locator("#mResults")).to_contain_text("vitrifit-tensile-mechanics-3")
        fl.locator("#mApply").click()
        expect(fl.locator(".outdated-note")).to_have_count(0, timeout=20000)
        results.append("earlier preview: tangent modulus recalculated and marked until the methods are applied again")
        fl.locator("#openFile").set_input_files(str(OLD))
        expect(fl.locator("#status")).to_contain_text("all analyses recomputed", timeout=30000)
        old = frame.evaluate("fetch('api/state').then(r=>r.json())")
        ref = json.loads((ROOT / "tests/fixtures/tensile_v45_reference.json").read_text(encoding="utf-8"))
        for s in old["tensile"]["samples"]:
            assert s["data_sha256"] == ref["data_sha256"][s["sample_id"]]
            for got, want in zip(s["items"], ref["items"][s["sample_id"]]):
                assert {k: v for k, v in got.items() if k != "value"} == {k: v for k, v in want.items() if k != "value"}
                assert got["value"] == want["value"] or abs(got["value"] - want["value"]) <= 1e-12 * abs(want["value"])
            assert len(s["items"]) == len(ref["items"][s["sample_id"]])
        assert old["tensile"]["cyclic"]["samples"] == []
        fl.get_by_role("tab", name="Tensile methods", exact=True).click()
        expect(fl.locator("#mResults")).to_be_visible(timeout=20000)
        results.append("accepted-2.0 .vdma opens with identical data hashes and monotonic results")
        assert not errors, errors
        browser.close()
    return results


def main():
    if not (ROOT / "vitrifit2/web/dist/index.html").is_file():
        raise SystemExit("Build the web app first: cd vitrifit2/web && npm ci && npm run build")
    with tempfile.TemporaryDirectory() as tmp:
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--host", "127.0.0.1", "--port", "8000"],
                                env={**os.environ, "VITRIFIT2_DATA_DIR": tmp, "VITRIFIT2_PROFILE": "full"},
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=ROOT)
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
            for line in exercise(tmp):
                print("PASS:", line)
        finally:
            proc.terminate()
            proc.wait(timeout=15)


if __name__ == "__main__":
    main()
