"""FS-05 CP3. Figure legend, exact plot areas, ticks, marker spacing and titles. Every data point stays drawn."""
import copy
import re
from xml.etree import ElementTree

import numpy as np
import pytest

from tests.test_fs04_mechanical_transfer import sent, ws  # noqa: F401
from tests.test_fs04_publication import fig, panels  # noqa: F401
from tests.test_fs05_editing import calculated, fits  # noqa: F401
from tests.test_v2_figure_composer import fixture  # noqa: F401
from vitrifit2.figure_composer import normalize_design, render_composition

@pytest.fixture
def listed(panels):  # noqa: F811
    for p in panels[:2]:
        p["legend"] = True
    return panels


PAGE = {"pub_preset": "Custom", "pub_w": 17.78, "pub_h": 13.5}
NS = "{http://www.w3.org/2000/svg}"


def svg(design, store=None):
    return ElementTree.fromstring(render_composition(store, design, "svg")[0])


def look(design, store=None):
    out = {}
    manifest = render_composition(store, design, "png", 300, preview=True, studio=out)[3]
    return out["geometry"], out["checks"], manifest["panels"]


def group(root, name):
    return next(g for g in root.iter(NS + "g") if g.get("id") == name)


def words(node):
    """Texts of a node. Marked text is written one character per tspan, so it is joined."""
    return ["".join(t.itertext()).strip().replace("\n", "") for t in node.iter(NS + "text")]


def page_legend(root):
    return next(g for g in group(root, "figure_1") if g.get("id") == "legend_1")


@pytest.mark.parametrize("place", ["below", "above", "right"])
def test_one_legend_for_the_figure_lies_outside_the_panels(listed, place):  # noqa: F811
    d = fig(listed, **PAGE, pub_shared_legend=place)
    geometry, checks, _ = look(d)
    box = geometry[0]["shared_legend"]
    assert not any("legend" in g for g in geometry)
    assert 0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1
    for g in geometry:
        for other in [g["box"], *g["axes"].values()]:
            assert box[2] <= other[0] + 1e-4 or box[0] >= other[2] - 1e-4 or box[3] <= other[1] + 1e-4 or box[1] >= other[3] - 1e-4
    assert next(c for c in checks if c["rule"] == "overlapping text")["status"] == "PASS"


def test_equal_entries_join_and_equal_names_with_another_look_name_their_panel(panels):  # noqa: F811
    two = [panels[1], copy.deepcopy(panels[1])]
    for p in two:
        p["legend"] = True
    names = [t["label"] for t in two[0]["snapshot"]["traces"] if t["visible"] and t["inLegend"]]
    d = fig(two, **PAGE, pub_shared_legend="below")
    assert words(page_legend(svg(d))) == names
    two[1]["snapshot"]["traces"][0]["color"] = "#00aa00"
    first, *rest = names
    assert words(page_legend(svg(d))) == [first + " (a)", *rest, first + " (b)"]
    two[1]["legend"] = False  # a panel can be left out
    assert words(page_legend(svg(d))) == names


def test_calculated_panels_share_a_legend_and_keep_typed_names(fits):  # noqa: F811
    store, runs = fits
    d = {"columns": 2, "style": {**PAGE, "pub_shared_legend": "below"}, "panels": [
        *calculated(runs, title="First")["panels"], *calculated(runs, "kinetics")["panels"]]}
    name = look(d, store)[0][0]["curves"][0]["name"]
    d["panels"][0]["curve_styles"] = {"sources": runs, "items": [{"index": 0, "name": name, "label": "Cold $x$"}]}
    root = svg(d, store)
    assert "Cold $x$" in words(page_legend(root)) and "First" in words(root)
    assert len(page_legend(root)) and not any(g.get("id") == "legend_1" for a in ("axes_1", "axes_2") for g in group(root, a))


def test_a_legend_too_wide_for_the_page_is_refused(panels):  # noqa: F811
    p = copy.deepcopy(panels[1])
    p["legend"] = True
    p["snapshot"]["traces"][0]["label"] = "W" * 130
    with pytest.raises(ValueError, match="shared legend"):
        render_composition(None, fig([p], pub_w=8., pub_h=8., pub_shared_legend="below"), "svg")


def test_plot_areas_get_exactly_the_chosen_size(panels):  # noqa: F811
    geometry = look(fig(panels, **PAGE, pub_plot_w_mm=50, pub_plot_h_mm=38.5))[0]
    for g in geometry:
        left, top, right, bottom = g["box"]
        assert abs((right - left) * 177.8 - 50) < 1e-6 and abs((bottom - top) * 135 - 38.5) < 1e-6
    boxes = [g["box"] for g in geometry]
    assert all(boxes[i][k] == pytest.approx(boxes[j][k], abs=1e-9) for i, j, k in ((0, 1, 1), (2, 3, 1), (0, 2, 0), (1, 3, 0)))
    paths = [e.get("d") for e in group(svg(fig(panels, **PAGE, pub_plot_w_mm=50, pub_plot_h_mm=38.5)), "axes_1").iter(NS + "path")]
    x = [float(v) for v in re.findall(r"[ML] ([\d.]+) ", paths[0])]
    assert (max(x) - min(x)) * 25.4 / 72 == pytest.approx(50, abs=1e-4)  # the frame in the file
    with pytest.raises(ValueError, match="can be at most .* mm wide"):
        look(fig(panels, **PAGE, pub_plot_w_mm=90))


def test_marker_spacing_and_open_markers_keep_every_point_on_the_line(panels):  # noqa: F811
    p = copy.deepcopy(panels[1])
    trace = p["snapshot"]["traces"][0]
    n = len(trace["x"])
    trace.update(marker="circle", dash="solid")

    def parts(**change):
        trace.update(change)
        root = group(svg(fig([p], **PAGE, pub_all_vertices=True)), "axes_1")
        lines = [e for e in root.iter(NS + "path") if e.get("clip-path") and len(re.findall("[ML]", e.get("d"))) == n]
        uses = [g for g in root if len(list(g.iter(NS + "use"))) > 1 and g.get("id", "").startswith("line2d")]
        return lines[0].get("d"), max(len(list(g.iter(NS + "use"))) for g in uses)

    line, marks = parts()
    assert marks == n
    thin, fewer = parts(markEvery=10, fill="open")
    assert thin == line and fewer == int(np.ceil(n / 10))
    notes = look(fig([p], **PAGE))[2][0]["limitations"]
    assert any("1 in 10 points" in v and "all points" in v for v in notes)
    trace["dash"] = "none"
    with pytest.raises(ValueError, match="every point stays drawn"):
        svg(fig([p], **PAGE))


@pytest.mark.parametrize("bad", [0, -3, 2.5, True, "5"])
def test_impossible_marker_spacing_is_refused(panels, bad):  # noqa: F811
    p = copy.deepcopy(panels[1])
    p["snapshot"]["traces"][0].update(marker="circle", markEvery=bad)
    with pytest.raises(ValueError):
        svg(fig([p], **PAGE))


def test_all_vertices_are_written_only_on_request(panels):  # noqa: F811
    def longest(**style):
        return max(len(re.findall("[ML]", e.get("d"))) for e in group(svg(fig([panels[1]], **PAGE, **style)), "axes_1").iter(NS + "path") if e.get("clip-path"))
    n = max(len(t["x"]) for t in panels[1]["snapshot"]["traces"] if t["visible"])
    assert longest(pub_all_vertices=True) == n >= longest()


def test_ticks_follow_the_figure_style_on_both_y_axes(panels):  # noqa: F811
    def marks(**style):
        root = svg(fig([panels[0]], **PAGE, **style))
        return {e.get("d").replace("\n", " ").strip() for e in root.iter(NS + "path") if e.get("id") and re.fullmatch(r"M 0 0 \s*L \S+ \S+", e.get("d").replace("\n", " ").strip())}
    lengths = {max(abs(float(v)) for v in d.split() if v not in "ML") for d in marks(pub_tick_len=6, pub_tick_dir="out")}
    assert lengths == {6., 3.75}
    assert {max(abs(float(v)) for v in d.split() if v not in "ML") for d in marks(pub_tick_len=6, pub_tick_dir="out", pub_minor_ticks=False)} == {6.}
    plain, more = (svg(fig([panels[1]], **PAGE, **s)) for s in ({}, {"pub_minor_ticks": True}))
    assert len(list(more.iter(NS + "use"))) > len(list(plain.iter(NS + "use")))


@pytest.mark.parametrize("bad", [{"pub_shared_legend": "left"}, {"pub_tick_dir": "up"}, {"pub_minor_ticks": 1}, {"pub_tick_len": 40},
                                 {"pub_legend_cols": 2.5}, {"pub_plot_w_mm": 2}, {"pub_all_vertices": "yes"}])
def test_unknown_layout_values_are_refused(panels, bad):  # noqa: F811
    with pytest.raises(ValueError):
        normalize_design(fig(panels, **PAGE, **bad))
