"""FS-03 browser checks: curve labels, export records and page size. Synthetic, isolated library.

    OUT=shots python validation/fs03_figure_records_browser.py            # all parts
    OUT=shots python validation/fs03_figure_records_browser.py labels     # one part
"""
import hashlib
import json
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
    u.send()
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
        axis = u.p.locator(".fs-axis").nth(i)
        axis.locator("summary").click()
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


PARTS = {"labels": (labels, 5173), "records": (records, 8000)}
for part, (work, port) in PARTS.items():
    setattr(fs02, part, work)
    fs02.PORTS[part] = port

if __name__ == "__main__":
    if len(sys.argv) > 1:
        fs02.run(sys.argv[1])
    else:
        jobs = [subprocess.Popen([sys.executable, __file__, part]) for part in PARTS]
        sys.exit(max(job.wait() for job in jobs))
