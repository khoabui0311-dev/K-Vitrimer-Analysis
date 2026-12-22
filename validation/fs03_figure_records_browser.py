"""FS-03 browser checks: curve labels, export records and page size. Synthetic, isolated library.

    OUT=shots python validation/fs03_figure_records_browser.py            # all parts
    OUT=shots python validation/fs03_figure_records_browser.py labels     # one part
"""
import subprocess
import sys
import tempfile
from math import exp
from pathlib import Path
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


PARTS = {"labels": (labels, 5173)}
for part, (work, port) in PARTS.items():
    setattr(fs02, part, work)
    fs02.PORTS[part] = port

if __name__ == "__main__":
    if len(sys.argv) > 1:
        fs02.run(sys.argv[1])
    else:
        jobs = [subprocess.Popen([sys.executable, __file__, part]) for part in PARTS]
        sys.exit(max(job.wait() for job in jobs))
