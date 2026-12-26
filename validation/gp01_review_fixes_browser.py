"""The findings of the independent review of generic plots (608d6d5), step by step in Chromium. Synthetic, isolated library.

    OUT=shots python validation/gp01_review_fixes_browser.py            # all parts
    OUT=shots python validation/gp01_review_fixes_browser.py limits     # one part

Each part writes what it saw to facts-<part>.json before it judges, so that the same script shows a build that fails.
"""
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.gp01_helpers import Svg  # noqa: E402
from validation import fs02_figure_stability_browser as fs02  # noqa: E402
from validation import gp01_generic_plot_browser as gp01  # noqa: E402
from validation.fs05_review_fixes_browser import judge  # noqa: E402
from validation.gp01_generic_plot_browser import builder, drawn, imported, panel, pick, picture, saved  # noqa: E402

gp01.HEAD = [["Place", "Height", "Place error", "Height error", "Tenth", "Pairs", "Group", "Minutes"], ["s", "MPa", "s", "MPa", "1", "s", "", "min"]]
gp01.ROWS = [[i + 1, i + 1, [1, "", 1][i % 3], [1.5, .2, .3][i % 3], i / 10, [.5, .6, 1.5, 1.6, 2.5, 2.6][i % 6], "AABBC"[i % 5], (i + 1) * 10 / 60] for i in range(11)]
OWN = ("Source not saved", "Unit not set")


def choose(u, kind, rows, **columns):
    """One curve in the Workbook builder. Columns are named by the label of their field."""
    builder(u).get_by_label("Plot type", exact=True).select_option(kind)
    for label, name in columns.items():
        pick(u, label.replace("_", " ") + " 1", name)
    builder(u).get_by_label("Rows 1", exact=True).fill(rows)


def limit(where, side, low, high):
    """Manual limits of one axis in the Workbook builder."""
    field = where.get_by_label(side + " range")
    if not field.is_visible():
        where.locator("summary", has_text=re.compile(rf"^{side}\b")).first.click()
    field.select_option("manual")
    where.get_by_label(side + " minimum").fill(str(low))
    where.get_by_label(side + " maximum").fill(str(high))


def warned(u):
    drawn(u)
    u.p.wait_for_timeout(300)
    return [n for n in u.p.locator(".pb-body .pb-note").all_inner_texts() if not any(o in n for o in OWN)]


def studio(u):
    """Send the plot. It replaces the figure that is open, if there is one."""
    u.b("Open in Figure Studio").click()
    u.p.wait_for_timeout(500)
    for name in ("Replace figure", "Start new figure"):
        if u.b(name).count():
            u.b(name).click()
            if u.ask().count():
                u.ask().get_by_role("button", name="Discard changes").click()
            break
    rest(u)


def rest(u):
    u.p.wait_for_timeout(700)
    u.ready()


def checks(u):
    rest(u)
    u.part("Page and style")
    u.p.wait_for_function("()=>document.querySelector('.fs-preflight li')")
    return next(t for t in u.p.locator(".fs-preflight li").all_text_contents() if "data inside the axes" in t.lower())


def back(u):
    u.back()
    u.b("Plot columns").click()
    builder(u).wait_for()


def limits(u, _):
    """1. Bars and bins that the axis limits hide or cut."""
    imported(u)
    choose(u, "bar", "1-5", X_column="Place", Y_column="Height")
    builder(u).get_by_label("Bars show", exact=True).select_option("values")
    limit(builder(u), "X", 0, 2.5)
    facts = {"Workbook, bars, X 0 to 2.5": warned(u)}
    picture(u, "limits-bars")
    studio(u)
    record = u.save()
    facts["preflight, bars"] = "3 of 5" in checks(u)
    facts["saved with the figure"] = any("3 of 5 bar(s) outside" in n for n in record["provenance"]["panels"][0]["disclosures"])
    back(u)
    choose(u, "histogram", "1-6", Values_column="Pairs")
    builder(u).get_by_label("Bins by", exact=True).select_option("edges")
    builder(u).get_by_label("Bin edges", exact=True).fill("0; 1; 2; 3")
    limit(builder(u), "Left Y", 0, 1.5)
    facts["Workbook, bins of 2, Y to 1.5"] = warned(u)
    picture(u, "limits-bins")
    studio(u)
    facts["preflight, bins"] = "3 of 3" in checks(u)
    judge("limits", facts, {"Workbook, bars, X 0 to 2.5": ["⚠ Height · 3 of 5 bar(s) outside the axis limits, not drawn. Source data retained."],
                            "preflight, bars": True, "saved with the figure": True, "preflight, bins": True,
                            "Workbook, bins of 2, Y to 1.5": ["⚠ Pairs · 3 of 3 bin(s) with values are cut at the axis limits. Source data retained."]})


def edges(u, _):
    """2. Values 0, 0.1 … 1 in ten bins, by number and by width. Then 10, 20 … 110 s, stored in minutes as seconds / 60."""
    imported(u)
    choose(u, "histogram", "", Values_column="Tenth")
    facts = {}
    for how, field, value in (("count", "Number of bins", "10"), ("width", "Bin width", "0.1"), ("count of minutes", "Number of bins", "10")):
        if "minutes" in how:
            pick(u, "Values column 1", "Minutes")
        builder(u).get_by_label("Bins by", exact=True).select_option(how.split()[0])
        builder(u).get_by_label(field, exact=True).fill(value)
        warned(u)
        picture(u, "edges-" + how.replace(" ", "-"))
        studio(u)
        record = u.save()
        svg = Svg(u.export("edges-" + how.replace(" ", "-"), "svg").read_bytes())
        heights = svg.bars("a-1", (0, 1), (0, 1))  # only the ratios count
        size = heights[:, 3] - heights[:, 2]
        facts[how + ": counts in the record"] = record["provenance"]["panels"][0]["derived"][0]["counts"]
        facts[how + ": bar heights in the SVG"] = [round(float(v / size.min()), 2) for v in size]
        back(u)
    ones = [1] * 9 + [2]
    judge("edges", facts, {k: ones for k in facts})


def errors(u, _):
    """3. Error bars that are cut or missing."""
    imported(u)
    choose(u, "scatter", "1-3", X_column="Place", Y_column="Height", Error_column="Height error", X_error_column="Place error")
    limit(builder(u), "X", .5, 3.5)
    facts = {"X error cut and missing": warned(u)}
    picture(u, "errors-x")
    studio(u)
    facts["preflight"] = "Error bars" in checks(u)
    back(u)
    u.b("Start again from “Film series”").click()
    choose(u, "bar", "1-3", X_column="Place", Y_column="Height", Error_column="Height error")
    builder(u).get_by_label("Bars show", exact=True).select_option("values")
    drawn(u)
    studio(u)
    fields = panel(u)
    u.fold("Side, colour and bar start", "Left Y bar start")
    fields.get_by_label("Left Y bar start", exact=True).fill("0.1")
    fields.get_by_label("Left Y scale").select_option("log")
    rest(u)
    facts["bar error below zero, log Y"] = [re.sub(r"^\W*(a\) )?", "", n) for n in u.notices() if not any(o in n for o in OWN)]
    picture(u, "errors-bar-log")
    judge("errors", facts, {"X error cut and missing": ["⚠ Height · 1 point(s) without an X error value are shown without X error bar.",
                                                        "⚠ Height · 2 X error bar(s) are cut at the axis limits."],
                            "preflight": True,
                            "bar error below zero, log Y": ["Height · 1 error bar(s) reach zero or below and are cut on the log axis."]})


def means(u, _):
    """4. The error of a mean is chosen by a person, in the Workbook and in Figure Studio."""
    imported(u)
    u.f("Plot type").select_option("bar")
    u.f("X values").select_option("category")
    choose(u, "bar", "1-5", Category_column="Group", Y_column="Height")
    builder(u).get_by_label("Bars show", exact=True).select_option("mean")
    facts = {"Workbook asks": "Choose the error bars of the means" in builder(u).inner_text() and builder(u).get_by_label("Error of the mean", exact=True).input_value() == ""}
    pick(u, "Category column 1", "Place")
    builder(u).get_by_label("Bars show", exact=True).select_option("values")
    drawn(u)
    studio(u)
    fields = panel(u)
    fields.get_by_label("Bars show", exact=True).select_option("mean")
    u.p.wait_for_timeout(1500)
    chosen = fields.get_by_label("Error of the mean", exact=True)
    facts["Figure Studio asks"] = chosen.input_value() == ""
    facts["it says what is missing"] = "Choose the error bars of the means" in u.p.locator("body").inner_text()
    facts["saving is blocked"] = u.b("Save new figure").is_disabled()
    facts["export is blocked"] = u.b("Export figure").is_disabled()
    picture(u, "means-asks")
    chosen.select_option("sd")
    rest(u)
    facts["saved choice"] = u.save()["design"]["panels"][0]["snapshot"]["bars"]["error"]
    fields.get_by_label("Bars show", exact=True).select_option("sum")
    rest(u)
    fields.get_by_label("Bars show", exact=True).select_option("mean")
    u.p.wait_for_timeout(1200)
    facts["asked again after another rule"] = chosen.input_value() == ""
    chosen.select_option("none")
    rest(u)
    facts["no error bars can be chosen"] = u.design()["design"]["panels"][0]["snapshot"]["bars"]["error"]
    judge("means", facts, {k: {"saved choice": "sd", "no error bars can be chosen": "none"}.get(k, True) for k in facts})


def same(a, b):
    """Two exports of one figure. Dates and generated IDs of SVG and PDF do not count."""
    if a.suffix in (".png", ".tiff"):
        with Image.open(a) as p, Image.open(b) as q:
            return p.size == q.size and np.array_equal(np.asarray(p), np.asarray(q))

    def core(path):
        text = path.read_bytes()
        if path.suffix == ".pdf":
            return re.sub(rb"/(CreationDate|ModDate) \([^)]*\)|/ID \[.*?\]", b"", text, flags=re.S)
        text = re.sub(rb"<dc:date>.*?</dc:date>", b"", text)
        names = {}
        return re.sub(rb"\b[mp][0-9a-f]{10}\b", lambda m: names.setdefault(m[0], str(len(names)).encode()), text)
    return core(a) == core(b)


def revision(u, fixture):
    """The sheet is revised after a figure was saved. The figure reopens in a new page and exports as before."""
    imported(u, fixture)
    choose(u, "histogram", "", Values_column="Tenth")
    builder(u).get_by_label("Bins by", exact=True).select_option("count")
    builder(u).get_by_label("Number of bins", exact=True).fill("10")
    drawn(u)
    studio(u)
    back(u)
    u.b("Start again from “Film series”").click()
    choose(u, "bar", "1-5", X_column="Place", Y_column="Height", Error_column="Height error")
    builder(u).get_by_label("Bars show", exact=True).select_option("values")
    limit(builder(u), "X", 0, 3)
    drawn(u)
    u.b("Open in Figure Studio").click()
    u.b("Add as panel (b)").click()
    rest(u)
    record = u.save()
    formats = ("svg", "pdf", "png", "tiff")
    first = {f: u.export("revision-before", f) for f in formats}
    u.back()
    if builder(u).count():
        u.b("← Back to workbook").click()
    cells = u.p.locator(".wb-table tbody input")
    for column, value in ((1, "40"), (4, "0.55")):  # height and tenth of the first row
        cells.nth(column).fill(value)
        cells.nth(column).press("Enter")
    saved(u)

    u.accept = True
    u.p.goto(u.base)
    u.b("Figure Studio").first.click()
    u.b("Figure Composer").click()
    u.p.locator("select").filter(has_text="Choose saved composition").select_option(record["id"])
    rest(u)
    facts = {"same design": u.draft() == (record["name"], record["design"])}
    facts["names the later version"] = any("later version of the sheet" in n for n in u.notices())
    facts["keeps the warnings"] = any("bar(s) outside the axis limits" in n for n in u.notices())
    picture(u, "revision-reopened")
    second = {f: u.export("revision-after", f) for f in formats}
    facts["unchanged exports"] = [f for f in formats if same(first[f], second[f])]
    facts["counts"] = record["provenance"]["panels"][0]["derived"][0]["counts"]
    bars = Svg(second["svg"].read_bytes(), 1).bars("b-1", (0, 3), (0, 1))
    size = bars[:, 3] - bars[:, 2]
    facts["bar heights in panel (b)"] = [round(float(v / size[0]), 2) for v in size[:3]]
    judge("revision", facts, {"same design": True, "names the later version": True, "keeps the warnings": True, "unchanged exports": list(formats),
                              "counts": [1] * 9 + [2], "bar heights in panel (b)": [1, 2, 3]})


PARTS = {"limits": (limits, 5173), "edges": (edges, 8000), "errors": (errors, 5173), "means": (means, 8000), "revision": (revision, 5173)}
for part, (work, port) in PARTS.items():
    setattr(fs02, part, work)
    fs02.PORTS[part] = port

if __name__ == "__main__":
    if len(sys.argv) > 1:
        fs02.run(sys.argv[1])
    else:
        sys.exit(max(subprocess.call([sys.executable, __file__, part]) for part in PARTS))
