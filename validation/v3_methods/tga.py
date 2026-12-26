"""Browser gate of TGA in VitriFit 3 (synthetic data only). Started by validation/v3_analysis_browser.py.

A  mass, time and DTG columns found; the atmosphere and what 100 % is are asked for; mass loss, DTG and onset with known answers
B  mass and DTG in one figure, save, reopen: the same numbers, nothing calculated again
C  an atmosphere column: a range over a change of the gas is refused
"""
import re
import tempfile
from pathlib import Path

from playwright.sync_api import expect

BASE = "http://127.0.0.1:8030"
TH02 = Path(__file__).parents[2] / "examples" / "workbook" / "th02"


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

    def calculate(current):
        button(re.compile("^Calculate")).click()
        expect(page.get_by_text("Current", exact=True)).to_have_count(current)

    # A
    page.goto(BASE)
    page.get_by_role("button", name=re.compile("^TGA")).click()
    page.set_input_files('input[aria-label="Data files"]', files=[{"name": f"Material {n}.csv", "mimeType": "text/csv", "buffer": (TH02 / f).read_bytes()} for n, f in (("A", "TGA-One.csv"), ("B", "TGA-Two.csv"))])
    expect(button("Confirm 2 curves and continue")).to_be_disabled()
    gas = page.get_by_label("Atmosphere of Material A")
    gas.fill("Nitrogen")
    gas.press("Enter")
    expect(page.get_by_label("Atmosphere of Material B")).to_have_value("Nitrogen")
    expect(page.get_by_text("also set for 1 other curve")).to_be_visible()
    shot("tga-1-data")
    button("Confirm 2 curves and continue").click()
    button("+ Mass loss and residue").click()
    button("Same analysis for the other curves").click()
    calculate(2)
    for text in ("272.17 °C", "277.67 °C", "306.73 °C"):
        expect(page.get_by_text(text, exact=True).first).to_be_visible()
    button("+ DTG", exact=True).click()
    calculate(3)
    expect(page.get_by_text("300 °C", exact=True).first).to_be_visible()
    button("+ Onset at the DTG peak").click()
    interval("Baseline before the loss", 120, 200)
    interval("Interval of the DTG peak", 250, 350)
    calculate(4)
    expect(page.get_by_text("273.31 °C", exact=True).first).to_be_visible()
    button("+ DTG of the instrument").click()
    button("Calculate", exact=True).click()
    expect(page.get_by_text("Say which sign the instrument uses for a mass loss")).to_be_visible()
    page.get_by_label("Remove DTG of the instrument of Material A").click()
    button("Onset at the DTG peak", exact=True).click()
    shot("tga-2-analyse")

    # B
    button("Figure", exact=True).click()
    page.get_by_label("Plot").select_option("both")
    page.get_by_label("Show Material B").uncheck()
    expect(page.locator("img.paper")).to_be_visible()
    expect(page.get_by_text("Material A · Atmosphere: Nitrogen.")).to_be_visible()
    shot("tga-3-figure")
    button("Analyse", exact=True).click()
    before = result()
    with tempfile.TemporaryDirectory() as folder:
        with page.expect_download() as d:
            button("Save analysis").click()
        saved = Path(folder) / "saved.vitrifit"
        d.value.save_as(saved)
        done = len(calls)
        page.set_input_files('input[aria-label="Analysis file"]', str(saved))
        expect(page.locator(".file b")).to_have_text("saved.vitrifit")
        expect(page.get_by_text("Current", exact=True)).to_have_count(4)
        assert result() == before and len(calls) == done, (before, result())

    # C
    button("VitriFit").click()
    rows = "\n".join(f"{25 + t},{100 - max(0, min(60, (t - 200) * .3)):.3f},{'Nitrogen' if t < 450 else 'Air'}" for t in range(0, 600, 3))
    page.get_by_role("button", name=re.compile("^TGA")).click()
    page.set_input_files('input[aria-label="Data files"]', files=[{"name": "Gas.csv", "mimeType": "text/csv", "buffer": f"Temperature,Weight,Gas\n°C,%,\n{rows}\n".encode()}])
    expect(page.get_by_text("Row by row from column C")).to_be_visible()
    page.get_by_label("What 100 % is for Gas").select_option("unknown")
    button("Confirm this curve and continue").click()
    expect(page.get_by_text("The atmosphere changes: Nitrogen from file row 3, Air from file row 153.")).to_be_visible()
    button("+ Mass loss and residue").click()
    button("Calculate", exact=True).click()
    expect(page.get_by_text("The atmosphere changes from Nitrogen to Air at file row 153.")).to_be_visible()
    interval("Range used", 25, 450)
    calculate(1)
    context.close()
    assert not problems, problems
    print("PASS TGA: columns, atmosphere, mass loss, DTG, onset, figure, save, reopen, change of the gas")
