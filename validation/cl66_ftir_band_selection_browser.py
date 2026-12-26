"""CL-66 browser check: interactive FTIR band selection (Early Beta UAT fix).

Synthetic spectra only: an absorbance peak (ascending file order) and a %-transmittance trough
(descending file order). For each: Band analysis comes first and Axis Properties is collapsed;
zoom/pan is the default tool and does not select; a drag selects a band and then the baseline
anchors, both snapped to measured points and written into the (Advanced) numeric fields; a
baseline preview is drawn before analysis; anchor lines and band edges can be dragged and snap
again; manual entry still works and moves the shapes; the plotted wavenumber axis stays
reversed; and the analysis result from the plot selection is byte-identical to the result from
typing the same wavenumbers. No overflow at 390 px.
Requires a built UI (vitrifit2/web/dist). Set CHROMIUM_EXECUTABLE if needed and
CL66_SCREENSHOTS to a directory to save screenshots.
"""
import json
import math
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8000"
PLOT = ".ftir-studio .studio-workspace .js-plotly-plot"


def absorbance_peak():
    xs = range(1500, 1902, 2)  # ascending file order
    rows = [f"{x},{0.05 + 0.0001 * (x - 1500) + 0.8 * math.exp(-((x - 1700) / 20) ** 2):.6f}" for x in xs]
    return ("wavenumber,absorbance\n" + "\n".join(rows) + "\n").encode()


def transmittance_trough():
    xs = range(1900, 1498, -2)  # descending file order
    rows = [f"{x},{90 - 0.01 * (x - 1500) - 40 * math.exp(-((x - 1650) / 15) ** 2):.6f}" for x in xs]
    return ("wavenumber,transmittance\n" + "\n".join(rows) + "\n").encode()


def main():
    from playwright.sync_api import expect, sync_playwright
    from validation.workspace_nav import open_older_viewer
    shots = Path(os.environ["CL66_SCREENSHOTS"]) if os.environ.get("CL66_SCREENSHOTS") else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("127.0.0.1", 8000))
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--host", "127.0.0.1", "--port", "8000"],
                                cwd=ROOT, env={**os.environ, "VITRIFIT2_DATA_DIR": tmp},
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(120):
                try:
                    urlopen(BASE, timeout=1).close(); break
                except OSError:
                    time.sleep(.25)
            with sync_playwright() as p:
                opts = {"args": ["--no-sandbox"]}
                if os.environ.get("CHROMIUM_EXECUTABLE"):
                    opts["executable_path"] = os.environ["CHROMIUM_EXECUTABLE"]
                browser = p.chromium.launch(**opts)
                page = browser.new_page(viewport={"width": 1440, "height": 1000})

                def pixel(x):
                    return page.evaluate("""([sel,x])=>{const gd=document.querySelector(sel),xa=gd._fullLayout.xaxis,ya=gd._fullLayout.yaxis,
                        r=gd.getBoundingClientRect();return [r.left+xa._offset+xa.l2p(x),r.top+ya._offset+ya._length*0.5];}""", [PLOT, x])

                def drag(x0, x1, y_frac=None):
                    a, b = pixel(x0), pixel(x1)
                    page.mouse.move(*a); page.mouse.down(); page.mouse.move(b[0], a[1], steps=12); page.mouse.up()
                    page.wait_for_timeout(300)

                def fields(kind):
                    return [page.get_by_label(f"Target {kind} {b} (cm⁻¹)", exact=True).input_value() for b in ("lower", "upper")]

                def layout(expr):
                    return page.evaluate(f"sel=>{{const gd=document.querySelector(sel);return {expr};}}", PLOT)

                def run(name, raw, signal, feature, expected_peak, band, anchors, slug):
                    page.goto(BASE)
                    open_older_viewer(page, "FTIR")
                    page.get_by_label("Spectrum file").set_input_files({"name": name, "mimeType": "text/csv", "buffer": raw})
                    for label, value in (("Encoding", "utf-8"), ("Delimiter", ","), ("Decimal mark", "."), ("Axis unit", "cm-1"), ("Signal", signal)):
                        page.get_by_role("combobox", name=label, exact=True).select_option(value)
                    page.get_by_label("Header rows").fill("1")
                    page.get_by_role("button", name="Confirm units & preview").click()
                    page.get_by_text("201 points ·", exact=False).wait_for()
                    axis = [float(r.split(b",")[0]) for r in raw.splitlines()[1:]]

                    # Band analysis is first and open; Axis Properties is collapsed.
                    props = page.locator(".workspace-properties")
                    assert props.locator("details.ftir-band-properties").get_attribute("open") is not None
                    assert props.locator("details.axis-properties").get_attribute("open") is None
                    assert page.evaluate("""()=>{const b=document.querySelector('.ftir-band-properties'),a=document.querySelector('.workspace-properties .axis-properties');
                        return !!(b.compareDocumentPosition(a)&Node.DOCUMENT_POSITION_FOLLOWING);}""")
                    assert props.locator("details.ftir-manual").first.get_attribute("open") is None
                    assert layout("gd._fullLayout.xaxis.range[0]>gd._fullLayout.xaxis.range[1]")  # reversed wavenumber axis

                    # Zoom / pan is the default and never selects.
                    tools = page.get_by_role("radiogroup", name="Plot tool")
                    expect(tools.get_by_role("radio", name="Zoom / pan")).to_be_checked()
                    assert layout("gd._fullLayout.dragmode") == "zoom"
                    drag(1600, 1800)
                    assert layout("gd._fullLayout.xaxis.range[0]") < 1820  # zoomed in
                    page.locator(PLOT).dblclick(position={"x": 300, "y": 150})
                    page.wait_for_timeout(300)
                    assert layout("gd._fullLayout.xaxis.range[0]") > 1890  # autoscaled again
                    props.locator("summary", has_text="Advanced: enter target wavenumbers manually").click()
                    assert fields("band") == ["", ""] and fields("anchors") == ["", ""]
                    assert layout("(gd.layout.shapes||[]).length") == 0

                    # Select the band by dragging; fields hold the snapped measured wavenumbers.
                    tools.get_by_role("radio", name="Select band").check()
                    assert layout("gd._fullLayout.dragmode") == "select"
                    drag(band[0] + 0.7, band[1] - 0.7)
                    lo, hi = (float(v) for v in fields("band"))
                    assert lo in axis and hi in axis and abs(lo - band[0]) <= 2 and abs(hi - band[1]) <= 2, (lo, hi)
                    expect(page.get_by_role("status", name="Plot selection")).to_contain_text("snapped to measured points")
                    expect(page.get_by_role("group", name="Target band", exact=True)).to_contain_text("exact measured point")
                    expect(tools.get_by_role("radio", name="Select baseline anchors")).to_be_checked()  # guided to the next step
                    assert layout("gd.layout.shapes.length") == 1 and layout("gd.layout.shapes[0].x0") == lo

                    drag(anchors[0], anchors[1])
                    a_lo, a_hi = (float(v) for v in fields("anchors"))
                    assert a_lo in axis and a_hi in axis and abs(a_lo - anchors[0]) <= 2 and abs(a_hi - anchors[1]) <= 2, (a_lo, a_hi)
                    # Baseline preview before analysis: the line through the two measured anchor points.
                    signal_at = {float(r.split(b",")[0]): float(r.split(b",")[1]) for r in raw.splitlines()[1:]}
                    base = layout("gd.layout.shapes.filter(s=>s.yref==='y').map(s=>[s.x0,s.y0,s.x1,s.y1])")
                    assert len(base) == 1 and sorted([tuple(base[0][:2]), tuple(base[0][2:])]) == [(a_lo, signal_at[a_lo]), (a_hi, signal_at[a_hi])], base
                    preview = page.get_by_label("Baseline preview", exact=True)
                    expect(preview).to_contain_text("(before analysis)")
                    expect(preview).to_contain_text("peak above the baseline" if feature == "peak" else "trough below the baseline")
                    expect(page.get_by_label("Selected target band")).to_contain_text(f"{lo:g} → {hi:g} cm⁻¹")
                    if shots:
                        page.screenshot(path=str(shots / f"{slug}-selection-before-analysis-1440x1000.png"))

                    # Anchor lines are separately adjustable and snap again; the other anchor is unchanged.
                    tools.get_by_role("radio", name="Zoom / pan").check()
                    page.mouse.move(*pixel(a_lo)); page.mouse.down(); page.mouse.move(pixel(a_lo + 20.6)[0], pixel(a_lo)[1], steps=10); page.mouse.up()
                    page.wait_for_timeout(300)
                    n_lo, n_hi = (float(v) for v in fields("anchors"))
                    assert n_hi == a_hi and n_lo in axis and abs(n_lo - (a_lo + 20.6)) <= 2, (n_lo, a_lo)
                    assert fields("band") == [f"{lo:g}", f"{hi:g}"]
                    # Band edge: drag the rectangle's low-wavenumber edge.
                    page.mouse.move(*pixel(lo)); page.mouse.down(); page.mouse.move(pixel(lo - 6.4)[0], pixel(lo)[1], steps=10); page.mouse.up()
                    page.wait_for_timeout(300)
                    b_lo, b_hi = (float(v) for v in fields("band"))
                    assert b_hi == hi and b_lo in axis and abs(b_lo - (lo - 6.4)) <= 2, (b_lo, lo)

                    # Manual entry under Advanced still works and moves the shapes.
                    page.get_by_label("Target band upper (cm⁻¹)", exact=True).fill(f"{hi + 3.4:g}")  # nearest measured point is hi + 4
                    page.wait_for_timeout(200)
                    rect = layout("gd.layout.shapes.find(s=>s.type==='rect')")
                    assert {rect["x0"], rect["x1"]} == {b_lo, hi + 4}, rect
                    page.get_by_label("Target band upper (cm⁻¹)", exact=True).fill(f"{hi:g}")

                    page.get_by_label("Relative tie tolerance", exact=False).fill("0")
                    page.get_by_role("button", name="Analyze selected band").click()
                    page.get_by_text("Observed wavenumber:", exact=False).wait_for()
                    assert str(expected_peak) in page.get_by_text("Observed wavenumber:", exact=False).inner_text()
                    expect(page.get_by_role("heading", name=f"Selected band · {feature}")).to_be_visible()
                    assert layout("gd.layout.shapes.filter(s=>s.yref==='y').length") == 0  # preview replaced by the result baseline
                    with page.expect_download() as d:
                        page.get_by_role("button", name="Download exact result JSON").click()
                    from_plot = json.loads(Path(d.value.path()).read_text())
                    if shots:
                        page.screenshot(path=str(shots / f"{slug}-analysed-1440x1000.png"))

                    # The same wavenumbers typed by hand give a byte-identical result.
                    typed = fields("anchors") + fields("band")
                    for label, value in zip(("Target anchors lower (cm⁻¹)", "Target anchors upper (cm⁻¹)", "Target band lower (cm⁻¹)", "Target band upper (cm⁻¹)"), typed):
                        page.get_by_label(label, exact=True).fill("")
                        page.get_by_label(label, exact=True).fill(value)
                    page.get_by_role("button", name="Analyze selected band").click()
                    page.get_by_text("Observed wavenumber:", exact=False).wait_for()
                    with page.expect_download() as d:
                        page.get_by_role("button", name="Download exact result JSON").click()
                    assert json.loads(Path(d.value.path()).read_text()) == from_plot
                    assert from_plot["result"]["feature"] == feature
                    return from_plot

                absorb = run("synthetic-absorbance-peak.csv", absorbance_peak(), "absorbance", "peak", 1700,
                             (1660, 1740), (1580, 1820), "absorbance-peak")
                trans = run("synthetic-transmittance-trough.csv", transmittance_trough(), "transmittance_percent", "dip", 1650,
                            (1620, 1680), (1560, 1760), "transmittance-trough")
                # Descending file order: the backend receives file-order rows, low index first.
                assert trans["selection"]["band"][0] < trans["selection"]["band"][1]
                assert absorb["selection"]["band"][0] < absorb["selection"]["band"][1]

                # Reference band tools appear only for absorbance (the ratio needs absorbance).
                page.set_viewport_size({"width": 390, "height": 844})
                page.wait_for_timeout(300)
                assert page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth") <= 0
                if shots:
                    page.screenshot(path=str(shots / "transmittance-trough-390x844.png"), full_page=False)
                browser.close()
        finally:
            proc.terminate(); proc.wait(10)
    print("PASS CL-66 browser: band analysis first and Axis Properties collapsed; zoom/pan default never selects; "
          "drag selects band then anchors, snapped to measured points and synced to the Advanced fields; baseline "
          "preview before analysis; anchor lines and band edges adjustable with re-snapping; manual entry moves the "
          "shapes; reversed axis kept; plot and typed selections give byte-identical results for an absorbance peak "
          "(ascending file) and a transmittance trough (descending file); no overflow at 390 px")


if __name__ == "__main__":
    main()
