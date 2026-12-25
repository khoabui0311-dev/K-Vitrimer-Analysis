"""Tensile gate of VitriFit 3 for loading cycles and the common strain window (synthetic data only). `python -m validation.v3_analysis_browser` starts it.

A  two cyclic tests and two tests to the break are told apart; sizes; cycles are proposed, shown and used; residual strain, softening
B  one cycle compared between specimens, with means; one cycle as a figure; save, reopen: the same results, nothing calculated again
C  work and mean stress of the tests to the break over the same strain window
"""
import json
import tempfile
from pathlib import Path

from playwright.sync_api import expect

from vitrifit_dma import synthetic
from vitrifit_dma.tensile_cyclic import synthetic_cyclic_csv

BASE = "http://127.0.0.1:8030"


def run(browser, shots):
    problems, calls = [], []
    context = browser.new_context(viewport={"width": 1366, "height": 900}, device_scale_factor=2 if shots else 1, accept_downloads=True)
    context.add_init_script("delete window.showSaveFilePicker; delete window.showOpenFilePicker;")
    page = context.new_page()
    page.set_default_timeout(15_000)
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" and "422" not in m.text else None)
    page.on("request", lambda r: calls.append(r.url) if r.url.endswith("/analyze") else None)

    def shot(name):
        if shots:
            page.wait_for_timeout(500)
            page.screenshot(path=str(Path(shots) / f"tensile-{name}.png"), full_page=True)

    def button(name, **more):
        return page.get_by_role("button", name=name, **more)

    def fill(label, value):
        page.get_by_label(label, exact=True).last.fill(value)
        page.keyboard.press("Enter")

    folder = Path(tempfile.mkdtemp())
    (folder / "Material A-1.csv").write_text(synthetic_cyclic_csv(e_mpa=2.0, seed=1), encoding="utf-8")
    (folder / "Material A-2.csv").write_text(synthetic_cyclic_csv(e_mpa=2.4, softening=.2, seed=2), encoding="utf-8")
    for i, e in enumerate((48, 52), 1):
        d = synthetic.tensile(e_mpa=e, yield_mpa=4, hardening_mpa=3, strain_break=1.4, noise=.01, seed=i)
        (folder / f"Material B-{i}.csv").write_text(synthetic.tensile_to_csv(d, columns="full"), encoding="utf-8")

    # A
    page.goto(BASE)
    button("Tensile").click()
    page.set_input_files('input[aria-label="Data files"]', sorted(map(str, folder.iterdir())))
    expect(page.get_by_role("heading", name="Check the data")).to_be_visible()
    for name, kind in (("Material A-1", "cyclic"), ("Material A-2", "cyclic"), ("Material B-1", "break"), ("Material B-2", "break")):
        expect(page.get_by_label(f"Test of {name}")).to_have_value(kind)
    for name in ("Material A-1", "Material A-2"):
        for label, v in (("Width", "4"), ("Thickness", "1"), ("Length L₀", "20")):
            fill(f"{label} of {name}", v)
    shot("7-cyclic-data")
    button("Confirm 4 specimens and continue").click()
    button("Loading cycles").click()
    fill("Residual strain at a stress of (MPa)", "0")
    fill("Compare the stress at a strain of (%)", "40")
    button("Use these settings for all cyclic tests").click()
    for name in ("Material A-1", "Material A-2"):
        button(name, exact=True).click()
        expect(page.locator("tbody tr").nth(int(name[-1]) - 1)).to_contain_text("Set the cycles")
        button("Find the cycles").click()
        button("Use these 3 cycles").click()
    expect(page.get_by_text("Current", exact=True)).to_have_count(2)
    button("Material A-1", exact=True).click()
    table = page.get_by_role("table", name="Cycles of Material A-1")
    expect(table.locator("tbody tr")).to_have_count(3)
    expect(table.locator("tbody tr").first.locator("td").nth(1)).to_have_text("50")
    expect(table.locator("tbody tr").first.locator("td").nth(6)).to_have_text("4")

    # B
    page.get_by_label("Compare one cycle of all specimens").check()
    expect(page.get_by_role("table", name="Cycle 1")).to_contain_text("Material A-2")
    expect(page.get_by_role("table", name="Means of Material A")).to_contain_text("Material A-1, Material A-2")
    shot("8-cycles")
    button("Continue to figure").click()
    expect(page.get_by_alt_text("Preview of the figure")).to_be_visible()
    shot("9-cycles-figure")
    fill("Only cycle", "1")
    expect(page.get_by_text("Cycle 1 is drawn.")).to_be_visible()

    # C
    button("Analyse").click()
    page.get_by_text("For all specimens", exact=True).click()
    group = page.get_by_role("group", name="Compare between two strains (%)")
    for side, v in (("From", "10"), ("To", "50")):
        group.get_by_label(side).fill(v)
        page.keyboard.press("Enter")
    expect(page.locator("thead").first).to_contain_text("mean σ window (MPa)")
    page.get_by_label("Show mean ± SD per material").check()
    expect(page.get_by_role("table", name="Means of Material B")).to_contain_text("W window (MJ/m³)")
    shot("10-window")
    with page.expect_download() as got:
        button("Save analysis").click()
    saved = folder / "a.vitrifit"
    got.value.save_as(saved)
    analysis = json.loads(saved.read_text(encoding="utf-8"))["analysis"]
    assert len(analysis["cyclic_results"]) == len(analysis["results"]) == 2
    calls.clear()
    page.goto(BASE)
    page.set_input_files('input[aria-label="Analysis file"]', str(saved))
    button("Loading cycles").click()
    expect(page.get_by_text("Current", exact=True)).to_have_count(2)
    page.wait_for_timeout(500)
    assert not calls, "a saved analysis is not calculated again"
    context.close()
    assert not problems, problems
    print("Tensile gate for loading cycles passed")
