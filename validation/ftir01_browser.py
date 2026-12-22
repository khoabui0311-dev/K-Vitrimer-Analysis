"""FTIR in the Workbook: import, plot, select, calculate, save, reopen, Figure Studio and export.

Synthetic files, an isolated temporary library and the built app. No external services.
"""
import csv
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen
from xml.etree import ElementTree

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:5173"
EX = Path("examples/workbook/ftir01")
OUT = Path(os.environ.get("OUT", "shots"))


def demonstrate(browser):
    errors, posts = [], []
    page = browser.new_page(viewport={"width": 1500, "height": 1000}, accept_downloads=True, device_scale_factor=2)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
    page.on("response", lambda r: print("HTTP", r.status, r.url, r.text()[:300], flush=True) if r.status >= 400 else None)
    page.set_default_timeout(10000)

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def label(name):
        return page.get_by_label(name, exact=True)

    def screen(name):
        page.wait_for_timeout(300)
        page.screenshot(path=OUT / (name + ".png"), full_page=True)

    def value(name):
        return label(name).input_value()

    def graph():
        gd = page.locator(".ft-work .js-plotly-plot")
        gd.scroll_into_view_if_needed()
        return gd, gd.locator(".nsewdrag").first.bounding_box()

    def pixels(*xs):
        gd, box = graph()
        return box, [box["x"] + v for v in gd.evaluate("(g,xs)=>xs.map(x=>g._fullLayout.xaxis.l2p(x))", list(xs))]

    def drag(start, end):
        page.wait_for_function("document.querySelector('.ft-work .js-plotly-plot')?._fullLayout?.dragmode==='select'")
        box, (a, b) = pixels(start, end)
        y = box["y"] + box["height"]*.35
        page.mouse.move(a, y)
        page.mouse.down()
        page.mouse.move(b, y, steps=12)
        page.mouse.up()

    def limits(name, low, high):
        page.wait_for_function("""([n,a,b])=>{const q=s=>+document.querySelector(`[aria-label="${n} ${s}"]`)?.value;
            return Math.abs(q('from')-a)<=5&&Math.abs(q('to')-b)<=5}""", arg=[name, low, high])

    def analyze(count):
        with page.expect_response(lambda r: r.url.endswith("/ftir/analyze")):
            page.get_by_role("button", name="Analyze").click()
        label("FTIR results").wait_for()
        assert page.locator(".ft-work thead th").count() == count + 1, page.locator(".ft-work .th-panel").inner_text()[:900]

    def cells(row):
        return label("FTIR results").locator("tr", has=page.get_by_role("rowheader", name=row)).locator("td").all_inner_texts()

    try:
        page.goto(BASE)
        page.get_by_role("button", name="Workbook").first.click()
        for name in ("Before", "After"):
            label("Open data file").set_input_files(EX/(name+".csv"))
            button("Create dataset and plot").click()
            page.get_by_role("tab", name=name).wait_for()
        page.get_by_role("tab", name="Before").click()
        button("FTIR").click()

        # Declare columns. Units come from the file, quantities from the user.
        label("Use After").check()
        for name in ("Before", "After"):
            label("Wavenumber column of "+name).select_option(index=1)
            label("Signal column of "+name).select_option(index=2)
            label("Recorded signal of "+name).select_option(label="Absorbance (AU)")
        page.wait_for_function("document.querySelector('.ft-work .js-plotly-plot')?.data?.length===2")
        low, high = page.locator(".ft-work .js-plotly-plot").evaluate("g=>g._fullLayout.xaxis.range")
        assert low > high, "The wavenumber axis runs from high to low"

        # Select on the graph: limits, anchors, then a second band from its peak.
        button("Integration limits").click()
        drag(1760, 1640)
        limits("Integration (cm⁻¹)", 1640, 1760)
        button("Baseline anchors").click()
        drag(1630, 1770)
        limits("Baseline (cm⁻¹)", 1630, 1770)
        label("Band label").fill("target")
        button("Pick peak").click()
        page.wait_for_function("document.querySelector('.ft-work .js-plotly-plot')?._fullLayout?.hovermode==='x'")
        box, (x,) = pixels(1200)
        page.mouse.move(x-3, box["y"]+box["height"]*.5)
        page.locator(".ft-work .hovertext").first.wait_for()
        page.mouse.move(x, box["y"]+box["height"]*.5)
        page.wait_for_timeout(200)
        page.mouse.click(x, box["y"]+box["height"]*.5)
        limits("Integration (cm⁻¹)", 1180, 1220)
        assert abs(float(page.get_by_text("Picked peak").inner_text().split()[2])-1200) <= 5
        for field, ends in (("Integration (cm⁻¹)", (1140, 1260)), ("Baseline (cm⁻¹)", (1130, 1270))):
            for end, v in zip((" from", " to"), ends):
                label(field+end).fill(str(v))
        # Move one baseline anchor on the graph and put it back.
        button("Integration limits").click()
        box, (a, b) = pixels(1130, 1100)
        y = box["y"]+box["height"]*.3
        active = """([x,state])=>[...document.querySelectorAll('.ft-work .shapelayer path')].some(
            n=>n.style.pointerEvents===state&&Math.abs(n.getBoundingClientRect().left-x)<2)"""
        page.wait_for_function(active, arg=[a, "stroke"])
        page.mouse.click(a, y)
        page.wait_for_function(active, arg=[a, "all"])
        page.mouse.move(a, y)
        page.mouse.down()
        page.mouse.move(b, y, steps=10)
        page.mouse.up()
        limits("Baseline (cm⁻¹)", 1100, 1270)
        limits("Integration (cm⁻¹)", 1140, 1260)
        label("Baseline (cm⁻¹) from").fill("1130")
        label("Reference band").select_option("2")
        screen("01-select")

        analyze(2)
        assert cells("B1 target / B2 height") == ["2", "0.5 · -1.5 (-75 %)"], cells("B1 target / B2 height")
        assert cells("B1 target area")[0] == "100" and cells("B1 target area")[1].startswith("37.5"), cells("B1 target area")
        assert cells("B1 target position")[0] == "1700"
        plain = label("FTIR results").inner_text()
        label("Display offset").fill("1.5")
        page.wait_for_function("document.querySelector('.ft-work .js-plotly-plot')._fullLayout.yaxis.title.text.includes('offset for clarity')")
        assert label("FTIR results").inner_text() == plain
        screen("02-results")

        # Save both spectra to a new project, sample and specimen.
        button("Library").click()
        for kind, name in (("New project", "Synthetic FTIR"), ("New sample", "Film")):
            page.once("dialog", lambda d, n=name: d.accept(n))
            button(kind).click()
            page.wait_for_function("n=>[...document.querySelectorAll('.wb-library option:checked')].some(o=>o.textContent===n)", arg=name)
        button("Library").click()
        label("New FTIR specimen").fill("Film 1")
        button("Save 2 revisions").click()
        page.get_by_text("Saved 2 revisions").wait_for()
        assert label("FTIR results").inner_text() == plain
        for kind in ("CSV", "JSON"):
            with page.expect_download() as got:
                button("Results "+kind).click()
            got.value.save_as(OUT/("FTIR-results."+kind.lower()))
        saved = json.loads((OUT/"FTIR-results.json").read_text(encoding="utf-8"))
        assert [r["title"] for r in saved] == ["Before", "After"] and all(r["analysis_id"] for r in saved)
        assert 1.5 < max(saved[1]["series"][0]["y"]) < 1.6, "Saved values exclude the display offset"
        assert "-75" in (OUT/"FTIR-results.csv").read_text(encoding="utf-8")

        # Figure Studio: same coordinates, offset as a drawing property, saved and exported.
        button("Send to Figure Studio").click()
        page.wait_for_function("""()=>{const i=document.querySelector('.fs-preview img');
            return i&&i.complete&&i.naturalWidth&&i.style.opacity=='1'}""")
        page.locator(".fs-composer").evaluate("el=>el.scrollIntoView({block:'start'})")
        with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/api/figure-compositions")) as made:
            button("Save new figure").click()
        assert made.value.status == 201, made.value.text()[:400]
        snap = made.value.json()["design"]["panels"][0]["snapshot"]
        assert snap["kind"] == "FTIR" and snap["axes"]["x"]["reverse"] is True
        assert snap["traces"][0]["y"] == saved[0]["series"][0]["y"]
        assert {t.get("offset", 0) for t in snap["traces"]} == {0, 1.5}
        page.locator(".fs-status").first.wait_for()
        screen("03-figure-studio")
        for fmt in ("svg", "png"):
            label("Export format").select_option(fmt)
            with page.expect_download() as got:
                button("Export figure").click()
            got.value.save_as(OUT/("FTIR-figure."+fmt))
        ElementTree.parse(OUT/"FTIR-figure.svg")

        # Reopen after a reload without recalculating.
        posts.clear()
        page.goto(BASE)
        page.get_by_role("button", name="Workbook").first.click()
        button("Library").click()
        for field, name in (("Library project", "Synthetic FTIR"), ("Library sample", "Film")):
            page.wait_for_function("([f,n])=>[...document.querySelectorAll(`[aria-label='${f}'] option`)].some(o=>o.textContent===n)", arg=[field, name])
            label(field).select_option(label=name)
        button("FTIR").click()
        for r in saved:
            page.wait_for_function("id=>[...document.querySelectorAll('[aria-label=\"Saved FTIR results\"] option')].some(o=>o.value===id)", arg=r["analysis_id"])
            label("Saved FTIR results").select_option(r["analysis_id"])
            page.get_by_text("Saved · "+r["analysis_id"][:8]).wait_for()
        page.get_by_text("(-75 %)").first.wait_for()
        assert label("FTIR results").inner_text() == plain
        assert not any(u.endswith(("/ftir/analyze", "/thermal")) for u in posts), posts
        button("Edit selections").click()
        assert value("Integration (cm⁻¹) from") and value("Reference band") == "2" and value("Band label") == "target"
        button("← Back to workbook").click()

        # Instrument export: metadata, decimal commas, trailing block, transmittance above 100 %.
        label("Open data file").set_input_files(EX/"Instrument-export.csv")
        page.get_by_text("after the table are not imported").wait_for()
        assert value("Decimal mark") == "," and value("Last data row") == "1011" and value("First data row") == "10"
        assert page.get_by_text("XUNITS 1/CM · YUNITS TRANSMITTANCE").count() == 1
        screen("04-import")
        button("Create dataset and plot").click()
        page.get_by_role("tab", name="Instrument-export").wait_for()
        button("FTIR").click()
        for name in ("Before", "After"):
            label("Use "+name).uncheck()
        label("Use Instrument-export").check()
        label("Wavenumber column of Instrument-export").select_option(index=1)
        label("Wavenumber unit of Instrument-export").select_option("cm⁻¹")
        label("Signal column of Instrument-export").select_option(index=2)
        label("Recorded signal of Instrument-export").select_option(label="Transmittance (%)")
        page.wait_for_function("document.querySelector('.ft-work .js-plotly-plot')?.data?.length===1")
        label("Reference band").evaluate("el=>{if(!el.disabled)throw Error('ratio offered for transmittance')}")
        page.get_by_role("button", name="Analyze").click()
        page.get_by_role("alert").filter(has_text="absorbance").first.wait_for()
        if button("Edit selections").count():
            button("Edit selections").click()
        label("Signal conversion").select_option("absorbance")
        page.wait_for_function("document.querySelector('.ft-work .js-plotly-plot')?._fullLayout?.yaxis?.title?.text?.includes('AU')")
        analyze(1)
        area = float(cells("B1 target area")[0])
        assert abs(area-40) < .01, area
        page.get_by_text("None was clipped").wait_for()
        screen("05-transmittance")
        button("Edit selections").click()
        button("← Back to workbook").click()

        # The same synthetic spectrum as spaced TXT and as Excel, in the opposite wavenumber order.
        from openpyxl import Workbook
        with open(EX/"Before.csv", newline="", encoding="utf-8") as stream:
            rows = list(csv.reader(stream))
        first = next(i for i, r in enumerate(rows) if r[0].replace(".", "").isdigit())
        table = [["Wavenumber (cm-1)", "Absorbance (AU)"]] + rows[first:][::-1]
        (OUT/"Spaced-text.txt").write_text("\n".join("  ".join(r) for r in table), encoding="utf-8")
        book = Workbook()
        for r in table:
            book.active.append([float(v) if v[0].isdigit() else v for v in r])
        book.save(OUT/"Excel-sheet.xlsx")
        for file in ("Spaced-text.txt", "Excel-sheet.xlsx"):
            name = Path(file).stem
            label("Open data file").set_input_files(OUT/file)
            button("Create dataset and plot").click()
            page.get_by_role("tab", name=name).wait_for()
        button("FTIR").click()
        label("Use Instrument-export").uncheck()
        label("Signal conversion").select_option("") if label("Signal conversion").count() else None
        for name in ("Spaced-text", "Excel-sheet"):
            label("Use "+name).check()
            for field in ("Wavenumber", "Signal"):
                label(f"{field} column of {name}").select_option(index=1 if field == "Wavenumber" else 2)
            label("Wavenumber unit of "+name).select_option("cm⁻¹")
            label("Recorded signal of "+name).select_option(label="Absorbance (AU)")
        page.wait_for_function("document.querySelector('.ft-work .js-plotly-plot')?.data?.length===2")
        analyze(2)
        assert [v.split(" ")[0] for v in cells("B1 target area")] == ["100", "100"], cells("B1 target area")
        assert not errors, errors
        print("Imported, selected, calculated, saved, exported and reopened FTIR spectra.")
    except Exception:
        page.screenshot(path=OUT/"failure.png", full_page=True)
        print(page.locator("body").inner_text()[-1800:], errors, flush=True)
        raise


if __name__ == "__main__":
    # Never point the demo at an already running library.
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(("127.0.0.1", 5173))
        probe.listen()
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        env = dict(os.environ, VITRIFIT2_DATA_DIR=folder, VITRIFIT2_PROFILE="full")
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--host", "127.0.0.1",
                                   "--port", "5173", "--no-access-log"], env=env)
        try:
            for _ in range(90):
                if server.poll() is not None:
                    raise RuntimeError("Could not start the test server")
                try:
                    with urlopen(BASE + "/api/profile", timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(.5)
            else:
                raise RuntimeError("No response from test server")
            with sync_playwright() as driver:
                browser = driver.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"))
                try:
                    if server.poll() is not None:
                        raise RuntimeError("The isolated server exited")
                    demonstrate(browser)
                finally:
                    browser.close()
        finally:
            server.terminate()
            server.wait(timeout=10)
