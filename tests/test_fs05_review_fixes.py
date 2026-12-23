"""The three findings of the independent FS-05 review of d0b0f1c. Each test follows its reproducer."""
import copy
import io
import json
import re
import zlib

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from tests.test_fs04_mechanical_transfer import sent, ws  # noqa: F401
from tests.test_fs04_publication import fig, panels  # noqa: F401
from tests.test_fs05_editing import calculated, studio
from tests.test_fs05_exports import curve, dense, rule
from tests.test_fs05_layout import NS, PAGE, group, look, svg
from tests.test_v2_figure_composer import fixture  # noqa: F401
from vitrifit2 import api
from vitrifit2.figure_composer import normalize_design, render_composition
from vitrifit2.mechanical_panel import coordinates_digest
from vitrifit2.science import fit_saved_curve
from vitrifit2.snapshot_panel import lonely_points, marked_points

ROOT = "/api/figure-compositions"


# Finding 1: a name typed for one source is never drawn on another one, and the figure says so.

@pytest.fixture
def films(fixture):  # noqa: F811
    """Two samples with the same name, one saved fit each at 120 °C."""
    store, t, runs = fixture[0], np.geomspace(.02, 300, 160), []
    for project, tau in (("Unaged", 40), ("Aged", 4)):
        c, = store.import_experiment(store.create_sample(store.create_project(project), "Film"), project + ".csv", project.encode(), [
            {"source_curve_id": project, "temperature_c": 120, "time_s": t.tolist(), "modulus_mpa": np.exp(-t / tau).tolist()}])["curve_ids"]
        runs.append(fit_saved_curve(store, c, "Maxwell")["run_id"])
    return store, runs


def named(store, runs, label="Reference (unaged)"):
    (g,), _ = studio(store, calculated(runs))
    return {"sources": runs, "items": [{"index": 0, "name": g["curves"][0]["name"], "label": label, "color": "#aa0000"}]}


def unused(entry):
    return [n for n in entry.get("disclosures") or [] if "other sources are not used" in n]


def test_a_changed_source_drops_the_name_and_says_so(films):
    store, (first, second) = films
    settings = named(store, [first])
    (g,), (entry,) = studio(store, calculated([first], curve_styles=settings))
    assert not unused(entry)
    # The same curve text and place, another source.
    (g,), (entry,) = studio(store, calculated([second], curve_styles=settings))
    assert g["curves"][0]["name"] == settings["items"][0]["name"] and g["curves"][0]["text"] == "Film · 120 °C"
    assert len(unused(entry)) == 1 and "“Reference (unaged)”" in unused(entry)[0]


@pytest.mark.parametrize("change", ["added", "removed", "reordered"])
def test_every_other_set_of_sources_gives_the_notice(films, change):
    store, runs = films
    before, after = {"added": (runs[:1], runs), "removed": (runs, runs[1:]), "reordered": (runs, runs[::-1])}[change]
    design = calculated(after, curve_styles=named(store, before))
    for shared in ({}, {"pub_shared_legend": "below"}):
        design["style"].update(shared)
        content, _, saved, manifest = render_composition(store, design, "svg")
        assert "Reference" not in content.decode() and "#aa0000" not in content.decode()
        assert unused(manifest["panels"][0]) and "curve_styles" not in saved["panels"][0]


def test_entries_without_a_setting_give_no_notice(films):
    store, runs = films
    design = calculated(runs[1:], curve_styles={"sources": runs[:1], "items": [{"index": 0, "name": "Film · 120 °C"}]})
    assert not studio(store, design)[1][0].get("disclosures")


def test_preview_record_and_versions_carry_the_notice(films):
    store, (first, second) = films
    settings = named(store, [first])
    own, other = calculated([first], curve_styles=settings), calculated([second], curve_styles=settings)
    api.app.dependency_overrides[api.get_store] = lambda: store
    try:
        http = TestClient(api.app)
        kept = http.post(ROOT, json={**own, "name": "Film"}).json()
        shown = http.post(ROOT + "/studio-preview", json=other)
        assert any("Reference (unaged)" in n for n in shown.json()["notices"])
        assert "Reference (unaged)" in http.post(ROOT + "/preview", json=other).headers["X-VitriFit-Notices"]
        newer = http.post(f"{ROOT}/{kept['id']}/versions", json={**other, "name": "Film"}).json()
        assert unused(newer["provenance"]["panels"][0]) and "curve_styles" not in newer["design"]["panels"][0]
        assert newer["design"]["panels"][0]["run_ids"] == [second]
        again = http.get(f"{ROOT}/{kept['id']}").json()
        assert again["design"] == kept["design"] and again["design"]["panels"][0]["curve_styles"] == settings
        text = {i: http.get(f"{ROOT}/{i}/export?fmt=svg&dpi=300").text for i in (kept["id"], newer["id"])}
        assert "Reference (unaged)" in text[kept["id"]] and "Reference" not in text[newer["id"]]
    finally:
        api.app.dependency_overrides.pop(api.get_store, None)


# Finding 2: a point that no line reaches keeps its marker.

def gapped(panel, y, x=None, every=10, **trace):
    t = panel["snapshot"]["traces"][0]
    panel["snapshot"]["traces"] = [t]
    t.update(x=list(map(float, x if x is not None else range(len(y)))), y=y, rows=list(range(2, len(y) + 2)), marker="circle", dash="solid", markEvery=every, **trace)
    t["pin"].update(points=len(y), sent_sha256=coordinates_digest(t))
    return panel


def line(root, color):
    """(path commands, marker places) of the curve in panel (a)."""
    for g in group(root, "axes_1").iter(NS + "g"):
        path = g.find(NS + "path")
        if g.get("id", "").startswith("line2d") and path is not None and path.get("clip-path") and color in path.get("style").lower():
            return re.findall(r"([ML]) (-?[\d.]+) (-?[\d.]+)", path.get("d")), [(float(u.get("x")), float(u.get("y"))) for u in g.iter(NS + "use")]


def pdf_markers(content, height):
    """Places of every marker series, read from the drawing commands. Each place is a step from the one before."""
    out = []
    for packed in re.findall(rb"stream\r?\n(.*?)\r?\nendstream", content, re.S):
        try:
            text = zlib.decompress(packed).decode("latin-1")
        except zlib.error:
            continue
        for series in re.findall(r"(?:1 0 0 1 -?[\d.]+ -?[\d.]+ cm\s+/M\d+ Do\s+)+", text):
            places = np.cumsum([[float(a), float(b)] for a, b in re.findall(r"1 0 0 1 (\S+) (\S+) cm", series)], axis=0)
            out.append([(x, height - y) for x, y in places])
    return out


SIGNAL = [None if row in (12, 14) else float(1e6 * (5 + 3 * np.sin(row / 4))) for row in range(1, 32)]


def test_a_point_between_gaps_keeps_its_marker_in_every_format(panels):  # noqa: F811
    p = gapped(panels[1], SIGNAL, every=1)
    color = p["snapshot"]["traces"][0]["color"].lower()
    all_lines, all_marks = line(svg(fig([p], **PAGE)), color)
    assert len(all_marks) == 29
    p["snapshot"]["traces"][0]["markEvery"] = 10
    lines, marks = line(svg(fig([p], **PAGE)), color)
    assert marks == [all_marks[0], all_marks[10], all_marks[11], all_marks[18], all_marks[28]]  # rows 1, 11, 13, 21 and 31
    assert lines == all_lines and [c for c, *_ in lines].count("M") == 3  # two gaps stay two gaps
    x, y = (round(v * 300 / 72) for v in all_marks[11])
    for fmt in ("png", "tiff"):
        im = Image.open(io.BytesIO(render_composition(None, fig([p], **PAGE), fmt)[0])).convert("L")
        assert min(im.getpixel((x + i, y + j)) for i in range(-9, 10) for j in range(-9, 10)) < 200
    in_pdf = pdf_markers(render_composition(None, fig([p], **PAGE), "pdf")[0], PAGE["pub_h"] / 2.54 * 72)
    assert any(len(found) == len(marks) and np.allclose(found, marks, atol=.01) for found in in_pdf), in_pdf
    note, = [n for n in look(fig([p], **PAGE))[2][0]["limitations"] if "1 in 10" in n]
    assert "all points except 1 between gaps, which keeps a marker" in note


def test_a_value_hidden_by_a_log_axis_isolates_its_neighbour(panels):  # noqa: F811
    p = gapped(panels[1], [1e6, 2e6, -1e6, 3e6, 0., 2e6, 4e6, 5e6])
    p["snapshot"]["axes"]["y1"]["scale"] = "log"
    _, marks = line(svg(fig([p], **PAGE)), p["snapshot"]["traces"][0]["color"].lower())
    assert len(marks) == 2


def test_places_of_points_without_a_line():
    nan, x = np.nan, np.arange(9.)
    y = np.array([1, nan, 2, 3, nan, 4, nan, nan, 5])
    assert lonely_points(x, y) == [0, 5, 8]
    assert marked_points(x, y, 4) == [0, 4, 5, 8]
    assert lonely_points(np.array([1., 1, nan, 2, 3]), np.array([2., 2, 1, 1, 1])) == [0]  # a line without length
    whole = np.arange(9.)
    assert [marked_points(x, whole, n) for n in (None, 1, 4)] == [None, 1, 4] and marked_points(x, y, 1) == 1
    assert lonely_points(x, np.full(9, nan)) == []


# Finding 3: left-out vertices are stated next to manual limits. The saved data stay complete.

def hidden_end(panel, lo=0., hi=1.39):
    p = dense(panel)
    p["snapshot"]["traces"] = p["snapshot"]["traces"][:1]
    p["snapshot"]["traces"][0]["marker"] = "none"
    p["snapshot"]["axes"]["x"].update(rangeMode="manual", min=lo * 100, max=hi * 100)  # fractions on an axis in %
    return p


@pytest.mark.parametrize("lo,hi", [(0., 1.39), (.4, 1.), (-.1, 1.5)])
def test_left_out_vertices_are_stated_with_manual_limits(panels, lo, hi):  # noqa: F811
    p = hidden_end(panels[1], lo, hi)
    color, x = p["snapshot"]["traces"][0]["color"], np.array(p["snapshot"]["traces"][0]["x"])
    normal, every = fig([p], **PAGE), fig([p], **PAGE, pub_all_vertices=True)
    short, full = (len(curve(svg(d), "axes_1", color)) for d in (normal, every))
    inside = int(((x >= lo) & (x <= hi)).sum())
    assert short < full and 0 <= full - inside <= 2  # the line goes on to the neighbours outside
    assert f"(a) {short:,} of {full:,} vertices" in rule(normal, "line vertices")["detail"]
    assert rule(every, "line vertices")["detail"] == "SVG and PDF contain a vertex for every point inside the axes"
    for d in (normal, every):
        where = rule(d, "data inside the axes")
        assert (f"{len(x) - inside} of 20001" in where["detail"]) == (inside < len(x)) and where["status"] == ("WARN" if inside < len(x) else "PASS")


def test_stated_vertices_match_the_file_with_y_limits_and_gaps(panels):  # noqa: F811
    p = hidden_end(panels[1])
    t = p["snapshot"]["traces"][0]
    t["y"][5000] = t["y"][5002] = None
    t["pin"]["sent_sha256"] = coordinates_digest(t)
    p["snapshot"]["axes"]["y1"].update(rangeMode="manual", min=2, max=7)
    normal, every = fig([p], **PAGE), fig([p], **PAGE, pub_all_vertices=True)
    short, full = (len(curve(svg(d), "axes_1", t["color"])) for d in (normal, every))
    assert short < full and f"{short:,} of {full:,}" in rule(normal, "line vertices")["detail"]


def test_a_short_line_with_hidden_points_is_not_called_thinned(panels):  # noqa: F811
    p = gapped(panels[1], [1e6 * v for v in (1, 5, 2, 7, 1, 8)], every=1)
    p["snapshot"]["axes"]["x"].update(rangeMode="manual", min=0, max=350)
    assert "a vertex for every point inside" in rule(fig([p], **PAGE), "line vertices")["detail"]


def test_both_exports_keep_the_same_data_and_draw_the_same_picture(panels):  # noqa: F811
    p = hidden_end(panels[1])
    source, records, pictures = copy.deepcopy(p["snapshot"]), [], []
    for extra in ({}, {"pub_all_vertices": True}):
        d = fig([p], **PAGE, **extra)
        saved = normalize_design(d)
        records.append(json.dumps(saved["panels"], sort_keys=True))
        pictures.append(np.asarray(Image.open(io.BytesIO(render_composition(None, d, "png")[0])).convert("L"), dtype=int))
        assert render_composition(None, d, "pdf")[0].startswith(b"%PDF")
        assert any("143 of 20001 point(s) outside the axis limits, not drawn. Source data retained." in n for n in look(d)[2][0]["disclosures"])
    assert records[0] == records[1] and json.loads(records[0])[0]["snapshot"] == source
    assert (abs(pictures[0] - pictures[1]) > 128).mean() < 1e-4
