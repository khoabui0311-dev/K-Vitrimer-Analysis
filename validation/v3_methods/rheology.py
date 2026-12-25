"""Rheology in the browser (synthetic data only), started by validation/v3_analysis_browser.py.

A  frequency sweeps at three temperatures in one instrument table and a strain sweep: proposals, crossovers of the Maxwell equation,
   a point left out, the linear range with a dragged reference, the check of a frequency sweep against it, figure, save, reopen
B  a file without units, tensile moduli, a header that contradicts the chosen unit
"""
import math
import tempfile
from pathlib import Path

from playwright.sync_api import expect

BASE = "http://127.0.0.1:8030"
TAU = {140: 1., 160: .1, 180: .01}
OMEGA = [10 ** (k / 4) for k in range(-4, 13)]
STRAIN = [10 ** (k / 4) for k in range(-8, 9)]


def files():
    folder = Path(tempfile.mkdtemp())
    rows = ["Angular frequency\tStorage modulus\tLoss modulus\tTemperature\tOscillation strain", "rad/s\tMPa\tMPa\t°C\t%"]
    for t, tau in TAU.items():
        rows += [f"{w!r}\t{.1 * (w * tau) ** 2 / (1 + (w * tau) ** 2)!r}\t{.1 * w * tau / (1 + (w * tau) ** 2)!r}\t{t}\t1" for w in OMEGA]
    (folder / "Material A.txt").write_text("\n".join(rows), encoding="utf-8")
    rows = ["Shear strain (%),G' (MPa),G'' (MPa),Frequency (Hz),Temperature (°C)"]
    rows += [f"{s!r},{.2 / (1 + (s / 20) ** 2)!r},{.01 / (1 + (s / 20) ** 2)!r},{10 / (2 * math.pi)!r},160" for s in STRAIN]
    (folder / "Material A strain.csv").write_text("\n".join(rows), encoding="utf-8")
    body = [f"{w!r},{(w * .1) ** 2 / (1 + (w * .1) ** 2)!r},{w * .1 / (1 + (w * .1) ** 2)!r}" for w in OMEGA]
    for name, header in (("Material B.csv", "freq,Gp,Gpp"), ("Material C.csv", "Frequency (Hz),E' (MPa),E'' (MPa)"), ("Material D.csv", "Frequency (Hz),G' (kPa),G'' (kPa)")):
        (folder / name).write_text("\n".join([header, *body]), encoding="utf-8")
    return folder


def run(browser, shots):
    problems, asked, folder = [], [], files()
    context = browser.new_context(viewport={"width": 1366, "height": 860}, device_scale_factor=2 if shots else 1, accept_downloads=True)
    context.add_init_script("delete window.showSaveFilePicker; delete window.showOpenFilePicker;")
    page = context.new_page()
    page.set_default_timeout(15_000)
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" and "422" not in m.text else None)
    page.on("request", lambda r: asked.append(r.url) if r.url.endswith(("/analyse", "/lvr")) else None)

    def shot(name):
        if shots:
            page.wait_for_timeout(500)
            page.screenshot(path=str(Path(shots) / f"rheology-{name}.png"), full_page=True)

    def button(name, **more):
        return page.get_by_role("button", name=name, **more)

    def load(*names):
        page.set_input_files('input[aria-label="Data files"]', [str(folder / n) for n in names])

    def fill(label, text):
        page.get_by_label(label, exact=True).fill(text)
        page.keyboard.press("Enter")

    # A
    page.goto(BASE)
    button("Rheology").click()
    load("Material A.txt", "Material A strain.csv")
    expect(page.locator("tbody tr")).to_have_count(4)
    expect(page.get_by_label("Temperature of Material A", exact=True)).to_have_count(3)
    assert [page.get_by_label("Temperature of Material A", exact=True).nth(i).input_value() for i in range(3)] == ["140", "160", "180"]
    expect(page.get_by_label("Type of Material A strain")).to_have_value("strain")
    shot("1-data")
    button("Confirm 4 sweeps and continue").click()
    rows = page.locator("tbody tr")
    expect(page.get_by_text("Current", exact=True)).to_have_count(3)
    for i, tau in enumerate(TAU.values()):
        assert math.isclose(float(rows.nth(i).locator("td").nth(1).inner_text()), 1 / tau, rel_tol=1e-3)
    rows.nth(1).get_by_role("button").click()
    shot("2-frequency")
    fill("Rows left out", "28")
    expect(rows.nth(1)).to_contain_text("None in the measured range")
    fill("Rows left out", "")
    expect(rows.nth(1).locator("td").nth(1)).to_have_text("10")
    for signal in ("tan", "complex", "viscosity"):
        page.get_by_label("Signal shown").select_option(signal)
        expect(page.locator(".chart .scatterlayer .trace")).to_have_count(3)
    page.get_by_label("Signal shown").select_option("moduli")
    page.get_by_label("Unit of the X axis").select_option("Hz")
    expect(rows.nth(1).locator("td").nth(1)).to_have_text("1.592")
    page.get_by_label("Unit of the X axis").select_option("rad/s")

    page.get_by_label("Sweeps shown").select_option("strain")
    limit = 20 * math.sqrt(1 / 19)  # G′ is 5 % below its first value
    row = rows.first.locator("td")
    expect(row.nth(4)).to_contain_text("Departure found")
    assert math.isclose(float(row.nth(2).inner_text()), max(s for s in STRAIN if s < limit), rel_tol=1e-3)
    assert math.isclose(float(row.nth(3).inner_text()), min(s for s in STRAIN if s > limit), rel_tol=1e-3)
    rows.first.get_by_role("button").click()
    expect(page.get_by_text("Reference plateau: rows 2 to 6, the five lowest amplitudes.")).to_be_visible()
    line = page.locator(".chart .layer-above .shapelayer path[style*='cursor: move']").last.bounding_box()
    x, y = line["x"] + line["width"] / 2, line["y"] + line["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 60, y, steps=5)
    page.mouse.up()
    expect(page.get_by_text("Reference plateau: rows 2 to 6,")).to_have_count(0)
    expect(page.get_by_text("Reference plateau: rows 2 to")).to_be_visible()
    shot("3-strain")
    page.get_by_text("Problems seen in the data").click()
    page.get_by_label("Slippage").check()
    expect(row.nth(4)).to_contain_text("Indeterminate")
    page.get_by_label("Slippage").uncheck()
    expect(row.nth(4)).to_contain_text("Departure found")
    page.get_by_text("Specimen and geometry").click()
    for label, value in (("Specimen", "A-1"), ("Geometry", "pp8"), ("Material state", "cured")):
        fill(label, value)
    button("Use these for all sweeps").click()

    page.get_by_label("Sweeps shown").select_option("frequency")
    rows.nth(1).get_by_role("button").click()
    page.get_by_label("Check the linear range against").select_option(index=1)
    expect(page.get_by_text("1 of 17 frequencies are verified.")).to_be_visible()
    expect(page.locator(".rheo-check tr").filter(has_text="In the linear range")).to_contain_text("28")
    shot("4-linear-range")
    with page.expect_download() as d:
        button("Download linear range (CSV)").click()
    assert "verified_oscillatory_lvr" in Path(d.value.path()).read_text(encoding="utf-8-sig")
    button("Make a figure").click()
    page.get_by_label("Plot", exact=True).select_option("moduli_tan")
    expect(page.locator("img.paper")).to_be_visible()
    expect(page.get_by_text("G′ = G″ at 10 rad/s")).to_be_visible()
    page.get_by_label("Width", exact=True).select_option("174")
    page.get_by_label("Plot", exact=True).select_option("moduli")
    page.wait_for_timeout(1500)
    shot("5-figure")
    with page.expect_download() as d:
        button("Export figure").click()
    assert Path(d.value.path()).read_bytes().startswith(b"%PDF")
    with page.expect_download() as d:
        button("Save analysis").click()
    saved = folder / "work.vitrifit"
    d.value.save_as(saved)
    count = len(asked)
    button("VitriFit").click()
    page.set_input_files('input[aria-label="Analysis file"]', str(saved))
    expect(page.locator(".file")).to_contain_text("work.vitrifit")
    expect(page.get_by_text("Current", exact=True)).to_have_count(3)
    rows.nth(1).get_by_role("button").click()
    expect(page.get_by_text("1 of 17 frequencies are verified.")).to_be_visible()
    expect(page.locator(".file span")).to_have_text("Saved")
    assert len(asked) == count, "opening a file must not calculate"

    # B
    button("VitriFit").click()
    button("Rheology").click()
    load("Material B.csv", "Material C.csv", "Material D.csv")
    expect(page.get_by_text("Material C.csv was not used: it holds tensile moduli")).to_be_visible()
    confirm = button("Confirm 2 sweeps and continue")
    expect(confirm).to_be_disabled()
    page.get_by_label("Frequency unit of Material B").select_option("rad/s")
    expect(confirm).to_be_disabled()
    page.get_by_label("G′ unit of Material B").select_option("MPa")
    page.get_by_label("Frequency unit of Material D").select_option("rad/s")
    confirm.click()
    expect(rows.filter(has_text="Material B")).to_contain_text("Current")
    expect(rows.filter(has_text="Material D").get_by_role("alert")).to_contain_text("declares Hz but the chosen frequency unit is rad/s")
    context.close()
    assert not problems, problems
