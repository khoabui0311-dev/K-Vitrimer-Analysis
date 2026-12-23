"""GP-01: plots of any workbook columns. Every expected position is worked out here, not read from the renderer.

The plot area is found in the exported SVG itself, and the entered axis limits turn page positions into values.
"""
import io
import json
import math
import random
import re

import numpy as np
import pytest
from PIL import Image

from tests.gp01_helpers import (COLORS, Svg, axis, bars, bins, column, design, limits, pdf_paths, plot, render, trace)
from tests.test_fs03_figure_records import client  # noqa: F401
from vitrifit2 import numeric_dataset as nd

T = [0.0, 1.0, 3.0, 2.0, 4.5]  # not sorted: the order of the rows is kept
V = [2.0, -1.0, 7.5, 3.25, 9.0]
CATS = ["Neat", "2 wt%", "5 wt%"]
near = lambda got, want, tol=2e-3: np.testing.assert_allclose(got, want, atol=tol)


# ------------------------------------------------------------ curves

def test_line_and_markers_pass_through_every_row_in_acquisition_order():
    svg = Svg(render(plot([trace(0, T, V)], x=limits(-1, 5, unit="s"), y1=limits(-2, 10)))[0])
    want = np.column_stack([T, V])
    near(svg.path("curve-a-1", (-1, 5), (-2, 10)), want)
    near(svg.markers("curve-a-1", (-1, 5), (-2, 10)), want)


def test_line_and_scatter_differ_only_in_what_is_drawn():
    line = Svg(render(plot([trace(0, T, V, marker="none")], x=limits(-1, 5, unit="s"), y1=limits(-2, 10)))[0])
    assert not list(line.ids("curve-a-1")[0].iter("{http://www.w3.org/2000/svg}use"))
    dots = Svg(render(plot([trace(0, T, V, dash="none")], x=limits(-1, 5, unit="s"), y1=limits(-2, 10)))[0])
    assert dots.ids("curve-a-1")[0].find("{http://www.w3.org/2000/svg}path") is None
    near(dots.markers("curve-a-1", (-1, 5), (-2, 10)), np.column_stack([T, V]))


@pytest.mark.parametrize("step, middle", [
    ("after", [(0, 2), (1, 2), (1, 4), (3, 4), (3, 1)]),
    ("before", [(0, 2), (0, 4), (1, 4), (1, 1), (3, 1)]),
    ("middle", [(0, 2), (.5, 2), (.5, 4), (2, 4), (2, 1), (3, 1)])])
def test_steps_change_where_chosen(step, middle):
    svg = Svg(render(plot([trace(0, [0, 1, 3], [2, 4, 1], step=step, marker="none")], x=limits(0, 4, unit="s"), y1=limits(0, 5)))[0])
    got = svg.path("curve-a-1", (0, 4), (0, 5))
    # Repeated vertices do not change the line.
    keep = [0] + [i for i in range(1, len(got)) if np.abs(got[i] - got[i - 1]).max() > 1e-6]
    near(got[keep], middle)


def test_curves_have_their_own_x_values_and_gaps_break_the_line():
    snap = plot([trace(0, [0, 1, 2, 3], [1, 1, None, 1]), trace(1, [10, 20], [5, 6])], x=limits(0, 25, unit="s"), y1=limits(0, 8))
    content, panel = render(snap)
    svg = Svg(content)
    near(svg.path("curve-a-2", (0, 25), (0, 8)), [(10, 5), (20, 6)])
    assert svg.ids("curve-a-1")[0].find("{http://www.w3.org/2000/svg}path").get("d").split()[-3] == "M"  # the point after the gap is not joined
    near(svg.markers("curve-a-1", (0, 25), (0, 8)), [(0, 1), (1, 1), (3, 1)])
    assert any("1 missing value(s) appear as gaps" in n for n in panel["disclosures"])


def test_error_bars_end_at_value_plus_and_minus_the_columns():
    snap = plot([trace(0, [1, 2, 3], [4, 6, 5], errors={"y": column([.5, 1, None]), "yMinus": column([1, 2, 1], name="low"),
                                                        "x": column([.25, .5, .1], "s")})], x=limits(0, 4, unit="s"), y1=limits(0, 8))
    content, panel = render(snap)
    svg = Svg(content)
    tall = svg.segments("error-a-1-y-bars", (0, 4), (0, 8))
    near(sorted((s[0, 0], s[:, 1].min(), s[:, 1].max()) for s in tall), [(1, 3, 4.5), (2, 4, 7)])
    wide = svg.segments("error-a-1-x-bars", (0, 4), (0, 8))
    near(sorted((s[:, 0].min(), s[:, 0].max(), s[0, 1]) for s in wide), [(.75, 1.25, 4), (1.5, 2.5, 6), (2.9, 3.1, 5)])
    assert any("1 point(s) without an error value" in n for n in panel["disclosures"])
    assert "Series 1: lower Y error bars show the column “low” (MPa) as entered." in panel["caption_notes"]


@pytest.mark.parametrize("values, unit, message", [([.1, -.2], "MPa", "cannot be negative (row 2"), ([.1, .2], "s", "is in s, the values are in MPa")])
def test_impossible_errors_are_refused(values, unit, message):
    with pytest.raises(ValueError, match=re.escape(message)):
        render(plot([trace(0, [1, 2], [3, 4], errors={"y": column(values, unit)})]))


# ------------------------------------------------------------ axes

def three(**more):
    return plot([trace(0, [1, 10, 100], [2e9, 5e8, 3e6], yUnit="Pa"), trace(1, [1, 10, 100], [.02, .4, .1], axis="y2", yUnit="1"),
                 trace(2, [2, 20, 90], [30, 80, 160], axis="y3", yUnit="°C")], x=limits(1, 100, unit="s", scale="log"),
                y1=limits(1e6, 1e10, "Storage modulus", "Pa", scale="log"), y2=limits(0, .5, "Loss factor", "1"),
                y3=limits(0, 200, "Temperature", "°C", reverse=True), **more)


def test_three_y_axes_keep_their_own_scale_limits_and_direction():
    content, panel = render(three())
    svg, x = Svg(content), ("log", 1, 100)
    near(np.log10(svg.path("curve-a-1", x, ("log", 1e6, 1e10))), np.log10([(1, 2e9), (10, 5e8), (100, 3e6)]))
    near(svg.path("curve-a-2", x, (0, .5)), [(1, .02), (10, .4), (100, .1)], 3e-3)
    near(svg.path("curve-a-3", x, (200, 0)), [(2, 30), (20, 80), (90, 160)], .02)
    assert [s["axis"] for s in panel["sources"]] == ["y1", "y2", "y3"]
    assert {k: (a["unit"], a["scale"]) for k, a in panel["axes"].items()} == {
        "x": ("s", "log"), "y1": ("Pa", "log"), "y2": ("1", "linear"), "y3": ("°C", "linear")}


def test_the_third_axis_stands_clear_of_the_second_and_can_be_placed():
    def spine(content, axes):
        """Left edge of the coloured line of an axis, in mm to the right of the plot area."""
        svg = Svg(content)
        group = next(g for g in svg.root.iter("{http://www.w3.org/2000/svg}g") if g.get("id") == f"axes_{axes}")
        lines = [np.array([[float(v) for v in p] for p in re.findall(r"[ML] (-?[\d.]+) (-?[\d.]+)", p.get("d"))]) for p in group.iter("{http://www.w3.org/2000/svg}path")
                 if COLORS[axes - 1] in (p.get("style") or "")]
        upright = [q for q in lines if len(q) == 2 and abs(q[0, 0] - q[1, 0]) < 1e-6 and abs(abs(q[0, 1] - q[1, 1]) - (svg.y0 - svg.y1)) < .01]
        return (upright[-1][0, 0] - svg.x1) * 25.4 / 72, svg
    snap = three()
    for name, color in zip(("y2", "y3"), COLORS[1:]):
        snap["axes"][name]["color"] = color
    content, panel = render(snap)
    assert abs(spine(content, 2)[0]) < .01
    assert 8 < spine(content, 3)[0] < 20 and not any("overlap" in n for n in panel["disclosures"])
    snap["axes"]["y3"]["offset"] = 25
    assert abs(spine(render(snap)[0], 3)[0] - 25) < .01
    snap["axes"]["y3"]["offset"] = 3
    assert any("Right Y and Third Y axis overlap" in n for n in render(snap)[1]["disclosures"])
    snap["axes"]["y3"].update(offset=None, side="left")
    assert spine(render(snap)[0], 3)[0] < -100 * .3


def test_units_convert_only_within_a_quantity_and_are_stated():
    snap = plot([trace(0, [0, 60], [1, 2]), trace(1, [0, 120], [1500, 3000], yUnit="kPa")], x=limits(0, 3, unit="min"), y1=limits(0, 4))
    content, panel = render(snap)
    svg = Svg(content)
    near(svg.path("curve-a-1", (0, 3), (0, 4)), [(0, 1), (1, 2)])
    near(svg.path("curve-a-2", (0, 3), (0, 4)), [(0, 1.5), (2, 3)])
    assert "X: values recorded in s are shown in min (× 0.0166667)." in panel["caption_notes"]
    assert "Left Y: values recorded in kPa are shown in MPa (× 0.001)." in panel["caption_notes"]
    with pytest.raises(ValueError, match="Incompatible axis units"):
        render(plot([trace(0, [0, 1], [1, 2]), trace(1, [0, 1], [1, 2], yUnit="°C")]))
    # Hidden curves cannot bring a wrong unit in unnoticed.
    with pytest.raises(ValueError, match="Incompatible axis units"):
        render(plot([trace(0, [0, 1], [1, 2]), trace(1, [0, 1], [1, 2], yUnit="°C", visible=False)]))


def test_log_axes_and_limits_say_what_they_hide():
    _, panel = render(plot([trace(0, [0, 1, 10, 100], [5, -1, 50, 500])], x=axis("Time", "s", scale="log"), y1=axis(scale="log")))
    assert any("2 point(s) at or below zero" in n for n in panel["disclosures"])
    _, panel = render(plot([trace(0, T, V, errors={"y": column([1, 1, 1, 1, 1])})], x=limits(0, 3.5, unit="s"), y1=limits(0, 8)))
    assert any("2 of 5 point(s) outside the axis limits" in n for n in panel["disclosures"])
    assert any("1 error bar(s) are cut at the axis limits" in n for n in panel["disclosures"])
    with pytest.raises(ValueError, match="no plottable values"):
        render(plot([trace(0, [1, 2], [-1, -2])], y1=axis(scale="log")))


# ------------------------------------------------------------ bars

def category(*rows, **more):
    return [trace(i, [], v, "bar", categories=CATS, **(more.get(f"t{i}") or {})) for i, v in enumerate(rows)]


def test_one_series_gives_ordinary_bars_from_zero():
    content, panel = render(plot(category([3, 5, 4]), "category", y1=limits(-1, 6), bars=bars(width=.5)))
    near(Svg(content).bars("a-1", (.4, 3.6), (-1, 6)), [(.75, 1.25, 0, 3), (1.75, 2.25, 0, 5), (2.75, 3.25, 0, 4)])
    assert [b["category"] for b in panel["derived"][0]["bars"]] == CATS
    texts = ["".join(t.itertext()).strip() for t in Svg(content).root.iter("{http://www.w3.org/2000/svg}text")]
    assert [t for t in texts if t in CATS] == CATS


def test_grouped_bars_share_the_width_and_keep_the_place_of_a_missing_value():
    content, panel = render(plot(category([3, 5, 4], [1, None, 2], t0={"errors": {"y": column([.5, 1, .25])}}), "category",
                                 y1=limits(0, 8), bars=bars(width=.8, gap=.25)))
    svg = Svg(content)
    # Two slots of 0.4. Each bar takes 75 % of its slot.
    near(svg.bars("a-1", (.4, 3.6), (0, 8)), [(c - .35, c - .05, 0, v) for c, v in zip((1, 2, 3), (3, 5, 4))])
    near(svg.bars("a-2", (.4, 3.6), (0, 8)), [(c + .05, c + .35, 0, v) for c, v in ((1, 1), (3, 2))])
    near(sorted((s[0, 0], s[:, 1].min(), s[:, 1].max()) for s in svg.segments("error-a-1-y-bars", (.4, 3.6), (0, 8))),
         [(.8, 2.5, 3.5), (1.8, 4, 6), (2.8, 3.75, 4.25)])
    assert any("Series 2 · 1 row(s) without a number" in n for n in panel["disclosures"])


def test_stacked_bars_add_up_on_each_side_of_zero():
    content, panel = render(plot(category([3, -2, 4], [1, -1, -2], [2, 5, 1], t2={"errors": {"y": column([.5, .5, .5])}}), "category",
                                 y1=limits(-4, 8), bars=bars("stacked", width=.6)))
    svg, lim = Svg(content), ((.4, 3.6), (-4, 8))
    near(svg.bars("a-1", *lim)[:, 2:], [(0, 3), (-2, 0), (0, 4)])
    near(svg.bars("a-2", *lim)[:, 2:], [(3, 4), (-3, -2), (-2, 0)])
    near(svg.bars("a-3", *lim)[:, 2:], [(4, 6), (0, 5), (4, 5)])
    near(sorted((s[:, 1].min(), s[:, 1].max()) for s in svg.segments("error-a-3-y-bars", *lim)), [(4.5, 5.5), (4.5, 5.5), (5.5, 6.5)])
    assert panel["derived"][2]["bars"][0] == {"category": "Neat", "value": 2, "n": 1, "rows": [1], "start": 4, "end": 6, "error": [.5, .5]}


def test_bars_at_numbers_keep_the_distances():
    content, _ = render(plot([trace(0, [0, 10, 40], [1, 2, 3], "bar"), trace(1, [0, 10, 40], [.5, 2.5, 3.5], marker="circle")],
                             x=limits(-10, 50, unit="s"), y1=limits(0, 4), bars=bars(width=.5)))
    near(Svg(content).bars("a-1", (-10, 50), (0, 4)), [(-2.5, 2.5, 0, 1), (7.5, 12.5, 0, 2), (37.5, 42.5, 0, 3)], .01)
    near(Svg(content).markers("curve-a-2", (-10, 50), (0, 4)), [(0, .5), (10, 2.5), (40, 3.5)], .01)


REPLICATES = {"categories": ["A", "B", "A", "B", "A", "C"]}
REPEATED = [1.0, 10.0, 2.0, 14.0, 6.0, 5.0]


@pytest.mark.parametrize("basis, error, want", [
    ("mean", "none", {"A": (3, None), "B": (12, None), "C": (5, None)}),
    ("mean", "sd", {"A": (3, 7 ** .5), "B": (12, 8 ** .5), "C": (5, None)}),
    ("mean", "se", {"A": (3, (7 / 3) ** .5), "B": (12, 2), "C": (5, None)}),
    ("mean", "ci95", {"A": (3, 4.302652730 * (7 / 3) ** .5), "B": (12, 12.7062047362 * 2), "C": (5, None)}),  # t tables, 2 and 1 degrees of freedom
    ("sum", "none", {"A": (9, None), "B": (24, None), "C": (5, None)}),
    ("count", "none", {"A": (3, None), "B": (2, None), "C": (1, None)})])
def test_rows_are_combined_only_by_the_chosen_rule(basis, error, want):
    unit = "1" if basis == "count" else "MPa"
    content, panel = render(plot([trace(0, [], REPEATED, "bar", **REPLICATES)], "category", y1=limits(-15, 40, unit=unit), bars=bars(basis=basis, error=error)))
    drawn = Svg(content).bars("a-1", (.4, 3.6), (-15, 40))
    near(drawn[:, 3], [v for v, _ in want.values()], .01)
    got = {b["category"]: b for b in panel["derived"][0]["bars"]}
    for name, (value, spread) in want.items():
        assert got[name]["value"] == pytest.approx(value) and (got[name]["error"] == (spread and [pytest.approx(spread)] * 2))
    assert got["A"]["rows"] == [1, 3, 5] and got["A"]["n"] == 3
    if error != "none":
        ends = sorted((s[:, 1].min(), s[:, 1].max()) for s in Svg(content).segments("error-a-1-y-bars", (.4, 3.6), (-15, 40)))
        near(ends, sorted((max(-1e9, v - e), v + e) for v, e in want.values() if e), .02)
        assert any("1 bar(s) with n = 1" in n for n in panel["disclosures"])


def test_repeated_rows_without_a_rule_are_refused():
    with pytest.raises(ValueError, match=re.escape("“A” occurs in 3 rows (1, 3, 5). Choose mean, sum or count")):
        render(plot([trace(0, [], REPEATED, "bar", **REPLICATES)], "category", bars=bars()))
    with pytest.raises(ValueError, match="Choose what the bars show"):
        render(plot(category([1, 2, 3]), "category", bars=bars(basis=None)))


def test_the_start_of_bars_is_explicit_on_a_log_axis_and_disclosed():
    snap = plot(category([3, 50, 400]), "category", y1=limits(1, 1000, scale="log"), bars=bars(width=.5))
    with pytest.raises(ValueError, match="start at 0, which the log Left Y axis cannot show"):
        render(snap)
    snap["axes"]["y1"]["base"] = "2"
    content, panel = render(snap)
    near(np.log10(Svg(content).bars("a-1", (.4, 3.6), ("log", 1, 1000))[:, 2:]), np.log10([(2, 3), (2, 50), (2, 400)]))
    assert "Bars on the Left Y axis start at 2 MPa, not at zero." in panel["caption_notes"]
    _, panel = render(plot(category([3, 5, 4]), "category", y1=limits(2, 6), bars=bars()))
    assert any("does not include 0, where the bars start" in n for n in panel["disclosures"])
    with pytest.raises(ValueError, match="Stacked bars start at zero"):
        render(plot(category([3, 5, 4], [1, 1, 1]), "category", y1=axis(base="1"), bars=bars("stacked")))


def test_bars_and_a_line_on_two_axes_share_the_categories():
    snap = plot([*category([3, 5, 4]), trace(1, [], [100, 300, 200], axis="y2", categories=CATS, yUnit="%")], "category",
                y1=limits(0, 6), y2=limits(0, 400, "Strain", "%"), bars=bars(width=.5))
    svg = Svg(render(snap)[0])
    near(svg.bars("a-1", (.4, 3.6), (0, 6))[:, 3], [3, 5, 4])
    near(svg.markers("curve-a-2", (.4, 3.6), (0, 400)), [(1, 100), (2, 300), (3, 200)], .1)


def test_bars_on_two_axes_say_when_their_starts_differ_in_height():
    two = lambda y1: [n for n in render(plot([*category([3, 5, 4]), trace(1, [], [1, 3, 2], "bar", axis="y2", categories=CATS, yUnit="%")], "category",
                                            y1=y1, y2=limits(0, 4, "Strain", "%"), bars=bars()))[1]["disclosures"] if "different heights" in n]
    assert two(limits(-2, 6)) and not two(limits(0, 6))


# ------------------------------------------------------------ histograms

SAMPLE = [0, .5, 1, 1, 1.5, 2, 2.5, 3.9, 4]


@pytest.mark.parametrize("how, edges, counts", [
    ({"mode": "count", "count": 4}, [0, 1, 2, 3, 4], [2, 3, 2, 2]),  # upper edges belong to the next bin, the last one closes
    ({"mode": "width", "width": 1.5}, [0, 1.5, 3, 4.5], [4, 3, 2]),
    ({"mode": "edges", "edges": [0, 1, 3]}, [0, 1, 3], [2, 5])])
def test_histogram_bins_follow_the_choice(how, edges, counts):
    content, panel = render(plot([trace(0, SAMPLE, [], "histogram")], "histogram", x=limits(-1, 5, unit="s"), y1=limits(0, 6, "Count", "1"), histogram=bins(**how)))
    near(Svg(content).bars("a-1", (-1, 5), (0, 6)), [(a, b, 0, c) for a, b, c in zip(edges, edges[1:], counts)])
    assert panel["derived"][0]["counts"] == counts and panel["derived"][0]["edges"] == pytest.approx(edges)
    outside = [n for n in panel["disclosures"] if "outside the bin edges" in n]
    assert outside == (["Series 1 · 2 of 9 value(s) lie outside the bin edges and are not counted."] if how["mode"] == "edges" else [])


def test_percent_density_stacked_and_grouped_histograms():
    two = [trace(0, SAMPLE, [], "histogram"), trace(1, [.5, 1.5, 1.5, None], [], "histogram")]
    how = {"mode": "edges", "edges": [0, 1, 4]}

    def draw(measure, unit, arrangement="overlay", top=1.):
        content, panel = render(plot(two, "histogram", x=limits(0, 4, unit="s"), y1=limits(0, top, measure, unit), histogram=bins(measure, arrangement, **how)))
        svg = Svg(content)
        return svg.bars("a-1", (0, 4), (0, top)), svg.bars("a-2", (0, 4), (0, top)), panel
    a, b, panel = draw("percent", "%", top=100)
    near(a[:, 3], [200 / 9, 700 / 9], .05)
    near(b[:, 3], [100 / 3, 200 / 3], .05)
    assert any("1 row(s) without a number are not counted" in n for n in panel["disclosures"])
    a, _, _ = draw("density", "1/s")
    near(a[:, 3], [2 / 9, 7 / 27])
    assert sum((r - l) * h for l, r, _, h in a) == pytest.approx(1, abs=5e-3)
    a, b, _ = draw("count", "1", "stacked", 12)
    near(b[:, 2:], [(2, 3), (7, 9)], .01)
    a, b, _ = draw("count", "1", "grouped", 12)
    near(np.vstack([a, b])[:, :2], [(0, .5), (1, 2.5), (.5, 1), (2.5, 4)])


def test_a_display_unit_or_a_hidden_curve_never_moves_a_bin():
    two = [trace(0, SAMPLE, [], "histogram"), trace(1, [60.0], [], "histogram")]
    snap = plot(two, "histogram", y1=axis("Count", "1"), histogram=bins(mode="count", count=6))
    first = render(snap)[1]["derived"][0]
    snap["axes"]["x"]["unit"] = "min"
    snap["traces"][1]["visible"] = False
    second = render(snap)[1]["derived"][0]
    assert first["counts"] == second["counts"] and np.allclose(np.array(first["edges"]) / 60, second["edges"], rtol=1e-12)
    with pytest.raises(ValueError, match="The Y axis of this histogram is in %"):
        render(plot(two[:1], "histogram", y1=axis("Count", "1"), histogram=bins("percent", mode="count", count=3)))


# ------------------------------------------------------------ other formats, composition, editor

def pdf_scale(paths, like):
    """The plot area is the first filled rectangle of the size known from the SVG."""
    for _, _, fill, p in paths:
        if len(p) >= 4 and fill == "#ffffff" and abs(np.ptp(p[:, 0]) - (like.x1 - like.x0)) < .02 and abs(np.ptp(p[:, 1]) - (like.y0 - like.y1)) < .02:
            return p[:, 0].min(), p[:, 0].max(), p[:, 1].min(), p[:, 1].max()
    raise AssertionError("no plot area")


def test_pdf_has_the_same_bars_whiskers_and_curves():
    snap = plot([*category([3, -2, 4], [1, -1, 2], t1={"errors": {"y": column([.5, .5, .5])}}),
                 trace(2, [], [10, 1000, 100], axis="y2", categories=CATS, yUnit="%", marker="none")], "category",
                y1=limits(-4, 8), y2=limits(1, 1e4, "Strain", "%", scale="log"), bars=bars("stacked", width=.6))
    svg, paths = Svg(render(snap)[0]), pdf_paths(render(snap, "pdf")[0])
    x0, x1, y0, y1 = pdf_scale(paths, svg)
    to = lambda p: np.column_stack([.4 + (p[:, 0] - x0) / (x1 - x0) * 3.2, (p[:, 1] - y0) / (y1 - y0)])
    for i, want in enumerate([[(0, 3), (-2, 0), (0, 4)], [(3, 4), (-3, -2), (4, 6)]]):
        found = [to(p) for op, _, fill, p in paths if fill == COLORS[i] and op.lower().startswith("b") and len(p) >= 4]
        got = sorted((q[:, 0].min(), q[:, 1].min() * 12 - 4, q[:, 1].max() * 12 - 4) for q in found)
        near(got, [(c - .3, *w) for c, w in zip((1, 2, 3), want)], .005)
    curve, = [to(p) for _, line, _, p in paths if line == COLORS[2] and len(p) == 3]
    near(np.column_stack([curve[:, 0], curve[:, 1] * 4]), [(1, 1), (2, 3), (3, 2)], .005)
    ends = sorted(tuple(sorted(to(p)[:, 1] * 12 - 4)) for _, line, _, p in paths if line == "#222222" and len(p) == 2 and abs(p[0, 0] - p[1, 0]) < 1e-6)
    near(ends, [(-3.5, -2.5), (3.5, 4.5), (5.5, 6.5)], .005)


def test_raster_formats_show_the_bars_at_their_place():
    snap = plot(category([3, 5, 4]), "category", y1=limits(0, 6), bars=bars(width=.5))
    svg = Svg(render(snap)[0])
    for fmt in ("png", "tiff"):
        im = Image.open(io.BytesIO(render(snap, fmt)[0])).convert("RGB")
        k = 300 / 72
        want = tuple(int(COLORS[0][i:i + 2], 16) for i in (1, 3, 5))
        for c, v in zip((1, 2, 3), (3, 5, 4)):
            x = (svg.x0 + (c - .4) / 3.2 * (svg.x1 - svg.x0)) * k
            for level, inside in ((v - .1, True), (v + .1, False), (.1, True)):
                pixel = im.getpixel((round(x), round((svg.y0 + level / 6 * (svg.y1 - svg.y0)) * k)))
                assert (pixel == want) == inside, (fmt, c, level, pixel)


def test_style_layout_and_annotations_leave_every_position_alone():
    snap = plot(category([3, 5, 4], [1, 2, 2]), "category", y1=limits(0, 8), bars=bars())
    note = {"id": "text-1", "type": "text", "space": "data", "axis": "y1", "x": 2, "y": 5, "xUnit": "1", "yUnit": "MPa", "text": "max", "size": 8}
    plain, panel = render(snap)
    styled = json.loads(json.dumps(snap))
    styled["traces"][0].update(color="#cc0000", width=2.5, fill="open", hatch="cross", label="Renamed", cap=5)
    styled["axes"]["y1"].update(title="Strength", color="#cc0000")
    other, changed = render(design(styled, snap, legend=True, annotations=[note]))
    for key in ("a-1", "a-2"):
        near(Svg(plain).bars(key, (.4, 3.6), (0, 8)), Svg(other).bars(key, (.4, 3.6), (0, 8)))
    assert changed["derived"] == panel["derived"] and [s["x_id"] for s in changed["sources"]] == ["a", "a"]
    assert len(Svg(other).ids("annotation-a-text-1")) == 1 and len(Svg(other).ids("bar-b-1-")) == 3


def test_the_editor_learns_where_bars_and_all_axes_are():
    from vitrifit2.figure_composer import render_composition
    snap = plot([*category([3, 5, 4]), trace(1, [], [1, 2, 3], axis="y2", categories=CATS, yUnit="%"), trace(2, [], [1, 2, 3], axis="y3", categories=CATS, yUnit="s")],
                "category", y1=limits(0, 6), y2=axis("Strain", "%"), y3=axis("Time", "s"), bars=bars(width=.5))
    studio = {}
    render_composition(None, design(snap, legend=True), "png", 300, preview=True, studio=studio)
    g, = studio["geometry"]
    l, t, r, b = g["box"]
    at = [(c["box"][0] - l) / (r - l) * 3.2 + .4 for c in g["curves"] if c["index"] == 0]
    near(at, [.75, 1.75, 2.75], .01)
    near([(b - c["box"][1]) / (b - t) * 6 for c in g["curves"] if c["index"] == 0], [3, 5, 4], .02)
    assert set(g["axes"]) == {"x", "y1", "y2", "y3"} and g["y3"]["unit"] == "s"
    assert g["axes"]["y2"][2] <= g["axes"]["y3"][0] and g["axes"]["y3"][2] <= 1
    assert [(g["x"]["min"], g["x"]["max"])] == [(pytest.approx(.4), pytest.approx(3.6))]


def test_a_legend_avoids_the_points_of_every_axis():
    up = list(range(20))
    snap = plot([trace(0, up, up), trace(1, up, [20 - v for v in up], axis="y2")], y2=axis())  # crossing diagonals leave the middle free
    svg = Svg(render(snap, legend=True)[0])
    box = np.vstack([np.array([[float(v) for v in p] for p in re.findall(r"[ML] (-?[\d.]+) (-?[\d.]+)", e.get("d"))]) for g in svg.ids("legend_") for e in g.iter("{http://www.w3.org/2000/svg}path") if e.get("d")])
    assert abs(box[:, 0].mean() - (svg.x0 + svg.x1) / 2) < (svg.x1 - svg.x0) * .15


def test_an_inset_enlarges_the_same_points():
    def inset_scale(svg):
        group, = svg.ids("inset-a")
        p = np.array([[float(v) for v in q] for q in re.findall(r"[ML] (-?[\d.]+) (-?[\d.]+)", next(group.iter("{http://www.w3.org/2000/svg}path")).get("d"))])
        return p[:, 0].min(), p[:, 0].max(), p[:, 1].max(), p[:, 1].min()
    snap = plot([trace(0, T, V, errors={"y": column([.5] * 5)}), trace(1, T, V, axis="y2", yUnit="%")], x=limits(0, 5, unit="s"), y1=limits(-2, 10), y2=limits(0, 20, "Strain", "%"))
    plain = Svg(render(snap)[0])
    snap["inset"] = {"box": [.1, .5, .4, .4], "axis": "y1", "x": ["0", "2.5"], "y": ["-2", "4"]}
    content, panel = render(snap)
    svg = Svg(content)
    x0, x1, y0, y1 = inset_scale(svg)
    near([(x0 - svg.x0) / (svg.x1 - svg.x0), (x1 - svg.x0) / (svg.x1 - svg.x0), (y0 - svg.y0) / (svg.y1 - svg.y0), (y1 - svg.y0) / (svg.y1 - svg.y0)], [.1, .5, .5, .9])
    svg.x0, svg.x1, svg.y0, svg.y1 = x0, x1, y0, y1
    # The points at t = 3 and 4.5 lie outside the enlarged part.
    seen = svg.markers("inset-curve-a-1", (0, 2.5), (-2, 4))
    near(seen[(seen[:, 0] <= 2.5) & (seen[:, 1] <= 4)], [(0, 2), (1, -1), (2, 3.25)], .01)
    assert all(g.get("clip-path") for use in svg.ids("inset-curve-a-1") for g in use.iter("{http://www.w3.org/2000/svg}g") if g.find("{http://www.w3.org/2000/svg}use") is not None)
    near(plain.markers("curve-a-1", (0, 5), (-2, 10)), Svg(content).markers("curve-a-1", (0, 5), (-2, 10)))
    assert not svg.ids("inset-curve-a-2") and panel["inset"]["axis"] == "y1"
    assert any("The inset enlarges 0–2.5 s in X and -2–4 MPa on the Left Y axis" in n for n in panel["caption_notes"])
    for change, message in (({"y": ["4", "1"]}, "increasing limits"), ({"box": [.8, .1, .4, .4]}, "stay inside"), ({"axis": "y3"}, "visible curve")):
        with pytest.raises(ValueError, match=message):
            render({**snap, "inset": {**snap["inset"], **change}})


def test_a_legend_avoids_error_bars():
    snap = plot([trace(0, [0, 1, 2, 3, 4, 5, 6, 7], [1] * 8, errors={"y": column([.2, .2, .2, .2, .2, 9, 9, 9])})], y1=limits(-10, 10))
    svg = Svg(render(snap, legend=True)[0])
    box = np.vstack([np.array([[float(v) for v in p] for p in re.findall(r"[ML] (-?[\d.]+) (-?[\d.]+)", e.get("d"))]) for g in svg.ids("legend_") for e in g.iter("{http://www.w3.org/2000/svg}path") if e.get("d")])
    assert box[:, 0].max() < svg.x0 + (svg.x1 - svg.x0) * .7


@pytest.mark.parametrize("change, message", [
    (lambda s: s.update(x_mode="auto"), "Choose numbers, categories or a histogram"),
    (lambda s: s["traces"][0]["rows"].__setitem__(1, 1), "its own workbook row number"),
    (lambda s: s["traces"][0]["y"].pop(), "row counts disagree"),
    (lambda s: s["axes"].update(y4=axis()), "up to two more Y axes"),
    (lambda s: s["traces"][0].update(plot="area"), "Choose a curve, bars or a histogram"),
    (lambda s: s["traces"][0].update(plot="bar"), "Choose what the bars show"),
    (lambda s: s["traces"][0].update(axis="y2"), "available Y axis"),
    (lambda s: s["axes"]["y1"].update(offset=5), "first Y axis stays"),
    (lambda s: s["traces"][0].update(step="after", dash="none"), "Steps need a line"),
    (lambda s: s["traces"][0].update(errors={"y": {"values": [1], "unit": "MPa", "name": "SD"}}), "Error values and source row counts disagree")])
def test_incomplete_plots_are_refused(change, message):
    snap = plot([trace(0, T, V)])
    change(snap)
    with pytest.raises(ValueError, match=message):
        render(snap)


# ------------------------------------------------------------ library

COLUMNS = [("t", "Time", "s", "Time"), ("s", "Stress", "MPa", "Stress"), ("e", "SD", "MPa", ""), ("c", "Film", "", "")]
ROWS = [[0, 1.0, .1, "Neat"], [1, .1 + .2, .2, "2 wt%"], [2, None, .3, "2 wt%"], [3, "n/a", .4, 5]]


def save(store, rows=ROWS, request="request-1", sample=None):
    sample = sample or store.create_sample(store.create_project("P"), "S")
    data = {"format": nd.FORMAT, "workbook": {"id": "sheet-1"}, "columns": [{"id": i, "name": n, "unit": u, **({"quantity": q} if q else {})} for i, n, u, q in COLUMNS],
            "rows": rows, "display": {"x": "t", "y1": "s", "y2": None}}
    return sample, nd.save_dataset(store, sample, request_id=request, title="Film", kind="workbook", dataset=data)


def pinned(rec, rows=(1, 2, 3, 4), **more):
    pin = {"workbook_id": "sheet-1", "dataset_id": rec["id"], "dataset_sha256": rec["dataset_sha256"], "title": "Film", "x_id": "t", "y_id": "s"}
    pick = lambda k: [v if type(v) in (int, float) else None for v in (ROWS[r - 1][k] for r in rows)]
    return trace(0, pick(0), pick(1), errors={"y": column(pick(2))}, rows=list(rows), pin=pin, **more)


def draft(t, mode="number", **more):
    return {"name": "Any columns", **design(plot([t], mode, **more), legend=True)}


def test_selected_rows_are_verified_saved_reopened_and_versioned(client):  # noqa: F811
    http, store = client
    _, rec = save(store)
    d = draft(pinned(rec, rows=(4, 1, 2)))  # any selection, in any order
    seen = http.post("/api/figure-compositions/studio-preview", json=d)
    assert seen.status_code == 200, seen.text
    assert seen.json()["notices"] == ["(a) Series 1 · 1 missing value(s) appear as gaps. Source data retained."]
    first = http.post("/api/figure-compositions", json=d)
    assert first.status_code == 201, first.text
    first = first.json()
    assert first["design"]["panels"][0]["snapshot"] == d["panels"][0]["snapshot"]
    source, = first["provenance"]["panels"][0]["sources"]
    assert source["verification"] == "matches_library" and source["errors"]["y"]["id"] == "e"
    d["panels"][0]["snapshot"]["traces"][0]["color"] = "#cc0000"
    second = http.post(f"/api/figure-compositions/{first['id']}/versions", json=d).json()
    assert http.post(f"/api/figure-library/figures/{second['id']}/name", json={"name": "Renamed"}).status_code == 200
    again = http.get(f"/api/figure-compositions/{second['id']}").json()
    assert (again["name"], again["version"]) == ("Renamed", 2)
    assert again["design"]["panels"][0]["snapshot"]["traces"][0]["color"] == "#cc0000"
    for fmt in ("svg", "pdf", "png", "tiff"):
        direct = http.get(f"/api/figure-compositions/{first['id']}/export?fmt={fmt}&dpi=300")
        assert direct.status_code == 200 and "missing" in direct.headers["x-vitrifit-notices"]
    assert http.get(f"/api/figure-compositions/{first['id']}").json()["design"] == first["design"]


def test_categories_rows_and_row_numbers_are_verified(client):  # noqa: F811
    http, store = client
    _, rec = save(store)
    t = pinned(rec)
    t.update(x=[], categories=["Neat", "2 wt%", "2 wt%", "5"], xUnit="unit not set", xQuantity="", plot="bar", errors={})
    t["pin"]["x_id"] = "c"
    good = draft(t, "category", bars=bars(basis="mean", error="none"))
    assert http.post("/api/figure-compositions", json=good).status_code == 201
    t["categories"][1] = "3 wt%"
    assert http.post("/api/figure-compositions", json=good).status_code == 422
    t = pinned(rec)
    t.update(x=[1, 2, 3, 4], xUnit="1", xQuantity="Row number")
    t["pin"]["x_id"] = "row"
    assert http.post("/api/figure-compositions", json=draft(t, x=axis("Row", "1"))).status_code == 201
    t["x"][0] = 9
    assert http.post("/api/figure-compositions", json=draft(t, x=axis("Row", "1"))).status_code == 422


@pytest.mark.parametrize("tamper", [
    lambda t: t["y"].__setitem__(0, 1.0000001), lambda t: t["rows"].__setitem__(0, 3), lambda t: t["pin"].update(y_id="gone"),
    lambda t: t["errors"]["y"]["values"].__setitem__(1, .21), lambda t: t["errors"]["y"].update(id="gone"),
    lambda t: t.update(yUnit="kPa"), lambda t: t["pin"].update(dataset_sha256="0" * 64), lambda t: t.update(yQuantity="Strain")])
def test_changed_or_removed_data_cannot_be_saved_and_is_named_on_a_draft(client, tamper):  # noqa: F811
    http, store = client
    _, rec = save(store)
    t = pinned(rec, rows=(1, 2, 4))
    tamper(t)
    if len(set(t["rows"])) < 3 or t["rows"] == [3, 2, 4]:
        t["rows"] = [3, 2, 4]
    d = draft(t)
    assert http.post("/api/figure-compositions", json=d).status_code == 422
    assert any("Does not match its saved source" in n for n in http.post("/api/figure-compositions/studio-preview", json=d).json()["notices"])


def test_a_later_save_of_the_sheet_is_reported_and_old_figures_stay(client):  # noqa: F811
    http, store = client
    sample, rec = save(store)
    d = draft(pinned(rec))
    kept = http.post("/api/figure-compositions", json=d).json()
    before = http.get(f"/api/figure-compositions/{kept['id']}/export?fmt=svg&dpi=300")
    save(store, [[9, *r[1:]] for r in ROWS], "request-2", sample)
    after = http.get(f"/api/figure-compositions/{kept['id']}/export?fmt=svg&dpi=300")
    assert "later version of the sheet" in after.headers["x-vitrifit-notices"] and "later version" not in before.headers["x-vitrifit-notices"]
    assert Svg(before.content).markers("curve-a-1", (0, 1), (0, 1)).tolist() == Svg(after.content).markers("curve-a-1", (0, 1), (0, 1)).tolist()


def test_cell_precision_survives_saving(client):  # noqa: F811
    http, store = client
    values = [.1 + .2, 1e-300, 123456789.123456789, math.pi]
    t = trace(0, [1, 2, 3, 4], values, pin={"workbook_id": "w", "title": "Draft"})
    rec = http.post("/api/figure-compositions", json=draft(t)).json()
    assert http.get(f"/api/figure-compositions/{rec['id']}").json()["design"]["panels"][0]["snapshot"]["traces"][0]["y"] == values
    assert "Source not saved in the Research Library: Draft" in json.dumps(rec["provenance"], ensure_ascii=False)


def test_many_rows_stay_within_the_limit():
    random.seed(3)
    values = [random.gauss(0, 1) for _ in range(100_000)]
    _, panel = render(plot([trace(0, values, [], "histogram")], "histogram", y1=axis("Count", "1"), histogram=bins(mode="count", count=50)))
    assert sum(panel["derived"][0]["counts"]) == 100_000
    with pytest.raises(ValueError, match="exceeds 100,000"):
        render(plot([trace(0, values + [0], [], "histogram")], "histogram", y1=axis("Count", "1"), histogram=bins(mode="count", count=5)))
