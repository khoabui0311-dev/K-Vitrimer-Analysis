"""Real-browser gate of LCE actuation in VitriFit 3 (synthetic data only), run by validation/v3_analysis_browser.py.

A workbook with heating and cooling in sheets of their own, a continuous CSV and a blocking force run are opened together,
the cycles are found, a load, a blocking force and a stability series are added, a figure is exported, and the saved
analysis reopens with the same numbers. The expected values follow from the lengths and forces that `files` writes.
"""
import json
import re
import math
import tempfile
from pathlib import Path

from openpyxl import Workbook
from playwright.sync_api import expect

BASE = "http://127.0.0.1:8030"
NO_PICKERS = "delete window.showSaveFilePicker; delete window.showOpenFilePicker;"
# Cold and hot length (mm) of the four cycles in the workbook: contraction 30, 27, 24 and 21 %.
CYCLES = [(20, 14), (20, 14.6), (20, 15.2), (20, 15.8)]


def shape(temperature):
    """How much of the contraction is reached, exactly 0 at 25 °C and 1 at 120 °C."""
    s = lambda t: 1 / (1 + math.exp(-(t - 80) / 8))
    return (s(temperature) - s(25)) / (s(120) - s(25))


def files(folder):
    book, minute = Workbook(), 0
    details = book.active
    details.title = "Details"
    for row in (["Specimen", "Material A"], ["Length", "20 mm"], ["Width", "4 mm"], ["Thickness", "0.5 mm"]):
        details.append(row)
    for i, (cold, hot) in enumerate(CYCLES):
        for heating in (True, False):
            sheet = book.create_sheet(f"IsoStress - {2 * i + (1 if heating else 2)}")
            for row in ([sheet.title], ["Time", "Step time", "Temperature", "Length", "Force"], ["min", "min", "°C", "mm", "N"]):
                sheet.append(row)
            for k in range(96):
                t = 25 + k if heating else 120 - k
                sheet.append([round(minute + k / 5, 4), round(k / 5, 4), t, round(cold - (cold - hot) * shape(t), 6), .05 * (i + 1)])
            minute += 20
    book.save(folder / "Material A.xlsx")
    rows = ["Time (s),Temperature (°C),Length (mm)"]
    for n in range(3 * 190 + 1):
        k = n % 190
        t = 25 + k / 1 if k <= 95 else 215 - k
        rows.append(f"{n * 10},{t},{15 - 3 * shape(t):.6f}")
    (folder / "Material B.csv").write_text("\n".join(rows), encoding="utf-8")
    book = Workbook()
    details = book.active
    details.title = "Details"
    for row in (["Specimen", "Material A"], ["Width", "4 mm"], ["Thickness", "0.5 mm"]):
        details.append(row)
    sheet = book.create_sheet("IsoStrain - 1")
    for row in (["IsoStrain - 1"], ["Time", "Temperature", "Length", "Force"], ["min", "°C", "mm", "N"]):
        sheet.append(row)
    for k in range(96):
        sheet.append([k / 5, 25 + k, 20, round(.02 + .6 * shape(25 + k), 6)])
    book.save(folder / "Material A blocking force.xlsx")
    return [str(folder / n) for n in ("Material A.xlsx", "Material B.csv", "Material A blocking force.xlsx")]


def run(browser, shots):
    problems, calls = [], []
    context = browser.new_context(viewport={"width": 1366, "height": 860}, device_scale_factor=2 if shots else 1, accept_downloads=True)
    context.add_init_script(NO_PICKERS)
    page = context.new_page()
    page.set_default_timeout(15_000)
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
    page.on("request", lambda r: calls.append(r.url) if r.url.endswith(("/cycles", "/blocking", "/stability")) else None)
    folder = Path(tempfile.mkdtemp())

    def shot(name):
        if shots:
            page.wait_for_timeout(500)
            page.screenshot(path=str(Path(shots) / f"actuation-{name}.png"), full_page=True)

    def button(name, **more):
        return page.get_by_role("button", name=name, **more)

    def step(name):
        page.get_by_role("navigation").get_by_role("button", name=name).click()

    def contractions():
        return page.locator("table.cycles tbody tr td:nth-child(6)").all_inner_texts()

    page.goto(BASE)
    button("LCE actuation").click()
    page.set_input_files('input[aria-label="Data files"]', files(folder))
    expect(page.get_by_text("8 sheets read as one run")).to_be_visible()
    expect(page.get_by_text("Width and thickness from the file")).to_be_visible()
    shot("1-data")
    button("Confirm 3 runs and continue").click()

    # Cycles: from pairs of sheets, then from temperatures
    button("One cycle per two sheets").click()
    expect(page.locator("table.cycles tbody tr")).to_have_count(4)
    expect(page.locator("table.cycles tbody tr td:nth-child(6)")).to_have_text(["30", "27", "24", "21"])
    page.get_by_label("Load", exact=True).select_option(label="Constant force")
    button("Read the forces at cold start from the file").click()
    expect(page.get_by_label("Force (N) of cycle 4")).to_have_value("0.2")
    for n in range(1, 5):
        page.get_by_label(f"Cold area (mm²) of cycle {n}").fill("2")
        page.keyboard.press("Enter")
    expect(page.locator("table.cycles tbody tr").first.locator("td").nth(10)).to_have_text("—")
    page.locator("aside input[type=checkbox]").check()
    # 0.05 N on 2 mm² is 0.025 MPa, times 30 % is 7.5 kJ/m³
    expect(page.locator("table.cycles tbody tr").first.locator("td").nth(10)).to_have_text("7.5")
    shot("2-cycles")
    button("Temperature", exact=True).click()
    shot("3-contraction")
    button("Material B").first.click()
    page.get_by_label("Cold below (°C)").fill("30")
    page.keyboard.press("Enter")
    page.get_by_label("Hot above (°C)").fill("115")
    page.keyboard.press("Enter")
    button("Find cycles").click()
    expect(page.locator("table.cycles tbody tr")).to_have_count(3)
    page.locator("table.cycles tbody tr").nth(1).get_by_role("button").first.click()
    shown = page.locator("table.cycles tbody tr td:nth-child(6)")
    number = re.compile(r"^-?[\d.]+$")
    expect(shown).to_have_text([number] * 3)  # a recalculation shows no value for a moment
    before = contractions()
    row = page.get_by_label("Hot end, file row")
    found = row.input_value()
    row.fill("250")
    page.keyboard.press("Enter")
    expect(page.locator("table.cycles tbody tr").nth(1).locator("td").nth(5)).not_to_have_text(before[1])
    expect(shown).to_have_text([number] * 3)
    after = contractions()
    assert after[0] == before[0] and after[2] == before[2], "only the edited cycle changes"
    row.fill(found)
    page.keyboard.press("Enter")
    expect(page.locator("table.cycles tbody tr").nth(1).locator("td").nth(5)).to_have_text(before[1])

    # Blocking force: 0.6 N on 4 × 0.5 mm² is 0.3 MPa
    step("Blocking force")
    expect(page.locator("tbody tr td").nth(5)).to_have_text("0.6")
    expect(page.locator("tbody tr td").nth(6)).to_have_text("0.3")
    shot("4-blocking")

    # Stability: cycles 1 to 4 with 0, 10, 20 and 30 min between them
    step("Stability")
    for n in range(1, 5):
        label = "Add the reference cycle" if n == 1 else "Add a later cycle"
        page.get_by_label(label).select_option(label=next(t for t in page.get_by_label(label).locator("option").all_inner_texts() if "Material A" in t and t.endswith(f"cycle {n}")))
    page.get_by_label("Time unit").select_option("min")
    for i, minutes in enumerate((10, 20, 30), 1):
        page.locator("table.cycles tbody tr").nth(i).locator("td").nth(1).locator("input").fill(str(minutes))
        page.keyboard.press("Enter")
    page.get_by_label("All cycles are of the same specimen").check()
    expect(page.locator("table.cycles tbody tr td:nth-child(6)")).to_have_text(["100", "90", "80", "70"])
    expect(page.locator("table.cycles tbody tr td:nth-child(4)").last).to_have_text("1")
    shot("5-stability")

    # Figure and tables
    step("Figure")
    picture = page.locator("img.paper")
    for plot in ("curves", "cycles", "work", "blocking", "stability", "both"):
        page.get_by_label("Plot", exact=True).select_option(plot)
        expect(picture).to_be_visible()
        page.wait_for_timeout(700)
        expect(page.get_by_role("alert")).to_have_count(0)
        shot(f"6-figure-{plot}")
    with page.expect_download() as got:
        button("Export figure").click()
    assert Path(got.value.path()).read_bytes().startswith(b"%PDF")
    step("Cycles")
    button("Material A").first.click()
    with page.expect_download() as got:
        button("Download cycles (CSV)").click()
    assert "Material A.xlsx" in Path(got.value.path()).read_text(encoding="utf-8-sig")

    # Save and reopen: the same numbers, and nothing is calculated again
    with page.expect_download() as got:
        page.keyboard.press("Control+s")
    saved = folder / "saved.vitrifit"
    got.value.save_as(saved)
    text = json.loads(saved.read_text(encoding="utf-8"))
    assert text["kind"] == "actuation" and len(text["analysis"]["results"]) == 2
    shown = contractions()
    page.reload()
    calls.clear()
    page.set_input_files('input[aria-label="Analysis file"]', str(saved))
    step("Cycles")
    expect(page.locator("table.cycles tbody tr td:nth-child(6)")).to_have_text(shown)
    step("Stability")
    expect(page.locator("table.cycles tbody tr td:nth-child(6)")).to_have_text(["100", "90", "80", "70"])
    assert not calls, calls
    context.close()
    assert not problems, problems
