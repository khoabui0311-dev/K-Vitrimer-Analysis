"""Real-browser gate of the master curve and the relaxation spectrum in VitriFit 3 (synthetic data only), run by validation/v3_analysis_browser.py.

The two views sit beside the kinetics. Shifts must be the ratios of the relaxation times on screen, a changed fit must take the results
away, figures and CSV files must come out, and the saved analysis must reopen with the same results and no new calculation.
"""
import tempfile
from pathlib import Path

from playwright.sync_api import expect

BASE = "http://127.0.0.1:8030"
NO_PICKERS = "delete window.showSaveFilePicker; delete window.showOpenFilePicker;"
SR01 = Path(__file__).parents[2] / "examples" / "workbook" / "sr01"


def run(browser, shots):
    problems, calls = [], []
    context = browser.new_context(viewport={"width": 1366, "height": 860}, device_scale_factor=2 if shots else 1, accept_downloads=True)
    context.add_init_script(NO_PICKERS)
    page = context.new_page()
    page.set_default_timeout(15_000)
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
    page.on("request", lambda r: calls.append(r.url) if "/master" in r.url or "/spectrum/" in r.url else None)

    def shot(name):
        if shots:
            page.wait_for_timeout(500)
            page.screenshot(path=str(Path(shots) / f"relaxation-{name}.png"), full_page=True)

    def button(name, **more):
        return page.get_by_role("button", name=name, **more)

    def step(name):
        page.get_by_role("navigation").get_by_role("button", name=name).click()

    def cell(row, column):
        return page.locator("table").first.locator("tbody tr").nth(row).locator("td").nth(column)

    page.goto(BASE)
    button("Stress relaxation").click()
    folder = Path(tempfile.mkdtemp())
    for t in (120, 140, 160, 180):  # named as a material, so that no series is named like a model
        (folder / f"Material A-{t}C.csv").write_bytes((SR01 / f"Arrhenius-{t}C.csv").read_bytes())
    page.set_input_files('input[aria-label="Data files"]', sorted(map(str, folder.iterdir())))
    button("A separator: 120 °C").click()
    button("Confirm 4 curves and continue").click()
    button("Fit all 4 curves").click()
    expect(page.get_by_text("Current", exact=True)).to_have_count(4)
    button("Continue to kinetics").click()

    # Master curve: only the reference has to be chosen
    button("Master curve", exact=True).click()
    expect(page.get_by_text("Choose the reference curve at the right.")).to_be_visible()
    page.get_by_label("Reference curve").select_option(label="160 °C")
    expect(cell(2, 3)).to_have_text("1")
    ratio = float(cell(0, 2).inner_text().replace(",", "")) / float(cell(2, 2).inner_text().replace(",", ""))
    assert abs(float(cell(0, 3).inner_text().replace(",", "")) / ratio - 1) < 2e-3
    shot("1-master-curve")
    page.get_by_role("checkbox", name="Use 180 °C").uncheck()
    expect(cell(3, 3)).to_have_text("—")
    page.get_by_role("checkbox", name="Use 180 °C").check()
    expect(cell(3, 3)).not_to_have_text("—")
    with page.expect_download() as file:
        button("Download curve (CSV)").click()
    assert "reduced_time_s" in Path(file.value.path()).read_text(encoding="utf-8-sig").splitlines()[0]
    button("Make a figure").click()
    expect(page.get_by_alt_text("Preview of the figure")).to_be_visible()
    expect(page.get_by_text("Candidate master curve at 160 °C")).to_be_visible()
    shot("2-master-figure")
    page.get_by_label("Plot", exact=True).select_option(label="Shift factors")
    expect(page.get_by_text("a_T = τ(T) / τ(reference)")).to_be_visible()

    # Spectrum: follows the curve and the settings
    step("Kinetics")
    button("Spectrum", exact=True).click()
    expect(page.get_by_text("Weighted geometric mean of τ")).to_be_visible()
    first = page.locator("table").inner_text()
    page.get_by_label("Smoothing α").fill("0.001")
    page.keyboard.press("Enter")
    expect(page.locator("table tr").first.locator("td").last).not_to_have_text(first.splitlines()[0].split("\t")[-1])
    button("Calculate all curves").click()
    expect(button("All curves are calculated")).to_be_visible()
    shot("3-spectrum")
    button("Make a figure").click()
    expect(page.get_by_text("Crosses lie outside the measured times.")).to_be_visible()
    shot("4-spectrum-figure")
    page.get_by_label("Plot", exact=True).select_option(label="Curves from the spectrum")
    expect(page.get_by_text("Crosses lie outside the measured times.")).to_have_count(0)
    expect(page.get_by_alt_text("Preview of the figure")).to_be_visible()

    # Saved and opened again: the same results, nothing calculated
    with page.expect_download() as file:
        button("Save analysis").click()
    saved = Path(tempfile.mkdtemp()) / "master.vitrifit"
    file.value.save_as(saved)
    page.goto(BASE)
    calls.clear()
    page.set_input_files('input[aria-label="Analysis file"]', str(saved))
    step("Kinetics")
    button("Master curve", exact=True).click()
    expect(cell(2, 3)).to_have_text("1")
    button("Spectrum", exact=True).click()
    expect(button("All curves are calculated")).to_be_visible()
    assert not calls, "opening calculates nothing"

    # Another model takes the results away until the curves are fitted again
    step("Fit")
    page.get_by_label("Model").select_option("Maxwell")
    step("Kinetics")
    expect(page.get_by_text("There is no current fit.")).to_be_visible()
    button("Master curve", exact=True).click()
    expect(page.get_by_text("4 curves have no current fit.")).to_be_visible()
    assert not problems, problems
    context.close()
