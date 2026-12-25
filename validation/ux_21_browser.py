"""First-time workflow of VitriFit 2.1 in the built app: find a technique, import, analyze, make a figure, save.

    OUT=shots python validation/ux_21_browser.py [start|kept|states|composer|studio|scaling|keyboard]

Synthetic data in a temporary library. Without an argument the parts run one after the other.
"""
import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validation import fs02_figure_stability_browser as fs02  # noqa: E402
from validation.fs01_figure_browser import EX  # noqa: E402
from validation.gp01_generic_plot_browser import builder, drawn, pick  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT / "tests/fixtures/tensile_v45_demo.vdma"
WORKBOOK = {"relaxation": "Stress relaxation", "dsc": "DSC", "tga": "TGA", "ftir": "FTIR", "rheology": "Rheology", "plot": "Plot columns"}
OPENED = {"relaxation": "Stress relaxation workflow", "dsc": "Thermal workbook analysis", "tga": "Thermal workbook analysis"}


def card(u, name): return u.p.locator(f'[data-technique="{name}"] .studio-technique')
def studio(u): return u.p.frame_locator('iframe[title="DMA and Tensile Studio"]')
def title(u, name): u.p.get_by_role("heading", level=1, name=name, exact=True).wait_for()
def label(u, where, status): u.p.locator(where).locator(f'[data-status="{status}"]').first.wait_for()


def post(u, path, data):
    request = Request(u.base + "/api" + path, json.dumps(data).encode(), {"Content-Type": "application/json", "Origin": u.base})
    return json.loads(urlopen(request).read())


def start(u, fixture):
    """Every technique leads to its tool. Choosing one sets no quantity, unit, method or parameter."""
    u.p.goto(u.base)
    title(u, "Quick Analysis")
    cards = u.p.locator("[data-technique]")
    assert [c.get_attribute("data-technique") for c in cards.all()] == ["relaxation", "dma", "tensile", "dsc", "tga", "ftir", "rheology", "plot"]
    u.p.screenshot(path=fs02.OUT / "start.png")
    # Without data: the workbook says what the tool needs.
    guide = u.p.get_by_role("note", name="Next step")
    for name, text in WORKBOOK.items():
        card(u, name).click()
        title(u, "Workbook")
        guide.filter(has_text=text).wait_for()
        assert u.p.get_by_role("button", name=f"Continue to {text} →").is_disabled()
        u.b("Quick Analysis").click()
    # With data: a column that has no quantity still has none after every tool was opened.
    card(u, "dsc").click()
    path = fs02.OUT / "scan.csv"
    path.write_text("Temp,Flow\n°C,mW\n" + "".join(f"{t},{1 + .01 * t}\n" for t in range(20, 121, 5)), encoding="utf-8")
    u.f("Open data file").set_input_files(path)
    u.b("Create dataset and plot").click()
    u.p.get_by_role("tab", name="scan").wait_for()
    guide.filter(has_text="DSC").wait_for()
    u.p.screenshot(path=fs02.OUT / "next-step.png")
    key = "() => JSON.stringify(Object.keys(sessionStorage).sort().map(k => [k, sessionStorage[k]]))"
    u.p.wait_for_timeout(500)
    before = u.p.evaluate(key)
    u.b("Continue to DSC →").click()
    u.p.get_by_role("heading", name="Differential scanning calorimetry").wait_for()
    for name in WORKBOOK:
        u.b("Quick Analysis").click()
        card(u, name).click()
        title(u, "Workbook")
        u.b("← Back to workbook").wait_for()
        assert not guide.count(), name
    u.b("← Back to workbook").click()
    u.p.wait_for_timeout(500)
    now = json.loads(u.p.evaluate(key))
    old = json.loads(before)
    for (k, a), (_, b) in zip(old, now, strict=True):
        a, b = json.loads(a), json.loads(b)
        assert a["datasets"] == b["datasets"], k
    assert [u.f("Quantity column " + c).input_value() for c in "AB"] == ["", ""]
    assert [u.f("Unit column " + c).input_value() for c in "AB"] == ["°C", "mW"]
    # DMA and Tensile open the matching page of one studio. Its project stays.
    u.b("Quick Analysis").click()
    card(u, "tensile").click()
    title(u, "DMA & Tensile")
    s = studio(u)
    s.get_by_role("tab", name="Tensile", exact=True, selected=True).wait_for()
    s.get_by_role("heading", name="No tensile tests yet").wait_for()
    s.get_by_role("button", name="Load synthetic demo").click()
    s.locator("#topTag").wait_for()
    u.b("Quick Analysis").click()
    card(u, "dma").click()
    s.get_by_role("tab", name="DMA ramp", exact=True, selected=True).wait_for()
    assert s.locator("#breadcrumb").inner_text().endswith("Synthetic DMA demo")
    u.b("Quick Analysis").click()
    card(u, "tensile").click()
    s.get_by_role("tab", name="Tensile", exact=True, selected=True).wait_for()
    # Other routes stay available.
    for name, text, page in (("dma", "One scan, saved with a specimen", "Workbook"), ("tga", "File preview, not saved to the library", "TGA"),
                             ("ftir", "File preview, not saved to the library", "IR / FTIR")):
        u.b("Quick Analysis").click()
        u.p.locator(f'[data-technique="{name}"]').get_by_role("button", name=text).click()
        title(u, page)
    print("Start: 8 techniques reach their tools; datasets, quantities and units unchanged", flush=True)


def kept(u, fixture):
    """Settings in the workbook survive a visit to every other workspace."""
    u.p.goto(u.base)
    u.b("Workbook").first.click()
    report = u.dma("DMA-A")
    label(u, ".th-panel", "draft")
    result = u.p.locator(".th-panel").first.inner_text()
    post(u, f"/projects/{fixture[0]}/samples", {"name": "Added elsewhere"})
    for place in ("Figure Studio", "Research Workspace", "Quick Analysis", "DMA & Tensile"):
        u.b(place).first.click()
    u.b("Workbook").first.click()
    assert u.p.locator(".th-panel").first.inner_text() == result
    # A look at the sheet keeps the analysis. A changed sheet does not.
    u.b("← Back to workbook").click()
    u.b("DMA").click()
    assert u.p.locator(".th-panel").first.inner_text() == result
    # New project and sample can be made where the work is saved.
    u.b("Library").click()
    u.f("Library project").select_option(fixture[0])
    u.f("Library sample").locator("option", has_text="Added elsewhere").wait_for(state="attached")
    assert u.b("New project").is_enabled() and u.b("New sample").is_enabled()
    u.b("Library").click()
    u.b("← Back to workbook").click()
    u.b("Plot columns").click()
    builder(u).wait_for()
    pick(u, "Y column 1", "tan delta")
    drawn(u)
    u.b("Figure Studio").first.click()
    u.b("Workbook", ).first.click() if u.b("Workbook").count() else (u.b("Quick Analysis").click(), u.b("Workbook").first.click())
    assert builder(u).get_by_label("Y column 1", exact=True).locator("option:checked").inner_text().startswith("tan delta")
    u.b("Open in Figure Studio").click()
    u.ready()
    name = u.f("Figure name").input_value()
    u.f("Figure name").fill("Draft to keep")
    u.b("← Back to source").click()
    builder(u).wait_for()
    u.b("Figure Studio").first.click()
    assert u.f("Figure name").input_value() == "Draft to keep", name
    (fs02.OUT / "dma-report.json").write_text(json.dumps(report), encoding="utf-8")
    print("Kept: DMA result, plot builder and figure draft survive navigation", flush=True)


def states(u, fixture):
    """Current is only said of a saved result that still matches its source. A late result stays with its own technique."""
    p, series = u.p, fixture[2]
    tools = p.get_by_role("toolbar", name="Workbook actions")

    def tool(name): tools.get_by_role("button", name=name, exact=True).click()
    def back(): u.b("← Back to workbook").click()

    def library():
        if not u.f("Library project").count():
            u.b("Library").last.click()
        u.f("Library project").select_option(fixture[0])
        u.f("Library sample").locator(f'option[value="{fixture[1]}"]').wait_for(state="attached")
        u.f("Library sample").select_option(fixture[1])

    def supersede(run, end):
        curve = json.loads(urlopen(u.base + "/api/v2/numeric/relaxation-fits/" + run).read())["curve_id"]
        post(u, f"/curves/{curve}/region", {"mode": "keep", "start_s": 0, "end_s": end})
    # FTIR: a saved result whose sheet is edited.
    p.goto(u.base)
    u.b("Workbook").first.click()
    u.sheet(EX / "ftir01" / "Before.csv", ["Wavenumber", "Absorbance"])
    tool("FTIR")
    plot = p.locator(".ft-work .js-plotly-plot")
    plot.wait_for()
    p.wait_for_timeout(500)
    u.b("Integration limits").click()
    box = plot.locator(".nsewdrag").first.bounding_box()
    a, b = plot.evaluate("(g, xs) => xs.map(x => g._fullLayout.xaxis.l2p(x))", [1760, 1640])
    y = box["y"] + box["height"] * .45
    p.mouse.move(box["x"] + a, y)
    p.mouse.down()
    p.mouse.move(box["x"] + b, y, steps=12)
    p.mouse.up()
    u.b("Analyze").click()
    label(u, ".ft-spectrum", "draft")
    library()
    u.f("New FTIR specimen").fill("F1")
    u.b("Save revision").click()
    label(u, ".ft-spectrum", "current")
    numbers = u.f("FTIR results").inner_text()
    back()
    # A new title changes no value.
    u.f("Dataset name").fill("Before, renamed")
    tool("FTIR")
    label(u, ".ft-spectrum", "current")
    assert u.f("FTIR results").inner_text() == numbers
    back()
    p.locator(".workbook td").nth(9).dblclick()
    p.keyboard.press("Control+A")
    p.keyboard.type("9.9")
    p.keyboard.press("Enter")
    tool("FTIR")
    label(u, ".ft-spectrum", "stale")
    p.get_by_text("The sheet was edited after this result.").wait_for()
    assert not p.locator('.ft-spectrum [data-status="current"]').count() and u.f("FTIR results").inner_text() == numbers
    p.screenshot(path=fs02.OUT / "ftir-stale.png")
    # A late DSC result, first while TGA is chosen on another page, then with nothing chosen.
    back()
    u.sheet(EX / "th01" / "DSC-Step.csv", ["Temperature", "Heat flow"])
    tool("DSC")
    p.wait_for_timeout(1200)
    held = []
    p.route("**/thermal/analyze", lambda route: held.append(route))
    u.b("Analyze").click()
    p.wait_for_timeout(300)
    u.b("Quick Analysis").click()
    card(u, "tga").click()
    p.get_by_text("Opens TGA when the running calculation is finished").wait_for()
    p.get_by_role("heading", name="Differential scanning calorimetry").wait_for()
    p.screenshot(path=fs02.OUT / "late-result.png")
    assert len(held) == 1
    held.pop().continue_()
    p.get_by_role("heading", name="Thermogravimetric analysis").wait_for()
    p.wait_for_timeout(800)
    assert not p.get_by_text("Tg midpoint").count() and not p.locator(".th-panel [data-status]").count()
    back()
    tool("DSC")
    p.wait_for_timeout(1200)
    u.b("Analyze").click()
    p.wait_for_timeout(300)
    u.b("Quick Analysis").click()
    held.pop().continue_()
    u.b("Workbook").first.click()
    label(u, ".th-panel", "draft")
    # A calculation that fails after another tool was chosen still says why.
    u.b("Adjust region").click()
    p.wait_for_timeout(1200)
    u.b("Analyze").click()
    p.wait_for_timeout(300)
    u.b("Quick Analysis").click()
    card(u, "tga").click()
    held.pop().fulfill(status=422, content_type="application/json", body='{"detail": "Synthetic failure"}')
    p.get_by_role("heading", name="Thermogravimetric analysis").wait_for()
    p.get_by_role("alert").filter(has_text="DSC did not finish: Synthetic failure").wait_for()
    p.unroute("**/thermal/analyze")
    back()
    # FTIR answers for each spectrum. A spectrum that fails late is named in the tool that was opened meanwhile.
    p.get_by_role("tab", name="Before, renamed").first.click()
    tool("FTIR")
    plot.wait_for()
    p.wait_for_timeout(500)
    p.route("**/ftir/analyze", lambda route: held.append(route))
    u.b("Edit selections").click()                 # the bands stay, so the same sheet can be analysed again
    u.b("Analyze").click()
    p.wait_for_timeout(300)
    u.b("Quick Analysis").click()
    card(u, "tga").click()
    held.pop().fulfill(status=422, content_type="application/json", body='{"detail": "Synthetic band failure"}')
    p.get_by_role("alert").filter(has_text="FTIR did not finish: “").filter(has_text="Synthetic band failure").wait_for()
    p.unroute("**/ftir/analyze")
    back()
    # Kinetics: one fit is superseded on another page while the series stays open here.
    tool("Stress relaxation")
    u.f("Saved kinetics").locator(f'option[value="{series["id"]}"]').wait_for(state="attached")
    u.f("Saved kinetics").select_option(series["id"])
    label(u, ".sr-detail", "current")
    energy = p.locator(".sr-stats").inner_text()
    u.b("Quick Analysis").click()
    supersede(series["run_ids"][0], 600)
    u.b("Workbook").first.click()
    label(u, ".sr-detail", "stale")
    assert not p.locator('.sr-detail [data-status="current"]').count() and p.locator(".sr-stats").inner_text() == energy
    p.get_by_text("A selected revision is stale.").wait_for()
    # The same series opened again says the same.
    p.reload()
    u.b("Workbook").first.click()
    library()
    tool("Stress relaxation")
    u.f("Saved kinetics").select_option(series["id"])
    label(u, ".sr-detail", "stale")
    assert not p.locator('.sr-detail [data-status="current"]').count()
    p.screenshot(path=fs02.OUT / "kinetics-stale.png")
    print("States: edited FTIR sheet, superseded fits and late results are never called current", flush=True)


def composer(u, fixture):
    """Figure Studio opens the composer. Its ways to start, its drafts and its states are visible."""
    u.p.goto(u.base)
    u.b("Figure Studio").click()
    title(u, "Figure Composer")
    first = u.p.get_by_role("region", name="Start a figure")
    go = lambda text: first.get_by_role("button", name=text)
    first.wait_for()
    u.p.screenshot(path=fs02.OUT / "composer-start.png")
    go("Legacy publication figures").click()
    title(u, "Legacy publication figures")
    u.b("Figure Composer").click()
    go("Send from an analysis").click()
    title(u, "Quick Analysis")
    u.b("Figure Studio").click()
    go("New figure from saved analyses").click()
    assert u.p.evaluate("document.activeElement.getAttribute('aria-label')") == "Figure project name"
    go("Plot from Workbook").click()
    u.p.get_by_role("note", name="Next step").filter(has_text="Plot columns").wait_for()
    u.sheet(EX / "th01" / "DMA-A.csv", fs02.DMA)
    u.b("Continue to Plot columns →").click()
    drawn(u)
    u.b("Open in Figure Studio").click()
    u.ready()
    label(u, ".fs-composer", "draft")
    record = u.save()
    # Nothing compares a sent plot with its sheet, so a saved one makes no claim about it.
    u.p.locator(".fs-status").wait_for()
    assert not u.p.locator(".fs-status [data-status]").count()
    u.f("Figure name").fill("Changed name")
    label(u, ".fs-status", "draft")
    # New figure asks first, then leaves the saved record as it is.
    u.b("New figure").click()
    u.ask().get_by_role("button", name="Cancel").click()
    assert u.f("Figure name").input_value() == "Changed name"
    u.b("New figure").click()
    u.ask().get_by_role("button", name="Discard changes").click()
    first.wait_for()
    assert [f["id"] for f in u.saved()] == [record["id"]]
    u.f("Open a saved figure").select_option(record["id"])
    u.ready()
    assert u.f("Figure name").input_value() == record["name"]
    assert u.design()["design"] == record["design"], "the saved design changed"
    u.b("New figure").click()
    first.wait_for()
    # A calculated figure, whose source curve is processed again after saving, is stale. Its design does not change.
    u.p.get_by_role("button", name="Remove").nth(1).click()
    u.p.locator(".composer-source input").first.check()
    head = ".fs-foot"
    label(u, head, "draft")
    u.p.get_by_label("Figure project name").fill("Relaxation figure")
    with u.p.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/api/figure-compositions")) as reply:
        u.b("Save new figure project").click()
    calculated = reply.value.json()
    label(u, head, "current")
    run = calculated["design"]["panels"][0]["run_ids"][0]
    curve = next(r["curve_id"] for r in json.loads(urlopen(u.base + "/api/analyses").read()) if r["id"] == run)
    post(u, f"/curves/{curve}/region", {"mode": "keep", "start_s": 0, "end_s": 600})
    # Seen on return with the figure still open, and after opening it again.
    u.b("Quick Analysis").click()
    u.b("Figure Studio").first.click()
    label(u, head, "stale")
    assert not u.p.locator(head).locator('[data-status="current"]').count()
    u.b("New figure").click()
    u.f("Open a saved figure").select_option(calculated["id"])
    label(u, head, "stale")
    assert not u.p.locator(head).locator('[data-status="current"]').count()
    u.p.get_by_text("1 historical source revisions. Original observations remain pinned.").wait_for()
    again = json.loads(urlopen(u.base + "/api/figure-compositions/" + calculated["id"]).read())
    assert again["design"] == calculated["design"] and again["provenance"] == calculated["provenance"]
    u.b("New figure").click()
    # Figure size and layouts stay as they were left.
    page = u.p.locator("details.remembered", has_text="Figure size, columns")
    assert page.get_attribute("open") is None
    page.locator("summary").first.click()
    u.p.get_by_label("Journal dimensions").wait_for()
    u.p.reload()
    u.b("Figure Studio").click()
    u.p.get_by_label("Journal dimensions").wait_for()
    print("Composer: default page, five ways to start, guarded drafts, states and remembered sections", flush=True)


def studio_part(u, fixture):
    """A project with parts that 2.0 does not know gets a format name that 2.0 refuses. A copy for 2.0 is a separate file."""
    u.p.goto(u.base)
    card(u, "tensile").click()
    s = studio(u)
    s.get_by_role("button", name="Load synthetic demo").click()
    s.locator("#topTag").wait_for()

    def save(name):
        with u.p.expect_download() as d:
            s.locator("#saveBtn").click()
        d.value.save_as(fs02.OUT / name)
        s.locator("#status").filter(has_text="Project saved as").wait_for()
        return json.loads((fs02.OUT / name).read_text("utf-8")), s.locator("#status").inner_text()
    plain, said = save("plain.vdma")
    assert "protocols" not in plain and "2.0" not in said and s.locator("#compatTag").is_hidden()
    s.get_by_role("tab", name="Protocols", exact=True).click()
    s.locator("#protoDemo").click()
    s.get_by_text("Protocol datasets (2)").wait_for()
    s.get_by_role("tab", name="Tensile methods", exact=True).click()
    s.locator('[data-ext="methods"]').click()
    s.locator("#corrStrainZero").fill("0.1")
    s.locator("label.ext-check", has_text="Zero strain").locator("input").check()
    s.locator("#mApply").click()
    u.p.wait_for_timeout(800)
    full, said = save("with-2.1-parts.vdma")
    assert "protocols" in full and "It contains protocols, tensile corrections, so VitriFit 2.0 refuses it" in said, said
    assert full["app_version"] == plain["app_version"] and (plain["schema"], full["schema"]) == ("vitrifit-dma-project-1", "vitrifit-dma-project-2")
    s.locator("#compatTag").click()
    s.get_by_role("dialog").filter(has_text="Keep your 2.1 file").wait_for()
    u.p.screenshot(path=fs02.OUT / "compatibility.png")
    with u.p.expect_download() as d:
        s.get_by_role("dialog").get_by_role("button", name="Save copy without these parts").click()
    d.value.save_as(fs02.OUT / "copy.vdma")
    s.locator("#status").filter(has_text="Left out: 2 protocol dataset(s), 1 tensile specimen(s)").wait_for()
    copy = json.loads((fs02.OUT / "copy.vdma").read_text("utf-8"))
    assert copy["schema"] == plain["schema"] and "protocols" not in copy and copy["samples"] == full["samples"]
    still, _ = save("after-copy.vdma")
    assert {k: v for k, v in still.items() if k != "saved_at"} == {k: v for k, v in full.items() if k != "saved_at"}
    s.locator("#openFile").set_input_files(str(OLD))
    s.locator("#status").filter(has_text="Opened").wait_for()
    assert s.locator("#compatTag").is_hidden()
    s.locator("#openFile").set_input_files(str(fs02.OUT / "with-2.1-parts.vdma"))
    s.locator("#status").filter(has_text="Opened with-2.1-parts.vdma").wait_for()
    s.locator("#compatTag").wait_for()
    # The server keeps the project over a reload of the page. The notice stays with it.
    u.p.reload()
    card(u, "tensile").click()
    s.locator("#compatTag").wait_for()
    again, _ = save("again.vdma")
    same = lambda p: {k: v for k, v in p.items() if k != "saved_at"}
    assert same(again) == same(full)
    # The application names itself, and says what each kind of save covers.
    u.b("Local library · 2.1.0-owner-preview.3 Where is my work saved?").click()
    box = u.p.get_by_role("dialog", name="Where your work is saved")
    text = box.inner_text()
    for part in ("Research project", ".vdma", "In the library backup", "protocols, tensile corrections and cyclic tests"):
        assert part in text, part
    commit = u.p.locator("#app-identity").get_attribute("data-source")
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    print("Studio: plain and old files silent, 2.1 parts named; interface built from", commit[:12], "checkout", head[:12], flush=True)


SCREENS = (("quick", lambda u: u.b("Quick Analysis").click(), lambda u: card(u, "plot")),
           ("workbook", lambda u: (u.b("Quick Analysis").click(), card(u, "relaxation").click()), lambda u: u.b("Library")),
           ("sheet", lambda u: u.b("← Back to workbook").click(), lambda u: u.b("Save to library")),
           ("composer", lambda u: u.b("Figure Studio").first.click(), lambda u: u.p.get_by_role("region", name="Start a figure")),
           ("research", lambda u: u.b("Research Workspace").click(), lambda u: u.b("+ New measurement").first),
           ("studio", lambda u: (u.b("Quick Analysis").click(), card(u, "dma").click()), lambda u: studio(u).get_by_role("tab", name="Protocols")))


def scaling(u, fixture):
    """1366x768 and 1920x1080 screens at 100, 125 and 150 % scaling: the page gets fewer CSS pixels, as in Windows."""
    browser = u.p.context.browser
    for width, height in ((1366, 768), (1920, 1080)):
        for scale in (1, 1.25, 1.5):
            context = browser.new_context(viewport={"width": int(width / scale), "height": int(height / scale)}, device_scale_factor=scale)
            v = fs02.Studio(context.new_page(), u.base)
            v.p.goto(u.base)
            v.b("Workbook").first.click()
            v.sheet(EX / "th01" / "DMA-A.csv", fs02.DMA)
            for name, go, shown in SCREENS:
                go(v)
                shown(v).wait_for()
                v.p.wait_for_timeout(250)
                wide = v.p.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                assert wide <= 0, (width, scale, name, wide)
                if name in ("quick", "composer", "sheet"):
                    v.p.screenshot(path=fs02.OUT / f"scale-{width}-{round(scale * 100)}-{name}.png")
                more = v.p.get_by_role("button", name="Where is my work saved?")
                assert more.is_visible(), (width, scale, name)
            v.p.get_by_role("button", name="Where is my work saved?").click()
            assert v.p.get_by_role("dialog").evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth&&r.bottom<=innerHeight+1}")
            assert not v.errors, v.errors
            context.close()
    print("Scaling: 6 screens at 2 sizes and 3 scales without sideways scrolling", flush=True)


def keyboard(u, fixture):
    """Import to figure without a mouse, except for the operating system's file dialog."""
    p = u.p
    focus = "() => { const e = document.activeElement; return (e.innerText || e.labels?.[0]?.innerText || e.getAttribute('aria-label') || e.tagName).trim().replace(/\\s+/g, ' '); }"

    def tab_to(text, limit=80, back=False):
        for _ in range(limit):
            p.keyboard.press("Shift+Tab" if back else "Tab")
            if p.evaluate(focus).startswith(text):
                return
        raise AssertionError(f"{text!r} is not reached with Tab; focus is on {p.evaluate(focus)!r}")

    def visible():
        return p.evaluate("() => { const s = getComputedStyle(document.activeElement); return s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0 || s.boxShadow !== 'none'; }")
    p.goto(u.base)
    title(u, "Quick Analysis")
    # The explanation opens, closes and gives the focus back.
    tab_to("Local library · 2.1.0-owner-preview.3 Where is my work saved?")
    assert visible()
    p.keyboard.press("Enter")
    p.get_by_role("dialog", name="Where your work is saved").wait_for()
    p.keyboard.press("Escape")
    assert p.evaluate(focus).endswith("Where is my work saved?")
    # Listens from here on. A listener attached just before the key press can miss the event.
    p.on("filechooser", lambda chooser: chooser.set_files(EX / "th01" / "DMA-A.csv"))
    tab_to("Plot data")
    assert visible()
    p.keyboard.press("Enter")
    title(u, "Workbook")
    p.wait_for_timeout(100)
    assert p.evaluate(focus) == "Workbook", p.evaluate(focus)
    tab_to("Open CSV / Excel…")
    p.keyboard.press("Enter")
    u.b("Create dataset and plot").wait_for()
    tab_to("Create dataset and plot")
    p.keyboard.press("Enter")
    p.get_by_role("tab", name="DMA-A").wait_for()
    p.evaluate("document.querySelector('main h1').focus()")
    tab_to("Continue to Plot columns →")
    p.keyboard.press("Enter")
    drawn(u)
    p.evaluate("document.querySelector('main h1').focus()")
    tab_to("Open in Figure Studio", 160)
    assert visible()
    p.keyboard.press("Enter")
    u.ready()
    p.evaluate("document.querySelector('main h1').focus()")
    tab_to("New figure")
    p.keyboard.press("Enter")
    p.get_by_role("region", name="Start a figure").wait_for()
    tab_to("Plot from Workbook", 200, back=p.evaluate("document.activeElement !== document.body"))
    p.keyboard.press("Enter")
    builder(u).wait_for()
    print("Keyboard: technique, import, plot, figure and new figure reached with Tab and Enter; focus visible", flush=True)


PARTS = {"start": start, "kept": kept, "states": states, "composer": composer, "studio": studio_part, "scaling": scaling, "keyboard": keyboard}
for name, work in PARTS.items():
    setattr(fs02, "ux_" + name, work)
    fs02.PORTS["ux_" + name] = 8000
if os.environ.get("CHROMIUM_EXECUTABLE"):
    os.environ.setdefault("CHROMIUM_PATH", os.environ["CHROMIUM_EXECUTABLE"])

if __name__ == "__main__":
    for name in sys.argv[1:] or PARTS:
        fs02.run("ux_" + name)
