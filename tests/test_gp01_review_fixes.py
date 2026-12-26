"""The four findings of the independent review of generic plots (608d6d5). Expected numbers are worked out here, not by the app."""
import copy
import math
from decimal import Decimal
from fractions import Fraction

import numpy as np
import pytest

from tests.gp01_helpers import Svg, axis, bars, bins, column, design, limits, plot, render, trace
from tests.test_fs05_exports import look
from vitrifit2 import generic_panel as gp

TENTHS = [i / 10 for i in range(11)]
COUNT = {"y1": axis("Count", "1")}


def notes(snap):
    return [n for n in render(snap)[1]["disclosures"] if "Source not saved" not in n]


def inside(snap):
    """The preflight row about data and axis limits."""
    row = next(c for c in look(design(snap))[1] if c["rule"] == "data inside the axes")
    return row["status"], row["detail"]


def five(**more):
    return [trace(0, [1, 2, 3, 4, 5], [1, 2, 3, 4, 5], "bar", **more)]


# ------------------------------------------------------------ 1. bars and bins at the limits

@pytest.mark.parametrize("x, y, hidden, cut", [
    (limits(0, 2.5, unit="s"), axis(), 3, 0),            # bars are 0.8 wide: 1.6–2.4 is inside, 2.6–3.4 is not
    (limits(0, 3, unit="s"), axis(), 2, 1),              # half of the bar at 3
    (limits(1, 6, unit="s", reverse=True), axis(), 0, 1),
    (limits(0, 2.6, unit="s"), axis(), 3, 0),            # the bar at 3 only touches the limit
    (axis("Time", "s"), limits(0, 3.5), 0, 2),
    (axis("Time", "s"), limits(3.5, 6), 3, 2),           # and the start of the others
    (limits(0, 6, unit="s"), limits(0, 5), 0, 0)])
def test_limits_that_hide_or_cut_bars_are_stated_on_both_axes(x, y, hidden, cut):
    snap = plot(five(), x=x, y1=y, bars=bars())
    found = notes(snap)
    assert any(f"{hidden} of 5 bar(s) outside the axis limits, not drawn" in n for n in found) == bool(hidden)
    assert any(f"{cut} of 5 bar(s) are cut at the axis limits" in n for n in found) == bool(cut)
    assert any("does not include 0, where the bars start" in n for n in found) == (y.get("min") == "3.5")
    status, detail = inside(snap)
    assert (status, detail) == (("WARN", f"Bars outside or cut at the axis limits: (a) {hidden + cut} of 5") if hidden + cut
                                else ("PASS", "Every plotted point and bar lies inside the axis limits"))


@pytest.mark.parametrize("arrangement, high, hidden, cut", [
    ("grouped", 2, (1, 2), (0, 0)),    # side by side at 1.6–2 and 2–2.4: the second one starts at the limit
    ("stacked", 2.2, (1, 1), (1, 1))])  # both at 1.6–2.4
def test_grouped_and_stacked_bars_are_counted_where_they_stand(arrangement, high, hidden, cut):
    two = [trace(0, [1, 2, 3], [1, 1, 1], "bar"), trace(1, [1, 2, 3], [1, 1, 1], "bar")]
    found = notes(plot(two, x=limits(0, high, unit="s"), bars=bars(arrangement)))
    for i in (0, 1):
        assert any(f"Series {i + 1} · {hidden[i]} of 3 bar(s) outside" in n for n in found)
        assert any(f"Series {i + 1} · {cut[i]} of 3 bar(s) are cut" in n for n in found) == bool(cut[i])


BINS = [.5, .6, 1.5, 1.6, 3.5]  # edges 0, 1, 2, 3, 4: 2, 2, 0, 1


@pytest.mark.parametrize("x, y, hidden, cut, start", [
    (axis("Time", "s"), limits(0, 1.5, "Count", "1"), 0, 2, False),
    (axis("Time", "s"), limits(.9, 3, "Count", "1"), 0, 3, True),
    (limits(0, 1.2, unit="s"), COUNT["y1"], 1, 1, False),
    (limits(2, 3, unit="s"), COUNT["y1"], 3, 0, False),   # only the empty bin is in view
    (limits(0, 4, unit="s"), limits(0, 2, "Count", "1"), 0, 0, False)])
def test_limits_that_hide_or_cut_bins_are_stated(x, y, hidden, cut, start):
    snap = plot([trace(0, BINS, [], "histogram")], "histogram", x=x, y1=y, histogram=bins(mode="edges", edges=[0, 1, 2, 3, 4]))
    found = notes(snap)
    assert any(f"{hidden} of 3 bin(s) with values outside the axis limits, not drawn" in n for n in found) == bool(hidden)
    assert any(f"{cut} of 3 bin(s) with values are cut at the axis limits" in n for n in found) == bool(cut)
    assert any("does not include 0, where the bars start" in n for n in found) == start
    assert inside(snap)[0] == ("WARN" if hidden or cut else "PASS")


def test_a_log_axis_states_its_bar_start():
    snap = plot([trace(0, BINS, [], "histogram")], "histogram", y1=limits(1, 10, "Count", "1", scale="log", base="1"),
                histogram=bins(mode="edges", edges=[0, 1, 2, 3, 4]))
    assert [n for n in notes(snap)] == ["Series 1 · 1 of 3 bin(s) with values equal the start value 1 and show no height."]
    snap["axes"]["y1"].update(min="0.5", base="0.1")
    assert any("does not include 0.1, where the bars start" in n for n in notes(snap)) and inside(snap)[0] == "WARN"
    snap = plot(five(), y1=limits(1, 10, scale="log", base="2.5"), bars=bars())
    assert notes(snap) == ["Series 1 · 2 of 5 bar(s) are below the start value 2.5 and point downwards."] and inside(snap)[0] == "PASS"


def test_a_lone_point_keeps_its_marker_and_the_notes_say_so():
    x = [float(i) for i in range(31)]
    y = [None if i in (12, 14) else 1. + i for i in range(31)]
    content, panel = render(plot([trace(0, x, y, markEvery=10)], x=limits(-1, 31, unit="s"), y1=limits(0, 40)))
    at = Svg(content).markers("curve-a-1", (-1, 31), (0, 40))
    assert [round(v) for v in at[:, 0]] == [0, 10, 13, 20, 30]
    assert any(n.endswith("The line passes through all points except 1 between gaps, which keeps a marker.") for n in panel["limitations"])
    _, panel = render(plot([trace(0, x, x, markEvery=10)]))
    assert any(n.endswith("The line passes through all points.") for n in panel["limitations"])


def test_the_export_note_of_a_long_generic_curve_counts_its_vertices():
    x = np.linspace(0, 1.4, 20001)
    snap = plot([trace(0, x.tolist(), (1 - np.exp(-6 * x)).tolist(), marker="none", axis="y1")], x=limits(0, 1.39, unit="s"))
    row = next(c for c in look(design(snap))[1] if c["rule"] == "line vertices")
    group, = Svg(render(snap)[0]).ids("curve-a-1")
    path = next(group.iter("{http://www.w3.org/2000/svg}path")).get("d")
    written = path.count("M") + path.count("L")
    assert written < 1000 and f"(a) {written:,} of 19,8" in row["detail"]


# ------------------------------------------------------------ 2. values on bin edges

def counted(values, how, **more):
    snap = plot([trace(0, values, [], "histogram")], "histogram", histogram={**bins(**how), "rule": "decimal"}, **COUNT, **more)
    return render(snap)[1]["derived"][0]["counts"]


def by_hand(values, edges):
    """Counts with decimal numbers and fractions only."""
    out = [0] * (len(edges) - 1)
    for v in (Fraction(Decimal(str(v))) for v in values):
        for k, (a, b) in enumerate(zip(edges, edges[1:])):
            if a <= v < b or v == b == edges[-1]:
                out[k] += 1
    return out


@pytest.mark.parametrize("how", [{"mode": "count", "count": 10}, {"mode": "width", "width": .1}, {"mode": "edges", "edges": TENTHS}])
def test_a_value_on_an_edge_stands_in_the_bin_that_starts_there(how):
    assert counted(TENTHS, how) == [1] * 9 + [2]
    assert counted([-v for v in TENTHS], how if how["mode"] != "edges" else {"mode": "edges", "edges": [-v for v in TENTHS[::-1]]}) == [1] * 9 + [2]


def test_neighbours_of_an_edge_stay_on_their_side():
    low, high = math.nextafter(.3, 0), math.nextafter(.3, 1)
    assert .1 * 3 == high  # the rounded edge that gave the wrong bin
    assert counted([0, low, 1], {"mode": "count", "count": 10})[2:4] == [1, 0]
    assert counted([0, .3, 1], {"mode": "count", "count": 10})[2:4] == [0, 1]
    assert counted([0, high, 1], {"mode": "count", "count": 10})[2:4] == [0, 1]
    # A cell cannot hold 1/3. The closest number is on the edge, the numbers beside it are not.
    third = 1 / 3
    assert counted([0, math.nextafter(third, 0), 1], {"mode": "count", "count": 3}) == [2, 0, 1]
    assert counted([0, third, 1], {"mode": "count", "count": 3}) == [1, 1, 1]
    assert counted([0, math.nextafter(third, 1), 1], {"mode": "count", "count": 3}) == [1, 1, 1]
    assert counted([0, third, math.nextafter(2 / 3, 0), 1], {"mode": "count", "count": 3}) == [1, 2, 1]


@pytest.mark.parametrize("parts", [3, 6, 7, 9, 12, 60, 360, 3600])
def test_evenly_spaced_results_of_a_division_fill_every_bin_once(parts):
    """Rows 1/parts apart, as after seconds / 60. The first and last value are often no decimal numbers either."""
    for first in (0, 1, -7, 31):
        for step in (1, 10):
            for n in (3, 30):
                values = np.array([(first + i * step) / parts for i in range(n + 1)])
                low, wide = gp._exact(values[0]), gp._exact(step / parts)
                assert (low, wide) == (Fraction(first, parts), Fraction(step, parts))
                for how in ({"mode": "count", "count": n}, {"mode": "width", "width": step / parts}):
                    edges = gp._edges(how, low, gp._exact(values[-1]))
                    assert gp._count(values, edges).tolist() == [1] * (n - 1) + [2], (first, step, n, how)


def test_seconds_and_the_same_times_in_minutes_give_one_histogram():
    seconds = [10 * k for k in range(31)]
    want = [1] * 29 + [2]
    for first in (0, 1):
        n = 30 - first
        minutes = [trace(0, [s / 60 for s in seconds[first:]], [], "histogram", xUnit="min")]
        for column in ([trace(0, seconds[first:], [], "histogram")], minutes):
            for unit in ("s", "min"):
                snap = plot(column, "histogram", x=axis("Time", unit), **COUNT, histogram={**bins(unit=column[0]["xUnit"], mode="count", count=n), "rule": "decimal"})
                assert render(snap)[1]["derived"][0]["counts"] == want[first:]
    old = plot([trace(0, [0, 1 / 3, 2 / 3, 1], [], "histogram")], "histogram", histogram=bins(mode="count", count=3), **COUNT)
    assert notes(old) == []  # these were right before


def test_hours_with_a_last_value_of_15_digits_count_like_seconds():
    """32000 s is 80/9 h. Its stored number is written 8.88888888888889, as short as a decimal number."""
    seconds = [19200, 22400, 25600, 28800, 32000]
    hours = [s / 3600 for s in seconds]
    assert repr(hours[-1]) == "8.88888888888889" and gp._exact(hours[-1]) == Fraction(80, 9)
    want = [1, 1, 1, 2]
    assert counted(seconds, {"mode": "count", "count": 4}) == counted(seconds, {"mode": "width", "width": 3200}) == want
    assert counted(hours, {"mode": "count", "count": 4}) == counted(hours, {"mode": "width", "width": 3200 / 3600}) == want
    assert counted([*hours[:3], math.nextafter(hours[3], 0), hours[4]], {"mode": "count", "count": 4}) == [1, 1, 2, 1]
    assert counted([*hours[:3], math.nextafter(hours[3], 9), hours[4]], {"mode": "count", "count": 4}) == want
    old = plot([trace(0, hours, [], "histogram", xUnit="h")], "histogram", x=axis("Time", "h"), histogram=bins(unit="h", mode="count", count=4), **COUNT)
    assert notes(old) == []  # these were right before
    typed = plot([trace(0, seconds, [], "histogram")], "histogram", x=axis("Time", "h"), **COUNT,
                 histogram={**bins(unit="h", mode="edges", edges=hours), "rule": "decimal"})
    assert render(typed)[1]["derived"][0]["counts"] == want


def test_grids_of_whole_seconds_in_hours():
    wrong = []
    for step in (100, 300, 400, 800, 1000, 1600, 2000, 3200, 6400):
        for first in range(13):
            for n in (3, 4, 5, 10, 12):
                hours = np.array([(first + i) * step / 3600 for i in range(n + 1)])
                for how in ({"mode": "count", "count": n}, {"mode": "width", "width": step / 3600}):
                    got = gp._count(hours, gp._edges(how, gp._exact(hours[0]), gp._exact(hours[-1]))).tolist()
                    if got != [1] * (n - 1) + [2]:
                        wrong.append((step, first, n, how["mode"]))
    assert wrong == []


@pytest.mark.parametrize("text", ["0.3", "8.445", "123456.789012345", "8.88888888888", "0.333333333333", "1.234567890123", "7.3890560989307",
                                  "2.71828182845905", "31.4159265358979", "-9.86960440108936", "0.000123456789012345"])
def test_long_decimal_numbers_stay_decimal(text):
    assert gp._exact(float(text)) == Fraction(text)


@pytest.mark.parametrize("first, step", [("1.234567890123", "0.310987654321"), ("7.3890560989307", "0.0123456789013"),
                                         ("2.71828182845905", "0.31415926535897"), ("-9.86960440108936", "0.27182818284591")])
def test_grids_of_long_decimal_numbers(first, step):
    for n in (4, 9, 20):
        exact = [Fraction(first) + i * Fraction(step) for i in range(n + 1)]
        values = [float(e) for e in exact]
        assert all(Fraction(repr(v)) == e for v, e in zip(values, exact))
        for how in ({"mode": "count", "count": n}, {"mode": "width", "width": float(step)}):
            assert counted(values, how) == [1] * (n - 1) + [2]


@pytest.mark.parametrize("value", [.3, .1, 1 / 6, 2 / 3, 80 / 9, 31 / 6, 1e-300 / 3, 8.445, math.pi, .1 + .2, 1e16 + 4, 1.7976931348623157e308, 5e-324, 123456.789012345])
def test_the_number_behind_a_stored_value_is_stored_as_that_value(value):
    assert float(gp._exact(value)) == value and gp._exact(-value) == -gp._exact(value)


def test_unequal_widths_typed_edges_and_values_outside():
    edges = [.1, .3, .35, .7, 1.1]
    values = [.1, .2, .3, .3, .34, .35, .6, .7, .7, 1.1, .09, 1.11, math.nextafter(.7, 0)]
    want = by_hand(values, [Fraction(Decimal(str(e))) for e in edges])
    assert want == [2, 3, 3, 3] and counted(values, {"mode": "edges", "edges": edges}) == want


def test_many_decimal_grids_agree_with_fractions():
    rng = np.random.default_rng(7)
    for step, n, digits in ((.1, 10, 1), (.05, 40, 2), (.7, 12, 1), (.003, 90, 3), (1.1, 7, 1)):
        start = round(float(rng.integers(-50, 50)) * step, digits)
        grid = [round(start + i * step, digits) for i in range(n + 1)]
        values = [*grid, *rng.permutation(grid)[:5].tolist()]
        exact = [Fraction(Decimal(str(start))) + Fraction(Decimal(str(step))) * i for i in range(n + 1)]
        want = by_hand(values, exact)
        assert sum(want) == len(values)
        assert counted(values, {"mode": "count", "count": n}) == want
        assert counted(values, {"mode": "width", "width": step}) == want


def test_units_do_not_move_values_off_an_edge():
    minutes = [trace(0, TENTHS, [], "histogram", xUnit="min"), trace(1, [6. * i for i in range(11)], [], "histogram")]
    snap = plot(minutes, "histogram", x=axis("Time", "h"), **COUNT, histogram={**bins(unit="min", mode="count", count=10), "rule": "decimal"})
    _, panel = render(snap)
    assert [d["counts"] for d in panel["derived"]] == [[1] * 9 + [2]] * 2
    np.testing.assert_allclose(panel["derived"][0]["edges"], [i / 600 for i in range(11)], rtol=1e-15)


def test_equal_values_and_bins_too_narrow():
    assert counted([2, 2, 2], {"mode": "count", "count": 4}) == [0, 0, 3, 0]
    assert counted([2, 2], {"mode": "width", "width": .5}) == [2]
    with pytest.raises(ValueError, match="bins are too narrow"):
        counted([1e16, 1e16 + 4], {"mode": "count", "count": 10})
    with pytest.raises(ValueError, match="more than 1000 bins"):
        counted([0, 1], {"mode": "width", "width": 1e-300})
    with pytest.raises(ValueError, match="beyond the largest number"):
        counted([0, 1e308, 1.5e308], {"mode": "width", "width": 1e308})


def test_a_saved_histogram_with_other_counts_says_so():
    old = plot([trace(0, TENTHS, [], "histogram")], "histogram", histogram=bins(mode="count", count=10), **COUNT)
    before = copy.deepcopy(old)
    found = notes(old)
    assert len(found) == 1 and "Counts have changed" in found[0] and "(1, 1, 2, 0, 1, 2, 1, 0, 1, 2)" in found[0]
    assert old == before  # the stored plot is not touched
    assert notes({**old, "histogram": {**old["histogram"], "rule": "decimal"}}) == []
    assert notes(plot([trace(0, BINS, [], "histogram")], "histogram", histogram=bins(mode="count", count=3), **COUNT)) == []
    # Computed values one stored step below 0.1 and 0.4 move to the bin before. The notice is true for them too.
    values = np.linspace(0, .7, 8).tolist()
    assert values[1] == math.nextafter(.1, 0) and values[4] == math.nextafter(.4, 0)
    found, = notes(plot([trace(0, values, [], "histogram")], "histogram", histogram=bins(mode="count", count=7), **COUNT))
    assert "a value just below it in the bin before" in found and "(1, 1, 1, 1, 1, 1, 2)" in found
    with pytest.raises(ValueError, match="Unknown rule"):
        render({**old, "histogram": {**old["histogram"], "rule": "nearest"}})


# ------------------------------------------------------------ 3. error bars

def three(**errors):
    return trace(0, [1, 2, 3], [1, 2, 3], errors=errors)


@pytest.mark.parametrize("snap, want", [
    (plot([three(x=column([1, 1, 1], "s"))], x=limits(.5, 3.5, unit="s")), ["2 X error bar(s) are cut at the axis limits"]),
    (plot([three(x=column([1, .5, 3], "s"))], x=axis("Time", "s", scale="log")), ["2 X error bar(s) reach zero or below and are cut on the log axis"]),
    (plot([three(x=column([.1, None, .1], "s"))]), ["1 point(s) without an X error value are shown without X error bar"]),
    (plot([three(y=column([.1, None, .1]), x=column([None, None, .1], "s"))]),
     ["1 point(s) without an error value are shown without error bar", "2 point(s) without an X error value are shown without X error bar"]),
    # The point at 3 is outside, a part of its error bar is not.
    (plot([three(x=column([.1, .1, 1], "s"))], x=limits(0, 2.5, unit="s")), ["1 X error bar(s) are cut", "1 of 3 point(s) outside"]),
    (plot([three(y=column([.1, .1, 1]))], y1=limits(0, 2.5)), ["1 error bar(s) are cut", "1 of 3 point(s) outside"]),
    # Out of sight in Y: only the point is reported.
    (plot([three(x=column([.1, .1, 1], "s"))], x=limits(0, 3.5, unit="s"), y1=limits(0, 2.5)), ["1 of 3 point(s) outside"]),
    (plot([three(y=column([.1, .1, .1]), x=column([.1, .1, .1], "s"))]), [])])
def test_missing_and_cut_error_bars_of_curves_are_stated(snap, want):
    found = notes(snap)
    assert len(found) == len(want) and all(w in n for w, n in zip(want, found)), found


LOG = {"scale": "log", "base": ".1"}


@pytest.mark.parametrize("snap, want", [
    (plot([trace(0, [1, 2, 3], [1, 2, 3], "bar", errors={"y": column([1.5, .1, 3])})], y1=axis(**LOG), bars=bars()),
     "2 error bar(s) reach zero or below and are cut on the log axis"),
    # A: 1 and 9, mean 5, SD 5.66. B: 5 and 6.
    (plot([trace(0, [], [1, 9, 5, 6], "bar", categories=["A", "A", "B", "B"])], "category", y1=axis(**LOG), bars=bars(basis="mean", error="sd")),
     "1 error bar(s) reach zero or below and are cut on the log axis"),
    (plot([trace(0, [], [1, 9, 5, 6], "bar", categories=["A", "A", "B", "B"])], "category", y1=limits(0, 7), bars=bars(basis="mean", error="sd")),
     "1 error bar(s) are cut at the axis limits"),
    (plot([trace(0, [1, 2, 3], [1, 2, 3], "bar", errors={"y": column([.1, .1, None])})], bars=bars()), "1 bar(s) without an error value")])
def test_missing_and_cut_error_bars_of_bars_are_stated(snap, want):
    assert [want in n for n in notes(snap)] == [True]


def test_the_visible_part_of_an_error_bar_of_a_hidden_bar_is_stated():
    # The second bar goes from 3 to 3.2, above the limit. Its error bar reaches down to 2.2.
    found = notes(plot([trace(0, [1, 2], [2, 3.2], "bar", errors={"y": column([.1, 1])})], y1=limits(1, 2.9, base="3"), bars=bars()))
    assert any("1 of 2 bar(s) outside the axis limits, not drawn" in n for n in found)
    assert any("1 error bar(s) are cut at the axis limits" in n for n in found)


def test_the_preflight_names_error_bars():
    snap = plot([three(x=column([1, 1, 1], "s"))], x=limits(.5, 3.5, unit="s"))
    assert inside(snap) == ("WARN", "Error bars outside or cut at the axis limits: (a) 2 of 3")
    snap = plot([trace(0, [1, 2, 3], [1, 2, 3], "bar", errors={"y": column([.5, .5, .5])})], x=limits(0, 2.7, unit="s"), bars=bars())
    assert inside(snap) == ("WARN", "Bars outside or cut at the axis limits: (a) 1 of 3. Error bars outside or cut at the axis limits: (a) 1 of 3")
    assert inside(plot([three(x=column([.1, .1, .1], "s"))])) == ("PASS", "Every plotted point and error bar lies inside the axis limits")
    assert inside(plot([three()])) == ("PASS", "Every plotted point lies inside the axis limits")


# ------------------------------------------------------------ 4. the error of a mean

@pytest.mark.parametrize("error", ["", None, "missing"])
def test_means_without_a_chosen_error_are_refused(error):
    rule = bars(basis="mean", error=error)
    if error == "missing":
        del rule["error"]
    with pytest.raises(ValueError, match="Choose the error bars of the means"):
        render(plot(five(), bars=rule))


def test_exact_counting_stays_fast_and_complete():
    values = np.round(np.random.default_rng(1).uniform(0, 1, 100_000), 2)
    got = gp._count(values, [Fraction(i, 100) for i in range(101)])
    assert got.tolist() == [*np.bincount(np.round(values * 100).astype(int), minlength=101)[:99], int((values >= .99).sum())]
