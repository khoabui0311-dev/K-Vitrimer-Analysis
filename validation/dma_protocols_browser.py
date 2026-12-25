"""Chromium end-to-end check of the DMA Studio protocol workflows on synthetic data only.

Run: python -m validation.dma_protocols_browser   (CHROMIUM_EXECUTABLE selects the browser binary)
Starts the standalone studio server on a free loopback port with an empty workspace. Covers the
isothermal hold, cycle, multifrequency and batch workflows, invalid inputs, stale results, CSV/JSON
export and .vdma save/open. Settings are entered by typing keys (not by setting the value in one step), so a
field that loses focus while typing fails the check. Also covers the review findings F1–F4: hold batches pool only
physically identical holds (mixed s/min and °C/K positive control), cycle selections stay bound to their proposed
rows, edits in the DMA ramp tab make Protocols results stale, and typing after a preview keeps focus.
"""
import base64
import math
import json
import os
import re
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from vitrifit_dma.server import make_server


def type_in(page, target, value):
    """Type like a user: click, select all, delete, type each key; the field must keep focus and the whole value."""
    loc = page.locator(target) if isinstance(target, str) else target
    loc.click()
    page.keyboard.press("Control+A")
    page.keyboard.press("Backspace")
    page.keyboard.type(str(value), delay=15)
    expect(loc).to_have_value(str(value))
    expect(loc).to_be_focused()


fill = type_in


def hold_file(out_dir, name, *, time_unit, temp_unit):
    """Known answer: E′ = 2000 MPa (1 − 0.006 t/min) on a 1 min grid, 0–60 min, at 150 °C (423.15 K)."""
    scale = 60 if time_unit == "s" else 1
    temp = "150.0" if temp_unit == "°C" else "423.15"
    lines = [f"Time ({time_unit}),Temperature ({temp_unit}),Storage modulus E' (MPa)"]
    lines += [f"{m * scale},{temp},{2000 * (1 - 0.006 * m)!r}" for m in range(61)]
    path = Path(out_dir) / f"{name}.csv"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def constant_hold_file(out_dir, name, temp_c, k_per_min):
    """Review file: E′ = 2000 MPa (1 − k t), one row per minute, 0–60 min, measured temperature constant in °C."""
    lines = ["Time (min),Temperature (°C),Storage modulus E' (MPa)"]
    lines += [f"{m},{temp_c},{2000 * (1 - k_per_min * m)!r}" for m in range(61)]
    path = Path(out_dir) / f"{name}.csv"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def import_protocol_file(page, path, *, time_unit, temp_unit):
    page.locator("#protoImport").click()
    page.locator("#protoFile").set_input_files(str(path))
    page.get_by_role("combobox", name="Elapsed time column").select_option("0")
    page.get_by_role("combobox", name="Elapsed time unit").select_option(time_unit)
    page.get_by_role("combobox", name="Temperature column").select_option("1")
    page.get_by_role("combobox", name="Temperature unit").select_option(temp_unit)
    page.get_by_role("combobox", name="Storage modulus column").select_option("2")
    page.get_by_role("combobox", name="Storage modulus unit").select_option("MPa")
    page.locator("#protoKind").select_option("tensile")
    page.locator("#protoImportConfirm").click()
    expect(page.locator("#status")).to_have_text(re.compile(f"Imported {path.stem}"), timeout=10000)


def small_reversal_csv():
    """Heat 30→42 °C, reverse to 40 °C, heat to 180 °C, cool, heat again (review F2 geometry; synthetic)."""
    temps = ([float(x) for x in range(30, 43)] + [41.0, 40.0] + [float(x) for x in range(41, 181)]
             + [float(x) for x in range(179, 29, -1)] + [float(x) for x in range(31, 181)])
    rows, t = [], 0.0
    for k, tc in enumerate(temps):
        tm, ta = (100, 110) if k >= 305 else (95, 105)
        e1 = 8 + (2500 - 8) / (1 + math.exp((tc - tm) / 6))
        tan = 0.015 + 0.9 * math.exp(-((tc - ta) / 9) ** 2)
        rows.append(f"{t},{tc},{e1},{tan * e1},{tan}")
        t += 0.5
    head = "Time (min),Temperature (°C),Storage modulus E' (MPa),Loss modulus E'' (MPa),Tan delta"
    return (head + "\n" + "\n".join(rows) + "\n").encode("utf-8")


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
        names = iter(["Hold A", "Cycles A", "Multi A", "Batch A", "Hold S", "Hold batch"] + ["extra"] * 10)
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
        type_in(page, "#holdRef", 600)                     # F4: every key lands; focus stays in the field
        expect(page.get_by_role("alert")).to_contain_text("out of date")
        expect(page.locator("#holdSave")).to_be_disabled()
        type_in(page, "#holdRef", 0)
        page.locator("#holdPreview").click()
        expect(page.get_by_role("alert")).to_have_count(0, timeout=10000)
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
        type_in(page, page.get_by_role("textbox", name="Role of Cycles H1"), "before hold")
        type_in(page, page.get_by_role("textbox", name="Role of Cycles H2"), "after hold")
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
        expect(page.locator(".proto-results").first).to_contain_text("line-")          # rows actually used
        results.append("cycles: H1/C1/H2 proposed, missing step refused, same-direction comparison, overlay, saved")

        # ---------------- F2: a selection stays bound to its proposed rows
        b64 = base64.b64encode(small_reversal_csv()).decode()
        page.evaluate("""async b64 => { const r = await fetch('api/import', {method: 'POST', headers: {'Content-Type':
            'application/json'}, body: JSON.stringify({filename: 'Rev.csv', label: 'Rev', data_base64: b64, mapping: {time: 0,
            temperature: 1, storage: 2, loss: 3, tan_delta: 4}, units: {temperature: '°C', modulus: 'MPa', time: 'min'},
            options: {encoding: 'utf-8', delimiter: ',', decimal: '.', skip_lines: 0, header_rows: 1}})});
            if (!r.ok) throw Error(await r.text()); }""", b64)
        page.reload(wait_until="networkidle")
        page.get_by_role("tab", name="Protocols", exact=True).click()
        page.locator('[data-sub="cycles"]').click()
        type_in(page, "#cycThr", 1.5)
        page.locator("#cycPropose").click()
        h2 = page.get_by_role("row").filter(has=page.get_by_role("checkbox", name="Use Rev H2"))
        expect(h2).to_contain_text("line-17–line-156", timeout=20000)          # H2 after the small reversal
        page.get_by_role("checkbox", name="Use Rev H2").check()
        type_in(page, page.get_by_role("textbox", name="Role of Rev H2"), "before hold")
        type_in(page, "#cycTaLo", 80)
        type_in(page, "#cycTaHi", 135)
        page.locator("#cycCompare").click()
        expect(page.locator(".proto-results").first).to_contain_text("line-17–line-156", timeout=20000)
        expect(page.locator(".proto-results").first).to_contain_text("105 °C")
        type_in(page, "#cycThr", 5)                                            # a new threshold, same view
        expect(page.locator("#cycProposalStale")).to_be_visible()
        expect(page.locator("#cycCompare")).to_be_disabled()
        expect(page.locator("#cycSave")).to_be_disabled()
        page.locator("#cycPropose").click()
        h2 = page.get_by_role("row").filter(has=page.get_by_role("checkbox", name="Use Rev H2"))
        expect(h2).not_to_contain_text("line-17–line-156", timeout=20000)      # H2 is now the final heating
        expect(page.get_by_role("checkbox", name="Use Rev H2")).not_to_be_checked()
        expect(page.get_by_role("textbox", name="Role of Rev H2")).to_have_value("")
        moved = page.evaluate("""async () => { const r = await fetch('api/protocols/cycles/preview', {method: 'POST',
            headers: {'Content-Type': 'application/json'}, body: JSON.stringify({spec: {reversal_threshold_c: 5,
            entries: [{sample_id: 'Rev', segment_index: 2, row_id_start: 'line-17', row_id_end: 'line-156', role: 'x'}],
            references: {}, transitions: [{kind: 'tan_delta_peak', label: 'Tα', t_low: 80, t_high: 135}]}})});
            return await r.json(); }""")
        assert not moved["rows"][0]["valid"] and "Propose segments again" in moved["rows"][0]["reason"], moved
        results.append("F2: new threshold blocks comparison until re-proposed; selection not carried to other rows; "
                       "server refuses moved rows; rows used are shown")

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
        type_in(page, page.get_by_role("textbox", name="Exclusion reason for Blend B"), "two-peak blend")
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

        # ---------------- F3: an edit in the DMA ramp tab makes Protocols results stale
        page.locator('[data-sub="cycles"]').click()
        page.locator("#cycPropose").click()
        page.get_by_role("checkbox", name="Use Rev H2").check()
        page.locator("#cycCompare").click()
        expect(page.locator(".proto-results").first).to_contain_text("Rev", timeout=20000)
        page.locator('[data-sub="saved"]').click()
        page.get_by_role("button", name="Open P4").click()
        expect(page.locator(".proto-summary")).to_contain_text("4 valid", timeout=10000)
        page.get_by_role("tab", name="DMA ramp", exact=True).click()
        page.locator("aside, nav, #sidebar").get_by_text("Film A-2", exact=True).first.click()
        if page.locator("#settingsBtn").get_attribute("aria-expanded") != "true":
            page.locator("#settingsBtn").click()
        page.get_by_role("button", name="Remove Tα").first.click()
        expect(status).to_have_text(re.compile("Window removed"), timeout=10000)
        page.get_by_role("tab", name="Protocols", exact=True).click()
        row = page.get_by_role("row").filter(has=page.get_by_role("button", name="Open P4"))
        expect(row).to_contain_text("stale: Source Film A-2 changed", timeout=10000)
        expect(page.get_by_role("button", name="Confirm P4")).to_be_visible()
        expect(page.get_by_role("button", name="Export P4 CSV")).to_be_disabled()
        expect(page.locator(".proto-summary")).to_have_count(0)            # old values not shown as current
        expect(page.get_by_role("alert").first).to_contain_text("changed since this analysis was saved")
        page.locator('[data-sub="cycles"]').click()                         # a draft computed before the edit
        expect(page.get_by_role("alert")).to_contain_text("studio data or recipes changed")
        expect(page.locator("#cycSave")).to_be_disabled()
        expect(page.locator("#cycThr")).to_have_value("5")                  # draft inputs kept
        page.locator('[data-sub="saved"]').click()
        page.get_by_role("button", name="Confirm P4").click()
        expect(status).to_have_text(re.compile("P4 confirmed"), timeout=20000)
        expect(page.get_by_role("button", name="Export P4 CSV")).to_be_enabled()
        results.append("F3: DMA ramp edit marks saved and draft results stale, export withheld, inputs kept; "
                       "confirm on current data")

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
        assert "Rev" in {s["sample_id"] for s in saved["samples"]}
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

        # ---------------- a project of Owner Previews 1 to 4: results of the older rules are withheld until confirmed
        earlier = json.loads(json.dumps(saved))
        earlier["protocols"]["protocol_version"] = "vitrifit-dma-protocols-1"
        for a in earlier["protocols"]["analyses"]:
            a.pop("protocol_version")
        (Path(out_dir) / "earlier.vdma").write_text(json.dumps(earlier), encoding="utf-8")
        page.locator("#openFile").set_input_files(str(Path(out_dir) / "earlier.vdma"))
        expect(page.locator("#outdatedNote")).to_contain_text("(P1)", timeout=20000)
        expect(page.locator("#outdatedNote")).to_contain_text("(P2)")
        page.locator("#dialog").get_by_role("button", name="Close").last.click()
        page.get_by_role("tab", name="Protocols", exact=True).click()
        page.locator('[data-sub="saved"]').click()
        for aid in ("P1", "P2"):
            row = page.get_by_role("row").filter(has=page.get_by_role("button", name=f"Open {aid}"))
            expect(row).to_contain_text("Outdated: calculated with vitrifit-dma-protocols-1", timeout=10000)
            expect(page.get_by_role("button", name=f"Export {aid} CSV")).to_be_disabled()
        expect(page.get_by_text("current", exact=True)).to_have_count(2)          # no hold and no value at a temperature
        page.get_by_role("button", name="Confirm P1").click()
        expect(status).to_have_text(re.compile("P1 confirmed"), timeout=20000)
        expect(page.get_by_role("button", name="Export P1 CSV")).to_be_enabled()
        expect(page.get_by_text("current", exact=True)).to_have_count(3)
        page.screenshot(path=str(Path(out_dir) / "outdated_protocols.png"))
        results.append("earlier preview: hold and value at a temperature withheld as outdated, others current; confirmed one by one")

        # ---------------- R1: a cycle record saved before row binding is withheld and re-selected in place
        old = json.loads(json.dumps(saved))
        p2 = next(a for a in old["protocols"]["analyses"] if a["id"] == "P2")
        for e in p2["spec"]["entries"]:
            e.pop("row_id_start"), e.pop("row_id_end")
        page.evaluate("""async t => { const r = await fetch('api/project', {method: 'POST', headers: {'Content-Type':
            'application/json'}, body: t}); if (!r.ok) throw Error(await r.text()); }""", json.dumps(old))
        page.reload(wait_until="networkidle")
        page.get_by_role("tab", name="Protocols", exact=True).click()
        page.locator('[data-sub="saved"]').click()
        row = page.get_by_role("row").filter(has=page.get_by_role("button", name="Open P2"))
        expect(row).to_contain_text("withheld: Confirm the rows of cycle 1", timeout=10000)
        expect(row).not_to_contain_text("current")
        expect(page.get_by_role("button", name="Export P2 CSV")).to_be_disabled()
        expect(page.get_by_role("button", name="Export P2 JSON")).to_be_disabled()
        expect(page.get_by_role("button", name="Confirm P2")).to_have_count(0)
        expect(page.get_by_text("current", exact=True)).to_have_count(3)
        page.get_by_role("button", name="Re-select cycles of P2").click()
        expect(page.locator("#cycReplaceNote")).to_contain_text("Cycles segment 0 (before hold), heating reference")
        expect(page.locator("#cycThr")).to_have_value("2")                       # saved settings loaded
        expect(page.locator("#cycStep")).to_have_value("2")
        expect(page.locator("#cycSegments input[type=checkbox]")).to_have_count(0)   # nothing selected for you
        expect(page.locator("#cycSave")).to_be_disabled()
        page.locator("#cycPropose").click()
        expect(page.get_by_role("checkbox", name="Use Cycles H2")).to_be_visible(timeout=20000)
        for cyc in ("H1", "C1", "H2"):
            expect(page.get_by_role("checkbox", name=f"Use Cycles {cyc}")).not_to_be_checked()
            page.get_by_role("checkbox", name=f"Use Cycles {cyc}").check()
        type_in(page, page.get_by_role("textbox", name="Role of Cycles H1"), "before hold")
        type_in(page, page.get_by_role("textbox", name="Role of Cycles H2"), "after hold")
        page.get_by_role("radio", name="Reference heating: Cycles H1").check()
        page.locator("#cycCompare").click()
        expect(page.locator(".proto-results").first).to_contain_text("after hold", timeout=20000)
        expect(page.locator("#cycSave")).to_have_text("Save as P2")
        page.locator("#cycSave").click()
        expect(status).to_have_text(re.compile("Saved P2 again with its re-selected rows"), timeout=10000)
        expect(page.locator("#cycReplaceNote")).to_have_count(0)
        page.locator('[data-sub="saved"]').click()
        expect(page.get_by_text("current", exact=True)).to_have_count(4, timeout=10000)
        expect(page.get_by_role("button", name=re.compile(r"^Open P\d+$"))).to_have_count(4)   # replaced, not added
        expect(page.get_by_role("button", name="Export P2 CSV")).to_be_enabled()
        st = page.evaluate("async () => (await (await fetch('api/protocols/analysis/P2')).json())")
        assert all(e.get("row_id_start") for e in st["analysis"]["spec"]["entries"]) and st["result"], st["error"]
        page.locator("#openFile").set_input_files(str(proj))                     # back to the saved project
        expect(status).to_have_text(re.compile("all analyses recomputed"), timeout=20000)
        results.append("R1: old cycle record withheld (not current), export disabled; re-selected by the researcher "
                       "and saved in place as P2")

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

        # ---------------- F1: hold batches pool only physically identical holds
        for name, tu, te in (("hold_s", "s", "°C"), ("hold_min_k", "min", "K"), ("hold_s_short", "s", "°C")):
            import_protocol_file(page, hold_file(out_dir, name, time_unit=tu, temp_unit=te), time_unit=tu, temp_unit=te)
        page.locator('[data-sub="hold"]').click()
        choose(page, "#holdDataset", "hold_s")
        choose(page, "#holdSignal", "storage")
        for sel, v in (("#holdStart", 0), ("#holdDuration", 3600), ("#holdRef", 0)):
            type_in(page, sel, v)
        choose(page, "#holdMethod", "exact_row")
        page.locator("#holdPreview").click()
        expect(page.get_by_text(re.compile(r"retention 64 %"))).to_be_visible(timeout=10000)
        page.locator("#holdSave").click()
        expect(status).to_have_text(re.compile("Saved P5"), timeout=10000)
        page.locator('[data-sub="batch"]').click()
        choose(page, "#batchKind", "hold")
        choose(page, "#batchFrom", "P5")
        page.get_by_role("checkbox", name="Include hold_s in the batch").check()
        page.get_by_role("checkbox", name="Include hold_min_k in the batch").check()
        type_in(page, page.get_by_role("spinbutton", name="duration for hold_min_k"), 60)    # 60 min = 3600 s
        page.locator("#batchPreview").click()
        expect(status).to_have_text(re.compile("2 valid, 0 invalid"), timeout=20000)
        summary = page.locator(".proto-results").last
        end = summary.get_by_role("row").filter(has_text=re.compile("^retention at end of hold"))
        expect(end).to_contain_text("64", timeout=10000)
        expect(end).to_contain_text("end 3600 s")
        expect(end).not_to_contain_text("withheld")
        page.get_by_role("checkbox", name="Include hold_s_short in the batch").check()
        type_in(page, page.get_by_role("spinbutton", name="duration for hold_s_short"), 600)  # a 10 min hold
        page.locator("#batchPreview").click()
        expect(status).to_have_text(re.compile("3 valid, 0 invalid"), timeout=20000)
        end = page.locator(".proto-results").last.get_by_role("row").filter(has_text=re.compile("^retention at end of hold"))
        expect(end).to_contain_text("withheld: Mean and SD withheld")
        expect(end).to_contain_text("hold end differs (hold_s 3600 s, hold_min_k 3600 s, hold_s_short 600 s)")
        expect(end).to_contain_text("hold_s_short: 94")                                       # individual value kept
        page.locator("#batchApply").click()
        expect(status).to_have_text(re.compile(r"Applied to 3 sample\(s\)"), timeout=20000)
        batch_id = re.search(r"saved as (P\d+)", status.inner_text()).group(1)
        page.locator('[data-sub="saved"]').click()
        with page.expect_download() as dl:
            page.get_by_role("button", name=f"Export {batch_id} CSV").click()
        text = (Path(out_dir) / "batch_f1.csv")
        dl.value.save_as(text)
        import csv
        import io
        rows = list(csv.reader(io.StringIO(text.read_text(encoding="utf-8-sig"))))
        head = next(i for i, r in enumerate(rows) if r and r[0] == "summary_label")
        end_row = next(dict(zip(rows[head], r)) for r in rows[head + 1:] if r and r[0] == "retention at end of hold")
        assert end_row["mean"] == "" and end_row["sd"] == "" and end_row["valid"] == "False", end_row
        assert "hold end differs" in end_row["reason"] and json.loads(end_row["conditions"]) is None, end_row
        assert [i["value"] for i in json.loads(end_row["individual"])] == [64.0, 64.0, 94.0], end_row
        results.append("F1: mixed s/min and °C/K holds pool when physically equal; a different end time withholds "
                       "mean/SD with the reason in UI and CSV, individual values kept")

        # ---------------- F1: measured hold temperatures (H150 / H180, set point empty)
        for name, temp, k in (("H150", 150.0, 0.006), ("H180", 180.0, 0.005)):
            import_protocol_file(page, constant_hold_file(out_dir, name, temp, k), time_unit="min", temp_unit="°C")
        page.locator('[data-sub="hold"]').click()
        choose(page, "#holdDataset", "H150")
        choose(page, "#holdSignal", "storage")
        for sel, v in (("#holdStart", 0), ("#holdDuration", 60), ("#holdRef", 0)):
            type_in(page, sel, v)
        choose(page, "#holdMethod", "exact_row")
        page.locator("#holdPreview").click()
        expect(page.get_by_role("row").filter(has_text="Measured temperature in the hold")).to_contain_text(
            "mean 150 °C, range 150–150 °C, hold rows line-2–line-62", timeout=10000)
        page.locator("#holdSave").click()
        expect(status).to_have_text(re.compile(r"Saved P\d+"), timeout=10000)
        hold_id = re.search(r"P\d+", status.inner_text()).group(0)
        page.locator('[data-sub="batch"]').click()
        for name in ("hold_s", "hold_min_k", "hold_s_short"):
            page.get_by_role("checkbox", name=f"Include {name} in the batch").uncheck()
        choose(page, "#batchFrom", hold_id)
        for name in ("H150", "H180"):
            page.get_by_role("checkbox", name=f"Include {name} in the batch").check()
        tolerance = page.locator("#batchTempTol")
        expect(tolerance).to_have_value("")                       # no default and no suggested value
        assert tolerance.get_attribute("placeholder") is None
        end = page.locator(".proto-results").last.get_by_role("row").filter(has_text=re.compile("^retention at end of hold"))

        def preview_batch():
            page.locator("#batchPreview").click()
            expect(status).to_have_text(re.compile("2 valid, 0 invalid"), timeout=20000)
        preview_batch()
        expect(end).to_contain_text("withheld: Mean and SD withheld: measured temperatures differ")
        expect(end).to_contain_text("largest difference 30 °C")
        expect(end).to_contain_text("H150: 64; H180: 70")
        expect(page.locator(".proto-results").first.get_by_role("row").filter(has_text=re.compile("^H180"))).to_contain_text(
            "mean 180 °C, range 180–180 °C, hold rows line-2–line-62")
        for bad in ("-5", "abc", "Infinity", "NaN", "1,5"):
            type_in(page, tolerance, bad)
            expect(page.locator("#batchApply")).to_be_disabled()  # a changed tolerance marks the preview out of date
            page.locator("#batchPreview").click()
            expect(status).to_have_text(re.compile("tolerance must be a finite number"), timeout=10000)
        type_in(page, tolerance, "29.9")
        preview_batch()
        expect(end).to_contain_text("the researcher's tolerance is 29.9 °C")
        expect(end).to_contain_text("withheld")
        type_in(page, tolerance, "30")
        preview_batch()
        expect(end).not_to_contain_text("withheld")
        expect(end).to_contain_text("67")
        expect(end).to_contain_text("4.243")
        expect(end).to_contain_text("the researcher's tolerance is 30 °C")
        expect(page.locator("#batchTolUsed")).to_contain_text("30 °C (researcher’s choice)")
        page.screenshot(path=str(Path(out_dir) / "measured_temperature.png"), full_page=True)
        page.locator("#batchApply").click()
        expect(status).to_have_text(re.compile(r"Applied to 2 sample\(s\)"), timeout=20000)
        batch_id = re.search(r"saved as (P\d+)", status.inner_text()).group(1)
        page.locator('[data-sub="saved"]').click()
        got = {}
        for fmt in ("CSV", "JSON"):
            with page.expect_download() as dl:
                page.get_by_role("button", name=f"Export {batch_id} {fmt}").click()
            got[fmt] = Path(out_dir) / f"measured_temperature.{fmt.lower()}"
            dl.value.save_as(got[fmt])
        rows = list(csv.reader(io.StringIO(got["CSV"].read_text(encoding="utf-8-sig"))))
        head = next(i for i, r in enumerate(rows) if r and r[0] == "sample_id")
        h180 = next(dict(zip(rows[head], r)) for r in rows[head + 1:] if r and r[0] == "H180")
        assert [h180[f"measured_temperature_{k}_c"] for k in ("mean", "min", "max")] == ["180.0"] * 3, h180
        head = next(i for i, r in enumerate(rows) if r and r[0] == "summary_label")
        end_row = next(dict(zip(rows[head], r)) for r in rows[head + 1:] if r and r[0] == "retention at end of hold")
        assert end_row["n"] == "2" and end_row["measured_temperature_tolerance_c"] == "30.0", end_row
        assert "largest difference 30 °C" in end_row["measured_temperature_check"], end_row
        body = json.loads(got["JSON"].read_text(encoding="utf-8"))
        assert body["analysis"]["spec"]["temperature_tolerance_c"] == 30
        assert [r["measured_temperature"]["mean_c"] for r in body["result"]["rows"]] == [150, 180]
        results.append("F1: holds measured at 150 and 180 °C are shown and not averaged without a tolerance; bad tolerances "
                       "are refused; 30 °C entered by the user pools and is recorded in the page, CSV and JSON")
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
