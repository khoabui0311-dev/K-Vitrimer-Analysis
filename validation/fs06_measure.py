"""FS-06: clicks, scrolling and waiting for four everyday figures, in this version or an earlier one.

    OUT=shots python -m validation.fs06_measure [line|scatter|bar|three]     # in the checkout to be measured
    python -m validation.fs06_measure compare before/ after/                 # one table and the parity of designs and files
    OUT=shots python -m validation.fs06_measure old before/                  # figures saved before, opened and exported here

The same steps run in both versions: open the plot builder, create, edit, undo and redo, save, copy where it exists,
and export four formats, at 1366 x 768 (ZOOM=1.5: the same screen at 150 %). A press counts when a person must press the mouse: 1 for a button or a text
field, 2 for a list (open, choose). A scroll counts when the next control is not fully inside the window.
Synthetic data in a temporary library.
"""
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.request import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validation import fs02_figure_stability_browser as fs02  # noqa: E402
from validation.gp01_generic_plot_browser import builder, imported  # noqa: E402

KINDS = ("line", "scatter", "bar", "three")
FORMATS = ("svg", "pdf", "png", "tiff")
# ZOOM=1.5 gives the window of the same screen at 150 %: fewer CSS pixels.
ZOOM = float(os.environ.get("ZOOM", 1))
VIEW = {"width": round(1366 / ZOOM), "height": round(768 / ZOOM)}


class Hand:
    """Counts what a person does. Every action names the locator it needs."""
    def __init__(self, u):
        self.u, self.stage, self.log, self.t = u, "", {}, 0

    def begin(self, stage):
        self.stage, self.t = stage, time.perf_counter()
        self.log[stage] = {"presses": 0, "scrolls": 0, "seconds": 0}

    def end(self):
        self.log[self.stage]["seconds"] = round(time.perf_counter() - self.t, 2)

    def see(self, spot):
        spot.wait_for()
        inside = spot.evaluate("""e=>{const r=e.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2;
            if(r.top<0||r.left<0||r.bottom>innerHeight||r.right>innerWidth)return false;
            const hit=document.elementFromPoint(x,y);return !!hit&&(e===hit||e.contains(hit)||!!hit.closest('label')?.contains(e));}""")
        if not inside:
            self.log[self.stage]["scrolls"] += 1
            spot.evaluate("e=>e.scrollIntoView({block:'center'})")

    def press(self, spot):
        self.see(spot)
        self.log[self.stage]["presses"] += 1
        spot.click()

    def choose(self, spot, text=None, **option):
        self.see(spot)
        self.log[self.stage]["presses"] += 2
        if text:
            option = {"label": next(v for v in spot.locator("option").all_inner_texts() if v == text or v.startswith(text + " ("))}
        spot.select_option(**option)

    def type(self, spot, value):
        self.see(spot)
        self.log[self.stage]["presses"] += 1
        spot.fill(value)

    def drawn(self):
        """The preview shows the latest settings. The pause covers the wait before a drawing starts."""
        self.u.p.wait_for_timeout(450)
        self.u.ready()


def built(u):
    u.p.wait_for_function("()=>{const i=document.querySelector('.pb-preview img');return i&&i.complete&&i.naturalWidth&&i.dataset.valid==='true'}")


def measure(u, kind):
    new = u.p.locator(".fs-parts").count  # the version with a part list
    u.p.set_viewport_size(VIEW)
    u.p.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=u.base)
    imported(u)
    u.p.evaluate("scrollTo(0,0)")
    u.b("← Back to workbook").click()
    u.p.evaluate("scrollTo(0,0)")
    hand, pb = Hand(u), builder(u)

    hand.begin("open")
    hand.press(u.b("Plot columns"))
    pb.wait_for()
    hand.end()

    field = lambda name: pb.get_by_label(name, exact=True)
    hand.begin("create")
    if kind == "bar":
        hand.choose(field("Plot type"), value="bar")
        hand.choose(field("X values"), value="category")
        hand.choose(field("Category column 1"), "Film")
        hand.choose(field("Y column 1"), "Modulus")
        hand.choose(field("Bars show"), value="mean")
        hand.choose(field("Error of the mean"), value="sd")
    else:
        if kind != "three":
            hand.choose(field("Plot type"), value=kind)
        # The sheet proposes its first two columns, so only what differs is chosen.
        for n, (column, side) in enumerate([("Modulus", "y1"), ("Loss factor", "y2"), ("Temperature", "y3")][:3 if kind == "three" else 1], 1):
            if n > 1:
                hand.press(u.b("+ Add curve"))
            if not field(f"Y column {n}").locator("option:checked").inner_text().startswith(column):
                hand.choose(field(f"Y column {n}"), column)
            if n > 1 and not pb.get_by_role("button", name="Use these axes").count():
                hand.choose(field(f"Y axis {n}"), value=side)
        if pb.get_by_role("button", name="Use these axes").count():
            hand.press(pb.get_by_role("button", name="Use these axes"))
    built(u)
    u.p.screenshot(path=fs02.OUT / f"{kind}-1-create.png")
    hand.press(u.b("Open in Figure Studio"))
    u.ready()
    hand.end()
    u.p.wait_for_timeout(200)
    u.p.screenshot(path=fs02.OUT / f"{kind}-2-figure.png")
    opened = u.p.evaluate("""()=>{const r=document.querySelector('.fs-canvas').getBoundingClientRect();
        const w=Math.max(0,Math.min(innerWidth,r.right)-Math.max(0,r.left)),h=Math.max(0,Math.min(innerHeight,r.bottom)-Math.max(0,r.top));
        return {figure_visible:+(w*h/(r.width*r.height)).toFixed(3),page_px:document.documentElement.scrollHeight}}""")

    hand.begin("edit")
    settings = {}
    hand.type(u.f("Curve color"), "#cc0000")
    if kind != "bar":
        hand.type(u.f("Line width"), "2")
    axis = "Left Y"
    if new():
        hand.press(u.b(f"Edit {axis} axis"))
    else:
        hand.press(u.p.locator(".fs-axis summary").filter(has_text=axis).first)
    part = u.p.get_by_role("region", name="Panel properties")
    hand.choose(part.get_by_label(f"{axis} range"), value="manual")
    hand.type(part.get_by_label(f"{axis} minimum (Pa)"), "0")
    hand.type(part.get_by_label(f"{axis} maximum (Pa)"), "3e9")
    hand.type(part.get_by_label(f"{axis} title"), "Storage modulus")
    if new():
        hand.press(u.p.get_by_role("checkbox", name="Show the legend", exact=True))
    else:
        hand.press(part.get_by_role("checkbox", name="Legend", exact=True))
    if new():
        hand.press(u.b("Page and style"))
    hand.type(u.f("Width (mm)"), "120")
    hand.drawn()
    hand.end()

    hand.begin("undo, redo")
    changed = settings["edited"] = design(u)
    hand.press(u.b("Undo"))
    hand.press(u.b("Redo"))
    hand.drawn()
    hand.end()
    assert design(u) == changed

    hand.begin("save")
    hand.press(u.b("Save new figure"))
    u.p.locator(".fs-status").filter(has_text="Research Library").first.wait_for()
    hand.end()
    u.ready()
    if u.b("Copy figure").count():
        hand.begin("copy")
        hand.press(u.b("Copy figure"))
        u.p.locator(".fs-status").filter(has_text="Copied").first.wait_for()
        hand.end()
    hand.begin("export")
    for fmt in FORMATS:
        hand.choose(u.f("Export format"), value=fmt)
        hand.see(u.b("Export figure"))
        hand.log["export"]["presses"] += 1
        with u.p.expect_download() as d:
            u.b("Export figure").click()
        d.value.save_as(fs02.OUT / f"{kind}.{fmt}")
    hand.end()
    u.p.screenshot(path=fs02.OUT / f"{kind}-3-edited.png")
    listed = u.saved()[0]
    stored = json.loads(fs02.urlopen(u.base + "/api/figure-compositions/" + listed["id"]).read())
    folded = u.p.locator(".fs-notes-toggle[aria-expanded=false]")  # low windows show the number of warnings and unfold them on request
    if folded.count():
        folded.click()
    record = {"steps": hand.log, **opened, "opened": settings, "notices": sorted(u.notices()),
              "record": {"design": stored["design"], "provenance": stored["provenance"], "name": stored["name"]}}
    (fs02.OUT / f"{kind}.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
    print(kind, json.dumps(hand.log), opened, flush=True)


def old(u, fixture):
    """Figures saved by the earlier version: opened here they have the same design, and all four files are the same."""
    before = Path(sys.argv[2])
    for kind in KINDS:
        record = json.loads((before / f"{kind}.json").read_text("utf-8"))["record"]
        body = json.dumps({**record["design"], "name": "Old " + kind}).encode()
        reply = fs02.urlopen(Request(u.base + "/api/figure-compositions", body, {"Content-Type": "application/json"}))
        saved = json.loads(reply.read())
        u.p.goto(u.base)
        u.b("Figure Studio").first.click()
        u.f("Open a saved figure").select_option(saved["id"])
        u.ready()
        assert u.draft() == ("Old " + kind, record["design"]), kind
        for part in ("Page and style", "Edit Left Y axis", "Edit legend", "Edit curve 1"):
            u.part(part)
        assert u.design()["design"] == record["design"], kind + ": looking at the settings changed the design"
        for fmt in FORMATS:
            assert masked(u.export("old-" + kind, fmt)) == masked(before / f"{kind}.{fmt}"), (kind, fmt)
        print(f"{kind}: same design, four identical files", flush=True)


def design(u):
    """Reads the draft without moving the page, so that the check does not change what is counted."""
    at = u.p.evaluate("scrollY")
    draft = u.design()["design"]
    u.p.evaluate("y=>scrollTo(0,y)", at)
    return draft


def masked(path):
    """File content without the time of writing and random names."""
    data = path.read_bytes()
    if path.suffix == ".pdf":
        return re.sub(rb"/(CreationDate|ModDate) \([^)]*\)", b"", data)
    if path.suffix == ".svg":
        text = re.sub(r"<dc:date>.*?</dc:date>", "", data.decode())
        names = list(dict.fromkeys(re.findall(r'id="([a-z]?[0-9a-f]{10,}|m[0-9a-f]+|p[0-9a-f]+)"', text)))
        for i, name in enumerate(names):
            text = text.replace(name, f"name{i}")
        return text.encode()
    return data


def plain(value, names):
    """Records without the random identifiers of a sheet, which differ in every run, and without the digest over a plot
    that contains them. The plot itself is compared in full."""
    text = json.dumps(value, sort_keys=True)
    text = re.sub(r'"(workbook_id|x_id|y_id|id)": "([^"]*)"', lambda m: f'"{m[1]}": "id{names.setdefault(m[2], len(names))}"', text)
    text = re.sub(r'"snapshot_sha256": "[0-9a-f]{64}"', '"snapshot_sha256": ""', text)
    return re.sub(r"\d{4}-\d\d-\d\dT[\d:.+]+", "time", text)


def compare(a, b):
    a, b, bad = Path(a), Path(b), 0
    stages = ("open", "create", "edit", "undo, redo", "save", "copy", "export")
    print("| Figure | Version | " + " | ".join(stages) + " | total | figure visible | page height |")
    print("|" + "---|" * (len(stages) + 5))
    for kind in KINDS:
        for word, folder in (("before", a), ("after", b)):
            r = json.loads((folder / f"{kind}.json").read_text("utf-8"))
            cell = lambda s: f"{s['presses']} + {s['scrolls']}" if s else "–"
            total = [sum(s[k] for name, s in r["steps"].items() if name != "copy") for k in ("presses", "scrolls")]
            print(f"| {kind} | {word} | " + " | ".join(cell(r["steps"].get(s)) for s in stages) +
                  f" | {total[0]} + {total[1]} | {r['figure_visible']:.0%} | {r['page_px']} px |")
    print("\nPresses + scrolls. Copy is new and not part of the total.\n")
    for kind in KINDS:
        x, y = (json.loads((f / f"{kind}.json").read_text("utf-8")) for f in (a, b))
        pairs = [(f"design and provenance of {kind}", plain(x["record"], {}), plain(y["record"], {})), (f"warnings of {kind}", str(x["notices"]), str(y["notices"]))]
        pairs += [(f"{kind}.{fmt}", masked(a / f"{kind}.{fmt}"), masked(b / f"{kind}.{fmt}")) for fmt in FORMATS]
        for name, p, q in pairs:
            digest = lambda v: hashlib.sha256(v if isinstance(v, bytes) else v.encode()).hexdigest()[:16]
            bad += p != q
            print("same     " if p == q else "DIFFERENT", digest(p), digest(q), name)
    raise SystemExit(bool(bad))


for name in KINDS:
    setattr(fs02, "fs06_" + name, lambda u, fixture, name=name: measure(u, name))
    fs02.PORTS["fs06_" + name] = 8000
fs02.fs06_old, fs02.PORTS["fs06_old"] = old, 8000
if os.environ.get("CHROMIUM_EXECUTABLE"):
    os.environ.setdefault("CHROMIUM_PATH", os.environ["CHROMIUM_EXECUTABLE"])

if __name__ == "__main__":
    if sys.argv[1:2] == ["compare"]:
        compare(*sys.argv[2:4])
    for name in ["old"] if sys.argv[1:2] == ["old"] else sys.argv[1:] or KINDS:
        fs02.run("fs06_" + name)
