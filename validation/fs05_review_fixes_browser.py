"""The three findings of the independent FS-05 review of d0b0f1c, step by step in Chromium. Synthetic, isolated library.

    OUT=shots python validation/fs05_review_fixes_browser.py            # all parts
    OUT=shots python validation/fs05_review_fixes_browser.py labels     # one part

Each part writes what it saw to facts-<part>.json before it judges, so that the same script shows a build that fails.
"""
import csv
import json
import re
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validation import fs02_figure_stability_browser as fs02  # noqa: E402
from validation.fs04_publication_browser import settle, watch  # noqa: E402
from validation.fs05_studio_browser import rest, stored, studio, versioned  # noqa: E402

SVG = "{http://www.w3.org/2000/svg}"


def seed(folder, own=fs02.seed):
    """Two samples with the same name, each with one saved Maxwell fit at 120 °C."""
    from vitrifit2.persistence import VitriFitStore
    from vitrifit2.science import fit_saved_curve
    result, store = own(folder), VitriFitStore(folder)
    t = np.geomspace(.02, 300, 160)
    for project, tau in (("Unaged", 40), ("Aged", 4)):
        curve, = store.import_experiment(store.create_sample(store.create_project(project), "Film"), project + ".csv", project.encode(), [
            {"source_curve_id": project, "temperature_c": 120, "time_s": t.tolist(), "modulus_mpa": np.exp(-t / tau).tolist()}])["curve_ids"]
        fit_saved_curve(store, curve, "Maxwell")
    return result


def judge(part, facts, wanted):
    facts = {"seen": facts, "wrong": [k for k, v in wanted.items() if facts[k] != v]}
    (fs02.OUT / f"facts-{part}.json").write_text(json.dumps(facts, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(facts, indent=1, ensure_ascii=False), flush=True)
    assert not facts["wrong"], facts["wrong"]


def labels(u, _):
    """A curve name and look typed for one source, then the source is replaced."""
    watch(u)
    studio(u)
    u.p.locator(".composer-panel").nth(1).get_by_role("button", name="Remove").click()
    rows = u.p.locator(".composer-panel").nth(0).locator(".composer-source label").filter(has_text="Film")
    first, second = rows.nth(0).locator("input"), rows.nth(1).locator("input")
    shown = lambda: [n for n in u.p.locator(".fs-artwork p[role=status]").all_inner_texts() if "not used" in n]
    names = lambda: u.p.locator(".fs-traces button").all_inner_texts()
    label = u.p.get_by_label("Curve label")
    first.check()
    u.b("Preview composition").click()
    rest(u)
    label.fill("Reference (unaged)")
    u.f("Curve color").fill("#aa0000")
    rest(u)
    facts = {"unchanged source keeps its name": label.input_value() == "Reference (unaged)", "notice without a change": bool(shown())}
    u.view("Sources")
    first.uncheck()
    second.check()
    u.view("Figure")
    rest(u)
    facts.update({"inspector shows the old name": "Reference" in "".join(names()) or "Reference" in label.input_value(),
                  "notice after the change": any("Reference (unaged)" in n for n in shown())})
    u.p.screenshot(path=fs02.OUT / "labels-after-change.png", full_page=True)

    # The first source again, without an edit in between: its name is still there.
    u.view("Sources")
    second.uncheck()
    first.check()
    u.view("Figure")
    rest(u)
    facts["name returns with its source"] = label.input_value() == "Reference (unaged)" and not shown()
    u.view("Sources")
    first.uncheck()
    second.check()
    u.view("Figure")
    rest(u)
    u.f("Curve color").fill("#0000aa")
    rest(u)
    u.p.get_by_label("Figure project name").fill("Aged film")
    record = u.saving(u.b("Save new figure project"))
    items = record["design"]["panels"][0]["curve_styles"]["items"]
    content = fs02.urlopen(f"{u.base}/api/figure-compositions/{record['id']}/export?fmt=svg&dpi=300").read().decode()
    facts.update({"settings saved for the new source": [{k: v for k, v in i.items() if k != "name"} for i in items],
                  "old name in the SVG": "Reference" in content, "new colour in the SVG": "#0000aa" in content.lower(),
                  "sources of the settings are the sources of the panel": record["design"]["panels"][0]["curve_styles"]["sources"] == record["design"]["panels"][0]["run_ids"]})

    # An intentional name on an unchanged source survives saving, a version, undo and reopening.
    label.fill("Aged 24 h")
    rest(u)
    newer = versioned(u, u.b("Save changes"))
    label.fill("Typing error")
    rest(u)
    u.b("Undo").click()
    rest(u)
    facts.update({"undo gives": label.input_value(), "version": newer["version"], "name in version 2": newer["design"]["panels"][0]["curve_styles"]["items"][0].get("label"),
                  "version 1 unchanged": stored(u, record["id"])["design"] == record["design"]})
    judge("labels", facts, {"unchanged source keeps its name": True, "notice without a change": False, "inspector shows the old name": False, "notice after the change": True,
                            "name returns with its source": True, "settings saved for the new source": [{"index": 0, "color": "#0000aa"}], "old name in the SVG": False,
                            "new colour in the SVG": True, "sources of the settings are the sources of the panel": True, "undo gives": "Aged 24 h", "version": 2,
                            "name in version 2": "Aged 24 h", "version 1 unchanged": True})


def workbook(u, name, rows):
    path = fs02.OUT / (name + ".csv")
    with path.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([["Time", "Signal"], ["s", "MPa"], *rows])
    watch(u)
    u.p.goto(u.base)
    u.b("Workbook").click()
    u.sheet(path, ["Time", "Stress"])
    u.send()
    settle(u)


def lines(path):
    """Curves of an SVG: (vertices, markers) of every group that is clipped to the axes."""
    out = []
    for g in ElementTree.parse(path).getroot().iter(SVG + "g"):
        drawn = g.find(SVG + "path")
        if g.get("id", "").startswith("line2d") and drawn is not None and drawn.get("clip-path"):
            out.append((re.findall(r"([ML]) (-?[\d.]+) (-?[\d.]+)", drawn.get("d")), [(float(e.get("x")), float(e.get("y"))) for e in g.iter(SVG + "use")]))
    return max(out, key=lambda c: len(c[0]))


def gaps(u, _):
    """31 rows, two of them blank around one measured point. A marker at every tenth point."""
    from PIL import Image
    workbook(u, "gaps", [[i, "" if i + 1 in (12, 14) else round(5 + 3 * np.sin(i / 4), 4)] for i in range(31)])
    u.f("Marker style").select_option("circle")
    settle(u)
    vertices, marks = lines(u.export("gaps-all-markers", "svg"))
    lonely = marks[11]  # row 13. The blank rows have no marker
    u.f("Marker spacing").fill("10")
    settle(u)
    after, thin = lines(u.export("gaps-thinned", "svg"))
    seen = {}
    for fmt in ("png", "tiff"):
        im = Image.open(u.export("gaps-thinned", fmt)).convert("RGB")
        x, y = (round(v * 300 / 72) for v in lonely)
        seen[fmt] = min(im.getpixel((x + dx, y + dy))[0] for dx in (-1, 0, 1) for dy in (-1, 0, 1)) < 128
    u.shot("gaps")
    record = u.design()
    judge("gaps", {"markers with spacing 1": len(marks), "markers with spacing 10": len(thin), "isolated point has a marker in SVG": lonely in thin,
                   "in PNG": seen["png"], "in TIFF": seen["tiff"], "same line": after == vertices, "separate lines": [c for c, *_ in after].count("M"),
                   "says that every point is on the line": "The line passes through all points." in json.dumps(record, ensure_ascii=False)
                   or "The line, the file and the saved data keep all" in u.p.get_by_role("region", name="Panel properties").inner_text(),
                   "rows in Data JSON": len(record["design"]["panels"][0]["snapshot"]["traces"][0]["x"])},
          {"markers with spacing 1": 29, "markers with spacing 10": 5, "isolated point has a marker in SVG": True, "in PNG": True, "in TIFF": True, "same line": True,
           "separate lines": 3, "says that every point is on the line": False, "rows in Data JSON": 31})


def limits(u, _):
    """20,001 points with manual X limits that hide the last ones, exported with and without every vertex."""
    x = np.linspace(0, 1.4, 20001)
    workbook(u, "dense", np.column_stack([x, 8 * (1 - np.exp(-6 * x)) + .1 * np.sin(40 * x)]).tolist())
    u.f("Marker style").select_option("none")
    u.part("Edit X axis")
    u.p.locator("[data-part=axis-x] label").filter(has_text="X range").locator("select").select_option("manual")
    settle(u)
    axis = u.p.locator("[data-part=axis-x]")
    axis.get_by_label("X minimum (s)").fill("0")
    axis.get_by_label("X maximum (s)").fill("1.39")
    settle(u)
    note = lambda: u.p.locator(".fs-export-notes").inner_text()
    short, said, normal = len(lines(u.export("limits", "svg"))[0]), note(), u.design()
    u.shot("limits")
    u.fold("Spacing, panel letters and axis lines")
    u.p.get_by_role("checkbox", name="Write every data point").check()
    settle(u)
    full, said_full, every = len(lines(u.export("limits-every-point", "svg"))[0]), note(), u.design()
    values = [d["design"]["panels"][0]["snapshot"] for d in (normal, every)]
    judge("limits", {"vertices": short, "vertices with every point": full, "note": said.split(" SVG text")[0], "note gives both numbers": f"{short:,} of {full:,}" in said,
                     "note with every point": said_full.split(" SVG text")[0], "every point is said to be complete": "a vertex for every point inside the axes" in said_full,
                     "Data JSON has the same values": values[0] == values[1] and len(values[0]["traces"][0]["x"]) == 20001,
                     "Data JSON warnings": [normal["warnings"], every["warnings"]],
                     "Data JSON names the hidden points": all(any("143 of 20001 point(s) outside" in w for w in d["warnings"]) for d in (normal, every))},
          {"note gives both numbers": True, "every point is said to be complete": True, "Data JSON has the same values": True, "Data JSON names the hidden points": True})


PARTS = {"labels": (labels, 5173), "gaps": (gaps, 8000), "limits": (limits, 5173)}
fs02.seed = seed
for part, (work, port) in PARTS.items():
    setattr(fs02, part, work)
    fs02.PORTS[part] = port

if __name__ == "__main__":
    if len(sys.argv) > 1:
        fs02.run(sys.argv[1])
    else:
        sys.exit(max([subprocess.call([sys.executable, __file__, part]) for part in PARTS]))
