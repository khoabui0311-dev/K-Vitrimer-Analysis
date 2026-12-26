"""Real-browser gate for VitriFit 3 (synthetic data only).

    python -m validation.v3_analysis_browser [folder for screenshots]

Then the gate of every other method, `run(browser, shots)` in validation/v3_methods/<kind>.py.

Needs the built interface (npm run build:v3 in vitrifit2/web), Playwright with Chromium and a free port 8030.

A  open ten files, one answer for the dash in their names, fit, set a window (typed and dragged), leave a point out,
   stale marks, kinetics with Ea = 62 kJ/mol, export a figure, save, reopen: the same numbers, nothing fitted again
B  Ctrl+S writes to the opened file again; a refused save leaves the mark "Unsaved changes"
C  a closed page with unsaved work is offered again
D  a file without units cannot be fitted before the units are chosen; "1,250" is asked about; a damaged file is refused
F  a file with many results below each other: only the relaxation intervals, their temperature, and the time from the loading
E  a two-mode model needs a chosen mode, and unqualified times enter only by choice, marked as exploratory
"""
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
from importlib import import_module
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

from validation.v3_interval_export import EA, LOADING, export

ROOT = Path(__file__).parents[1]
SR01 = ROOT / "examples" / "workbook" / "sr01"
BASE = "http://127.0.0.1:8030"
# A file on disk as the save dialog gives it, kept in the page.
DISK = """() => { window.disk = {writes: 0, fail: false}; const file = {name: 'mine.vitrifit', getFile: async () => new File([disk.blob], 'mine.vitrifit'),
  createWritable: async () => ({write: async b => { if (disk.fail) throw new Error('The disk is full'); disk.next = b; }, close: async () => { disk.blob = disk.next; disk.writes++; }})};
  window.showSaveFilePicker = async () => file; window.showOpenFilePicker = async () => [file]; }"""
NO_PICKERS = "delete window.showSaveFilePicker; delete window.showOpenFilePicker;"


def run(browser, shots):
    problems, fits = [], []

    def new_page(context):
        page = context.new_page()
        page.set_default_timeout(15_000)
        page.on("pageerror", lambda e: problems.append(str(e)))
        page.on("console", lambda m: problems.append(m.text) if m.type == "error" and "422" not in m.text else None)
        page.on("request", lambda r: fits.append(r.url) if r.url.endswith(("/fit", "/kinetics")) else None)
        page.goto(BASE)
        return page

    def shot(page, name):
        if shots:
            page.wait_for_timeout(500)
            page.screenshot(path=str(Path(shots) / f"{name}.png"), full_page=True)

    def button(page, name, **more):
        return page.get_by_role("button", name=name, **more)

    def load(page, *files):
        if page.get_by_role("heading", name="What do you want to analyse?").count():
            button(page, "Stress relaxation").click()
        page.set_input_files('input[aria-label="Data files"]', files)

    context = browser.new_context(viewport={"width": 1366, "height": 860}, device_scale_factor=2 if shots else 1, accept_downloads=True)
    context.add_init_script(NO_PICKERS)
    page = new_page(context)
    expect(page.get_by_role("heading", name="What do you want to analyse?")).to_be_visible()
    shot(page, "1-start")
    # Files that arrive before a method is chosen wait for the choice
    page.set_input_files('input[aria-label="Data files"]', str(SR01 / "Prony-160C.csv"))
    expect(page.get_by_text("Prony-160C.csv will open in the method you choose.")).to_be_visible()
    button(page, "Stress relaxation").click()
    expect(page.get_by_role("heading", name="Check the data")).to_be_visible()
    page.once("dialog", lambda q: q.accept())
    button(page, "VitriFit").click()
    button(page, "Stress relaxation").click()
    expect(page.get_by_role("heading", name="Stress relaxation")).to_be_visible()
    button(page, "All methods").click()

    # A
    # The example files under the names of two materials, so no series is named like a model.
    folder = Path(tempfile.mkdtemp())
    for s, name in (("Arrhenius", "Material A"), ("VFT", "Material B")):
        for t in (120, 140, 160, 180, 200):
            (folder / f"{name}-{t}C.csv").write_bytes((SR01 / f"{s}-{t}C.csv").read_bytes())
    load(page, *sorted(map(str, folder.iterdir())))
    expect(button(page, "Confirm 10 curves and continue")).to_be_disabled()
    button(page, "A separator: 120 °C").click()
    shot(page, "2-data")
    button(page, "Confirm 10 curves and continue").click()
    button(page, "Fit all 10 curves").click()
    expect(page.get_by_text("Current", exact=True)).to_have_count(10)
    shot(page, "3-fit")
    first = page.locator("tbody tr").first
    tau = first.locator("td").nth(2)
    expect(tau).to_have_text("259.4")
    first.get_by_role("button").click()
    page.get_by_label("End (s)").fill("500")
    page.keyboard.press("Enter")
    expect(first).to_contain_text("Stale")
    expect(tau).to_have_text("259.4")
    line = page.locator(".chart .shapelayer path[style*='cursor: move']").last.bounding_box()
    x, y = line["x"] + line["width"] / 2, line["y"] + line["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x - 25, y, steps=5)
    page.mouse.up()
    expect(page.get_by_label("End (s)")).not_to_have_value("500")
    dragged = float(page.get_by_label("End (s)").input_value())
    assert 100 < dragged < 450, dragged
    times = [float(r.split(",")[0]) for r in (SR01 / "Arrhenius-120C.csv").read_text().splitlines()[2:]]
    assert any(math.isclose(dragged, t) for t in times), "the boundary is a measured time"
    page.get_by_label("Removed rows").fill("20-22, 30")
    page.keyboard.press("Enter")
    expect(page.get_by_label("Removed rows")).to_have_value("20-22, 30")
    # Points and regions on the plot: removed with a box, undone, redone, taken back
    def box(left, right):
        area = page.locator(".chart .nsewdrag").first.bounding_box()
        page.mouse.move(area["x"] + area["width"] * left, area["y"] + 2)
        page.mouse.down()
        page.mouse.move(area["x"] + area["width"] * right, area["y"] + area["height"] - 2, steps=6)
        page.mouse.up()

    rows, others = page.get_by_label("Removed rows"), page.locator("tbody tr").nth(1)
    button(page, "Remove points").click()
    expect(page.locator(".chart .shapelayer path[style*='cursor: move']")).to_have_count(0)  # a box cannot move the fit window
    box(.3, .5)
    expect(rows).not_to_have_value("20-22, 30")
    boxed = rows.input_value()
    assert "removed" not in others.inner_text(), "only the selected curve changes"
    shot(page, "6-remove-points")
    button(page, "Undo").click()
    expect(rows).to_have_value("20-22, 30")
    button(page, "Redo").click()
    expect(rows).to_have_value(boxed)
    button(page, "Take points back").click()
    box(.02, .98)
    expect(rows).to_have_value("")
    page.keyboard.press("Control+z")
    expect(rows).to_have_value(boxed)
    page.keyboard.press("Control+Shift+z")
    expect(rows).to_have_value("")
    # Only the open curve is on the plot; with the others behind it, a box over them still changes this one alone
    points = page.locator(".chart .scatterlayer .trace")
    alone = points.count()
    page.get_by_label("Others in the background").check()
    expect(points).not_to_have_count(alone)
    button(page, "Remove points").click()
    box(.02, .98)
    expect(rows).not_to_have_value("")
    expect(page.get_by_text(re.compile(r"points? removed"))).to_have_count(1)
    button(page, "Undo").click()
    expect(rows).to_have_value("")
    page.get_by_label("Others in the background").uncheck()
    expect(points).to_have_count(alone)
    # Next and back, and an undo that shows the curve it changes
    work = page.get_by_label("Curve to work on")
    here = work.input_value()
    button(page, "Next curve").click()
    expect(work).not_to_have_value(here)
    expect(rows).to_have_value("")
    rows.fill("12")
    page.keyboard.press("Enter")
    expect(others).to_contain_text("1 point removed")
    button(page, "Previous curve").click()
    expect(work).to_have_value(here)
    button(page, "Undo").click()
    expect(work).not_to_have_value(here)
    expect(others).not_to_contain_text("removed")
    button(page, "Previous curve").click()
    button(page, "Show all curves").click()
    # The plot and the kinetics are two choices
    page.get_by_label("Plot Material A, 140 °C").uncheck()
    expect(page.get_by_label("Kinetics with Material A, 140 °C")).to_be_checked()
    page.get_by_label("Kinetics with Material A, 160 °C").uncheck()
    expect(page.get_by_label("Plot Material A, 160 °C")).to_be_checked()
    expect(page.get_by_text("Left out", exact=True)).to_have_count(1)
    shot(page, "3-fit-choices")
    # A box for every curve says so, and reaches only the curves on the plot
    button(page, "Remove from all 9").click()
    box(.4, .5)
    expect(page.locator("tbody tr").nth(2)).to_contain_text("removed")
    expect(others).not_to_contain_text("removed")
    button(page, "Undo").click()
    page.get_by_label("Every curve on the plot").check()
    page.get_by_label("Every curve in the kinetics").check()
    expect(page.get_by_text("Left out", exact=True)).to_have_count(0)
    button(page, "Remove from all 10").click()
    box(.4, .5)
    expect(others).to_contain_text("removed")
    button(page, "Undo").click()
    expect(others).not_to_contain_text("removed")
    button(page, "Zoom").click()
    page.locator("tbody tr").first.get_by_role("button").first.click()
    rows.fill("20-22, 30")
    page.keyboard.press("Enter")
    page.get_by_label("End (s)").fill(str(dragged))
    page.keyboard.press("Enter")
    expect(rows).to_have_value("20-22, 30")
    button(page, "Kinetics", exact=True).click()
    expect(page.get_by_text("1 included curve has no current fit.")).to_be_visible()
    button(page, "Fit it").click()
    button(page, "Fit 1 changed curve").click()
    expect(page.get_by_text("Current", exact=True)).to_have_count(10)
    button(page, "Continue to kinetics").click()
    row = page.locator("tbody tr").first
    expect(row.locator("td").nth(1)).to_have_text("62")
    expect(page.get_by_text("Arrhenius model for every series.")).to_be_visible()
    shot(page, "4-kinetics")
    # A curve left out of the kinetics is named beside the result, on the plot and in the figure
    page.get_by_role("checkbox", name="Use Material A, 160 °C").uncheck()
    expect(row).to_contain_text("1 curve left out by you")
    expect(page.locator(".chart").get_by_text("Left out by you")).to_be_visible()
    shot(page, "4-kinetics-left-out")
    button(page, "Make a figure").click()
    expect(page.get_by_text("Material A, 160 °C · Left out of the kinetics by the researcher")).to_be_visible()
    button(page, "Kinetics", exact=True).click()
    page.get_by_role("checkbox", name="Use Material A, 160 °C").check()
    expect(row).not_to_contain_text("left out by you")
    expect(row.locator("td").nth(1)).to_have_text("62")
    button(page, "Make a figure").click()
    page.get_by_label("Plot", exact=True).select_option("both")
    expect(page.locator("img.paper")).to_be_visible()
    expect(page.get_by_text("Modulus divided by the first value")).to_be_visible()
    shot(page, "5-figure")
    with page.expect_download() as d:
        button(page, "Export figure").click()
    assert Path(d.value.path()).read_bytes().startswith(b"%PDF")
    with page.expect_download() as d:
        page.keyboard.press("Control+s")
    expect(page.locator(".file")).to_contain_text("Saved")
    saved = Path(tempfile.mkdtemp()) / "work.vitrifit"
    d.value.save_as(saved)
    count = len(fits)
    button(page, "VitriFit").click()
    page.set_input_files('input[aria-label="Analysis file"]', str(saved))
    expect(page.locator(".file")).to_contain_text("work.vitrifit")
    expect(page.locator("tbody tr").first.locator("td").nth(1)).to_have_text("62")
    button(page, "Fit", exact=True).click()
    expect(page.get_by_text("Current", exact=True)).to_have_count(10)
    page.locator("tbody tr").first.get_by_role("button").first.click()
    assert float(page.get_by_label("End (s)").input_value()) == dragged
    button(page, "Figure", exact=True).click()
    expect(page.get_by_label("Plot", exact=True)).to_have_value("both")
    assert len(fits) == count, "opening a file must not calculate"

    # C: the page goes away with unsaved work
    page.get_by_label("Height (mm)").fill("90")
    page.keyboard.press("Enter")
    expect(page.locator(".file")).to_contain_text("Unsaved changes")
    page.wait_for_timeout(1200)
    page.close(run_before_unload=False)
    page = new_page(context)
    button(page, "Restore").click()
    expect(page.locator(".file")).to_contain_text("Not saved yet")
    button(page, "Figure", exact=True).click()
    expect(page.get_by_label("Height (mm)")).to_have_value("90")
    context.close()

    # B
    context = browser.new_context(viewport={"width": 1366, "height": 860})
    context.add_init_script(f"({DISK})()")
    page = new_page(context)
    load(page, str(SR01 / "Prony-160C.csv"))
    button(page, "A separator: 160 °C").click() if button(page, "A separator: 160 °C").count() else button(page, "Use 160 °C").click()
    button(page, "Save analysis").click()
    expect(page.locator(".file")).to_contain_text("mine.vitrifit")
    button(page, "Confirm this curve and continue").click()
    page.keyboard.press("Control+s")
    expect(page.locator(".file span")).to_have_text("Saved")
    assert page.evaluate("disk.writes") == 2
    page.evaluate("disk.fail = true")
    page.get_by_label("Model").select_option("Maxwell")
    button(page, "Save analysis").click()
    expect(page.get_by_role("alert")).to_contain_text("The analysis was not saved. The disk is full")
    expect(page.locator(".file span")).to_have_text("Unsaved changes")
    assert page.evaluate("disk.writes") == 2

    # A window shorter than the relaxation time: the reason is a sentence, not a code
    page.get_by_label("Model").select_option("Single_KWW")
    page.evaluate("disk.fail = false")
    load(page, str(SR01 / "Arrhenius-120C.csv"), str(SR01 / "Arrhenius-180C.csv"), str(SR01 / "Arrhenius-200C.csv"))
    button(page, "A separator: 120 °C").click()
    button(page, "Confirm 3 curves and continue").click()
    page.get_by_label("Series shown").select_option("Arrhenius")
    page.locator("tbody tr").first.get_by_role("button").click()
    page.get_by_label("End (s)").fill("200")
    page.keyboard.press("Enter")
    button(page, "Fit all 4 curves").click()
    expect(page.get_by_text("Current", exact=True)).to_have_count(3)
    button(page, "Continue to kinetics").click()
    expect(page.get_by_text("τ is longer or shorter than the times inside the fit window")).to_be_visible()
    assert "tau_outside_window" not in page.inner_text("main")
    # No usable time at all: the page says so
    for name in ("Prony", "200 °C"):
        for box in page.locator("tbody tr").filter(has_text=name).get_by_role("checkbox").all():
            box.uncheck()
    button(page, "Fit", exact=True).click()
    page.locator("tbody tr").filter(has_text="180").get_by_role("button").first.click()
    page.get_by_label("End (s)").fill("15")
    page.keyboard.press("Enter")
    button(page, "Fit 1 changed curve").click()
    button(page, "Kinetics", exact=True).click()
    expect(page.get_by_text("None of these relaxation times can be used")).to_be_visible()
    button(page, "Fit", exact=True).click()

    # E
    page.get_by_label("Model").select_option("Dual_KWW")
    expect(button(page, "Fit all 4 curves")).to_be_disabled()
    page.once("dialog", lambda q: q.accept())
    button(page, "VitriFit").click()
    load(page, *[str(SR01 / f"Arrhenius-{t}C.csv") for t in (140, 160, 180)])
    button(page, "A separator: 140 °C").click()
    button(page, "Confirm 3 curves and continue").click()
    page.get_by_label("Model").select_option("Dual_KWW")
    page.get_by_label("Relaxation time to report").select_option("slow")
    button(page, "Fit all 3 curves").click()
    expect(page.get_by_text("Current", exact=True)).to_have_count(3, timeout=60_000)
    button(page, "Continue to kinetics").click()
    choices = page.get_by_label("Use it anyway, marked as exploratory")
    expect(choices).to_have_count(3)
    for i in range(3):
        choices.nth(i).check()
    expect(page.get_by_text("Exploratory", exact=True)).to_have_count(3)
    expect(page.get_by_text("Exploratory: uses times")).to_be_visible()
    context.close()

    # D
    context = browser.new_context(viewport={"width": 1366, "height": 860})
    context.add_init_script(NO_PICKERS)
    page = new_page(context)
    load(page, str(ROOT / "examples" / "toy_data.csv"))
    confirm = button(page, "Confirm 4 curves and continue")
    expect(confirm).to_be_disabled()
    page.get_by_label("Time unit").first.select_option("s")
    expect(confirm).to_be_disabled()
    page.get_by_label("Modulus unit").first.select_option("MPa")
    expect(page.get_by_text("MPa was also set for 3 other curves")).to_be_visible()
    expect(confirm).to_be_enabled()
    button(page, "Paste data").click()
    page.get_by_label("Pasted data").fill("Time (s)\tG(t) (MPa)\n" + "\n".join(f"{i}\t1,{900 - i * 60}" for i in range(12)))
    button(page, "Use this data").click()
    expect(page.get_by_text("The comma is read as a decimal mark: “1,900” is 1.900.")).to_be_visible()
    damaged = json.loads(saved.read_text())
    damaged["analysis"]["fits"][damaged["analysis"]["curves"][0]["id"]]["results"]["tau_s"] = 1
    saved.write_text(json.dumps(damaged))
    page.once("dialog", lambda q: q.accept())
    page.set_input_files('input[aria-label="Analysis file"]', str(saved))
    expect(page.get_by_role("alert")).to_contain_text("damaged or was edited outside VitriFit")
    expect(page.get_by_role("heading", name="Check the data")).to_be_visible()
    context.close()

    # F
    context = browser.new_context(viewport={"width": 1366, "height": 860}, accept_downloads=True)
    context.add_init_script(NO_PICKERS)
    page, many = new_page(context), Path(tempfile.mkdtemp()) / "export.csv"
    many.write_bytes(export(test="Material A 1/2"))
    load(page, str(many))
    expect(page.get_by_text("5 relaxation curves found. 5 other intervals hold no relaxation modulus")).to_be_visible()
    expect(page.get_by_text("160 °C was measured more than once")).to_be_visible()
    expect(page.get_by_text(f"t₀ is at {LOADING:g} s of the file.")).to_have_count(5)
    expect(page.get_by_label("Temperature of 150 C Test 1")).to_have_value("150")
    expect(page.locator(".file")).to_contain_text("Material A 1-2 relaxation.vitrifit")  # a file name cannot hold a slash
    button(page, "Confirm 5 curves and continue").click()
    button(page, "Fit all 5 curves").click()
    expect(page.get_by_text("Current", exact=True)).to_have_count(5)
    # t0 is suggested, and the researcher chooses it: from the list, as a number, on the plot, for the series
    page.locator("tbody tr").nth(1).get_by_role("button").first.click()
    source, zero, stale = page.get_by_label("Time counts from"), page.get_by_label("t₀ in the file (s)"), page.get_by_text("Stale, fit again")
    expect(source).to_have_value("loading")
    source.select_option("first")
    expect(zero).to_have_value("55.1")
    expect(stale).to_have_count(1)
    zero.fill("56")
    page.keyboard.press("Enter")
    expect(source).to_have_value("own")
    button(page, "Fit 1 changed curve").click()
    expect(stale).to_have_count(0)
    button(page, "Undo").click()
    expect(zero).to_have_value("55.1")
    source.select_option("file")
    button(page, "Use this choice for the series").click()
    expect(stale).to_have_count(5)
    source.select_option("loading")
    button(page, "Use this choice for the series").click()
    expect(stale).to_have_count(1)
    button(page, "Pick t₀ on the plot").click()
    page.wait_for_timeout(500)
    spot = page.evaluate("""() => { const el = document.querySelector('.chart'), i = el.data.findIndex(d => d.opacity === 1 && d.mode === 'markers' && d.x.length > 40), d = el.data[i], n = 45,
      xa = el._fullLayout.xaxis, ya = el._fullLayout.yaxis, b = el.getBoundingClientRect(); return [b.x + xa._offset + xa.l2p(Math.log10(d.x[n])), b.y + ya._offset + ya.l2p(d.y[n])]; }""")
    page.mouse.move(*spot)
    page.wait_for_timeout(200)
    page.mouse.click(*spot)
    expect(source).to_have_value("own")
    expect(zero).not_to_have_value(f"{LOADING:g}")  # the number follows the choice one paint later
    assert float(zero.input_value()) > LOADING + 1
    source.select_option("loading")
    page.wait_for_timeout(500)
    page.mouse.move(spot[0], spot[1] - 60)
    page.mouse.move(*spot)
    page.wait_for_timeout(200)
    page.mouse.click(*spot)  # a point inside the shaded window of the selected curve
    expect(page.get_by_text("1 point removed.")).to_have_count(1)
    button(page, "Undo").click()
    expect(page.get_by_text("1 point removed.")).to_have_count(0)
    button(page, "Fit 1 changed curve").click()
    expect(page.get_by_text("Current", exact=True)).to_have_count(5)
    shot(page, "7-time-zero")
    button(page, "Continue to kinetics").click()
    ea = page.locator("tbody tr").first.locator("td").nth(1)
    expect(ea).to_have_text(re.compile(r"^[\d.]+$"))  # the first table is another one until the result is there
    assert math.isclose(float(ea.inner_text()), EA / 1000, rel_tol=2e-3), ea.inner_text()
    context.close()
    assert not problems, problems


def main():
    shots = sys.argv[1] if len(sys.argv) > 1 else None
    # desktop_v3/smoke.py has started the packaged program already.
    server = None if os.environ.get("VITRIFIT3_RUNNING") else subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "vitrifit3.api:app", "--host", "127.0.0.1", "--port", "8030"],
        cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(120):
            assert server is None or server.poll() is None, "The server stopped. Is port 8030 free?"
            try:
                urlopen(BASE, timeout=1).close()
                break
            except OSError:
                time.sleep(.25)
        with sync_playwright() as p:
            path = os.environ.get("CHROMIUM_EXECUTABLE")
            browser = p.chromium.launch(args=["--no-sandbox"], **({"executable_path": path} if path else {}))
            for gate in [run] + [import_module(f"validation.v3_methods.{f.stem}").run for f in sorted((ROOT / "validation" / "v3_methods").glob("[a-z]*.py"))]:
                gate(browser, shots)
            browser.close()
    finally:
        if server:
            server.terminate()
            server.wait(10)
    print("PASS VitriFit 3: open, fit, kinetics, figure, save, reopen, restore, refusals")


if __name__ == "__main__":
    main()
