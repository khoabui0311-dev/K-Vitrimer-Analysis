"""FS-03 browser checks: curve labels, export records and page size. Synthetic, isolated library.

    OUT=shots python validation/fs03_figure_records_browser.py            # all parts
    OUT=shots python validation/fs03_figure_records_browser.py labels     # one part
"""
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from math import exp
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validation import fs02_figure_stability_browser as fs02  # noqa: E402

TIMES = [0, 1, 2, 5, 10, 20, 50, 100, 200, 400, 700, 1000, 1500, 2000, 3000]


def write(name, header, rows):
    path = Path(tempfile.mkdtemp()) / (name + ".csv")
    path.write_text("\n".join([*header, *(f"{a:g},{b:.8g}" for a, b in rows)]))
    return path, [[float(f"{v:.8g}") for v in col] for col in zip(*rows)]


def relaxation(name, g0, tau):
    return write(name, ("Elapsed,G(t)", "s,MPa"), [(t, g0 * exp(-t / tau)) for t in TIMES])


def film(name, slope):
    return write(name, ("Temperature,Storage", "°C,MPa"), [(t, 2000 - slope * t) for t in range(20, 121, 10)])


def legend(path):
    texts = [t.text or "" for t in ElementTree.parse(path).iter("{http://www.w3.org/2000/svg}text")]
    return [t for t in texts if "120 °C" in t]


def fitted(u, names):
    """Fit exactly these relaxation sheets, by position, and return to a plot that can be sent."""
    uses = u.p.locator("input[aria-label^='Use ']")
    for i in range(uses.count()):
        if uses.nth(i).is_checked() != (i in names):
            uses.nth(i).click()
    u.f("Relaxation model").select_option("Maxwell")
    u.b(f"Fit selected ({len(names)})").click()
    u.p.wait_for_function("n=>document.querySelector('.sr-chart .js-plotly-plot')?.data?.length===n", arg=2 * len(names))


def add(u, path, quantities):
    """Open a file as a new sheet, also when its name is already in use."""
    tabs = u.p.get_by_role("tab", name=path.stem)
    count = tabs.count()
    u.f("Open data file").set_input_files(path)
    u.b("Create dataset and plot").click()
    tabs.nth(count).wait_for()
    for column, quantity in zip("AB", quantities):
        u.f("Quantity column " + column).fill(quantity)


def relaxation_sheets(u, files):
    u.p.goto(u.base)
    u.b("Workbook").click()
    for path, _ in files:
        add(u, path, ["Time", "Relaxation modulus"])
    u.b("Stress relaxation").click()
    for box in u.p.locator("input.sr-temp").all():
        box.fill("120")
    u.b("Continue to Fit & Overlay →").click()


def check(u, name, expected):
    """expected: (label, columns) per measured curve. Screen, exported SVG, then saved and reopened."""
    u.ready()
    traces = u.design()["design"]["panels"][0]["snapshot"]["traces"]
    measured = [t for t in traces if t["role"] == "measured"]
    for t, (_, columns) in zip(measured, expected, strict=True):
        assert [t["x"], t["y"]] == columns, "coordinates changed"
    labels = [e[0].format(t["pin"]["workbook_id"][-6:]) for t, e in zip(measured, expected)]
    assert [t["label"] for t in measured] == labels, [t["label"] for t in measured]
    assert len(set(labels)) == len({t["color"] for t in measured}) == len(labels)
    screen = u.p.locator(".fs-traces").inner_text()
    assert all(label in screen for label in labels)
    assert legend(u.export(name, "svg")) == labels
    return traces


def labels(u, fixture):
    two, one = relaxation("2", 1.4, 900), relaxation("1", 2, 300)
    relaxation_sheets(u, [two, one])
    fitted(u, [0])
    u.send()
    u.ready()
    u.b("← Back to source").click()
    fitted(u, [1])
    u.send("Overlay on (a)")
    traces = check(u, "numeric-names", [("2 · 120 °C", two[1]), ("1 · 120 °C", one[1])])
    u.shot("after-1-numeric-names")

    # A label and style chosen by a person survive saving, reopening and another overlay.
    u.b("Edit curve 1").click()
    u.f("Curve label").fill("120 °C control")
    u.f("Curve color").fill("#cc0000")
    u.f("Marker style").select_option("square")
    saved = u.save()
    u.b("← Back to source").click()
    fitted(u, [1])
    u.send("Start new figure")
    u.ready()
    u.reopen(saved)
    u.p.get_by_label("Edit curve 4").wait_for()
    traces = check(u, "numeric-names-reopened", [("120 °C control", two[1]), ("1 · 120 °C", one[1])])
    assert traces == saved["design"]["panels"][0]["snapshot"]["traces"]
    u.b("← Back to source").click()
    u.send("Overlay on (a)")
    more = u.design()["design"]["panels"][0]["snapshot"]["traces"]
    assert more[:4] == traces and more[4]["label"] == "1 · 120 °C (curve 2)"
    print("Numeric names: sample 2 and sample 1 named on screen, in SVG and after reopening", flush=True)

    # Two datasets with one name and one temperature, sent together.
    films = [relaxation("Film", 2, 300), relaxation("Film", 2, 900)]
    relaxation_sheets(u, films)
    total = u.p.locator("input[aria-label^='Use ']").count()
    fitted(u, [total - 2, total - 1])
    u.send("Start new figure")  # the unsaved overlay is open again after the page load
    u.ask().get_by_role("button", name="Discard changes").click()
    expected = [("Film [{}] · 120 °C", f[1]) for f in films]
    traces = check(u, "same-name", expected)
    assert u.p.get_by_text("“Film” names more than one dataset here", exact=False).count() == 1
    u.shot("after-2-same-name")
    saved = u.save()
    u.b("← Back to source").click()
    u.send("Start new figure")
    u.ready()
    u.reopen(saved)
    u.p.locator(".fs-status").filter(has_text=saved["id"][:8]).wait_for()
    assert check(u, "same-name-reopened", expected) == traces == saved["design"]["panels"][0]["snapshot"]["traces"]
    print("Same name and temperature: each dataset identified on screen, in SVG and after reopening", flush=True)


def record(u, button="Data JSON"):
    with u.p.expect_download() as d:
        u.b(button).click()
    return d.value.suggested_filename, json.loads(Path(d.value.path()).read_text())


def post(u, path, body):
    try:
        with urlopen(Request(u.base + "/api/figure-compositions" + path, json.dumps(body).encode(),
                             {"Content-Type": "application/json"})) as r:
            return r.status, r.headers, r.read()
    except HTTPError as e:
        return e.code, e.headers, e.read()


def records(u, fixture):
    project, sample, series = fixture
    path, columns = write("no_units", ("Temperature,Signal",), [(t, t * t / 100) for t in range(20, 121, 10)])
    u.p.goto(u.base)
    u.b("Workbook").click()
    u.sheet(path, ["Temperature", "Signal"])
    u.send()
    u.ready()
    for i, limits in ((0, ("50", "100")), (1, ("30", "90"))):
        u.part(("Edit X axis", "Edit Left Y axis")[i])
        axis = u.p.locator(".fs-axis")
        axis.locator("label.field").filter(has_text=" range").locator("select").select_option("manual")
        for j, limit in enumerate(limits):
            axis.locator(".axis-limits input").nth(j).fill(limit)
    u.p.get_by_text("7 of 11 point(s) outside the axis limits").wait_for()
    u.ready()

    def complete(r):
        text = " ".join(r["warnings"])
        assert "7 of 11 point(s) outside" in text and "Unit not set: Signal (X), Signal (Y)" in text
        assert "not saved in the Research Library: no_units" in text
        found, = r.get("current_provenance", r["provenance"])["panels"][0]["sources"]
        trace, = r["design"]["panels"][0]["snapshot"]["traces"]
        assert found["verification"] == "not_saved" and trace["pin"].items() <= found.items()
        assert found["workbook_id"] and [trace["x"], trace["y"]] == columns
        return found

    # Direct export. No save, but a record that belongs to exactly this file.
    first = complete(record(u)[1])
    assert u.p.get_by_text("not printed on the artwork").count() == 1
    for fmt in ("svg", "pdf", "png", "tiff"):
        file = u.export("direct", fmt)
        name, r = record(u, "Download its provenance record")
        assert r["state"] == "draft" and "id" not in r and complete(r) == first
        assert r["artwork"]["sha256"] == hashlib.sha256(file.read_bytes()).hexdigest()
        assert r["artwork"]["file"].rsplit(".", 1)[0] == name.rsplit(".", 1)[0]
    assert u.saved() == []
    u.shot("after-3-record")
    print("Direct exports: warnings, source identity and file digest recorded without a save", flush=True)

    saved = u.save()
    r = record(u)[1]
    complete(r)
    assert (r["state"], r["id"], r["provenance"]) == ("saved", saved["id"], saved["provenance"])
    u.f("Curve color").fill("#111111")
    u.ready()
    r = record(u)[1]
    complete(r)
    assert r["state"] == "draft" and "id" not in r
    assert u.p.get_by_text("Download its provenance record").count() == 0
    # The record is still available while the limits are wrong.
    u.part("Edit X axis")
    u.p.locator(".fs-axis").first.locator(".axis-limits input").first.fill("500")
    u.p.locator(".fs-preview [role=alert]").wait_for()
    r = record(u)[1]
    assert r["provenance"] is None and r["warnings"][0].startswith("Sources were not checked")
    print("Saved, edited and unrenderable drafts: each record states the current draft", flush=True)

    # A saved fit is compared with the library. An altered copy is never called verified.
    u.back()
    u.b("Library").click()
    u.f("Library project").select_option(project)
    u.f("Library sample").select_option(sample)
    u.b("Library").click()
    u.b("Stress relaxation").click()
    u.f("Saved kinetics").select_option(series["id"])
    u.p.get_by_text("Reopened the saved regression", exact=False).wait_for()
    u.p.locator(".sr-title nav button").nth(1).click()
    u.send("Start new figure")
    u.ask().get_by_role("button", name="Discard changes").click()
    u.b("(a) relaxation").wait_for()
    u.ready()
    r = record(u)[1]
    sources = r["provenance"]["panels"][0]["sources"]
    assert {s["verification"] for s in sources} == {"matches_library"} and r["warnings"] == [] == u.notices()
    assert all(s["run_id"] and s["revision_id"] and s["dataset_sha256"] for s in sources)
    design = r["design"]
    design["panels"][0]["snapshot"]["traces"][0]["y"][50] *= 1.05
    status, headers, _ = post(u, "/preview", design)
    assert status == 200 and "Does not match its saved source" in headers["X-VitriFit-Notices"]
    reply = json.loads(post(u, "/provenance", design)[2])
    states = [s["verification"] for s in reply["provenance"]["panels"][0]["sources"]]
    assert states[0] == "differs" and set(states[1:]) == {"matches_library"}
    assert post(u, "", {**design, "name": "altered"})[0] >= 400
    print("Saved fits verified; an altered coordinate is marked in the preview and the record", flush=True)


def frames(path):
    """Axes frames of an exported SVG in mm."""
    out = []
    for g in ElementTree.parse(path).iter("{http://www.w3.org/2000/svg}g"):
        if g.get("id", "").startswith("axes_"):
            patch = next(x for x in g if x.get("id", "").startswith("patch_"))
            numbers = [float(v) * 25.4 / 72 for v in re.findall(r"-?[\d.]+", patch[0].get("d"))]
            out.append([min(numbers[::2]), min(numbers[1::2]), max(numbers[::2]), max(numbers[1::2])])
    return out


def sizes(u, fixture):
    def size_input(name, value):
        u.f(name + " (mm)").fill(str(value))
        u.ready()

    def add_panel(letter):
        u.back()
        u.send(f"Add as panel ({letter})")
        u.b(f"({letter}) workbook").wait_for()
        u.ready()

    def fresh():
        u.back()
        u.send("Start new figure")
        if u.ask().count():
            u.ask().get_by_role("button", name="Discard changes").click()
        u.p.wait_for_function("()=>document.querySelectorAll('.fs-tabs > div').length===1")
        u.ready()

    def reopened(record):
        u.reopen(record)
        u.p.locator(".fs-status").filter(has_text=record["id"][:8]).wait_for()
        u.ready()
        assert u.draft() == (record["name"], record["design"])

    path, columns = film("Film", 9)
    u.p.goto(u.base)
    u.b("Workbook").click()
    u.sheet(path, ["Temperature", "Storage modulus"])
    u.send()
    u.ready()
    add_panel("b")
    assert u.size() == [170, 90]  # the automatic size of two panels
    size_input("Height", 120)
    size_input("Height", 90)
    chosen = u.save()
    fresh()
    reopened(chosen)
    add_panel("c")
    assert u.size() == [170, 90], u.size()
    for fmt in ("svg", "pdf", "png", "tiff"):
        file = u.export("chosen-170x90", fmt)
        assert all(abs(a - b) < .06 for a, b in zip(fs02.physical(file), (170, 90))), (fmt, fs02.physical(file))
        if fmt == "svg":
            boxes = frames(file)
            assert len(boxes) == 3 and all(0 <= b[0] < b[2] <= 170 and 0 <= b[1] < b[3] <= 90 for b in boxes)
    u.shot("after-4-size")
    three = u.save()
    u.b("Remove panel").click()
    u.ready()
    assert u.size() == [170, 90]
    u.reopen(three)
    u.ask().get_by_role("button", name="Discard changes").click()
    u.b("(c) workbook").wait_for()
    u.ready()
    assert u.draft() == (three["name"], three["design"]) and u.size() == [170, 90]
    data = [[p["snapshot"]["traces"][0][k] for k in "xy"] for p in three["design"]["panels"]]
    assert data == [columns] * 3 and three["design"]["panels"][:2] == chosen["design"]["panels"]
    print("Chosen 170 × 90 mm kept through save, reopen, add and remove; four formats measured", flush=True)

    # Without a choice the size still follows the panels, also after reopening. A new figure takes the last chosen size
    # (FS-06), which is forgotten here.
    u.p.evaluate("localStorage.removeItem('vitrifit-figure-style')")
    fresh()
    auto = u.save()
    fresh()
    reopened(auto)
    add_panel("b")
    assert u.size() == [170, 90]
    # A figure saved before the choice was recorded: its size may have been chosen, so it stays.
    old = json.loads(json.dumps(auto["design"]))
    del old["style"]["pub_size_mode"]
    status, _, body = post(u, "", {**old, "name": "Older figure"})
    older = json.loads(body)
    assert status == 201 and "pub_size_mode" not in older["design"]["style"]
    u.p.goto("about:blank")
    u.p.goto(u.base)
    u.b("Workbook").click()
    u.send("Start new figure")  # the unsaved figure from before the reload is open again
    u.ask().get_by_role("button", name="Discard changes").click()
    u.p.wait_for_function("()=>document.querySelectorAll('.fs-tabs > div').length===1")
    u.ready()
    reopened(older)
    add_panel("b")
    assert u.size() == [140, 90]
    print("Automatic size still grows; an older figure without a recorded choice keeps its size", flush=True)


def caption(u, fixture):
    u.p.goto(u.base)
    u.b("DMA & Tensile").first.click()
    studio = u.p.frame_locator('iframe[title="DMA and Tensile Studio"]')
    studio.get_by_role("button", name="Load synthetic demo").click()
    studio.locator("#topTag").wait_for()
    studio.get_by_role("tab", name="Tensile", exact=True).click()
    studio.get_by_text("Film A (n=3)", exact=False).wait_for()
    studio.get_by_label("Calculate mean ± SD").check()
    studio.get_by_role("tab", name="Figure", exact=True).click()
    studio.get_by_alt_text("Figure preview").wait_for()
    assert studio.get_by_label("Caption notes").count() == 0  # stress–strain curves show no statistics
    studio.locator("select:has(option[value='T4'])").select_option("T4")
    notes = studio.get_by_label("Caption notes")
    notes.wait_for()
    text = notes.inner_text()
    paper = studio.locator(".figure-paper")
    assert paper.evaluate("e=>e.scrollHeight<=e.clientHeight+1"), "the preview is cut off"
    assert "± 1 sample standard deviation" in text and text.count("n = 3") == 2, text
    with u.p.expect_download() as d:
        notes.get_by_role("button", name="Download caption notes").click()
    lines = Path(d.value.path()).read_text("utf-8-sig").splitlines()
    assert all(line in text for line in lines if line) and len(lines) >= 3
    u.p.screenshot(path=fs02.OUT / "after-5-caption.png")
    print("Bar chart: n and SD stated beside the preview and in the download, not on the artwork", flush=True)


PARTS = {"labels": (labels, 5173), "records": (records, 8000), "sizes": (sizes, 5173), "caption": (caption, 8000)}
for part, (work, port) in PARTS.items():
    setattr(fs02, part, work)
    fs02.PORTS[part] = port

if __name__ == "__main__":
    if len(sys.argv) > 1:
        fs02.run(sys.argv[1])
    else:
        for pair in (("labels", "records"), ("sizes", "caption")):  # two ports, so two at a time
            jobs = [subprocess.Popen([sys.executable, __file__, part]) for part in pair]
            if any([job.wait() for job in jobs]):
                sys.exit(1)
