"""Leftovers of the figure reviews (#52, #62, #64). Expected values are worked out here, not read from the renderer."""
import random
from fractions import Fraction

import numpy as np
import pytest
from matplotlib.lines import Line2D

from tests.gp01_helpers import axis, bins, design, limits, plot, render, trace
from tests.test_fs05_layout import look
from vitrifit2 import figure_shared
from vitrifit2.mechanical_panel import coordinates_digest

MS = {"h": 3_600_000, "min": 60_000, "s": 1_000}


def histogram(ms, unit, how, shown="h", **options):
    values = [float(Fraction(m, MS[unit])) for m in ms]
    snap = plot([trace(0, values, [], "histogram", xUnit=unit)], "histogram", x=axis("Time", shown), y1=axis("Count", "1"),
                histogram={**bins(unit=how.pop("unit", unit), **how), "rule": "decimal", "times": "ms", **options})
    return render(snap)


@pytest.mark.parametrize("unit", ["h", "min", "s"])
def test_histogram_counts_do_not_depend_on_the_time_unit(unit):
    """Whole milliseconds stored in s, min or h. The truth is integer arithmetic on the milliseconds."""
    r = random.Random(7)
    from vitrifit2 import generic_panel as g
    for case in range(400):
        n, span = r.randrange(5, 60), r.randrange(3_600_000, 11 * 3_600_000)
        step = span // n
        start = r.randrange(1, 11 * 3_600_000 - step * n)
        ms = [start + step * i for i in range(n)]
        values, count = np.array([float(Fraction(m, MS[unit])) for m in ms]), r.choice([2, 3, 4, 5, 6, 8, 10])
        want = [0] * count
        for m in ms:
            want[min(count - 1, (m - ms[0]) * count // (ms[-1] - ms[0]))] += 1
        edges = g._edges({"mode": "count", "count": count}, g._exact(values[0], unit), g._exact(values[-1], unit), unit)
        assert g._count(values, edges).tolist() == want, (case, start, step, n, count)


def test_bins_chosen_in_ms_steps_are_the_same_in_every_display_unit():
    ms = [1_234_567 + 7_200_123 * i for i in range(7)]      # 7 values, bins of exactly two steps: 2, 2, 3 (the last bin has both ends)
    for unit in ("h", "min", "s"):
        width = float(Fraction(2 * 7_200_123, MS[unit]))
        for shown in ("h", "min", "s"):
            _, panel = histogram(ms, unit, {"mode": "width", "width": width}, shown)
            assert panel["derived"][0]["counts"] == [2, 2, 3], (unit, shown)
            assert panel["derived"][0]["edges"] == pytest.approx([(1_234_567 + i * 14_400_246) / MS[shown] for i in range(4)], rel=1e-14)


def test_a_figure_of_the_earlier_rule_tells_when_its_counts_change():
    from vitrifit2 import generic_panel as g
    r = random.Random(1)
    for _ in range(4000):                                  # find one case where reading the digits alone went wrong
        n = r.randrange(5, 40)
        step, start = r.randrange(100_000, 900_000), r.randrange(1, 3_600_000)
        ms = [start + step * i for i in range(n)]
        v, count = np.array([float(Fraction(m, MS["h"])) for m in ms]), r.choice([3, 4, 5, 6])
        old = g._count(v, g._edges({"mode": "count", "count": count}, g._exact(v[0]), g._exact(v[-1])))
        new = g._count(v, g._edges({"mode": "count", "count": count}, g._exact(v[0], "h"), g._exact(v[-1], "h"), "h"))
        if old.tolist() != new.tolist():
            break
    else:
        pytest.fail("no case found")
    _, before = histogram(ms, "h", {"mode": "count", "count": count}, times=None)
    assert any("read as whole milliseconds" in d and f"({str(old.tolist())[1:-1]})" in d for d in before["disclosures"])
    _, now = histogram(ms, "h", {"mode": "count", "count": count})
    assert not any("Counts have changed" in d for d in now["disclosures"])


def test_measured_point_that_a_line_cannot_show_is_told():
    x, y = [0, 1, 2, 3, 4, 5], [1, 1, None, 2, None, 3]     # 3 and 5 stand alone
    told = "2 measured point(s) between gaps are not visible"
    line = plot([trace(0, x, y, marker="none")])
    assert any(told in d for d in render(line)[1]["disclosures"])
    assert not any("not visible" in d for d in render(plot([trace(0, x, y)]))[1]["disclosures"])
    table = {"kind": "workbook", "axes": line["axes"], "traces": [{k: v for k, v in trace(0, x, y, role="raw", marker="none").items() if k != "plot"}]}
    assert any(told in d for d in render(table)[1]["disclosures"])


def test_equal_names_with_another_look_are_told_apart_in_the_shared_legend():
    def entry(color, panel, name="Film"):
        return {"name": name, "handle": Line2D([], [], color=color), "panel": panel, "typed": None}
    names = lambda *e: [x["name"] for x in figure_shared.merge(list(e))]
    assert names(entry("red", "a"), entry("blue", "b"), entry("green", "b")) == ["Film (a)", "Film (b, 1)", "Film (b, 2)"]
    assert names(entry("red", "a"), entry("blue", "b")) == ["Film (a)", "Film (b)"]
    assert names(entry("red", "a"), entry("red", "b")) == ["Film"]


@pytest.mark.parametrize("display", ["bar", "points"])
def test_caps_of_error_bars_are_not_points(display):
    """Mean 5, SD 2: the caps at 3 and 7 lie outside 4 to 6, the three measured values 3, 5 and 7 as well except 5."""
    pin = {"title": "G", "studio": "DMA & Tensile Studio"}
    t = {**trace(0, [1, 1, 1], [3e6, 5e6, 7e6], role="group", xUnit="1", yUnit="Pa", xQuantity="Category", yQuantity="Stress at break",
                 dash="none"), "rows": [], "stats": {"n": 3, "mean": 5e6, "sd": 2e6}, "pin": pin}
    t.pop("plot")
    pin["sent_sha256"] = coordinates_digest(t)
    snap = {"kind": "Statistics", "axes": {"x": axis("", "1"), "y1": limits(4, 6)}, "traces": [t],
            "statistics": {"display": display, "points": True}}
    checks = look(design(snap))[1]
    [inside] = [c for c in checks if c["rule"] == "data inside the axes"]
    assert "Points outside the axis limits: (a) 2 of 3" in inside["detail"], inside
    assert "Error bars outside or cut at the axis limits: (a) 1 of 1" in inside["detail"], inside


def test_text_copied_from_svg_reads_the_subscript_first():
    from xml.etree import ElementTree
    for title in ("T_{g}^{∞}", "T^{∞}_{g}"):                 # both draw the same picture, so both read the same
        content, _ = render(plot([trace(0, [0, 1], [1, 2])], x=axis(title, "s")))
        texts = ["".join(t.itertext()) for t in ElementTree.fromstring(content).iter("{http://www.w3.org/2000/svg}text")]
        assert "Tg∞ (s)" in texts
