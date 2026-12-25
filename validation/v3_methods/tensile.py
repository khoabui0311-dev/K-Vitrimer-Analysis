"""Tensile gate of VitriFit 3 (synthetic data only). `python -m validation.v3_analysis_browser` starts it.

A  open six tests of two materials, sizes are asked for, the E window by a box, the break by a click, means
B  offset yield with a chosen crossing, a correction as a second curve
C  all curves, one curve per material and bars; save, reopen: the same results, nothing calculated again
"""
import json
import tempfile
from pathlib import Path

from playwright.sync_api import expect

from vitrifit_dma import synthetic

BASE = "http://127.0.0.1:8030"


def run(browser, shots):
    problems, calls = [], []
    context = browser.new_context(viewport={"width": 1366, "height": 900}, device_scale_factor=2 if shots else 1, accept_downloads=True)
    context.add_init_script("delete window.showSaveFilePicker; delete window.showOpenFilePicker;")
    page = context.new_page()
    page.set_default_timeout(15_000)
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" and "422" not in m.text else None)
    page.on("request", lambda r: calls.append(r.url) if r.url.endswith("/tensile/analyze") else None)

    def shot(name):
        if shots:
            page.wait_for_timeout(500)
            page.screenshot(path=str(Path(shots) / f"tensile-{name}.png"), full_page=True)

    def button(name, **more):
        return page.get_by_role("button", name=name, **more)

    folder, breaks = Path(tempfile.mkdtemp()), {}
    curves = {"Material A-1": (48, 4.0, 3.0, 1.42), "Material A-2": (52, 4.2, 3.1, 1.55), "Material A-3": (50, 4.1, 2.9, 1.36),
              "Material B-1": (175, 8.8, 1.5, .6), "Material B-2": (185, 9.1, 1.6, .66), "Material B-3": (180, 9.0, 1.4, .55)}
    for i, (name, (e, sy, h, end)) in enumerate(curves.items()):
        d = synthetic.tensile(e_mpa=e, yield_mpa=sy, hardening_mpa=h, strain_break=end, noise=.01, seed=i)
        (folder / f"{name}.csv").write_text(synthetic.tensile_to_csv(d, columns="full"), encoding="utf-8")
        breaks[name] = int(d["break_index"]) + 2

    # A
    page.goto(BASE)
    button("Tensile").click()
    page.set_input_files('input[aria-label="Data files"]', sorted(map(str, folder.iterdir())))
    expect(page.get_by_role("heading", name="Check the data")).to_be_visible()
    # Without a size the stress and strain of the file are proposed, and it says so
    expect(page.get_by_label("Stress of Material A-1 from")).to_have_value("stress")
    first = page.locator("tbody tr").first
    page.get_by_label("Stress of Material A-1 from").select_option("force")
    page.get_by_label("Force column of Material A-1").select_option("1")
    page.get_by_label("Force unit of Material A-1").select_option("N")
    expect(first).to_contain_text("Enter width")
    expect(button("Confirm 6 specimens and continue")).to_be_disabled()
    for label, v in (("Width", "5"), ("Thickness", "0.5"), ("Length L₀", "20")):
        page.get_by_label(f"{label} of Material A-1").fill(v)
        page.keyboard.press("Enter")
    shot("1-data")
    button("Confirm 6 specimens and continue").click()
    expect(page.get_by_text("Set E window and break point")).to_have_count(6)
    page.get_by_label("Only Material A-1").check()
    button("Set the E window").click()
    page.wait_for_timeout(300)
    area = page.locator(".chart .nsewdrag").first.bounding_box()
    page.mouse.move(area["x"] + 2, area["y"] + 2)
    page.mouse.down()
    page.mouse.move(area["x"] + area["width"] * .08, area["y"] + area["height"] - 2, steps=6)
    page.mouse.up()
    expect(page.get_by_label("To", exact=True).first).not_to_have_value("")
    page.get_by_label("From", exact=True).first.fill("0.5")
    page.keyboard.press("Enter")
    page.get_by_label("To", exact=True).first.fill("2")
    page.keyboard.press("Enter")
    expect(first).to_contain_text("Set break point")
    button("Mark the break point").click()
    # The highest point of this curve is its last point before the break
    area = page.locator(".chart .nsewdrag").first.bounding_box()
    at = page.evaluate("""() => { const g = document.querySelector('.chart'), t = g.data[0], l = g._fullLayout; let i = 0; t.y.forEach((v, k) => { if (v > t.y[i]) i = k; });
      return [l.xaxis.l2p(t.x[i]), l.yaxis.l2p(t.y[i]), t.customdata[i]]; }""")
    page.mouse.move(area["x"] + at[0], area["y"] + at[1])
    page.wait_for_timeout(150)
    page.mouse.click(area["x"] + at[0], area["y"] + at[1])
    expect(first).to_contain_text("Current")
    marked = int(page.get_by_label("Break point (file row)").input_value())
    assert abs(marked - at[2]) <= 3, (marked, at)
    button("Use this E window for all specimens").click()
    page.get_by_label("Only Material A-1").uncheck()
    for name, row in breaks.items():
        button(name).click()
        page.get_by_label("Break point (file row)").fill(str(row))
        page.keyboard.press("Enter")
    expect(page.get_by_text("Current", exact=True)).to_have_count(6)
    expect(page.get_by_role("group", name="Strain window for E (%)")).to_have_count(1)
    page.get_by_label("Show mean ± SD per material").check()
    expect(page.get_by_role("table", name="Means of Material B")).to_contain_text("Material B-1, Material B-2, Material B-3")
    shot("2-analyse")

    # B
    page.get_by_text("More moduli and yield").click()
    page.get_by_label("Offset yield").check()
    expect(page.locator("thead").first).to_contain_text("σy (offset) (MPa)")
    crossing = page.get_by_label("The line crosses the curve several times")
    page.wait_for_timeout(600)
    if crossing.count():
        crossing.select_option("0")
        expect(crossing).to_have_value("0")
    page.get_by_text("Corrections", exact=True).click()
    page.get_by_label("Toe compensation, with the E window").check()
    page.get_by_label("Curve for results and figures").select_option("corrected")
    expect(page.get_by_text("No corrected curve")).to_have_count(5)
    shot("3-corrected")
    page.get_by_label("Toe compensation, with the E window").uncheck()
    page.get_by_label("Curve for results and figures").select_option("raw")
    page.get_by_label("Offset yield").uncheck()
    expect(page.get_by_text("Current", exact=True)).to_have_count(6)

    # C
    button("Continue to figure").click()
    expect(page.get_by_alt_text("Preview of the figure")).to_be_visible()
    shot("4-curves")
    page.get_by_label("Plot", exact=True).select_option("representative")
    expect(page.get_by_text("Material A · Representative specimen:")).to_be_visible()
    page.get_by_label("Material B", exact=True).select_option(label="Material B-3")
    expect(page.get_by_text("Material B · Representative specimen: Material B-3, chosen by the researcher.")).to_be_visible()
    shot("5-representative")
    page.get_by_label("Plot", exact=True).select_option("bars")
    expect(page.get_by_text("Material A: n = 3; Material B: n = 3.")).to_be_visible()
    shot("6-bars")
    with page.expect_download() as got:
        button("Save analysis").click()
    saved = folder / "a.vitrifit"
    got.value.save_as(saved)
    assert len(json.loads(saved.read_text(encoding="utf-8"))["analysis"]["results"]) == 6
    calls.clear()
    page.goto(BASE)
    page.set_input_files('input[aria-label="Analysis file"]', str(saved))
    expect(page.get_by_alt_text("Preview of the figure")).to_be_visible()
    button("Analyse").click()
    expect(page.get_by_text("Current", exact=True)).to_have_count(6)
    page.wait_for_timeout(500)
    assert not calls, "a saved analysis is not calculated again"
    context.close()
    assert not problems, problems
    print("Tensile gate passed")
