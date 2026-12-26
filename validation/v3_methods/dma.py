"""DMA gate of VitriFit 3 (synthetic data only). `python -m validation.v3_analysis_browser` starts it.

A  open two ramps, confirm, take the suggested peak, drag its window, plateau moduli, the same settings for both, means
B  rows that cannot be used are named and left out by the researcher
C  export a figure, save, reopen: the same results, nothing calculated again
D  a 2.1 project (.vdma) with DMA and tensile data opens by choice, as an analysis that is not saved yet
"""
import json
import tempfile
from pathlib import Path

from playwright.sync_api import expect

from vitrifit_dma import synthetic
from vitrifit_dma.workspace import Workspace

BASE = "http://127.0.0.1:8030"


def run(browser, shots):
    problems, calls = [], []
    context = browser.new_context(viewport={"width": 1366, "height": 900}, device_scale_factor=2 if shots else 1, accept_downloads=True)
    context.add_init_script("delete window.showSaveFilePicker; delete window.showOpenFilePicker;")
    page = context.new_page()
    page.set_default_timeout(15_000)
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" and "422" not in m.text else None)
    page.on("request", lambda r: calls.append(r.url) if r.url.endswith("/dma/analyze") else None)

    def shot(name):
        if shots:
            page.wait_for_timeout(500)
            page.screenshot(path=str(Path(shots) / f"dma-{name}.png"), full_page=True)

    def button(name, **more):
        return page.get_by_role("button", name=name, **more)

    folder = Path(tempfile.mkdtemp())
    (folder / "Material A-1.csv").write_text(synthetic.to_csv(synthetic.ramp(er=8, noise=.002, seed=1)), encoding="utf-8")
    lines = synthetic.to_csv(synthetic.ramp(er=8.6, peaks=((107.0, .95, 9.0),), noise=.002, seed=2)).splitlines()
    for at in (300, 301, 340):
        cells = lines[at].split(",")
        lines[at] = ",".join([*cells[:3], "-0.01", cells[4]])
    (folder / "Material A-2.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # A and B
    page.goto(BASE)
    button("DMA").click()
    page.set_input_files('input[aria-label="Data files"]', sorted(map(str, folder.iterdir())))
    expect(page.get_by_role("heading", name="Check the data")).to_be_visible()
    expect(page.get_by_label("Material of Material A-1")).to_have_value("Material A")
    shot("1-data")
    button("Confirm 2 samples and continue").click()
    leave = button("Leave out these 3 rows")
    expect(leave).to_be_visible()
    expect(page.get_by_text("3 rows with E″ below zero: 301-302, 341")).to_be_visible()
    leave.click()
    expect(page.get_by_text("Current", exact=True)).to_have_count(2)
    expect(page.get_by_text("3 rows left out")).to_be_visible()
    page.get_by_role("button", name="Measure the tan δ peak at").first.click()
    row = page.locator("tbody tr").first
    expect(row).to_contain_text("105")
    page.get_by_label("E′ glassy").select_option("window")
    page.get_by_label("E′ rubbery").select_option("point")
    page.get_by_label("Temperature (°C)").fill("160")
    page.keyboard.press("Enter")
    page.get_by_label("Density (g/cm³), for Mc").fill("1.1")
    page.keyboard.press("Enter")
    expect(page.locator("thead")).to_contain_text("Mc (g/mol)")
    shown = page.get_by_label("To (°C)").first.input_value()
    before = float(shown)
    line = page.locator(".chart .shapelayer path[style*='cursor: move']").nth(1).bounding_box()
    x, y = line["x"] + line["width"] / 2, line["y"] + line["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 25, y, steps=5)
    page.mouse.up()
    expect(page.get_by_label("To (°C)").first).not_to_have_value(shown)
    dragged = float(page.get_by_label("To (°C)").first.input_value())
    assert dragged != before, (before, dragged)
    button("Use these settings for all samples").click()
    expect(page.locator("tbody tr").nth(1)).to_contain_text("107")
    expect(page.get_by_text("Current", exact=True)).to_have_count(2)
    page.get_by_label("Show mean ± SD per material").check()
    expect(page.get_by_role("table", name="Means of Material A")).to_contain_text("Material A-1, Material A-2")
    shot("2-analyse")

    # C
    button("Continue to figure").click()
    expect(page.get_by_alt_text("Preview of the figure")).to_be_visible()
    shot("3-figure")
    for plot in ("combined", "storage", "tan", "bars"):
        page.get_by_label("Plot", exact=True).select_option(plot)
        with page.expect_response("**/dma/figure/preview") as answer:
            pass
        assert answer.value.ok, answer.value.text()
    expect(page.get_by_text("Material A: n = 2.")).to_be_visible()
    shot("4-bars")
    with page.expect_download() as got:
        button("Save analysis").click()
    saved = folder / "a.vitrifit"
    got.value.save_as(saved)
    results = json.loads(saved.read_text(encoding="utf-8"))["analysis"]["results"]
    assert len(results) == 2
    calls.clear()
    page.goto(BASE)
    page.set_input_files('input[aria-label="Analysis file"]', str(saved))
    expect(page.get_by_alt_text("Preview of the figure")).to_be_visible()
    button("Analyse").click()
    expect(page.get_by_text("Current", exact=True)).to_have_count(2)
    page.wait_for_timeout(500)
    assert not calls, "a saved analysis is not calculated again"

    # D
    ws = Workspace()
    ws.load_demo()
    ws.tensile.load_demo()
    old = folder / "old project.vdma"
    old.write_text(json.dumps(ws.to_project()), encoding="utf-8")
    page.goto(BASE)
    page.set_input_files('input[aria-label="Analysis file"]', str(old))
    choice = page.get_by_role("dialog")
    expect(choice).to_be_visible()
    shot("5-old-project")
    choice.get_by_role("button", name="DMA").click()
    expect(page.locator(".file")).to_contain_text("old project.vitrifit")
    expect(page.locator(".file")).to_contain_text("Not saved yet")
    button("Analyse").click()
    expect(page.get_by_text("Current", exact=True)).to_have_count(len(ws.order))
    shot("6-opened-project")
    context.close()
    assert not problems, problems
    print("DMA gate passed")
