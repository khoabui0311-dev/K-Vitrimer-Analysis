"""Browser gate of DSC in VitriFit 3 (synthetic data only). Started by validation/v3_analysis_browser.py.

A  an instrument workbook with heating, cooling and a hold: three curves told apart, mass, rate and direction read from it,
   glass transition by typed and by dragged intervals, the same analysis for the other scan, undo, stale marks
B  figure, save, reopen: the same numbers, nothing calculated again
C  a temperature that repeats is refused until its rows are left out by choice
"""
import re
import tempfile
from pathlib import Path

from openpyxl import Workbook
from playwright.sync_api import expect

BASE = "http://127.0.0.1:8030"
STEPS = [("Ramp to 180", range(0, 361), 1), ("Isothermal", [360] * 20, 1), ("Ramp to 0", range(360, -1, -1), -1), ("Ramp to 180-2", range(0, 361), 1)]


def heat(t, sign):
    """W/g, exotherm up: a step at 80 °C and a melting peak at 140 °C on heating."""
    step = min(1, max(0, (t - 70) / 20))
    return -sign * (.2 + .1 * step + (.5 * max(0, 1 - abs(t - 140) / 8) if sign > 0 else 0))


def instrument_file(folder):
    book = Workbook()
    details = book.active
    details.title = "Details"
    for row in (("Sample Name", "Material A"), ("Sample Mass", "5,00 mg"), ("Exotherm Direction", "Up")):
        details.append(row)
    for name, half, sign in STEPS:
        sheet = book.create_sheet(name)
        sheet.append([name.replace("Ramp", "Ramp 10,00 °C/min")])
        sheet.append(["Time", "Temperature", "Heat Flow (Normalized)"])
        sheet.append(["min", "°C", "W/g"])
        for i, h in enumerate(half):
            sheet.append([i / 20, h / 2, heat(h / 2, sign)])
    path = Path(folder) / "Material A.xlsx"
    book.save(path)
    return path


def run(browser, shots):
    problems, calls = [], []
    context = browser.new_context(viewport={"width": 1366, "height": 860}, device_scale_factor=2 if shots else 1, accept_downloads=True)
    context.add_init_script("delete window.showSaveFilePicker; delete window.showOpenFilePicker;")
    page = context.new_page()
    page.set_default_timeout(15_000)
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" and "422" not in m.text else None)
    page.on("request", lambda r: calls.append(r.url) if r.url.endswith("/run") else None)
    button = lambda name, **more: page.get_by_role("button", name=name, **more)
    result = lambda: page.locator("tbody dd").all_inner_texts()

    def shot(name):
        if shots:
            page.wait_for_timeout(500)
            page.screenshot(path=str(Path(shots) / f"{name}.png"), full_page=True)

    def interval(name, a, b):
        for side, value in (("from", a), ("to", b)):
            field = page.get_by_label(f"{name}, {side} (°C)")
            field.fill(str(value))
            field.press("Enter")

    with tempfile.TemporaryDirectory() as folder:
        # A
        page.goto(BASE)
        page.get_by_role("button", name=re.compile("^DSC")).click()
        page.set_input_files('input[aria-label="Data files"]', str(instrument_file(folder)))
        for name in ("heating 1", "cooling", "heating 2"):
            expect(page.get_by_label(f"Name of Material A, {name}", exact=True)).to_be_visible()
        expect(page.get_by_text("1 step without a temperature scan was not used (Isothermal)")).to_be_visible()
        expect(page.get_by_label("Endothermic direction of Material A, heating 1")).to_have_value("endo-down")
        expect(page.get_by_label("Sample mass of Material A, heating 1")).to_have_value("5")
        expect(page.get_by_label("Scan rate of Material A, heating 1")).to_have_value("10")
        shot("dsc-1-data")
        button("Confirm 3 curves and continue").click()
        button("+ Glass transition").click()
        interval("Baseline before the step", 20, 60)
        interval("Baseline after the step", 100, 125)
        interval("Range used", 10, 128)
        button("Calculate", exact=True).click()
        expect(page.locator("tbody dd").first).to_have_text("80 °C")
        expect(page.locator("tbody dd").nth(1)).to_have_text("0.6 J/(g·K)")
        button("Same analysis for the other curves").click()
        expect(page.get_by_text("added to 1 other curve")).to_be_visible()
        expect(page.get_by_text("Not added to Material A, cooling")).to_be_visible()
        button("Calculate", exact=True).click()
        expect(page.get_by_text("Current", exact=True)).to_have_count(2)
        # A dragged line makes the result stale and can be undone
        line = page.locator(".shapelayer path[style*='rgb(37, 99, 235)']").last.bounding_box()
        page.mouse.move(line["x"] + line["width"] / 2, line["y"] + 150)
        page.mouse.down()
        page.mouse.move(line["x"] - 30, line["y"] + 150, steps=6)
        page.mouse.up()
        expect(page.get_by_text("Stale, calculate again")).to_be_visible()
        button("Undo").click()
        expect(page.get_by_text("Current", exact=True)).to_have_count(2)
        button("+ Melting").click()
        interval("From the start to the end of the peak", 130, 150)
        button("Calculate", exact=True).click()
        expect(page.get_by_text("140 °C", exact=True).first).to_be_visible()
        shot("dsc-2-analyse")

        # B
        button("Figure", exact=True).click()
        expect(page.locator("img.paper")).to_be_visible()
        shot("dsc-3-figure")
        with page.expect_download() as d:
            button("Export figure").click()
        assert Path(d.value.path()).read_bytes().startswith(b"%PDF")
        button("Analyse", exact=True).click()
        before = result()
        with page.expect_download() as d:
            button("Save analysis").click()
        saved = Path(folder) / "saved.vitrifit"
        d.value.save_as(saved)
        done = len(calls)
        page.set_input_files('input[aria-label="Analysis file"]', str(saved))
        expect(page.locator(".file b")).to_have_text("saved.vitrifit")
        expect(page.get_by_text("Current", exact=True)).to_have_count(3)
        assert result() == before and len(calls) == done, (before, result())

        # C
        page.get_by_role("button", name="VitriFit").click()
        rows = "\n".join(f"{t // 2},{heat(t // 2, 1)}" for t in range(20, 250))
        page.get_by_role("button", name=re.compile("^DSC")).click()
        page.set_input_files('input[aria-label="Data files"]', files=[{"name": "Rounded.csv", "mimeType": "text/csv", "buffer": f"Temperature,Heat flow\n°C,W/g\n{rows}\n".encode()}])
        expect(page.get_by_text("Enter the endothermic direction")).to_be_visible()
        expect(button("Confirm this curve and continue")).to_be_disabled()
        page.get_by_label("Endothermic direction of Rounded").select_option("endo-down")
        button("Confirm this curve and continue").click()
        button("+ Glass transition").click()
        interval("Baseline before the step", 20, 60)
        interval("Baseline after the step", 100, 120)
        button("Calculate", exact=True).click()
        expect(page.get_by_text(re.compile("The temperature repeats or turns back in .* of this range, first at file row"))).to_be_visible()
        button("Leave these rows out").click()
        button("Calculate", exact=True).click()
        expect(page.locator("tbody dd").first).to_have_text("80 °C")
        expect(page.get_by_text(re.compile("were left out, as you chose"))).to_be_visible()
    context.close()
    assert not problems, problems
    print("PASS DSC: scans told apart, glass transition, melting, undo, figure, save, reopen, rows left out by choice")
