"""FS-04 browser checks: mechanical transfer, annotations, typography, layout and editing. Synthetic, isolated library.

    OUT=shots python validation/fs04_publication_browser.py            # all parts
    OUT=shots python validation/fs04_publication_browser.py transfer   # one part
"""
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.request import urlopen
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.test_fs04_publication import place, points, ticks  # noqa: E402
from validation import fs02_figure_stability_browser as fs02  # noqa: E402

FORMATS = ("svg", "pdf", "png", "tiff")


class Mechanical:
    """The embedded DMA & Tensile Studio, driven as a person would."""
    def __init__(self, u):
        self.u, self.p = u, u.p
        self.s = u.p.frame_locator('iframe[title="DMA and Tensile Studio"]')

    def open(self):
        self.p.goto(self.u.base)
        self.u.b("DMA & Tensile").first.click()
        self.s.get_by_role("button", name="Load synthetic demo").click()
        self.s.locator("#topTag").wait_for()
        for tab in ("DMA ramp", "Tensile"):
            self.s.get_by_role("tab", name=tab, exact=True).click()
            self.s.get_by_label("Calculate mean ± SD").check()

    def figure(self, kind, template, only=None, **selects):
        self.s.get_by_role("tab", name={"DMA": "DMA ramp"}.get(kind, kind), exact=True).click()
        self.s.get_by_role("tab", name="Figure", exact=True).click()
        self.s.locator(f"select:has(option[value='{template}'])").select_option(template)
        for value in selects.values():
            self.s.locator(f"select:has(option[value='{value}'])").select_option(value)
        if only:
            boxes = self.s.locator(".drawer-section .checklist").first.locator("label")
            for i, name in enumerate(boxes.all_inner_texts()):
                box = boxes.nth(i).locator("input")
                if box.is_checked() != (only == "all" or name.strip() in only):
                    with self.p.expect_response(lambda r: r.url.endswith("/figure/preview")):
                        box.click()
                    self.p.wait_for_timeout(150)  # the panel is rebuilt after the preview arrives
        self.s.get_by_alt_text("Figure preview").wait_for()

    def send(self, choice=None):
        self.p.wait_for_timeout(400)  # the studio redraws 250 ms after its last change
        self.s.get_by_alt_text("Figure preview").wait_for()
        with self.p.expect_response(lambda r: r.url.endswith("/figure/transfer")) as reply:
            self.s.get_by_role("button", name="Send to Figure Studio").click()
        self.u.f("Figure name").or_(self.u.b("Start new figure")).first.wait_for()
        if choice:
            self.u.b(choice).click()
        self.u.ready()
        return reply.value.json()

    def back(self):
        self.u.b("← Back to source").click()
        self.s.get_by_alt_text("Figure preview").wait_for()

    def trace(self, kind, sid):
        prefix = "tensile/" if kind == "Tensile" else ""
        return json.loads(urlopen(f"{self.u.base}/api/mechanical-studio/api/{prefix}trace/{sid.replace(' ', '%20')}").read())


def numbers(traces):
    return [[t[k] for k in ("x", "y", "rows", "xUnit", "yUnit")] + [t.get("stats")] for t in traces]


def transfer(u, fixture):
    m = Mechanical(u)
    m.open()
    m.figure("Tensile", "T1", only=["Film A-1", "Film A-2"])
    m.send()
    u.shot("cp1-1-curves")
    curves = [t for t in u.design()["design"]["panels"][0]["snapshot"]["traces"] if t["role"] == "signal"]
    assert [t["label"] for t in curves] == ["Film A-1", "Film A-2"], [t["label"] for t in curves]
    for t in curves:
        source = m.trace("Tensile", t["label"])
        n = len(t["x"])
        assert t["x"] == source["strain"][:n] and t["y"] == source["stress_pa"][:n]
        assert t["rows"] == [int(r.split("-")[1]) for r in source["row_ids"][:n]]
    m.back()
    m.figure("Tensile", "T1", only=["Blend B-1"])
    m.send("Overlay on (a)")
    traces = u.design()["design"]["panels"][0]["snapshot"]["traces"]
    lines = [t for t in traces if t["role"] == "signal"]
    assert ["Film A-1", "Film A-2", "Blend B-1"] == [t["label"] for t in lines] and len({t["color"] for t in lines}) == 3
    print("Tensile curves: selected specimens only, stored values and rows, overlay keeps identity", flush=True)

    m.back()
    m.figure("Tensile", "T4", property="tensile_strength")
    m.send("Add as panel (b)")
    u.p.get_by_text("(n = 3)", exact=False).wait_for()
    m.back()
    m.figure("DMA", "F4")
    m.send("Add as panels (c) to (d)")
    u.shot("cp1-2-four-panels")
    draft = u.design()
    assert len(draft["design"]["panels"]) == 4
    stats = draft["design"]["panels"][1]["snapshot"]["traces"]
    state = json.loads(urlopen(u.base + "/api/mechanical-studio/api/state").read())["tensile"]["group_summaries"]
    for t in stats:
        g = next(g for g in state if g["group"] == t["label"] and g["quantity"] == "tensile_strength")
        assert t["stats"] == {k: g[k] for k in ("n", "mean", "sd")}, (t["stats"], g)
    saved = u.save()
    assert [numbers(p["snapshot"]["traces"]) for p in saved["design"]["panels"]] == [
        numbers(p["snapshot"]["traces"]) for p in draft["design"]["panels"]]
    before = u.export("cp1-before", "svg").read_bytes()
    m.back()
    m.figure("DMA", "F3", only=["Film A-1"])
    m.send("Start new figure")
    u.reopen(saved)
    u.p.locator(".fs-status").filter(has_text=saved["id"][:8]).wait_for()
    paths = {f: u.export("cp1-reopened", f) for f in FORMATS}
    strip = lambda b: b[b.index(b"<defs>"):]
    assert strip(before).replace(b"\r", b"").count(b"<path") == strip(paths["svg"].read_bytes()).count(b"<path")
    for path in paths.values():
        assert max(abs(a - b) for a, b in zip(fs02.physical(path), u.size())) < .06, path
    print("Statistics, two-panel summary, save, reopen and four exports", flush=True)


def area(u, panel=0):
    """Screen rectangle of one plot area and the values at its edges, from the renderer's own reply."""
    u.ready()
    box = u.p.locator(".fs-canvas").bounding_box()
    l, t, r, b = u.geometry[panel]["box"]
    return [box["x"] + l * box["width"], box["y"] + t * box["height"], box["x"] + r * box["width"], box["y"] + b * box["height"]]


def at(u, x, y, panel=0):
    l, t, r, b = area(u, panel)
    return l + x * (r - l), b - y * (b - t)


def drag(u, start, end, drop=True):
    u.p.mouse.move(*start)
    u.p.mouse.down()
    u.p.mouse.move(*end, steps=6)
    if drop:
        u.p.mouse.up()


def watch(u):
    u.geometry, u.checks, u.open = [], [], set()

    def mine(request): return request.url.endswith("/studio-preview")

    def keep(request):
        reply = request.response()
        if mine(request) and reply and reply.status == 200:
            body = reply.json()
            u.geometry, u.checks = body["geometry"], body["checks"]
        u.open.discard(request)
    u.p.on("request", lambda r: mine(r) and u.open.add(r))
    u.p.on("requestfinished", keep)
    u.p.on("requestfailed", lambda r: u.open.discard(r))  # replaced by a newer preview


def notes(u, panel=0):
    return u.design()["design"]["panels"][panel].get("annotations", [])


def settle(u):
    answered(u, u.ready)


def answered(u, ready):
    """Wait until the picture is current and the last reply has been read."""
    u.p.wait_for_timeout(500)
    ready()
    for _ in range(80):
        if not u.open:
            return
        u.p.wait_for_timeout(50)
    raise AssertionError("A preview request was never answered")


def fraction(u, value, axis="x", panel=0):
    a = u.geometry[panel][axis]
    return (value - a["min"]) / (a["max"] - a["min"])


def drawn(path, gid):
    root = ElementTree.parse(path).getroot()
    page = [float(root.get(k)[:-2]) for k in ("width", "height")]
    group = next(g for g in root.iter() if g.get("id") == gid)
    d = next(e.get("d") for e in group.iter() if e.tag.endswith("path"))
    return [(float(x) / page[0], float(y) / page[1]) for x, y in re.findall(r"[ML] (-?[\d.]+) (-?[\d.]+)", d)]


def annotations(u, fixture):
    watch(u)
    m = Mechanical(u)
    m.open()
    m.figure("Tensile", "T1", only=["Film A-1", "Film A-2"])
    m.send()
    settle(u)
    before = numbers(u.design()["design"]["panels"][0]["snapshot"]["traces"])
    # Place each type with the pointer.
    u.b("+ Text").click()
    u.p.mouse.click(*at(u, .3, .3))
    u.f("Annotation text").fill("<i>σ</i>_{b} region")
    u.b("+ Arrow").click()
    drag(u, at(u, .6, .3), at(u, .8, .6))
    u.b("+ Vertical line").click()
    u.p.mouse.click(*at(u, .5, .5))
    u.b("+ Horizontal line").click()
    u.p.mouse.click(*at(u, .5, .75))
    settle(u)
    items = {a["type"]: a for a in notes(u)}
    assert set(items) == {"text", "arrow", "vline", "hline"} and all(a["space"] == "data" for a in items.values())
    for key, kind, axis, expected in (("x", "text", "x", .3), ("x2", "arrow", "x", .8), ("y2", "arrow", "y1", .6), ("x", "vline", "x", .5), ("y", "hline", "y1", .75)):
        assert abs(fraction(u, items[kind][key], axis) - expected) < .006, (kind, key, items[kind])
    # Escape during a drag keeps the position. A finished drag moves only the grabbed end.
    drag(u, at(u, .8, .6), at(u, .4, .9), drop=False)
    u.p.keyboard.press("Escape")
    u.p.mouse.up()
    assert {a["type"]: a for a in notes(u)} == items
    drag(u, at(u, .8, .6), at(u, .7, .8))
    settle(u)
    arrow = {a["type"]: a for a in notes(u)}["arrow"]
    assert (arrow["x"], arrow["y"]) == (items["arrow"]["x"], items["arrow"]["y"]) and abs(fraction(u, arrow["x2"]) - .7) < .006
    u.b("+ Text").click()
    u.p.keyboard.press("Escape")
    u.p.mouse.click(*at(u, .15, .15))
    assert len(notes(u)) == 4
    # Exact numbers and keyboard steps.
    u.b("Edit annotation vline-1").click()
    u.f("X").fill("40")
    settle(u)
    u.b("Move vertical line vline-1 in panel a").press("ArrowRight")
    settle(u)
    v = next(a for a in notes(u) if a["type"] == "vline")
    assert 40 < v["x"] < 41.5, v
    u.f("X").fill("40")
    u.f("Annotation text").fill("40 %")
    settle(u)
    # The same place in plot-area coordinates, and back.
    u.b("Edit annotation hline-1").click()
    y = next(a for a in notes(u) if a["type"] == "hline")["y"]
    u.f("Annotation coordinates").select_option("axes")
    h = next(a for a in notes(u) if a["type"] == "hline")
    assert h["space"] == "axes" and abs(h["y"] - .75) < .006 and "yUnit" not in h
    u.f("Annotation coordinates").select_option("data")
    settle(u)
    assert abs(next(a for a in notes(u) if a["type"] == "hline")["y"] - y) < .02
    u.shot("cp2-1-annotations")
    # Data coordinates follow a change of the axis unit.
    svg = u.export("cp2-percent", "svg")
    x = drawn(svg, "annotation-a-vline-1")[0][0]
    box = u.geometry[0]["box"]
    assert abs(x - (box[0] + fraction(u, 40) * (box[2] - box[0]))) < 2e-4
    saved = u.save()
    assert numbers(saved["design"]["panels"][0]["snapshot"]["traces"]) == before
    m.back()
    m.figure("DMA", "F3", only=["Film A-1"])
    m.send("Start new figure")
    u.reopen(saved)
    u.p.locator(".fs-status").filter(has_text=saved["id"][:8]).wait_for()
    assert notes(u) == saved["design"]["panels"][0]["annotations"]
    again = u.export("cp2-reopened", "svg")
    for kind in ("vline", "hline", "arrow"):
        assert drawn(svg, f"annotation-a-{kind}-1") == drawn(again, f"annotation-a-{kind}-1")
    for fmt in ("pdf", "png", "tiff"):
        u.export("cp2-reopened", fmt)
    u.b("Remove annotation text-1").click()
    settle(u)
    assert len(notes(u)) == 3
    print("Annotations: placed, dragged, cancelled, typed, converted, saved, reopened, exported. Data unchanged", flush=True)


def layout(u, fixture):
    watch(u)
    m = Mechanical(u)
    m.open()
    m.figure("Tensile", "T1", only=["Film A-1", "Film A-2"])
    m.send()
    m.back()
    m.figure("Tensile", "T4", property="tensile_strength")
    m.send("Add as panel (b)")
    settle(u)
    # Typography. The symbol bar writes into the field used last.
    u.p.get_by_text("Typography", exact=False).first.click()
    title = u.p.get_by_label("X title").first
    if not title.is_visible():
        u.p.locator(".fs-inspector summary").filter(has_text=re.compile("^(X|Axes|Bottom)")).first.click()
    title.fill("Strain ")
    title.press("End")
    u.b("Italic").click()
    u.p.keyboard.type("ε")
    u.p.keyboard.press("End")
    u.b("Subscript").click()
    u.p.keyboard.type("b")
    settle(u)
    axes = u.design()["design"]["panels"][1]["snapshot"]["axes"]
    assert axes["x"]["title"] == "Strain <i>ε</i>_{b}", axes["x"]["title"]
    names = u.f("Font").locator("option").all_inner_texts() if u.f("Font").count() else u.p.locator("select:has(option:text-is('STIXGeneral'))").locator("option").all_inner_texts()
    assert {"DejaVu Sans", "STIXGeneral"} <= set(names)
    u.p.locator("select:has(option:text-is('STIXGeneral'))").select_option("STIXGeneral")
    settle(u)
    title.fill("Strain 漢")
    u.p.locator(".fs-preview [role=alert]").filter(has_text="cannot draw 漢").wait_for()
    assert u.p.locator(".fs-canvas img").count() and u.design()["design"]["panels"][1]["snapshot"]["axes"]["x"]["title"] == "Strain 漢"
    u.shot_error = u.p.screenshot(path=fs02.OUT / "cp5-invalid-keeps-draft.png")
    title.fill("Cure ᵃ x_{2}")  # drawn alone, but not beside markup
    alert = u.p.locator(".fs-preview [role=alert]").filter(has_text="cannot draw ᵃ correctly in this text. Choose DejaVu Sans")
    alert.wait_for()
    assert u.b("Export figure").is_disabled() and u.design()["design"]["panels"][1]["snapshot"]["axes"]["x"]["title"] == "Cure ᵃ x_{2}"
    # A figure with literal text, as older ones have, still shows and keeps the draft. Its export is refused.
    u.p.get_by_role("checkbox", name="Scientific text").uncheck()
    title.fill("Cure 漢")
    settle(u)
    u.p.get_by_text("export is refused", exact=False).first.wait_for()
    with u.p.expect_response(lambda r: "export" in r.url and r.request.method == "POST") as reply:
        u.b("Export figure").click()
    assert reply.value.status == 422, reply.value.status
    u.p.get_by_role("alert").filter(has_text="cannot draw 漢 correctly in this text").first.wait_for()
    assert u.design()["design"]["panels"][1]["snapshot"]["axes"]["x"]["title"] == "Cure 漢"
    # The name of a curve counts only where the legend prints it. Bars print it below the axis.
    title.fill("Specimen")
    settle(u)
    u.p.locator(".fs-tabs button").first.click()
    name, legend = u.f("Curve label"), u.p.get_by_role("checkbox", name="Legend", exact=True)
    first = name.input_value()
    legend.uncheck()
    name.fill("漢")
    settle(u)
    assert not u.p.get_by_text("export is refused", exact=False).count()
    u.export("cp3-unlisted-name", "svg")
    legend.check()
    settle(u)
    u.p.get_by_text("export is refused", exact=False).first.wait_for()
    name.fill(first)
    legend.uncheck()
    settle(u)
    u.p.locator(".fs-tabs button").nth(1).click()
    u.p.get_by_role("checkbox", name="Scientific text").check()
    settle(u)
    # Page: journal width, points, spacing.
    size = u.p.locator("select:has(option[value='macromolecules|double'])")
    size.select_option("macromolecules|double")
    settle(u)
    assert abs(u.size()[0] - 177.8) < 1e-6
    found = {c["rule"]: c["status"] for c in u.checks}
    assert found["width"] == found["journal rules"] == "PASS" and found["height"] == "UNKNOWN", found  # caption length unknown
    size.select_option("rsc|double")
    settle(u)
    found = {c["rule"]: c["status"] for c in u.checks}
    assert found["width"] == found["journal rules"] == "UNKNOWN", found
    size.select_option("macromolecules|double")
    settle(u)
    u.f("Size unit").select_option("pt")
    assert abs(float(u.f("Width (pt)").input_value()) - 504) < .01
    u.f("Height (pt)").fill("240")
    u.f("Size unit").select_option("mm")
    assert abs(u.size()[1] - 240 * 25.4 / 72) < 1e-4
    u.p.get_by_text("Spacing, panel letters and axis lines").click()
    u.f("Page margin").fill("3")
    u.f("Gap between columns").fill("8")
    u.f("Panel letters").select_option("a")
    settle(u)
    a, b = (g["box"] for g in u.geometry)
    assert a[1] == b[1] and a[3] == b[3] and abs((a[2] - a[0]) - (b[2] - b[0])) < 1e-3
    u.shot("cp4-1-layout")
    paths = {f: u.export("cp4-layout", f) for f in FORMATS}
    for path in paths.values():
        assert max(abs(p - q) for p, q in zip(fs02.physical(path), u.size())) < .06, path
    print("Typography and layout: symbols, fonts, glyph stop, journal width, points, margins, four exports", flush=True)
    # Editing: duplicate, reorder, undo, redo.
    u.b("Duplicate panel").click()
    u.p.locator(".fs-preview [role=alert]").filter(has_text="Your draft is kept").wait_for()  # too low for two rows
    u.f("Height (mm)").fill("140")
    settle(u)
    three = u.design()["design"]
    assert len(three["panels"]) == 3 and three["panels"][1]["snapshot"] == three["panels"][2]["snapshot"]
    u.b("Move earlier").click()
    u.b("Undo").click()
    assert u.design()["design"] == three
    u.b("Undo").click()
    u.b("Undo").click()
    assert len(u.design()["design"]["panels"]) == 2
    u.p.locator(".fs-canvas").click(position={"x": 3, "y": 3})
    u.p.keyboard.press("Control+Shift+z")
    u.p.keyboard.press("Control+Shift+z")
    assert u.design()["design"] == three
    u.b("Remove panel").click()
    u.p.keyboard.press("Control+z")
    settle(u)
    assert u.design()["design"] == three
    # A refused value stays out of the draft and the field shows the last valid one again.
    u.f("Page margin").fill("99")
    assert u.f("Page margin").get_attribute("aria-invalid") == "true"
    u.f("Page margin").blur()
    assert u.f("Page margin").input_value() == "3" and u.design()["design"] == three
    saved = u.save()
    u.b("Undo").click()
    u.reopen(saved)
    u.ask().get_by_role("button", name="Cancel").click()
    assert len(u.design()["design"]["panels"]) != 3 or u.design()["design"] != saved["design"]
    print("Editing: duplicate, move, undo, redo, refused values, cancelled reopen keep the draft", flush=True)


def curve_error(root, axes, trace):
    """Largest distance in pt between the drawn curve and the stored values, measured with the drawn ticks."""
    group = next(g for g in root.iter() if g.get("id") == axes)
    paths = [e.get("d") for e in group.iter() if e.tag.endswith("path") and trace["color"].lower() in (e.get("style") or "").lower()
             and "fill: none" in (e.get("style") or "")]
    drawn_points = [(float(x), float(y)) for x, y in re.findall(r"[ML] (-?[\d.]+) (-?[\d.]+)", max(paths, key=len))]
    xs, ys = ticks(root, "x", axes), ticks(root, "y", axes)
    data = sorted((place(x * 100, xs), place(y / 1e6, ys)) for x, y in zip(trace["x"], trace["y"]))
    assert len(drawn_points) > 50
    worst = 0
    for x, y in drawn_points:
        i = min(range(len(data) - 1), key=lambda k: abs((data[k][0] + data[k + 1][0]) / 2 - x))
        near = data[max(0, i - 4):i + 6]
        worst = max(worst, min(((x - a) ** 2 + (y - b) ** 2) ** .5 for a, b in near))
    return worst, len(drawn_points)


def publication(u, fixture):
    """One figure from start to finish: DMA ramp, tensile curves, strength and Tα, 177.8 mm wide."""
    from PIL import Image, ImageChops, ImageFilter
    watch(u)
    m = Mechanical(u)
    m.open()
    m.figure("DMA", "F1", only=["Film A-1"])
    m.send()
    for kind, template, choice, extra in (("Tensile", "T1", "Add as panel (b)", {"only": ["Film A-1", "Blend B-1"]}),
                                          ("Tensile", "T4", "Add as panel (c)", {"property": "tensile_strength"})):
        m.back()
        m.figure(kind, template, **extra)
        m.send(choice)
    m.back()
    m.figure("DMA", "F4", only="all")
    m.send("Add as panels (d) to (e)")
    u.p.locator(".fs-tabs button").nth(4).click()
    u.b("Remove panel").click()  # F4 sends two plots. The figure keeps Tα
    u.p.locator(".fs-tabs button").first.click()
    settle(u)
    source = u.design()["design"]
    assert [p["snapshot"]["kind"] for p in source["panels"]] == ["Mechanical", "Mechanical", "Statistics", "Statistics"]
    u.p.locator("select:has(option[value='macromolecules|double'])").select_option("macromolecules|double")
    u.f("Height (mm)").fill("135")
    u.p.get_by_text("Typography", exact=False).first.click()
    family = u.p.locator("select:has(option:text-is('STIXGeneral'))")
    offered = family.locator("option").all_inner_texts()
    family.select_option(next(f for f in ("Arial", "Liberation Sans", "DejaVu Sans") if f in offered))
    u.p.get_by_text("Spacing, panel letters and axis lines").click()
    u.f("Panel letters").select_option("a")
    u.f("Page margin").fill("2")
    u.f("Gap between columns").fill("5")
    u.f("Gap between rows").fill("4")
    settle(u)
    # Annotations in the panels they belong to.
    u.b("+ Vertical line").click()
    u.p.mouse.click(*at(u, .4, .5, 0))
    u.f("X").fill("105")
    u.f("Annotation text").fill("<i>T</i>_{α}")
    u.f("Annotation alignment").select_option("right")
    settle(u)
    u.b("+ Arrow").click()
    drag(u, at(u, .56, .76, 1), at(u, .36, .89, 1))
    u.f("Annotation text").fill("Blend B")
    settle(u)
    u.b("+ Text").click()
    u.p.mouse.click(*at(u, .04, .94, 2))
    u.f("Annotation text").fill("<i>n</i> = 3 per group")
    u.f("Annotation coordinates").select_option("axes")
    settle(u)
    u.p.mouse.move(5, 5)
    u.shot("cp6-1-editor")
    assert not [c for c in u.checks if c["status"] == "FAIL"], u.checks
    draft = u.design()
    assert [numbers(p["snapshot"]["traces"]) for p in draft["design"]["panels"]] == [numbers(p["snapshot"]["traces"]) for p in source["panels"]]
    saved = u.save()
    first = u.export("cp6-first", "svg").read_bytes()
    m.back()
    m.figure("DMA", "F3", only=["Film A-1"])
    m.send("Start new figure")
    u.reopen(saved)
    u.p.locator(".fs-status").filter(has_text=saved["id"][:8]).wait_for()
    paths = {f: u.export("cp6-figure", f) for f in FORMATS}
    clean = lambda b: re.sub(rb"([mp#\"])[0-9a-f]{10,}", rb"\1", re.sub(rb"<dc:date>.*?</dc:date>|<metadata>.*?</metadata>", b"", b, flags=re.S))
    assert clean(first) == clean(paths["svg"].read_bytes()), "the reopened figure is drawn differently"
    # Measured in the exported SVG, with its own ticks.
    root = ElementTree.parse(paths["svg"]).getroot()
    panels = saved["design"]["panels"]
    report = {"size_mm": {f: [round(v, 3) for v in fs02.physical(p)] for f, p in paths.items()}, "curves": {}, "bars": {}}
    of_panel = {1: "axes_2", 2: "axes_3"}  # panels are created first, right axes after them
    for t in panels[1]["snapshot"]["traces"]:
        if t["role"] == "signal":
            error, count = curve_error(root, of_panel[1], t)
            report["curves"][t["label"]] = {"vertices": count, "largest_distance_pt": round(error, 4)}
            assert error < .35, report
    marks = ticks(root, "y", of_panel[2])
    state = json.loads(urlopen(u.base + "/api/mechanical-studio/api/state").read())["tensile"]["group_summaries"]
    for t in panels[2]["snapshot"]["traces"]:
        g = next(g for g in state if g["group"] == t["label"] and g["quantity"] == "tensile_strength")
        group = next(e for e in root.iter() if e.get("id") == of_panel[2])
        bar = next(e.get("d") for e in group.iter() if e.tag.endswith("path") and "fill: " + t["color"].lower() in (e.get("style") or "").lower())
        top = min(float(y) for _, y in re.findall(r"[ML] (-?[\d.]+) (-?[\d.]+)", bar))
        value = marks[0][0] + (top - marks[0][1]) / (marks[-1][1] - marks[0][1]) * (marks[-1][0] - marks[0][0])
        report["bars"][t["label"]] = {"studio_mean_MPa": g["mean"] / 1e6, "drawn_MPa": round(value, 5), "n": g["n"], "sd_MPa": g["sd"] / 1e6}
        assert abs(value - g["mean"] / 1e6) < .002, report
    line = points(root, "annotation-a-vline-1")[0][0]
    report["Tα line"] = {"entered": 105, "off_by_pt": round(abs(line - place(105, ticks(root, "x", "axes_1"))), 4)}
    assert report["Tα line"]["off_by_pt"] < .02
    for gid in ("annotation-a-vline-1", "annotation-a-vline-1-label", "annotation-b-arrow-1", "annotation-b-arrow-1-label", "annotation-c-text-1"):
        assert any(e.get("id") == gid for e in root.iter()), gid
    for sizes in report["size_mm"].values():
        assert abs(sizes[0] - 177.8) < .06 and abs(sizes[1] - 135) < .06, report
    png, tiff = (Image.open(paths[f]).convert("RGB") for f in ("png", "tiff"))
    assert ImageChops.difference(png, tiff).getbbox() is None
    try:
        import pymupdf
        page = pymupdf.open(paths["pdf"])[0]
        shot = page.get_pixmap(dpi=300)
        pdf = Image.frombytes("RGB", (shot.width, shot.height), shot.samples).resize(png.size)
        # Text is hinted differently in a raster, so labels may move by a few pixels. Nothing may be missing or added.
        alone = {}
        for name, a, b in (("png", png, pdf), ("pdf", pdf, png)):
            ink = a.convert("L").point(lambda v: 255 * (v < 110))
            near = b.convert("L").filter(ImageFilter.MinFilter(9)).point(lambda v: 255 * (v >= 190))
            alone[f"ink only in {name}"] = ImageChops.multiply(ink, near).histogram()[255]
        report["pdf_against_png_within_4_px"] = alone
        assert max(alone.values()) < 20, report
        assert "Temperature" in page.get_text()
    except ImportError:
        print("PyMuPDF is not installed: the PDF is checked by size only", flush=True)
    (fs02.OUT / "cp6-report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    assert all(t["pin"].get("sent_sha256") for p in panels for t in p["snapshot"]["traces"])
    print("Four-panel figure:", json.dumps(report, ensure_ascii=False), flush=True)


PARTS = {"publication": (publication, 5173), "transfer": (transfer, 8000), "annotations": (annotations, 5173), "layout": (layout, 8000)}
for part, (work, port) in PARTS.items():
    setattr(fs02, part, work)
    fs02.PORTS[part] = port

if __name__ == "__main__":
    if len(sys.argv) > 1:
        fs02.run(sys.argv[1])
    else:
        names = list(PARTS)
        for pair in (names[i:i + 2] for i in range(0, len(names), 2)):
            jobs = [subprocess.Popen([sys.executable, __file__, part]) for part in pair]
            if any([job.wait() for job in jobs]):
                sys.exit(1)
