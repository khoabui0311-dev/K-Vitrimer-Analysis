"""FS-05 browser checks of Figure Studio. Synthetic, isolated library.

    OUT=shots python validation/fs05_studio_browser.py              # all parts
    OUT=shots python validation/fs05_studio_browser.py calculated   # one part
"""
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validation import fs02_figure_stability_browser as fs02  # noqa: E402
from validation import fs04_publication_browser as fs04  # noqa: E402
from validation.fs04_publication_browser import Mechanical, answered, drawn, settle, watch  # noqa: E402
from validation.fs05_backlog_browser import choice, seed_fits, visible_part  # noqa: E402


def studio(u):
    u.p.goto(u.base)
    u.b("Figure Studio").first.click()
    u.b("Figure Composer").click()
    u.p.get_by_label("Figure project name").wait_for()


def canvas(u):
    return u.p.locator(".fs-canvas img").bounding_box()


def press(u, x, y, to=None):
    """Click at a place given in fractions of the page, or drag from there."""
    u.p.locator(".fs-canvas").scroll_into_view_if_needed()
    b = canvas(u)
    u.p.mouse.move(b["x"] + x * b["width"], b["y"] + y * b["height"])
    u.p.mouse.down()
    if to:
        u.p.mouse.move(b["x"] + to[0] * b["width"], b["y"] + to[1] * b["height"], steps=8)
    u.p.mouse.up()


def rest(u):
    """Wait for the preview of a calculated figure."""
    answered(u, lambda: u.p.wait_for_function(
        "()=>{const i=document.querySelector('.fs-canvas img');return i&&i.complete&&i.naturalWidth&&i.style.opacity=='1'}"))


def middle(b):
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def lonely(g, index):
    """A drawn point of one curve that keeps clear of the other curves and the legend."""
    others = [q for c in g["curves"] if c["index"] != index for q in c.get("points", []) if q]
    box = g.get("legend") or [2, 2, 2, 2]
    points = [q for c in g["curves"] if c["index"] == index for q in c["points"] if q]
    return max((q for q in points if not (box[0] - .02 < q[0] < box[2] + .02 and box[1] - .02 < q[1] < box[3] + .02)),
               key=lambda q: min([abs(q[0] - o[0]) + abs(q[1] - o[1]) for o in others] or [1]))


def three_panels(u):
    watch(u)
    m = Mechanical(u)
    m.open()
    m.figure("DMA", "F1", only=["Film A-1"])
    m.send()
    m.back()
    m.figure("Tensile", "T1", only=["Film A-1", "Blend B-1"])
    m.send("Add as panel (b)")
    m.back()
    m.figure("Tensile", "T4", property="tensile_strength")
    m.send("Add as panel (c)")
    settle(u)
    assert visible_part(u) >= .9, visible_part(u)  # as it opens


def chosen(u, part):
    return "fs-chosen" in u.p.locator(f"[data-part='{part}']").evaluate("e=>(e.closest('.fs-part')).className")


def editing(u, fixture):
    """Transferred panels: pick, drag, type, undo. Nothing changes until something is really edited."""
    u.p.set_viewport_size({"width": 1366, "height": 768})
    three_panels(u)
    source, (a, b, c) = u.design()["design"], u.geometry
    for g, index, name in ((a, 1, "tan δ"), (b, 2, "Blend B-1"), (a, 0, "E′")):
        press(u, *lonely(g, index))
        assert u.f("Curve label").input_value() == name and chosen(u, "curve"), name
    press(u, *middle(c["curves"][1]["box"]))
    assert u.f("Curve label").input_value() == "Blend B"
    press(u, *middle(b["axes"]["x"]))
    assert chosen(u, "axis-x") and u.f("X title").input_value() == "Strain" and choice(u, "X range").is_visible()
    press(u, *middle(a["axes"]["y2"]))
    assert chosen(u, "axis-y2")
    press(u, *middle(a["legend"]))
    assert chosen(u, "legend")
    press(u, a["legend"][0] + .01, a["legend"][1] + .01, (a["legend"][0] + .011, a["legend"][1] + .01))  # a shaking hand
    press(u, *middle(a["legend"]), (middle(a["legend"])[0] + .1, .3))
    u.b("Undo").click()
    assert u.design()["design"] == source
    u.p.mouse.move(0, 0)
    press(u, .985, .985)
    assert u.p.locator(".fs-chosen").count() == 0 and u.design()["design"] == source
    print("Picking curves, bars, axes and legends by click changes nothing in the design", flush=True)

    # Drag the legend. Its corner lands where it was dropped, on screen, in the record and in the SVG.
    x, y = middle(a["legend"])
    press(u, x, y, (x - .12, y + .17))
    settle(u)
    moved, g = u.design()["design"]["panels"][0], u.geometry[0]
    assert moved["legend_position"] == "custom" and moved["snapshot"] == source["panels"][0]["snapshot"]
    for k, d in ((0, -.12), (1, .17)):
        assert abs(g["legend"][k] - a["legend"][k] - d) < .004, (g["legend"], a["legend"])
    u.f("Legend left").fill("0.05")
    u.f("Legend top").fill("0.6")
    settle(u)
    g = u.geometry[0]
    (left, top, right, bottom), box = g["box"], g["legend"]
    assert abs((box[0] - left) / (right - left) - .05) < .002 and abs((bottom - box[1]) / (bottom - top) - .6) < .002
    u.f("Legend top").fill("7")
    assert u.f("Legend top").get_attribute("aria-invalid") == "true"
    u.f("Legend top").blur()
    assert u.f("Legend top").input_value() == "0.6"
    u.p.get_by_role("button", name="Move legend in panel a").focus()
    u.p.keyboard.press("ArrowRight")
    settle(u)
    assert abs(u.design()["design"]["panels"][0]["legend_at"][0] - .055) < .0021
    u.f("Line width").fill("")
    u.f("Line width").blur()
    assert float(u.f("Line width").input_value()) == u.design()["design"]["panels"][0]["snapshot"]["traces"][0]["width"]
    u.shot("editing-legend")
    print("Legend: dragged, typed and moved by keyboard; refused values stay out of the draft", flush=True)

    # Manual limits keep the current view, also after the view has changed.
    for _ in range(2):
        before = u.geometry[0]
        choice(u, "Left Y range").select_option("manual")
        settle(u)
        after = u.geometry[0]
        assert all(abs(after["y1"][k] / before["y1"][k] - 1) < 1e-5 for k in ("min", "max")) and after["box"] == before["box"]
        u.p.get_by_label("Left Y maximum (MPa)").fill("20000")
        settle(u)
        choice(u, "Left Y range").select_option("auto")
        settle(u)
        assert u.geometry[0]["y1"] == a["y1"]
        scale = choice(u, "Left Y scale")
        scale.select_option("log" if scale.input_value() == "linear" else "linear")
        settle(u)
        a = u.geometry[0]
    print("Manual limits start from the drawn view on linear and logarithmic axes", flush=True)

    # The preview stays in view, sharp and quick.
    shares = []
    u.p.locator(".fs-composer").evaluate("e=>e.scrollIntoView({block:'start'})")
    for spot in u.p.locator(".fs-right .fs-inspector>*, .fs-foot>*, .fs-messages>*").all():
        spot.scroll_into_view_if_needed()
        shares.append(round(visible_part(u), 3))
    assert min(shares) >= .9, shares
    ratio = u.p.evaluate("()=>{const i=document.querySelector('.fs-canvas img');return i.naturalWidth/i.clientWidth}")
    times = []
    for width in ("1.4", "1.6", "1.8", "2", "2.2"):
        with u.p.expect_response(lambda r: r.url.endswith("/studio-preview") and r.status == 200):
            start = u.p.evaluate("()=>performance.now()")
            u.f("Line width").fill(width)
        u.ready()
        times.append(u.p.evaluate("()=>performance.now()") - start)
    report = {"least visible share of the preview at 1366 x 768": min(shares), "picture px per screen px": round(ratio, 2),
              "ms from typing to the new preview": [round(t) for t in sorted(times)]}
    (fs02.OUT / "editing-report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    assert ratio >= 1.5 and sorted(times)[2] < 1500, report
    print(report, flush=True)

    # The picture, the record and the file agree after saving and reopening.
    path = u.export("editing", "svg")
    assert drawn(path, "axes_1")
    draft = u.design()["design"]
    assert [t[k] for p in draft["panels"] for t in p["snapshot"]["traces"] for k in ("x", "y", "rows", "pin")] == \
        [t[k] for p in source["panels"] for t in p["snapshot"]["traces"] for k in ("x", "y", "rows", "pin")]
    record = u.save()
    u.reopen(record)
    settle(u)
    strip = re.compile(r"<dc:date>.*?</dc:date>|(?<=[mp#])[0-9a-f]{10}")
    assert strip.sub("", u.export("editing-reopened", "svg").read_text()) == strip.sub("", path.read_text())
    print("Saved and reopened: same drawing, coordinates and sources unchanged", flush=True)


def calculated_editing(u, fixture):
    """The same on panels calculated from saved fits."""
    watch(u)
    studio(u)
    panels = u.p.locator(".composer-panel")
    for p in (panels.nth(0), panels.nth(1)):
        rows = p.locator(".composer-source label")
        for i in range(rows.count()):
            if "Material A" in rows.nth(i).inner_text():
                rows.nth(i).locator("input").check()
    u.b("Preview composition").click()
    rest(u)
    a, k = u.geometry
    press(u, *lonely(a, 2))
    assert chosen(u, "curve") and "140" in u.p.get_by_label("Curve label").get_attribute("placeholder")
    assert not u.b("Undo").is_disabled()  # choosing the sources can be undone too
    u.f("Curve label").fill("Hot")
    u.f("Curve color").fill("#aa0000")
    u.f("Marker size").fill("5")
    rest(u)
    line = next(c for c in k["curves"] if c["line"])
    press(u, *lonely(k, line["index"]))
    assert u.f("Line style").input_value() == "dash"
    u.f("Line style").select_option("solid")
    rest(u)
    g = u.geometry[1]
    x, y = middle(g["legend"])
    press(u, x, y, (x - .03, y + .05))
    rest(u)
    assert abs(u.geometry[1]["legend"][1] - g["legend"][1] - .05) < .004
    press(u, *middle(u.geometry[0]["axes"]["x"]))
    assert chosen(u, "axis-x")
    before = u.geometry[0]["x"]
    u.p.locator("[data-part=axis-x] label").filter(has_text="X range").locator("select").select_option("manual")
    rest(u)
    assert all(abs(u.geometry[0]["x"][e] / before[e] - 1) < 1e-5 for e in ("min", "max"))
    u.f("X minimum").fill("1")
    rest(u)
    assert u.p.locator("p[role=status]").filter(has_text="outside the manual X limits").count()
    u.b("+ Text").click()
    box = u.geometry[0]["box"]
    press(u, (box[0] + box[2]) / 2, box[1] + .1)
    u.f("Annotation text").fill("onset")
    rest(u)
    u.p.screenshot(path=fs02.OUT / "calculated-editing.png", full_page=True)
    u.p.get_by_label("Figure project name").fill("Calculated")
    record = u.saving(u.b("Save new figure project"))
    first, second = record["design"]["panels"]
    assert {**first["curve_styles"]["items"][0], "name": ""} == {"index": 2, "name": "", "label": "Hot", "color": "#aa0000", "size": 5}
    assert first["annotations"][0]["xUnit"] == "s" and first["axis_settings"]["x"]["min"] == 1 and second["legend_position"] == "custom"
    u.p.get_by_label("Export format").select_option("svg")
    with u.p.expect_download() as d:
        u.b("Export saved figure").click()
    path = fs02.OUT / "calculated-editing.svg"
    d.value.save_as(path)
    text = path.read_text()
    assert ">Hot<" in text and 'id="annotation-a-text-1"' in text
    rest(u)
    u.b("Undo").click()
    rest(u)
    print("Calculated panels: curve, line, legend, axis and annotation edited on the figure, saved and exported", flush=True)


def layout(u, fixture):
    """Figure legend, exact plot areas, ticks, marker spacing, titles and a style used again."""
    three_panels(u)
    source = u.design()["design"]
    u.p.locator(".fs-tabs > div > button").nth(1).click()
    u.f("Legends").select_option("below")
    u.f("Panel title").fill("Tensile")
    u.f("Marker style").select_option("circle")
    u.f("Marker fill").select_option("open")
    u.f("Marker spacing").fill("25")
    u.b("Use this line width and marker size for all curves").click()
    u.fold("Spacing, panel letters and axis lines")
    u.f("Plot area width").fill("55")
    u.f("Plot area height").fill("50")
    u.f("Tick direction").select_option("out")
    u.f("Minor ticks").select_option("true")
    u.p.get_by_role("checkbox", name="Write every data point").check()
    settle(u)
    g = u.geometry
    page = u.size()
    assert all(abs((p["box"][2] - p["box"][0]) * page[0] - 55) < 1e-6 and abs((p["box"][3] - p["box"][1]) * page[1] - 50) < 1e-6 for p in g)
    assert "shared_legend" in g[0] and not any("legend" in p for p in g)
    u.p.get_by_text("Plot area now 55.00 × 50.00 mm").wait_for()
    press(u, *middle(g[0]["shared_legend"]))
    assert chosen(u, "legend")
    path = u.export("layout", "svg")
    text, trace = path.read_text(), source["panels"][1]["snapshot"]["traces"][0]
    lines = [len(re.findall("[ML]", d)) for d in re.findall(r'<path d="([^"]+)" clip-path', text)]
    assert len(trace["x"]) in lines and 'id="legend_1"' in text and ">Tensile<" in text
    draft = u.design()["design"]
    for old, new in zip(source["panels"], draft["panels"]):
        for s, t in zip(old["snapshot"]["traces"], new["snapshot"]["traces"]):
            assert all(s[k] == t[k] for k in ("x", "y", "rows", "pin", "label", "color"))
    u.shot("layout")
    print(f"Layout: plot areas 55 × 50 mm, one legend, 1 marker in 25 and all {len(trace['x'])} points in the file", flush=True)

    # The style carries over to another figure without data or names.
    u.p.locator(".fs-tabs > div > button").nth(1).click()  # curve looks come from the active panel
    u.fold("Typography and reusable style")
    u.f("Preset name").fill("House style")
    u.b("Save style").click()
    u.p.get_by_text("Style saved without data or source labels.").wait_for()
    preset = next(p for p in json.loads(fs02.urlopen(u.base + "/api/figures/presets").read()) if p["name"] == "House style")
    assert "Film A-1" not in json.dumps(preset) and "Tensile" not in json.dumps(preset)
    for _ in range(40):
        if u.design()["design"] == source:
            break
        u.b("Undo").click()
    settle(u)
    assert u.design()["design"] == source
    u.p.locator(".fs-tabs > div > button").nth(1).click()
    u.f("Style preset").select_option(label="House style")
    settle(u)
    again = u.design()["design"]
    for d in (again, draft):
        d["style"].pop("pub_size_mode")
    assert again["style"] == draft["style"] and again["panels"][1]["snapshot"] == draft["panels"][1]["snapshot"]
    print("Style: saved without data, used on the original figure with the same result", flush=True)


def zoom(u, fixture):
    """The zoom of the source plot is offered as limits and never applied by itself."""
    watch(u)
    u.p.goto(u.base)
    u.b("Workbook").click()
    u.dma("DMA-A")
    graph = u.p.locator(".th-work .js-plotly-plot")
    u.p.wait_for_function("()=>document.querySelector('.th-work .js-plotly-plot')?._fullLayout?.dragmode==='zoom'")
    area = graph.locator(".nsewdrag").first.bounding_box()
    u.p.mouse.move(area["x"] + .3 * area["width"], area["y"] + .2 * area["height"])
    u.p.mouse.down()
    u.p.mouse.move(area["x"] + .7 * area["width"], area["y"] + .9 * area["height"], steps=8)
    u.p.mouse.up()
    u.p.wait_for_function("()=>document.querySelector('.th-work .js-plotly-plot')._fullLayout.xaxis.autorange===false")
    seen = graph.evaluate("g=>g._fullLayout.xaxis.range.map(Number)")
    u.send()
    settle(u)
    before = u.design()["design"]
    assert before["panels"][0]["snapshot"]["axes"]["x"]["rangeMode"] == "auto"
    u.p.get_by_text("The source plot was zoomed to X").wait_for()
    u.shot("zoom-offer")
    u.b("Use as limits").click()
    settle(u)
    after, x = u.design()["design"], u.geometry[0]["x"]
    assert abs(x["min"] - min(seen)) < .01 and abs(x["max"] - max(seen)) < .01, (x, seen)
    assert after["panels"][0]["snapshot"]["traces"] == before["panels"][0]["snapshot"]["traces"]
    assert any("outside the axis limits" in n for n in u.notices())
    u.b("Undo").click()
    assert u.design()["design"] == before
    print("Source zoom: offered, used as limits, counted in a warning, undone", flush=True)


def picture_of(tool, path, out):
    """One page of an SVG or PDF as another program draws it. None when that program is not installed."""
    import shutil
    from PIL import Image
    program = {"LibreOffice": "soffice", "Poppler": "pdftocairo"}.get(tool)
    if program and not shutil.which(program):
        return None
    if tool == "MuPDF":
        try:
            import pymupdf
        except ImportError:
            return None
        shot = pymupdf.open(path)[0].get_pixmap(dpi=300)
        return Image.frombytes("RGB", (shot.width, shot.height), shot.samples)
    target = out / f"{path.stem}-{path.suffix[1:]}-{tool}"
    if tool == "Poppler":
        subprocess.run([program, "-png", "-r", "300", "-singlefile", path, target], check=True, capture_output=True, timeout=60)
        return Image.open(f"{target}.png").convert("RGB")
    # LibreOffice reads the SVG as a drawing. Its PDF of that drawing is rendered at the same resolution.
    subprocess.run([program, "--headless", f"-env:UserInstallation=file://{out}/office", "--convert-to", "pdf", "--outdir", target, path],
                   check=True, capture_output=True, timeout=90)
    return picture_of("MuPDF", next(target.glob("*.pdf")), out) or picture_of("Poppler", next(target.glob("*.pdf")), out)


def alone(a, b, reach):
    """Dark pixels of each picture without anything drawn within some pixels in the other."""
    from PIL import ImageChops, ImageFilter
    b = b.resize(a.size)
    out = []
    for one, two in ((a, b), (b, a)):
        ink = one.convert("L").point(lambda v: 255 * (v < 110))
        near = two.convert("L").filter(ImageFilter.MinFilter(2 * reach + 1)).point(lambda v: 255 * (v >= 190))
        out.append(ImageChops.multiply(ink, near).histogram()[255])
    return out


def exports(u, fixture):
    """The four-panel figure of FS-04 in other programs: same drawing, same text, stated file details."""
    from PIL import Image
    fs04.publication(u, fixture)
    out = fs02.OUT
    rows = {c["rule"]: c for c in u.checks}
    assert rows["data inside the axes"]["status"] == "PASS" and rows["text in files"]["status"] == "INFO"
    assert "n = 3" in rows["n and SD"]["detail"] and rows["n and SD"]["status"] == "WARN", rows["n and SD"]  # one group has a single specimen
    u.f("Export format").select_option("svg")
    note = u.p.locator(".fs-export-notes")
    assert rows["line vertices"]["detail"] in note.inner_text() and "not part of the file" in note.inner_text()
    note.scroll_into_view_if_needed()
    u.p.evaluate("window.scrollBy(0,320)")
    u.p.screenshot(path=out / "exports.png")
    u.fold("Spacing, panel letters and axis lines")
    u.p.get_by_text("SVG text as outlines").click()
    settle(u)
    outlined = u.export("outlined", "svg")
    settle(u)
    assert "written as shapes" in note.inner_text()
    u.f("Export format").select_option("pdf")
    assert "Fonts are part of the PDF" in note.inner_text()
    u.b("Undo").click()
    settle(u)

    png = Image.open(out / "cp6-figure.png").convert("RGB")
    # Dark pixels at 300 dpi without a counterpart within 6 px (0.5 mm). LibreOffice moves editable SVG text a little: 10 px.
    report = {}
    for tool, path in (("Poppler", out / "cp6-figure.pdf"), ("MuPDF", out / "cp6-figure.pdf"), ("LibreOffice", out / "cp6-figure.svg"), ("LibreOffice", outlined)):
        shot = picture_of(tool, path, out)
        name = f"{tool} {path.name}"
        report[name] = "not installed" if shot is None else dict(zip(("ink_only_in_png", "ink_only_there"), alone(png, shot, 6 if tool != "LibreOffice" or path == outlined else 10)))
    page = u.p.context.browser.new_context().new_page()
    page.goto((out / "cp6-figure.svg").as_uri())
    copied = page.evaluate("()=>{const s=getSelection();return [...document.querySelectorAll('text')].map(t=>{s.removeAllRanges();const r=document.createRange();r.selectNodeContents(t);s.addRange(r);return s.toString();});}")
    page.goto(outlined.as_uri())
    assert page.locator("text").count() == 0 and page.locator("path").count() > 100
    page.close()
    wanted = ["Temperature (°C)", "E′ (MPa)", "tan δ", "Stress (MPa)", "Strain (%)", "Blend B-1", "n = 3 per group", "Tα"]
    report["copied from the SVG in Chromium"] = {w: w in copied for w in wanted}
    try:
        import pymupdf
        words = pymupdf.open(out / "cp6-figure.pdf")[0].get_text()
        report["copied from the PDF"] = {w: w in words for w in wanted}
    except ImportError:
        pass
    (out / "exports-report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print("Viewers:", json.dumps(report, ensure_ascii=False), flush=True)
    for name, row in report.items():
        assert row == "not installed" or all(v is True or v is not False and v < 60 for v in row.values()), (name, row)


def versioned(u, button, status=201):
    with u.p.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/versions")) as reply:
        button.click()
    assert reply.value.status == status, reply.value.text()[:300]
    return reply.value.json()


def stored(u, key): return json.loads(fs02.urlopen(u.base + "/api/figure-compositions/" + key).read())


def library(u, fixture):
    """Save changes, versions, copies, failures, conflicts, rename, delete and restore."""
    three_panels(u)
    u.f("Figure name").fill("Fig 1")
    first = u.save()
    assert u.b("Save changes").is_disabled()  # nothing changed yet
    u.f("Line width").fill("2")
    settle(u)
    second = versioned(u, u.b("Save changes"))
    assert second["version"] == 2 and [f["id"] for f in u.saved()] == [second["id"]]
    assert stored(u, first["id"])["design"] == first["design"]
    u.p.get_by_text("version 2 of 2").wait_for()

    # A refused or interrupted save leaves the draft, its history and the library as they are.
    u.f("Line width").fill("3")
    settle(u)
    draft, before = u.draft(), u.saved()
    u.p.route("**/versions", lambda r: r.abort())
    u.b("Save changes").click()
    u.p.locator("p[role=alert]").wait_for()
    assert u.draft() == draft and u.saved() == before and u.b("Undo").is_enabled()
    u.p.unroute("**/versions")
    u.p.route("**/versions", lambda r: (r.fetch(), r.abort()))  # stored, but the answer never arrives
    u.b("Save changes").click()
    u.p.wait_for_function("()=>!document.querySelector('.composer-fields').disabled")
    u.p.unroute("**/versions")
    assert u.draft() == draft and u.saved()[0]["version"] == 3
    refused = versioned(u, u.b("Save changes"), 409)
    assert "newer version" in refused["detail"].lower()
    u.p.locator("p[role=alert]").filter(has_text="newer version").wait_for()
    assert u.draft() == draft and u.saved()[0]["version"] == 3
    copy = u.save()
    assert copy["name"] == "Fig 1 (copy)" and copy["version"] == 1 and len(u.saved()) == 2
    print("Save changes adds a version. A failed, lost or outdated save keeps the draft and never overwrites", flush=True)

    # Go back to version 1 and continue from it.
    u.reopen({"id": u.saved()[1]["id"]})
    u.f("Version").wait_for()
    u.f("Version").select_option(first["id"])
    u.p.get_by_text("An earlier version").wait_for()
    settle(u)
    assert u.design()["design"] == first["design"]
    fourth = versioned(u, u.b("Save changes"))
    assert fourth["version"] == 4 and fourth["design"] == first["design"] and stored(u, second["id"])["design"] == second["design"]
    u.f("Line width").fill("1.5")
    settle(u)
    u.f("Version").select_option(second["id"])
    u.ask().get_by_role("button", name="Cancel").click()
    assert u.f("Line width").input_value() == "1.5" and u.f("Version").input_value() == fourth["id"]
    u.f("Version").select_option(second["id"])
    with u.p.expect_response(lambda r: r.url.endswith("/versions")) as fifth:
        u.ask().get_by_role("button", name="Save changes").click()
    assert fifth.value.json()["version"] == 5
    u.p.get_by_text("version 2 of 5").wait_for()
    print("Versions: reopened exactly, continued from version 1, cancel keeps the edit", flush=True)

    # Names and removal.
    u.p.get_by_text("Manage saved figures").click()
    u.f("Name of Fig 1").fill("Figure S1")
    u.b("Rename").click()
    u.f("Name of Figure S1").wait_for()
    assert u.f("Figure name").input_value() == "Figure S1" and "Figure S1" in [f["name"] for f in u.saved()]
    u.b("Delete Figure S1…").click()
    u.b("Keep").click()
    assert len(u.saved()) == 2
    u.b("Delete Figure S1…").click()
    u.p.screenshot(path=fs02.OUT / "library.png")
    u.b("Delete figure").click()
    u.p.get_by_text("This figure was deleted from the list").wait_for()
    assert [f["name"] for f in u.saved()] == ["Fig 1 (copy)"] and not u.b("Save changes").count()
    assert stored(u, first["id"])["design"] == first["design"]
    u.b("Restore Figure S1").click()
    u.b("Save changes").wait_for()
    assert len(u.saved()) == 2 and [v["version"] for v in stored(u, first["id"])["versions"]] == [1, 2, 3, 4, 5]
    print("Renamed, delete cancelled, deleted, restored with all five versions", flush=True)


def calculated_library(u, fixture):
    """Versions of a figure calculated from saved fits, and a layout used again."""
    studio(u)
    rows = u.p.locator(".composer-panel").nth(0).locator(".composer-source label").filter(has_text="Material A")
    for i in range(rows.count()):
        rows.nth(i).locator("input").check()
    u.b("Remove").nth(1).click()
    u.p.get_by_label("Figure project name").fill("Relaxation")
    first = u.saving(u.b("Save new figure project"))
    rows.nth(0).locator("input").uncheck()
    second = versioned(u, u.b("Save changes"))
    assert second["version"] == 2 and len(second["design"]["panels"][0]["run_ids"]) == 2
    u.f("Version").select_option(first["id"])
    u.p.wait_for_function("()=>document.querySelectorAll('.composer-source input:checked').length===3")
    u.p.get_by_text("Reusable layout templates").click()
    u.p.get_by_label("New template name").fill("Lab layout")
    u.b("Save current layout").click()
    u.p.get_by_text("Manage layout templates").click()
    u.f("Name of Lab layout").fill("Group layout")
    u.b("Rename").click()
    u.f("Name of Group layout").wait_for()
    u.accept = True
    u.b("Apply layout").click()
    u.p.wait_for_function("()=>!document.querySelectorAll('.composer-source input:checked').length")
    assert stored(u, first["id"])["design"] == first["design"]
    # The saved calculated figure in other programs.
    from PIL import Image
    paths = {}
    for fmt in ("png", "pdf", "svg"):
        paths[fmt] = fs02.OUT / f"calculated.{fmt}"
        paths[fmt].write_bytes(fs02.urlopen(f"{u.base}/api/figure-compositions/{first['id']}/export?fmt={fmt}&dpi=300").read())
    png = Image.open(paths["png"]).convert("RGB")
    for tool, fmt, reach in (("Poppler", "pdf", 6), ("MuPDF", "pdf", 6), ("LibreOffice", "svg", 18)):  # it moved this axis title by 15 px
        shot = picture_of(tool, paths[fmt], fs02.OUT)
        found = "not installed" if shot is None else alone(png, shot, reach)
        print(f"Calculated {fmt} in {tool}: stray dark pixels {found}", flush=True)
        assert found == "not installed" or max(found) < 60
    print("Calculated figure: versions kept, layout renamed and used again without sources", flush=True)


def calculated(u, fixture):
    """A calculated figure shows the same warnings before saving, after export and in the file response."""
    studio(u)
    panels = u.p.locator(".composer-panel")
    panels.first.get_by_role("button", name="Remove").click()
    rows = panels.first.locator(".composer-source label")
    for i in range(rows.count()):
        if "Material A" in rows.nth(i).inner_text():
            rows.nth(i).locator("input").check()
    panels.first.get_by_label("Set window (°C)").check()
    u.f("Material A minimum temperature").fill("110")
    u.b("Preview composition").click()
    u.p.get_by_alt_text("Rendered multi-panel figure preview").wait_for()
    shown = u.p.locator(".fs-messages [role=status]").all_inner_texts()
    assert any("Excluded from the fit: 100" in n for n in shown), shown
    u.p.get_by_label("Figure project name").fill("Windowed fit")
    u.saving(u.b("Save new figure project"))
    u.p.get_by_label("Export format").select_option("svg")
    with u.p.expect_download(), u.p.expect_response(lambda r: "/export?fmt=svg" in r.url) as reply:
        u.b("Export saved figure").click()
    assert reply.value.headers.get("x-vitrifit-notices")
    u.p.get_by_role("group", name="Warnings of the saved file").locator("p[role=status]").filter(has_text="Excluded from the fit").wait_for()
    u.p.screenshot(path=fs02.OUT / "calculated-warnings.png", full_page=True)
    print("Calculated figure: warnings shown in the preview, sent with the export and shown again after it", flush=True)


PARTS = {"calculated": (calculated, 5173), "editing": (editing, 5173), "calculated_editing": (calculated_editing, 8000),
         "layout": (layout, 5173), "zoom": (zoom, 8000),
         "exports": (exports, 5173), "library": (library, 5173), "calculated_library": (calculated_library, 8000)}
fs02.seed = seed_fits
for part, (work, port) in PARTS.items():
    setattr(fs02, part, work)
    fs02.PORTS[part] = port

if __name__ == "__main__":
    if len(sys.argv) > 1:
        fs02.run(sys.argv[1])
    else:
        sys.exit(max(subprocess.call([sys.executable, __file__, part]) for part in PARTS))
