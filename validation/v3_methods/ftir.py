"""IR in the browser (synthetic data only): files without units, bands by a click and a drag, ratios and changes, a figure, saving, and old files."""
import base64
import csv
import hashlib
import io
import json
import re
import tempfile
from pathlib import Path

from playwright.sync_api import expect

ROOT = Path(__file__).parents[2]
FTIR01 = ROOT / "examples" / "workbook" / "ftir01"
BASE = "http://127.0.0.1:8030"


def session(folder):
    """A session file as the viewer of 2.1 saves it."""
    raw = ("x,y\n" + "\n".join(f"{1000 + 10 * i},{.1 + max(0, 1 - abs(i - 20) / 5)}" for i in range(41))).encode()
    settings = {"encoding": "utf-8", "delimiter": ",", "decimal_mark": ".", "header_rows": "1", "axis_unit": "cm-1", "signal_type": "absorbance"}
    declared = json.dumps({**settings, "header_rows": 1}, sort_keys=True, separators=(",", ":")).encode()
    sha = hashlib.sha256(raw).hexdigest()
    token = hashlib.sha256(b"ftir-workspace-v1\0" + bytes.fromhex(sha) + declared).hexdigest()
    path = folder / "vitrifit-ftir-session.json"
    path.write_text(json.dumps({"schema": "vitrifit-ftir-session-v1", "traces": [
        {"label": "Old film", "settings": settings, "raw_sha256": sha, "source_token": token, "raw_base64": base64.b64encode(raw).decode()}]}))
    return path


def click_at(page, wavenumber):
    """Clicks the first spectrum at a wavenumber."""
    x, y = page.evaluate("""at => { const g = document.querySelector('.chart'), t = g._fullData.find(t => t.mode === 'lines' && t.hoverinfo !== 'skip'), i = t.x.indexOf(at),
      r = g.getBoundingClientRect(), l = g._fullLayout; return [r.left + l.xaxis._offset + l.xaxis.d2p(t.x[i]), r.top + l.yaxis._offset + l.yaxis.d2p(t.y[i])]; }""", wavenumber)
    page.mouse.move(x, y)
    page.wait_for_timeout(200)
    page.mouse.click(x, y)


def run(browser, shots):
    problems, measured = [], []
    context = browser.new_context(viewport={"width": 1366, "height": 860}, device_scale_factor=2 if shots else 1, accept_downloads=True)
    context.add_init_script("delete window.showSaveFilePicker; delete window.showOpenFilePicker;")
    page = context.new_page()
    page.set_default_timeout(15_000)
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" and "422" not in m.text else None)
    page.on("request", lambda r: measured.append(r.url) if r.url.endswith("/measure") else None)
    page.goto(BASE)

    def button(name, **more):
        return page.get_by_role("button", name=name, **more)

    def shot(name):
        if shots:
            page.wait_for_timeout(500)
            page.screenshot(path=str(Path(shots) / f"ir-{name}.png"), full_page=True)

    def load(*files):
        page.set_input_files('input[aria-label="Data files"]', [str(f) for f in files])

    def enter(label, value):
        page.get_by_label(label, exact=True).fill(value)
        page.keyboard.press("Enter")

    def cells(row):
        return [t.split("\n")[0] for t in page.locator("tbody tr").nth(row).locator("td").all_inner_texts()]

    folder = Path(tempfile.mkdtemp())
    for name, new in (("Before", "Film before"), ("After", "Film after")):
        (folder / f"{new}.csv").write_bytes((FTIR01 / f"{name}.csv").read_bytes())
    # The third film as an instrument writes it: XYDATA, semicolons, decimal commas, no unit
    lines = (FTIR01 / "Instrument-export.csv").read_bytes().split(b"\r\n" if b"\r\n" in (FTIR01 / "Instrument-export.csv").read_bytes() else b"\n")
    (folder / "Film aged.csv").write_bytes(b"\r\n".join([b"XYDATA;Film.jws", *lines[10:1011]]))

    button(re.compile("^IR")).click()
    expect(page.get_by_text("JASCO .jws and FTIR sessions")).to_be_visible()
    load(folder / "Film before.csv", folder / "Film after.csv", folder / "Film aged.csv")
    confirm = button("Confirm 3 spectra and continue")
    expect(confirm).to_be_disabled()
    expect(page.get_by_text("title “Film.jws”")).to_be_visible()
    shot("1-data")
    button("Yes, use cm⁻¹ and Transmittance (%)").click()
    expect(page.get_by_label("Signal unit of Film aged")).to_have_value("Transmittance (%)")
    confirm.click()

    # Different signals are not drawn on one scale before the researcher chooses one form
    expect(page.get_by_text("Not drawn, because the position or signal is of another kind: Film aged.")).to_be_visible()
    page.get_by_label("Show and measure as").select_option("absorbance")
    expect(page.locator(".chart .legend .traces")).to_have_count(3)
    click_at(page, 1700)
    expect(page.get_by_label("Limit from")).to_have_value("1680")
    # A dragged limit takes the baseline with it and stays on a measured point
    line = page.locator(".chart .shapelayer path[style*='cursor: move']").nth(3).bounding_box()
    x, y = line["x"] + line["width"] / 2, line["y"] + line["height"] * .8
    page.mouse.move(x, y)
    page.mouse.down()
    before = page.get_by_label("Limit to").input_value()
    page.mouse.move(x - 18, y, steps=5)
    page.mouse.up()
    expect(page.get_by_label("Limit to")).not_to_have_value(before)
    dragged = float(page.get_by_label("Limit to").input_value())
    assert 1725 < dragged < 1800 and dragged % 5 == 0, dragged
    assert float(page.get_by_label("Baseline to").input_value()) == dragged
    for label, value in (("Baseline from", "1630"), ("Baseline to", "1770"), ("Limit from", "1640"), ("Limit to", "1760")):
        enter(label, value)
    enter("Name of B1", "C=O")
    click_at(page, 1200)
    for label, value in (("Baseline from", "1130"), ("Baseline to", "1270"), ("Limit from", "1140"), ("Limit to", "1260")):
        enter(label, value)
    page.get_by_label("Reference band for ratios").select_option("2")
    button("Measure 2 bands in 3 spectra").click()
    expect(page.get_by_text("Current", exact=True)).to_have_count(3)
    button("B1 C=O").click()
    # Heights, areas and ratios of the triangles that generated the files
    before, after = cells(0), cells(1)
    assert before[1:3] == ["1700", "2"] and abs(float(before[3]) - 100) < .3 and before[4] == "2", before
    assert after[1:3] == ["1700", "0.75"] and abs(float(after[3]) - 37.5) < .1 and after[4] == "0.5", after
    expect(page.locator("tbody tr").nth(1)).to_contain_text("(-75 %)")
    shot("2-bands")
    with page.expect_download() as d:
        button("Download results (CSV)").click()
    rows = list(csv.DictReader(io.StringIO(Path(d.value.path()).read_text(encoding="utf-8-sig"))))
    assert len(rows) == 24 and rows[0]["band_name"] == "C=O"

    enter("Limit from", "1650")
    expect(page.get_by_text("Stale, measure again")).to_have_count(3)
    enter("Limit from", "1640")
    expect(page.get_by_text("Current", exact=True)).to_have_count(3)

    button("Make a figure").click()
    expect(page.locator("img.paper")).to_be_visible()
    enter("Shift each spectrum up by (AU)", "1")
    page.get_by_label("Mark the measured bands").check()
    expect(page.get_by_text("Each spectrum is shifted up by 1 AU")).to_be_visible()
    button("Move Film aged up").click()
    expect(page.get_by_label("Name of Film aged")).to_be_visible()
    shot("3-figure")
    with page.expect_download() as d:
        button("Export figure").click()
    assert Path(d.value.path()).read_bytes().startswith(b"%PDF")
    with page.expect_download() as d:
        page.keyboard.press("Control+s")
    saved = folder / "work.vitrifit"
    d.value.save_as(saved)
    count = len(measured)
    button("VitriFit", exact=True).click()
    page.set_input_files('input[aria-label="Analysis file"]', str(saved))
    expect(page.locator(".file")).to_contain_text("work.vitrifit")
    expect(page.get_by_text("Current", exact=True)).to_have_count(3)
    assert cells(0) == before and cells(2) == after and cells(1)[0] == "Film aged"
    expect(page.locator(".file span")).to_have_text("Saved")
    assert len(measured) == count, "opening a file must not measure"

    # An old session and a spectrum in µm. No band is needed for a figure, and µm is never measured.
    button("VitriFit", exact=True).click()
    button(re.compile("^IR")).click()
    load(session(folder))
    expect(page.get_by_label("Position unit of vitrifit-ftir-session")).to_have_value("cm⁻¹")
    button("Confirm this spectrum and continue").click()
    button("Make a figure").click()
    expect(page.locator("img.paper")).to_be_visible()
    page.once("dialog", lambda q: q.accept())
    button("VitriFit", exact=True).click()
    button(re.compile("^IR")).click()
    (folder / "long.dpt").write_text("\n".join(f"{2.5 + i / 10:.1f}\t{i / 100}" for i in range(50)))
    load(folder / "long.dpt")
    page.get_by_label("Position unit of long").select_option("µm")
    page.get_by_label("Signal unit of long").select_option("Absorbance")
    button("Confirm this spectrum and continue").click()
    expect(page.get_by_text("Bands need wavenumbers")).to_be_visible()
    expect(button(re.compile("^Measure"))).to_have_count(0)
    page.once("dialog", lambda q: q.accept())
    context.close()
    assert not problems, problems
