"""DMA gate of VitriFit 3 for holds, heating against cooling, and frequencies (synthetic data only). `python -m validation.v3_analysis_browser` starts it.

A  two isothermal holds are recognised, one setting for both, retention, means within a tolerance, figure, save, reopen
B  a ramp that heats and cools: the runs are chosen, a transition and a temperature are compared with the reference
C  one file with three frequencies becomes three samples; the chosen points give the activation energy
"""
import json
import tempfile
from pathlib import Path

from playwright.sync_api import expect

from vitrifit_dma import protocols, synthetic

BASE = "http://127.0.0.1:8030"


def heating_and_cooling() -> str:
    up = synthetic.to_csv(synthetic.ramp(er=8, noise=0, seed=1)).splitlines()
    down = synthetic.to_csv(synthetic.ramp(er=8, peaks=((101.0, .95, 9.0),), noise=0, seed=1)).splitlines()
    return "\n".join(up + down[2:][::-1][1:]) + "\n"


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
            page.screenshot(path=str(Path(shots) / f"dma-{name}.png"), full_page=True)

    def button(name, **more):
        return page.get_by_role("button", name=name, **more)

    def fill(label, value):
        page.get_by_label(label, exact=True).fill(value)
        page.keyboard.press("Enter")

    def start(*files):
        page.goto(BASE)
        button("DMA").click()
        page.set_input_files('input[aria-label="Data files"]', [str(f) for f in files])
        expect(page.get_by_role("heading", name="Check the data")).to_be_visible()

    def preview():
        expect(page.get_by_alt_text("Preview of the figure")).to_be_visible()

    folder = Path(tempfile.mkdtemp())
    names = {"Material A-1": protocols.synthetic_hold_csv(), "Material A-2": protocols.synthetic_hold_csv(e0_mpa=2100.0, k_per_s=3e-5, t_c=150.4),
             "Material B": heating_and_cooling(), "Material C": protocols.synthetic_multifrequency_csv()[0]}
    files = {k: folder / f"{k}.csv" for k in names}
    for k, text in names.items():
        files[k].write_text(text, encoding="utf-8")

    # A
    start(files["Material A-1"], files["Material A-2"])
    expect(page.get_by_role("heading", name="Isothermal holds")).to_be_visible()
    expect(page.get_by_text("so this is read as an isothermal hold")).to_have_count(2)
    shot("7-hold-data")
    button("Confirm 2 samples and continue").click()
    expect(page.get_by_text("Settings open")).to_have_count(2)
    page.get_by_label("Signal", exact=True).select_option("storage")
    button("Use the whole measurement, from its first row").click()
    page.get_by_label("Value at a time").select_option("exact_row")
    button("Use these settings for all holds").click()
    expect(page.get_by_text("Current", exact=True)).to_have_count(2)
    first = page.locator("tbody tr").first
    last = protocols.synthetic_hold_csv().splitlines()[-1].split(",")
    expect(first).to_contain_text(f"{100 * float(last[2]) / 2000:.4g}")
    page.get_by_label("Show mean ± SD per material").check()
    expect(page.get_by_role("table", name="Means of Material A")).to_be_visible()
    fill("Measured temperatures may differ by (°C)", "1")
    expect(page.get_by_role("table", name="Means of Material A")).to_contain_text("Material A-1, Material A-2")
    shot("8-holds")
    button("Continue to figure").click()
    preview()
    shot("9-hold-figure")
    with page.expect_download() as got:
        button("Save analysis").click()
    saved = folder / "a.vitrifit"
    got.value.save_as(saved)
    assert len(json.loads(saved.read_text(encoding="utf-8"))["analysis"]["hold_results"]) == 2
    calls.clear()
    page.goto(BASE)
    page.set_input_files('input[aria-label="Analysis file"]', str(saved))
    preview()
    button("Analyse").click()
    expect(page.get_by_text("Current", exact=True)).to_have_count(2)
    page.wait_for_timeout(500)
    assert not calls, "a saved analysis is not calculated again"

    # B
    start(files["Material B"])
    button("Confirm this sample and continue").click()
    expect(page.get_by_text("Current", exact=True)).to_have_count(1)
    page.get_by_role("button", name="Measure the tan δ peak at").first.click()
    button("Compare runs or frequencies").click()
    page.get_by_label("H1, heating", exact=False).check()
    page.get_by_label("C1, cooling", exact=False).check()
    page.get_by_label("H1 is the reference").check()
    page.get_by_role("button", name="Measure what was measured on the ramps").click()
    fill("E′, E″ and tan δ at (°C)", "25, 150")
    page.get_by_label("Value at a temperature").select_option("linear_consecutive")
    fill("Largest step between the rows (°C)", "2")
    expect(page.locator("thead").first).to_contain_text("E′ at 150 °C (MPa)")
    expect(page.locator("tbody tr").first).to_contain_text("105")
    expect(page.locator("tbody tr").nth(1)).to_contain_text("101")
    shot("10-runs")
    button("Continue to figure").click()
    preview()
    shot("11-runs-figure")

    # C
    start(files["Material C"])
    expect(page.get_by_text("holds 3 frequencies. Each one is a sample of its own.")).to_be_visible()
    button("Confirm 3 samples and continue").click()
    expect(page.get_by_text("Current", exact=True)).to_have_count(3)
    page.get_by_role("button", name="Measure the tan δ peak at").first.click()
    for side, value in (("From (°C)", "40"), ("To (°C)", "180")):
        page.get_by_label(side).first.fill(value)
        page.keyboard.press("Enter")
    button("Use these settings for all samples").click()
    button("Compare runs or frequencies").click()
    expect(page.locator("tbody").last.locator("tr")).to_have_count(3)
    page.get_by_label("Temperature of").select_option(index=1)
    button("Use all points").click()
    row = page.locator("tbody tr").first
    expect(row).to_contain_text("Current")
    ea = float(row.locator("td").nth(1).inner_text())
    assert abs(ea - 300) < 10, ea
    shot("12-frequencies")
    button("Continue to figure").click()
    preview()
    shot("13-frequency-figure")
    context.close()
    assert not problems, problems
    print("DMA gate for holds, runs and frequencies passed")
