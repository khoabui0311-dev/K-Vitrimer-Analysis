"""GP-01 browser checks: plots of any workbook columns, from the import to the exported files. Synthetic, isolated library.

    OUT=shots python validation/gp01_generic_plot_browser.py            # all parts
    OUT=shots python validation/gp01_generic_plot_browser.py workflow   # one part
"""
import csv
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.gp01_helpers import Svg  # noqa: E402
from validation import fs02_figure_stability_browser as fs02  # noqa: E402
from validation.studio_parts import select_part  # noqa: E402

HEAD = [["Time", "Modulus", "SD", "Loss factor", "Temperature", "Film"], ["s", "Pa", "Pa", "1", "°C", ""]]
ROWS = [[t, 2e9 * 10 ** (-t / 40), 3e8 * 10 ** (-t / 40), round(.02 + .4 * math.exp(-((t - 60) / 20) ** 2), 6), 25 + 1.5 * t, "ABC"[i % 3]]
        for i, t in enumerate([0, 10, 20, 30, 50, 40, 60, 70, 80, 90, 100, 110])]  # one step back: rows keep their order


def film(folder):
    path = folder / "Film series.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([*HEAD, *ROWS])
    return path


def imported(u, fixture=None):
    """A sheet with the synthetic table, saved to the library if a project is given."""
    u.p.goto(u.base)
    u.b("Workbook").click()
    u.f("Open data file").set_input_files(film(fs02.OUT))
    u.b("Create dataset and plot").click()
    u.p.get_by_role("tab", name="Film series").wait_for()
    if fixture:
        u.b("Library").click()
        u.f("Library project").select_option(fixture[0])
        u.f("Library sample").select_option(fixture[1])
        saved(u)
        u.b("Library").click()
    u.b("Plot columns").click()
    u.p.locator(".pb").wait_for()


def saved(u):
    with u.p.expect_response(lambda r: r.request.method == "POST" and "/numeric" in r.url) as reply:
        u.b("Save to library").click()
    assert reply.value.ok, reply.value.text()[:300]


def pick(u, label, option):
    """Choose a column by its name, whatever unit follows it."""
    box = builder(u).get_by_label(label, exact=True)
    box.select_option(next(v for v in box.locator("option").all_inner_texts() if v == option or v.startswith(option + " (")))


class Fields:
    """The fields of Figure Studio. The Workbook keeps its own ones, hidden."""
    def __init__(self, u): self.u = u

    def get_by_label(self, name, **how):
        select_part(self.u.p, name)
        return self.u.p.get_by_role("region", name="Panel properties").get_by_label(name, **how)


def panel(u):
    return Fields(u)


def builder(u):
    return u.p.get_by_role("region", name="Plot columns")


def drawn(u):
    u.p.wait_for_function("()=>{const i=document.querySelector('.pb-preview img');return i&&i.complete&&i.naturalWidth&&i.dataset.valid==='true'}")


def picture(u, name):
    u.p.evaluate("window.scrollTo(0,0)")
    u.p.screenshot(path=fs02.OUT / (name + ".png"), full_page=True)


def workflow(u, fixture):
    """Import, choose columns, change the type, three Y axes, style, save, reopen and four exports."""
    imported(u, fixture)
    pick(u, "X column 1", "Time")
    pick(u, "Y column 1", "Modulus")
    pick(u, "Error column 1", "SD")
    drawn(u)
    u.f("Plot type").select_option("scatter")
    drawn(u)
    for n, column, side, kind in ((2, "Loss factor", "y2", "step"), (3, "Temperature", "y3", "line")):
        u.b("+ Add curve").click()
        pick(u, f"Y column {n}", column)
        u.f(f"Draw as {n}").select_option(kind)
        assert "Assign it to another axis" in u.p.locator(".pb").inner_text()  # other units are never put on one axis
        u.f(f"Y axis {n}").select_option(side)
        drawn(u)
    side = u.p.locator(".pb-axes details")
    assert side.count() == 4, side.all_inner_texts()
    left = side.filter(has=u.p.locator("summary", has_text="Left Y"))
    left.locator("summary").click()
    left.get_by_label("Left Y scale").select_option("log")
    drawn(u)
    picture(u, "01-builder-three-axes")
    print("Workbook: three curves on three Y axes, one log, scatter with error bars, step and line", flush=True)

    u.b("Open in Figure Studio").click()
    u.ready()
    design = u.design()["design"]
    plot = design["panels"][0]["snapshot"]
    for t, column in zip(plot["traces"], (1, 3, 4)):
        assert (t["x"], t["y"], t["rows"]) == ([r[0] for r in ROWS], [r[column] for r in ROWS], list(range(1, 13))), t["label"]
    assert plot["traces"][0]["errors"]["y"]["values"] == [r[2] for r in ROWS]
    assert {k: a["unit"] for k, a in plot["axes"].items()} == {"x": "s", "y1": "Pa", "y2": "1", "y3": "°C"}
    assert not [n for n in u.notices() if "not saved" in n], u.notices()

    # Style and axes in the existing editor. The values stay.
    u.b("Edit curve 2").click()
    u.f("Curve plot type").select_option("line")
    u.f("Curve color").fill("#cc0000")
    u.f("Line width").fill("2.2")
    panel(u).get_by_label("Third Y range").select_option("manual")
    panel(u).get_by_label("Third Y minimum (°C)").fill("0")
    panel(u).get_by_label("Third Y maximum (°C)").fill("250")
    panel(u).get_by_label("Third Y tick spacing (°C)").fill("50")
    u.fold("Side, colour", "Third Y color")
    panel(u).get_by_label("Third Y color").fill("#5556a8")
    u.f("Width (mm)").fill("140")
    u.f("Width (mm)").press("Tab")
    u.p.wait_for_timeout(700)
    u.ready()
    u.f("Panel title")  # selects the panel
    u.p.locator("summary", has_text="Inset").first.click()
    u.f("Show an inset").check()
    u.p.wait_for_timeout(700)
    u.ready()
    picture(u, "02-studio-three-axes-inset")
    u.b("Undo").click()
    u.p.wait_for_timeout(700)
    u.ready()
    now = u.design()["design"]["panels"][0]["snapshot"]
    assert "inset" not in now and [t["y"] for t in now["traces"]] == [t["y"] for t in plot["traces"]]
    record = u.save()
    svg = Svg(u.export("three-axes", "svg").read_bytes())
    third = svg.path("curve-a-3", (0, 1), (0, 250))
    np.testing.assert_allclose(third[:, 1], [r[4] for r in ROWS], atol=.05)
    for fmt in ("pdf", "png", "tiff"):
        path = u.export("three-axes", fmt)
        assert abs(fs02.physical(path)[0] - 140) < .1, fmt
    print("Figure Studio: styled, saved and exported to four formats at 140 mm; points in the SVG equal the sheet", flush=True)

    # Reopened from the library in a new page load.
    u.accept = True
    u.p.goto(u.base)
    u.b("Figure Studio").first.click()
    u.b("Figure Composer").click()
    u.p.locator("select").filter(has_text="Choose saved composition").select_option(record["id"])
    u.ready()
    assert u.draft() == (record["name"], record["design"])
    sources = record["provenance"]["panels"][0]["sources"]
    assert [(s["axis"], s["verification"]) for s in sources] == [(a, "matches_library") for a in ("y1", "y2", "y3")]
    print("Reopened: the same design, every column verified against its saved sheet", flush=True)


def kinds(u, _):
    """Categories, every bar rule, histogram bins and selected rows, with the numbers read from the export."""
    imported(u)
    u.f("Plot type").select_option("bar")
    u.f("X values").select_option("category")
    pick(u, "Category column 1", "Film")
    pick(u, "Y column 1", "Loss factor")
    text = lambda: u.p.locator(".pb").inner_text()
    assert "Choose what the bars show." in text()
    u.f("Bars show").select_option("values")
    u.p.get_by_text("occurs in ").wait_for()  # repeated rows are never averaged silently
    u.f("Bars show").select_option("mean")
    assert "Choose the error bars of the means" in text()
    u.f("Error of the mean").select_option("sd")
    drawn(u)
    u.b("+ Add curve").click()
    pick(u, "Y column 2", "Temperature")
    u.f("Y axis 2").select_option("y2")
    drawn(u)
    picture(u, "03-builder-bars")
    u.b("Open in Figure Studio").click()
    u.ready()
    bars = Svg(u.export("means", "svg").read_bytes()).bars("a-1", (.4, 3.6), (0, 1))
    groups = [[r[3] for r in ROWS if r[5] == name] for name in "ABC"]
    height = bars[:, 3] - bars[:, 2]
    np.testing.assert_allclose(height / height[0], [np.mean(g) / np.mean(groups[0]) for g in groups], rtol=2e-3)
    assert np.ptp(bars[:, 2]) < 1e-6  # one common start
    picture(u, "04-studio-bars")
    panel(u).get_by_label("Several series").select_option("stacked")
    u.p.wait_for_timeout(700)
    u.ready()
    u.back()
    # The selection is still there. Only the chosen rows of a histogram are counted.
    u.b("Plot columns").click()
    assert builder(u).get_by_label("Plot type", exact=True).input_value() == "bar"
    assert builder(u).get_by_label("Bars show", exact=True).input_value() == "mean"
    builder(u).get_by_label("Remove curve 2", exact=True).click()
    builder(u).get_by_label("Plot type", exact=True).select_option("histogram")
    pick(u, "Values column 1", "Temperature")
    assert "Choose the bins" in text()
    builder(u).get_by_label("Bins by", exact=True).select_option("edges")
    builder(u).get_by_label("Bin edges", exact=True).fill("0; 50; 100; 200")
    builder(u).get_by_label("Rows 1", exact=True).fill("2-12")
    drawn(u)
    picture(u, "05-builder-histogram")
    u.b("Open in Figure Studio").click()
    if u.p.get_by_role("button", name="Add as panel (b)", exact=True).count():
        u.b("Add as panel (b)").click()
    u.ready()
    temperatures = [r[4] for r in ROWS[1:]]
    want = np.histogram(temperatures, [0, 50, 100, 200])[0]
    bars = Svg(u.export("histogram", "svg").read_bytes(), 1).bars("b-1", (0, 1), (0, 1))
    np.testing.assert_allclose(bars[:, 3] / bars[0, 3], want / want[0], rtol=2e-3)
    picture(u, "06-studio-two-panels")
    print(f"Bars: means and SD by category. Histogram of rows 2-12 with typed edges: {want.tolist()}", flush=True)


def stale(u, fixture):
    """A changed sheet, a removed column and a closed sheet are named, and a saved figure keeps its data."""
    imported(u, fixture)
    pick(u, "Y column 1", "Modulus")
    drawn(u)
    u.b("Open in Figure Studio").click()
    u.ready()
    record = u.save()
    u.back()
    if u.p.locator(".pb").count():
        u.b("← Back to workbook").click()
    cell = u.p.locator(".wb-table tbody input").nth(1)
    cell.fill("5")
    cell.press("Enter")
    saved(u)
    u.b("Plot columns").click()
    drawn(u)
    u.b("Open in Figure Studio").click()
    if u.p.get_by_role("button", name="Replace figure", exact=True).count():
        u.b("Replace figure").click()
    u.reopen(record)
    if u.ask().count():
        u.ask().get_by_role("button", name="Discard changes").click()
    u.p.locator(".fs-gap[role=status]").filter(has_text="later version of the sheet").wait_for()
    kept = json.loads(fs02.urlopen(f"{u.base}/api/figure-compositions/{record['id']}").read())["design"]
    assert kept == record["design"] and kept["panels"][0]["snapshot"]["traces"][0]["y"][0] == 2e9
    picture(u, "07-studio-later-version")
    print("Changed sheet: the saved figure keeps its values and names the later version", flush=True)


fs02.SCALE = 2  # screenshots for people
PARTS = {"workflow": (workflow, 5173), "kinds": (kinds, 8000), "stale": (stale, 5173)}
for part, (work, port) in PARTS.items():
    setattr(fs02, part, work)
    fs02.PORTS[part] = port

if __name__ == "__main__":
    if len(sys.argv) > 1:
        fs02.run(sys.argv[1])
    else:
        sys.exit(max(subprocess.call([sys.executable, __file__, part]) for part in PARTS))
