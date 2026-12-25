"""Plots of any workbook columns: curves, bars and histograms with up to three Y axes. No analysis runs here.

A generic plot is one more kind of frozen plot of the Figure Composer. It stores the chosen cells with their row
numbers, units and column identities. What a bar or bin shows is calculated from those cells when the figure is
drawn, by the rule the person chose. The statistics come from the vendored Library tool SCIPLOT-01. Bin edges are
worked out here as exact fractions, and each value is compared with the number a cell would hold for the edge.

Positions: "number" places X values on a numeric axis, "category" gives each distinct entry of a column one place
(1, 2, 3 …) in the order of the rows, "histogram" counts the X values in bins.
"""
from __future__ import annotations

import hashlib
import math
import re
from decimal import Decimal
from fractions import Fraction

import numpy as np
from matplotlib import font_manager
from matplotlib.collections import LineCollection
from matplotlib.cbook import STEP_LOOKUP_MAP
from matplotlib.patches import Rectangle
from matplotlib.transforms import IdentityTransform, ScaledTranslation, blended_transform_factory

from vitrifit_dma.vendor.kpa_sciplot import hist_edges, summary

from . import numeric_dataset as nd
from .figure_text import FALLBACK
from .mechanical_panel import category_ticks
from .snapshot_panel import (DASHES, DISPLAY_GROUPS, MARKERS, _check_axis, _factor, _names, _number, _outside, _text, _values, apply_axis,
                             lonely_points)

KIND = "plot"
MODES = ("number", "category", "histogram")
TYPES = ("curve", "bar", "histogram")
SIDES = {"y1": "left", "y2": "right", "y3": "right"}
AXIS_NAMES = {"x": "X", "y1": "Left Y", "y2": "Right Y", "y3": "Third Y"}
STEPS = {"after": "steps-post", "before": "steps-pre", "middle": "steps-mid"}
HATCHES = {"none": None, "diagonal": "///", "cross": "xxx", "dots": "..."}
BASES = ("values", "mean", "sum", "count")
ERRORS = {"none": "", "sd": "± 1 sample standard deviation (n − 1 in the denominator)",
          "se": "± 1 standard error of the mean", "ci95": "95 % confidence intervals of the mean (t distribution)"}
MEASURES = {"count": "Count", "percent": "Percent", "density": "Density"}
MAX_BARS, MAX_BINS = 1000, 1000
EXACT = "decimal"  # histograms chosen since bin edges are exact fractions
WHOLE_MS = "ms"  # histograms chosen since times in min and h are also read as whole milliseconds
PER_UNIT = {"h": 3_600_000, "min": 60_000}  # milliseconds
GAP_PT = 9.  # between two Y axes on the same side, room for ticks that point inwards


def category_axis(snap):
    return snap.get("kind") == "Statistics" or snap.get("kind") == KIND and snap.get("x_mode") == "category"


def _choice(value, allowed, message):
    if value not in allowed:
        raise ValueError(message)
    return value


def _within(value, low, high, what):
    if not low <= _number(value) <= high:
        raise ValueError(f"Choose {low:g}–{high:g} for the {what}")
    return float(value)


def _unit(unit):
    return "" if unit in ("", "1", "unit not set") else f" {unit}"


def _g(value):
    return f"{value:.6g}"


# ---------------------------------------------------------------- checks

def _check(snap):
    mode = _choice(snap.get("x_mode"), MODES, "Choose numbers, categories or a histogram for X")
    axes, traces = snap.get("axes"), snap.get("traces")
    if not isinstance(axes, dict) or not {"x", "y1"} <= set(axes) <= {"x", *SIDES}:
        raise ValueError("A plot needs X and a left Y axis, with up to two more Y axes")
    for name, axis in axes.items():
        _check_axis(axis)
        if name == "x":
            continue
        _choice(axis.get("side", SIDES[name]), ("left", "right"), "Place each Y axis left or right")
        if axis.get("offset") is not None:
            _within(axis["offset"], 0, 60, "distance of a Y axis (mm)")
            if name == "y1" and axis["offset"]:
                raise ValueError("The first Y axis stays at the plot area")
        if axis.get("color") is not None and not re.fullmatch(r"#[a-fA-F0-9]{6}", str(axis["color"])):
            raise ValueError("Invalid axis colour")
        if axis.get("base") not in (None, ""):
            _number(axis["base"])
    if mode == "category" and (axes["x"]["scale"] != "linear" or axes["x"]["rangeMode"] != "auto"):
        raise ValueError("Categories are evenly spaced. They take no log scale and no limits")
    if not isinstance(traces, list) or not 1 <= len(traces) <= 80:
        raise ValueError("Choose 1–80 curves")
    kinds = set()
    for t in traces:
        if not isinstance(t, dict) or t.get("axis") not in SIDES or t["axis"] not in axes:
            raise ValueError("Choose an available Y axis")
        for key in ("label", "xQuantity", "yQuantity", "xUnit", "yUnit"):
            _text(t.get(key))
        if (t.get("role") != "data" or not isinstance(t.get("visible"), bool) or not isinstance(t.get("pin"), dict)
                or not re.fullmatch(r"#[a-fA-F0-9]{6}", str(t.get("color")))
                or t.get("dash") not in DASHES or t.get("marker") not in MARKERS
                or not .1 <= _number(t.get("width")) <= 8 or not 1 <= _number(t.get("size")) <= 20
                or t.get("fill", "filled") not in ("open", "filled") or t.get("hatch", "none") not in HATCHES):
            raise ValueError("Invalid curve styling or source reference")
        _within(t.get("cap", 2.5), 0, 20, "width of the error bar ends (pt)")
        for key, value in t["pin"].items():
            if key.endswith("_id") and value is not None:
                _text(value)
        kinds.add(_choice(t.get("plot"), TYPES, "Choose a curve, bars or a histogram"))
        if (t["plot"] == "histogram") != (mode == "histogram"):
            raise ValueError("A histogram needs a panel of its own")
        if t.get("step") is not None:
            _choice(t["step"], STEPS, "Choose where the steps change")
        rows = t.get("rows")
        lengths = {"x": 0 if mode == "category" else len(rows or []), "y": 0 if mode == "histogram" else len(rows or [])}
        if not isinstance(rows, list) or not rows or any(type(r) is not int or r < 1 for r in rows) or len(set(rows)) != len(rows):
            raise ValueError("Every plotted value needs its own workbook row number")
        if any(not isinstance(t.get(k), list) or len(t[k]) != n for k, n in lengths.items()):
            raise ValueError("Coordinate and source row counts disagree")
        names = t.get("categories")
        if (mode == "category") != isinstance(names, list) or names is not None and (
                len(names) != len(rows) or any(c is not None and (not _text(c).strip()) for c in names)):
            raise ValueError("Each row of a category plot needs its category or an explicit gap")
        errors = t.get("errors", {})
        if not isinstance(errors, dict) or not set(errors) <= {"y", "yMinus", "x"} or "yMinus" in errors and "y" not in errors:
            raise ValueError("Unknown error column")
        if errors and (t["plot"] == "histogram" or "x" in errors and (mode != "number" or t["plot"] == "bar")):
            raise ValueError("This plot type takes no such error column")
        for e in errors.values():
            if not isinstance(e, dict) or not isinstance(e.get("values"), list) or len(e["values"]) != len(rows):
                raise ValueError("Error values and source row counts disagree")
            _text(e.get("unit"))
            _text(e.get("name"))
    if "bar" in kinds:
        bars = snap.get("bars")
        if not isinstance(bars, dict):
            raise ValueError("Choose what the bars show")
        _choice(bars.get("arrangement"), ("grouped", "stacked"), "Choose grouped or stacked bars")
        _choice(bars.get("basis"), BASES, "Choose what the bars show: single values, mean, sum or count")
        _within(bars.get("width"), .05, 1, "bar width")
        _within(bars.get("gap"), 0, .9, "space between bars")
        if bars["basis"] == "mean":
            _choice(bars.get("error"), ERRORS, "Choose the error bars of the means")
        if bars["basis"] != "values" and any(t["plot"] == "bar" and t.get("errors") for t in traces):
            raise ValueError("An error column belongs to single values. Choose bars of single values or remove it")
        if mode == "number" and axes["x"]["scale"] == "log":
            raise ValueError("Bars at numeric positions need a linear X axis. Use categories instead")
    if mode == "histogram":
        _check_histogram(snap.get("histogram"), axes, traces)
    return mode, axes, traces


def _check_histogram(options, axes, traces):
    if not isinstance(options, dict) or not isinstance(options.get("bins"), dict):
        raise ValueError("Choose the bins of the histogram")
    bins = options["bins"]
    kind = _choice(bins.get("mode"), ("count", "width", "edges"), "Choose the number, the width or the edges of the bins")
    if kind == "count" and (type(bins.get("count")) is not int or not 1 <= bins["count"] <= MAX_BINS):
        raise ValueError(f"Choose 1–{MAX_BINS} bins")
    if kind == "width" and _number(bins.get("width")) <= 0:
        raise ValueError("The bin width must be positive")
    if kind == "edges":
        edges = bins.get("edges")
        if not isinstance(edges, list) or not 2 <= len(edges) <= MAX_BINS + 1 or not np.all(np.diff([_number(e) for e in edges]) > 0):
            raise ValueError("Bin edges are two or more increasing numbers")
    measure = _choice(options.get("measure"), MEASURES, "Choose count, percent or density")
    _choice(options.get("arrangement"), ("overlay", "stacked", "grouped"), "Choose how several histograms are shown")
    _choice(options.get("rule"), (None, EXACT), "Unknown rule for values on bin edges")
    _choice(options.get("times"), (None, WHOLE_MS), "Unknown rule for times on bin edges")
    _text(options.get("unit"))
    if any(t["axis"] != "y1" for t in traces):
        raise ValueError("Histograms share the left Y axis")
    x = axes["x"]["unit"]
    wanted = {"count": "1", "percent": "%", "density": "1" if x in ("", "1", "unit not set") else f"1/{x}"}[measure]
    if axes["y1"]["unit"] != wanted:
        raise ValueError(f"The Y axis of this histogram is in {wanted}")


# ---------------------------------------------------------------- what is drawn

def _linear(values, unit, axis):
    return _values(values, unit, {**axis, "scale": "linear"})


def _errors(trace, side, unit, axis, name):
    """Error column in display units. A negative error is refused, a missing one stays a gap."""
    e = trace.get("errors", {}).get(side)
    if e is None:
        return None
    try:
        _factor(e["unit"], unit)
    except ValueError:
        raise ValueError(f"{name} · The error column “{e['name']}” is in {e['unit'] or 'no unit'}, the values are in {unit or 'no unit'}") from None
    out = _linear(e["values"], e["unit"], axis)
    negative = np.flatnonzero(out < 0)
    if len(negative):
        raise ValueError(f"{name} · Error values cannot be negative (row {trace['rows'][negative[0]]} of “{e['name']}”)")
    return out


def _positions(mode, trace, x, places):
    """Place on X of every row: the value, or the place of its category."""
    if mode != "category":
        return x
    return np.array([places.get(c, np.nan) for c in trace["categories"]], dtype=float)


def _curve(trace, x, y, axis, name):
    lower = _errors(trace, "yMinus", trace["yUnit"], axis, name)
    upper = _errors(trace, "y", trace["yUnit"], axis, name)
    lower = upper if lower is None else lower
    item = {"x": x, "y": y, "lower": lower, "upper": upper}
    shown = np.isfinite(x) & np.isfinite(y)
    return item, shown


def _error_notes(name, kind, at, other, lower, upper, axis, across, shown, warnings):
    """What the error bars of a curve do not show. kind is "" for Y and "X " for X; `other` is the place on the other axis."""
    known = shown & np.isfinite(lower) & np.isfinite(upper)
    absent = int((shown & ~known).sum())
    if absent:
        warnings.append(f"{name} · {absent} point(s) without an {kind}error value are shown without {kind}error bar.")
    low = np.zeros(len(at), dtype=bool)
    if axis["scale"] == "log":
        low = known & (np.where(known, at - lower, 1) <= 0)
        if low.any():
            warnings.append(f"{name} · {int(low.sum())} {kind}error bar(s) reach zero or below and are cut on the log axis.")
    # Also the visible part of an error bar whose point lies outside.
    cut = int((known & ~low & _span(at - lower, at + upper, axis)[1] & ~across(other)).sum())
    if cut:
        warnings.append(f"{name} · {cut} {kind}error bar(s) are cut at the axis limits.")


def _bars(snap, trace, at, y, axis, name, warnings):
    """One value per bar by the chosen rule. Rows are never combined unless a rule that combines them was chosen."""
    basis = snap["bars"]["basis"]
    groups = {}
    for i, place in enumerate(at):
        if np.isfinite(place):
            groups.setdefault(float(place), []).append(i)
    category = trace.get("categories")

    def called(i):
        return f"“{category[i]}”" if category else f"X = {_g(at[i])}"

    low, high = _errors(trace, "yMinus", trace["yUnit"], axis, name), _errors(trace, "y", trace["yUnit"], axis, name)
    low = high if low is None else low
    out, missing, single = [], 0, 0
    for place, members in groups.items():
        valid = [i for i in members if np.isfinite(y[i])]
        missing += len(members) - len(valid)
        if basis == "values" and len(valid) > 1:
            raise ValueError(f"{name} · {called(valid[0])} occurs in {len(valid)} rows ({', '.join(str(trace['rows'][i]) for i in valid[:4])}"
                             + (" …" if len(valid) > 4 else "") + "). Choose mean, sum or count, or plot fewer rows")
        if not valid and basis != "count":
            continue
        values, error = y[valid], None
        if basis == "values":
            value = values[0]
            if high is not None and np.isfinite(high[valid[0]]) and np.isfinite(low[valid[0]]):
                error = float(low[valid[0]]), float(high[valid[0]])
        elif basis == "mean":
            value, spread, n = summary(values, snap["bars"]["error"])
            if snap["bars"]["error"] != "none":
                error = (float(spread), float(spread)) if n > 1 else None
                single += n == 1
        else:
            value = values.sum() if basis == "sum" else len(valid)
        out.append({"at": place, "value": float(value), "error": error, "n": len(valid), "rows": [trace["rows"][i] for i in valid],
                    **({"category": category[members[0]]} if category else {})})
    if missing:
        warnings.append(f"{name} · {missing} row(s) without a number are left out of the bars.")
    if single:
        warnings.append(f"{name} · {single} bar(s) with n = 1 are shown without error bar.")
    if high is not None and basis == "values" and any(b["error"] is None for b in out):
        warnings.append(f"{name} · {sum(b['error'] is None for b in out)} bar(s) without an error value are shown without error bar.")
    return out


def _simplest(low, high):
    """The fraction with the smallest denominator from low to high, both above zero."""
    whole = math.floor(low)
    if whole == low:
        return Fraction(whole)
    if whole + 1 <= high:
        return Fraction(whole + 1)
    return whole + 1 / _simplest(1 / (high - whole), 1 / (low - whole))


def _exact(value, unit=None):
    """The number that a stored value stands for. Its nearest stored number is always the value itself.

    A time in min or h that is the stored number of a whole count of milliseconds is read as that count. Instruments
    record such times, and up to 1000 h this happens by chance for fewer than 1 in 1000 other values.

    0.3 is 3/10. A value that needs more than 15 digits is the result of a calculation: 0.16666666666666666 is the
    closest a cell can hold to 1/6, so the simplest fraction with this closest number is taken. Some results need fewer
    digits by chance: 80/9 is stored as 8.88888888888889. Between two whole numbers lie about q² fractions with
    denominators up to q, and 10^d decimals with d places. The fraction is taken if its kind is 100 times rarer, because
    a chance hit is then unlikely. For 80/9 that is 9² against 10^14.
    """
    value = float(value)
    if unit in PER_UNIT and abs(value) < 1000:
        whole = Fraction(round(Fraction(value) * PER_UNIT[unit]), PER_UNIT[unit])
        if float(whole) == value:
            return whole
    written = Fraction(repr(value))
    if value.is_integer():
        return written
    size = abs(value)
    here = Fraction(size)
    found = _simplest((here + Fraction(math.nextafter(size, 0))) / 2, (here + Fraction(math.nextafter(size, math.inf))) / 2)
    decimal = Decimal(repr(value)).normalize().as_tuple()
    if float(found) != size or len(decimal.digits) <= 15 and 100 * found.denominator ** 2 >= 10 ** -decimal.exponent:
        return written
    return found if value > 0 else -found


def _exact_factor(unit, target):
    """The unit conversion without rounding. 1/60 stays a sixtieth."""
    def size(value):
        whole = round(1 / value)
        return Fraction(1, whole) if whole and float(Fraction(1, whole)) == value else _exact(value)
    if unit != target:
        for units in DISPLAY_GROUPS:
            if unit in units and target in units:
                return size(units[unit]) / size(units[target])
    return _exact(_factor(unit, target))


def _edges(bins, low, high, unit=None):
    """Exact bin edges in the unit they were chosen in. low and high are the smallest and largest listed value."""
    if bins["mode"] == "edges":
        return [_exact(e, unit) for e in bins["edges"]]
    if bins["mode"] == "width":
        width = _exact(bins["width"], unit)
        if (high - low) / width > MAX_BINS:
            raise ValueError(f"This bin width gives more than {MAX_BINS} bins")
        return [low + width * i for i in range(max(1, math.ceil((high - low) / width)) + 1)]
    if low == high:
        low, high = low - Fraction(1, 2), high + Fraction(1, 2)
    return [low + (high - low) * i / bins["count"] for i in range(bins["count"] + 1)]


def _count(values, edges):
    """Values per bin. Each bin includes its lower edge, the last one both. edges are exact, in the unit of the values.

    A cell cannot hold every edge: 1/6 is stored as the closest number. A value that is stored as the same number as the
    edge is on the edge. Its neighbours, one stored step away, are not. The values themselves are never rounded.
    """
    near = np.array([float(e) for e in edges])
    if not np.all(np.diff(near) > 0):
        raise ValueError("The bins are too narrow for numbers of this size. Choose fewer or wider bins")
    place = np.searchsorted(near, values, "right") - 1
    place[values == near[-1]] = len(edges) - 2
    return np.bincount(place[(place >= 0) & (place < len(edges) - 1)], minlength=len(edges) - 1)


def _earlier_counts(data, edges, bins, factors):
    """Counts of a histogram as drawn before values on an edge were compared exactly."""
    own = [v * f for v, f in zip(data, factors)]
    old = np.array(bins["edges"], dtype=float) if bins["mode"] == "edges" else hist_edges(np.concatenate(own), bins.get("count", 1), bins.get("width"))
    return [np.histogram(v, old)[0].tolist() for v in own]


def _histogram(snap, warnings):
    """Counts per bin. The edges come from all listed columns in the unit they were chosen in, so that neither hiding a
    curve nor another display unit moves a bin."""
    options, axis = snap["histogram"], snap["axes"]["x"]
    bins = options["bins"]
    for t in snap["traces"]:  # refuses other quantities and numbers that the unit of the bins cannot hold
        _values(t["x"], t["xUnit"], {"unit": options["unit"], "scale": "linear"})
    data = [_values(t["x"], t["xUnit"], {"unit": t["xUnit"], "scale": "linear"}) for t in snap["traces"]]
    valid = [v[np.isfinite(v)] for v in data]
    factors = [_exact_factor(t["xUnit"], options["unit"]) for t in snap["traces"]]
    if not any(len(v) for v in valid):
        raise ValueError("The chosen column has no numbers")

    def exact_edges(times):
        """times: whether times are read as whole milliseconds, as figures do since that rule exists."""
        units = [t["xUnit"] if times else None for t in snap["traces"]]
        ends = [_exact(e, u) * f for v, f, u in zip(valid, factors, units) if len(v) for e in (v.min(), v.max())]
        return _edges(bins, min(ends), max(ends), options["unit"] if times else None)

    def counts_for(edges):
        return [_count(v, [e / f for e in edges]) for v, f in zip(valid, factors)]
    edges = exact_edges(True)
    display = _exact_factor(options["unit"], axis["unit"])
    try:
        shown = np.array([float(e * display) for e in edges])
        every = counts_for(edges)
    except OverflowError as exc:
        raise ValueError("The bins reach beyond the largest number that can be stored. Choose narrower bins") from exc
    if options.get("rule") == EXACT and options.get("times") != WHOLE_MS:
        old = [c.tolist() for c in counts_for(exact_edges(False))]
        if old != [c.tolist() for c in every]:
            warnings.append("Counts have changed: times in min and h are now read as whole milliseconds where they are the stored number "
                            "of one. This figure was made with a version that did not"
                            + (f" ({', '.join(map(str, old[0]))})." if len(old) == 1 and len(old[0]) <= 20 else "."))
    if options.get("rule") != EXACT and (old := _earlier_counts(valid, edges, bins, [float(f) for f in factors])) != [c.tolist() for c in every]:
        warnings.append("Counts have changed: values are now compared with the exact bin edges. A value on an edge stands in the bin that "
                        "starts there, a value just below it in the bin before. This figure was made with a version that used rounded "
                        "edges" + (f" ({', '.join(map(str, old[0]))})." if len(old) == 1 and len(old[0]) <= 20 else "."))
    if axis["scale"] == "log" and shown[0] <= 0:
        raise ValueError("A log X axis needs positive bin edges")
    items = []
    for i, (t, all_values, v) in enumerate(zip(snap["traces"], data, valid)):
        counts = every[i]
        if not t["visible"]:
            continue
        if not len(v):
            raise ValueError(f"{t['label']} has no plottable values")
        if len(v) < len(all_values):
            warnings.append(f"{t['label']} · {len(all_values) - len(v)} row(s) without a number are not counted.")
        if counts.sum() < len(v):
            warnings.append(f"{t['label'][:80]} · {len(v) - int(counts.sum())} of {len(v)} value(s) lie outside the bin edges and are not counted.")
        heights = {"count": counts, "percent": 100 * counts / len(v), "density": counts / (len(v) * np.diff(shown))}[options["measure"]]
        items.append({"trace": t, "index": i, "edges": shown, "heights": heights.astype(float), "counts": counts, "n": len(v)})
    return items


def _base(axis, name):
    """Value at which bars start, in the displayed unit. Zero, unless a person entered another one."""
    given = axis.get("base")
    base = 0. if given in (None, "") else _number(given)
    if axis["scale"] == "log" and base <= 0:
        raise ValueError(f"Bars start at 0, which the log {AXIS_NAMES[name]} axis cannot show. Enter a positive start value for the bars, or show points")
    return base


def _stack(snap, items):
    """Place, width and start of every bar. Stacked values above and below zero pile up on their own side."""
    axes, bars = snap["axes"], [i for i in items if "bars" in i]
    if not bars:
        return
    stacked = snap["bars"]["arrangement"] == "stacked"
    places = sorted({b["at"] for i in bars for b in i["bars"]})
    unit = 1. if snap["x_mode"] == "category" or len(places) < 2 else float(np.min(np.diff(places)))
    slots = list(dict.fromkeys(i["trace"]["axis"] for i in bars)) if stacked else [i["index"] for i in bars]
    slot = snap["bars"]["width"] * unit / len(slots)
    piles = {}
    for item in bars:
        name = item["trace"]["axis"]
        base = _base(axes[name], name)
        if stacked and (base or axes[name]["scale"] == "log"):
            raise ValueError("Stacked bars start at zero on a linear axis")
        shift = (slots.index(name if stacked else item["index"]) - (len(slots) - 1) / 2) * slot
        for b in item["bars"]:
            start = base
            if stacked:
                key = name, b["at"], b["value"] < 0
                start = piles.get(key, 0.)
                piles[key] = start + b["value"]
            if axes[name]["scale"] == "log" and b["value"] <= 0:
                b["hidden"] = True
            b.update(center=b["at"] + shift, width=slot * (1 - snap["bars"]["gap"]), start=start,
                     end=start + b["value"] if stacked else b["value"])


def _stack_bins(snap, items):
    options, base = snap["histogram"], _base(snap["axes"]["y1"], "y1")
    if options["arrangement"] == "stacked" and (base or snap["axes"]["y1"]["scale"] == "log"):
        raise ValueError("Stacked bars start at zero on a linear axis")
    pile = 0.
    for k, item in enumerate(items):
        left, width = item["edges"][:-1], np.diff(item["edges"])
        if options["arrangement"] == "grouped":
            width = width / len(items)
            left = left + k * width
        item["start"] = np.full(len(left), base) if options["arrangement"] != "stacked" else np.zeros(len(left)) + pile
        item["end"] = item["heights"] + (pile if options["arrangement"] == "stacked" else 0)
        pile = item["end"] if options["arrangement"] == "stacked" else pile
        item["left"], item["wide"] = left, width


def _outside_note(trace, hidden, total):
    return f"{trace['label'][:80]} · {hidden} of {total} point(s) outside the axis limits, not drawn. Source data retained."


def prepare(snap, index, remaining):
    """Validated plot: (what is drawn, provenance, number of coordinates)."""
    mode, axes, traces = _check(snap)
    count = sum(len(t["rows"]) for t in traces)
    if count > remaining:
        raise ValueError("Composition exceeds 100,000 coordinates. Use fewer sources or panels.")
    notes, warnings, caption, items = [], [], [], []
    shown = [t for t in traces if t["visible"]]
    if not shown:
        raise ValueError("Select at least one visible trace")
    # Categories keep the order of the rows, first curve first.
    names = list(dict.fromkeys(c for t in shown for c in t.get("categories") or [] if c is not None))
    if len(names) > MAX_BARS:
        raise ValueError(f"More than {MAX_BARS} categories. Choose fewer rows")
    if mode == "category" and not names:
        raise ValueError("The chosen category column is empty")
    places = {c: i + 1 for i, c in enumerate(names)}
    if mode == "histogram":
        items = _histogram(snap, warnings)
        _stack_bins(snap, items)
        _limit_notes(snap, items, warnings)
    else:
        for i, t in enumerate(traces):
            axis, name = axes[t["axis"]], t["label"][:80]
            counted = t["plot"] == "bar" and snap["bars"]["basis"] == "count"
            if counted and axis["unit"] != "1":
                raise ValueError("Bars that count rows need a Y axis without a unit")
            # Hidden curves are checked as well, so that showing them later cannot fail on their units.
            x = np.zeros(len(t["rows"])) if mode == "category" else _values(t["x"], t["xUnit"], axes["x"])
            y = _linear(t["y"], t["yUnit"], {"unit": t["yUnit"]} if counted else axis)
            if not t["visible"]:
                continue
            at = _positions(mode, t, x, places)
            if mode == "category" and np.isnan(at).any():
                warnings.append(f"{name} · {int(np.isnan(at).sum())} row(s) without a category are not drawn.")
            if t["plot"] == "bar":
                item = {"trace": t, "index": i, "bars": _bars(snap, t, at, y, axis, name, warnings)}
                if not item["bars"]:
                    raise ValueError(f"{name} has no plottable values on these scales")
                items.append(item)
                continue
            if t["marker"] == t["dash"] == "none" or t.get("step") and t["dash"] == "none":
                raise ValueError("Show a line, markers or both on each visible curve. Steps need a line")
            every = t.get("markEvery")
            if every is not None:
                if type(every) is not int or not 1 <= every <= 10_000 or t["dash"] == "none":
                    raise ValueError("Show a marker at every 1st to 10,000th point of a line")
            raw_x = np.asarray(t["x"], dtype=float) if mode == "number" else at
            missing = int((~(np.isfinite(raw_x) & np.isfinite(y))).sum())
            low = 0
            if axis["scale"] == "log" or axes["x"]["scale"] == "log":
                low = int((np.isfinite(raw_x) & np.isfinite(y) & ((axes["x"]["scale"] == "log") & (raw_x <= 0)
                                                                 | (axis["scale"] == "log") & (y <= 0))).sum())
                if low:
                    warnings.append(f"{name} · {low} point(s) at or below zero cannot be shown on the log axis. Source data retained.")
            if axis["scale"] == "log":
                y = np.where(y > 0, y, np.nan)
            if missing + low == len(y):
                raise ValueError(f"{name} has no plottable values on these scales")
            if missing:
                warnings.append(f"{name} · {missing} missing value(s) appear as gaps. Source data retained.")
            item, seen = _curve(t, at, y, axis, name)
            alone = len(lonely_points(at, y)) if t["marker"] == "none" and not t.get("step") else 0
            if alone:
                warnings.append(f"{name} · {alone} measured point(s) between gaps are not visible, because a line needs two points. "
                                "Show markers to see them.")
            item["wide"] = _errors(t, "x", t["xUnit"], axes["x"], name)
            if (every or 1) > 1 and t["marker"] != "none":
                lonely = len(lonely_points(at, y))
                notes.append(f"{name} · Markers at 1 in {every} points. The line passes through all points"
                             + (f" except {lonely} between gaps, which keep{'s' if lonely == 1 else ''} a marker." if lonely else "."))
            off = lambda values, along=axes["x"]: _outside(values, along) if mode == "number" else np.zeros(len(values), dtype=bool)
            if item["upper"] is not None:
                _error_notes(name, "", y, at, item["lower"], item["upper"], axis, off, seen, warnings)
            if item["wide"] is not None:
                _error_notes(name, "X ", at, y, item["wide"], item["wide"], axes["x"], lambda values: _outside(values, axis), seen, warnings)
            hidden = int((seen & ((_outside(at, axes["x"]) if mode == "number" else False) | _outside(y, axis))).sum())
            if hidden:
                warnings.append(_outside_note(t, hidden, int(seen.sum())))
            items.append({"trace": t, "index": i, **item})
        _stack(snap, items)
        _bar_warnings(snap, items, warnings)
    unitless = [f"{t['label']} ({side})" for t in shown for side, unit in (("X", t["xUnit"]), ("Y", t["yUnit"]))
                if unit in ("", "unit not set") and not (side == "X" and mode == "category" or side == "Y" and mode == "histogram"
                                                        or side == "Y" and t["plot"] == "bar" and snap["bars"]["basis"] == "count")]
    if unitless:
        warnings.append("Unit not set: " + _names(unitless) + ". Set it in the source workbook.")
    unsaved = [str(t["pin"].get("title") or t["label"]) for t in shown if not t["pin"].get("dataset_id")]
    if unsaved:
        warnings.append("Source not saved in the Research Library: " + _names(unsaved) + ". Coordinates cannot be verified.")
    inset = _inset(snap, items)
    caption += _caption(snap, items)
    if inset:
        caption.append(f"The inset enlarges {inset['x'][0]}–{inset['x'][1]}{_unit(axes['x']['unit'])} in X and {inset['y'][0]}–{inset['y'][1]}"
                       f"{_unit(axes[inset['axis']]['unit'])} on the {AXIS_NAMES[inset['axis']]} axis. It shows the same points.")
    sources = [{**t["pin"], "role": "data", "label": t["label"], "plot": t["plot"], "axis": t["axis"], "quantity": t["yQuantity"],
                "unit": t["yUnit"], "x_unit": t["xUnit"], "visible": t["visible"], "rows": len(t["rows"]),
                "errors": {k: {n: e.get(n) for n in ("id", "name", "unit")} for k, e in t.get("errors", {}).items()}} for t in traces]
    provenance = {"panel": chr(97 + index), "kind": "snapshot", "plot": KIND, "sources": sources, "run_ids": [], "session_ids": [],
                  "limitations": notes, "disclosures": warnings, "comparison_id": None, "caption_notes": caption,
                  "axes": {k: {n: a.get(n) for n in ("title", "unit", "scale", "side")} for k, a in axes.items()},
                  **({"inset": inset} if inset else {}), "derived": _derived(snap, items), "snapshot_sha256": hashlib.sha256(nd.canonical(snap).encode()).hexdigest()}
    return {"items": items, "categories": names}, provenance, count


def _span(low, high, axis):
    """(nothing of it is inside the axis limits, a part of it is outside) for spans from low to high."""
    if axis["rangeMode"] != "manual":
        return np.zeros(len(low), dtype=bool), np.zeros(len(low), dtype=bool)
    bottom, top = _number(axis["min"]), _number(axis["max"])
    ends = _outside(low, axis) | _outside(high, axis)
    # A bar that only touches a limit shows nothing. One without height does, on the limit as well.
    hidden = ends & ((high <= bottom) | (low >= top))
    return hidden, ends & ~hidden


def _limit_notes(snap, items, warnings):
    """Bars and bins that the axis limits hide or cut, with their error bars, and where bars start."""
    axes, along = snap["axes"], snap["axes"]["x"]
    for item in items:
        t = item["trace"]
        if "bars" in item:
            middle, width, start, end = (np.array([b[k] for b in item["bars"]], dtype=float) for k in ("center", "width", "start", "end"))
        elif "edges" in item:
            full = item["counts"] > 0
            width, start, end = item["wide"][full], item["start"][full], item["end"][full]
            middle = item["left"][full] + width / 2
        else:
            continue
        name, axis = t["label"][:80], axes[t["axis"]]
        what, total = "bar(s)" if "bars" in item else "bin(s) with values", len(end)
        gone, narrowed = _span(middle - width / 2, middle + width / 2, along)
        lost, shortened = _span(np.minimum(start, end), np.maximum(start, end), axis)
        hidden = gone | lost
        cut = ~hidden & (narrowed | shortened)
        if hidden.any():
            warnings.append(f"{name} · {int(hidden.sum())} of {total} {what} outside the axis limits, not drawn. Source data retained.")
        if cut.any():
            warnings.append(f"{name} · {int(cut.sum())} of {total} {what} are cut at the axis limits. Source data retained.")
        base = _base(axis, t["axis"])
        if base:
            level, down = int((end == start).sum()), int((end < start).sum())
            if level:
                warnings.append(f"{name} · {level} of {total} {what} equal the start value {_g(base)} and show no height.")
            if down:
                warnings.append(f"{name} · {down} of {total} {what} are below the start value {_g(base)} and point downwards.")
        if "bars" not in item:
            continue
        errors = np.array([b["error"] or (np.nan, np.nan) for b in item["bars"]], dtype=float)
        known, tips = np.isfinite(errors).all(axis=1), (end - errors[:, 0], end + errors[:, 1])
        low = known & (tips[0] <= 0) if axis["scale"] == "log" else np.zeros(total, dtype=bool)
        if low.any():
            warnings.append(f"{name} · {int(low.sum())} error bar(s) reach zero or below and are cut on the log axis.")
        across = _outside(middle, along)
        # Also the visible part of an error bar whose bar lies outside.
        cut = known & ~low & np.where(hidden, ~across & _span(*tips, axis)[1], across | _outside(tips[0], axis) | _outside(tips[1], axis))
        if cut.any():
            warnings.append(f"{name} · {int(cut.sum())} error bar(s) are cut at the axis limits.")
    for name in dict.fromkeys(i["trace"]["axis"] for i in items if "bars" in i or "edges" in i):
        base = _base(axes[name], name)
        if _outside(np.array([base]), axes[name])[0]:
            warnings.append(f"{AXIS_NAMES[name]} does not include {_g(base)}, where the bars start. Bar lengths no longer show proportions.")


def _bar_warnings(snap, items, warnings):
    for item in items:
        if "bars" not in item:
            continue
        t, axis = item["trace"], snap["axes"][item["trace"]["axis"]]
        low = sum("hidden" in b for b in item["bars"])
        if low:
            warnings.append(f"{t['label'][:80]} · {low} bar(s) at or below zero cannot be shown on the log axis. Source data retained.")
        item["bars"] = [b for b in item["bars"] if "hidden" not in b]
        if not item["bars"]:
            raise ValueError(f"{t['label'][:80]} has no plottable values on these scales")
    _limit_notes(snap, items, warnings)
    for name in dict.fromkeys(i["trace"]["axis"] for i in items if "bars" in i):
        stacked = [i["trace"] for i in items if "bars" in i and i["trace"]["axis"] == name]
        quantities = {t["yQuantity"].strip().lower() for t in stacked}
        if snap["bars"]["arrangement"] == "stacked" and snap["bars"]["basis"] != "count" and len(quantities) > 1:
            warnings.append(f"{AXIS_NAMES[name]} stacks different quantities: " + _names([t["yQuantity"] or t["label"] for t in stacked]) + ".")


def _caption(snap, items):
    """Facts a reader needs and the artwork does not say."""
    axes, notes = snap["axes"], []
    if snap["x_mode"] == "histogram":
        options, edges = snap["histogram"], items[0]["edges"]
        unit = _unit(axes["x"]["unit"])
        width = np.diff(edges)
        same = np.allclose(width, width[0], rtol=1e-9)
        notes.append(f"Histogram: {len(width)} bins " + (f"of {_g(width[0])}{unit} " if same else "of different widths ")
                     + f"from {_g(edges[0])} to {_g(edges[-1])}{unit}. Each bin includes its lower edge, the last one both edges.")
        notes.append({"count": "Bars show counts", "percent": "Bars show the percentage of all values of the curve",
                      "density": "Bars show the probability density (area 1 for all values of the curve)"}[options["measure"]]
                     + ". " + "; ".join(f"{i['trace']['label']}: n = {i['n']}" for i in items) + ".")
    bars = [i for i in items if "bars" in i]
    if bars:
        basis, n = snap["bars"]["basis"], sorted({b["n"] for i in bars for b in i["bars"]})
        many = f" n = {n[0]}" + (f" to {n[-1]}" if n[-1] != n[0] else "") + " per bar."
        notes.append({"values": "Each bar shows one measured value.", "mean": "Bars show means." + many,
                      "sum": "Bars show sums." + many, "count": "Bars show the number of valid values."}[basis])
        if basis == "mean" and snap["bars"]["error"] != "none":
            notes.append("Error bars show " + ERRORS[snap["bars"]["error"]] + ".")
        on = [i["trace"]["axis"] for i in items if "bars" in i]
        if snap["bars"]["arrangement"] == "stacked" and len(set(on)) < len(on):
            notes.append("Stacked bars add up from zero, positive values upwards and negative values downwards.")
    if bars or snap["x_mode"] == "histogram":
        for name in dict.fromkeys(i["trace"]["axis"] for i in items if "bars" in i or "edges" in i):
            base = _base(axes[name], name)
            if base:
                notes.append(f"Bars on the {AXIS_NAMES[name]} axis start at {_g(base)}{_unit(axes[name]['unit'])}, not at zero.")
    for item in items:
        t = item["trace"]
        for side, e in t.get("errors", {}).items():
            what = {"y": "upper Y" if "yMinus" in t["errors"] else "Y", "yMinus": "lower Y", "x": "X"}[side]
            notes.append(f"{t['label']}: {what} error bars show the column “{e['name']}”{' (' + e['unit'] + ')' if _unit(e['unit']) else ''} as entered.")
    for side in ("x", *SIDES):
        used = [i["trace"] for i in items if side == "x" or i["trace"]["axis"] == side]
        if side not in axes or side == "x" and snap["x_mode"] == "category" or side != "x" and snap["x_mode"] == "histogram":
            continue
        for unit in dict.fromkeys(t["xUnit" if side == "x" else "yUnit"] for t in used
                                  if side == "x" or not (t["plot"] == "bar" and snap["bars"]["basis"] == "count")):
            if unit != axes[side]["unit"]:
                notes.append(f"{AXIS_NAMES[side]}: values recorded in {unit} are shown in {axes[side]['unit']} (× {_g(_factor(unit, axes[side]['unit']))}).")
    return notes


def _derived(snap, items):
    """Numbers that the figure shows and the columns do not contain, in display units."""
    out = []
    for i in items:
        if "bars" in i:
            out.append({"curve": i["index"] + 1, "bars": [{**({"category": b["category"]} if "category" in b else {"x": b["at"]}),
                        "value": b["value"], "n": b["n"], "rows": b["rows"], "start": b["start"], "end": b["end"],
                        "error": list(b["error"]) if b["error"] else None} for b in i["bars"]]})
        elif "edges" in i:
            out.append({"curve": i["index"] + 1, "edges": i["edges"].tolist(), "counts": i["counts"].tolist(),
                        "values": i["heights"].tolist(), "n": i["n"]})
    return out


# ---------------------------------------------------------------- sources

def _cells(rows, index):
    return [r[index] if type(r[index]) in (float, int) else None for r in rows]


def _same_text(cell, text):
    if text is None or cell is None:
        return (text or "") == ("" if cell is None else str(cell).strip())
    if type(cell) in (float, int):
        try:
            return float(text) == cell
        except ValueError:
            return False
    return str(cell).strip() == text


def verify(store, trace, datasets):
    """Compare every plotted cell with its row and column of the saved dataset, found by their stable identities."""
    pin = trace["pin"]
    key = pin.get("dataset_id")
    if not key:
        return
    if key not in datasets:
        datasets[key] = nd.get_dataset(store, key)
    rec = datasets[key]
    ds = rec["dataset"]
    if pin.get("dataset_sha256") != rec["dataset_sha256"] or pin.get("workbook_id") != ds.get("workbook", {}).get("id", key):
        raise ValueError("Dataset digest mismatch")
    places = {c["id"]: i for i, c in enumerate(ds["columns"])}
    total = len(ds["rows"])
    # Empty rows at the end of a sheet are not saved. They can only be empty here as well.
    rows = [ds["rows"][r - 1] if r <= total else [None] * len(places) for r in trace["rows"]]

    def column(identity, unit, quantity=None):
        if identity not in places:
            raise ValueError("Saved column not found")
        saved = ds["columns"][places[identity]]
        if unit != (saved["unit"] or "unit not set") or quantity is not None and quantity != saved.get("quantity", ""):
            raise ValueError("Plotted column differs from the saved dataset")
        return places[identity]

    if trace.get("categories") is not None:
        at = column(pin.get("x_id"), trace["xUnit"], trace["xQuantity"])
        good = all(_same_text(r[at], c) for r, c in zip(rows, trace["categories"]))
    elif pin.get("x_id") == "row":
        good = trace["x"] == trace["rows"] and trace["xUnit"] == "1"
    else:
        good = trace["x"] == _cells(rows, column(pin.get("x_id"), trace["xUnit"], trace["xQuantity"]))
    if trace["plot"] != "histogram":
        good = good and trace["y"] == _cells(rows, column(pin.get("y_id"), trace["yUnit"], trace["yQuantity"]))
    for e in trace.get("errors", {}).values():
        good = good and e["values"] == _cells(rows, column(e.get("id"), e["unit"]))
    if not good:
        raise ValueError("Plotted column differs from the saved dataset")


def newer_version(store, pin):
    """Date of the latest different save of the same sheet, made after the plotted one."""
    nd.ensure_schema(store)
    with store._db() as db:
        row = db.execute(f"""SELECT max(b.created_at) AS at FROM {nd.TABLE} a JOIN {nd.TABLE} b ON b.sample_id=a.sample_id
            AND b.created_at>a.created_at AND b.dataset_sha256<>a.dataset_sha256
            WHERE a.id=? AND json_extract(b.dataset_json,'$.workbook.id')=?""", (pin.get("dataset_id"), pin.get("workbook_id"))).fetchone()
    return row["at"]


# ---------------------------------------------------------------- drawing

def _inset(snap, items):
    """An enlarged part of the same plot: its place in fractions of the plot area and its limits in displayed units."""
    inset = snap.get("inset")
    if inset is None:
        return None
    if not isinstance(inset, dict) or snap["x_mode"] != "number":
        raise ValueError("An inset needs a plot with numbers on X")
    if not any(i["trace"]["axis"] == inset.get("axis") and "bars" not in i for i in items):
        raise ValueError("Choose the Y axis of a visible curve for the inset")
    box, spans = inset.get("box"), [inset.get("x"), inset.get("y")]
    if not isinstance(box, list) or len(box) != 4 or not all(isinstance(s, list) and len(s) == 2 for s in spans):
        raise ValueError("Give the place and the limits of the inset")
    left, bottom, width, height = (_within(v, 0, 1, "place of the inset") for v in box)
    if min(width, height) < .1 or left + width > 1 + 1e-9 or bottom + height > 1 + 1e-9:
        raise ValueError("The inset must be at least a tenth of the plot area and stay inside it")
    for which, span in zip(("x", inset["axis"]), spans):
        if not all(isinstance(v, str) for v in span):
            raise ValueError("Enter the limits of the inset as numbers")
        _check_axis(_zoomed(snap["axes"][which], span))
    return {k: inset[k] for k in ("box", "axis", "x", "y")}


def _zoomed(axis, span):
    return {**axis, "title": "", "rangeMode": "manual", "min": span[0], "max": span[1], "tickSpacing": ""}


def _draw_inset(ax, twins, snap, items, style, letter, series):
    """Drawn on the uppermost axes, so that no curve of another axis runs over it."""
    inset, axes = snap["inset"], snap["axes"]
    child = [ax, *twins.values()][-1].inset_axes(inset["box"], zorder=6)
    child.set_gid(f"inset-{letter}")
    for item in items:
        t = item["trace"]
        if t["axis"] != inset["axis"] or "bars" in item:
            continue
        before = len(child.lines)
        series(child, item["x"], item["y"], "_nolegend_", item["index"], style, trace=t)
        child.lines[before].set_gid(f"inset-curve-{letter}-{item['index'] + 1}")
        if t.get("step"):
            child.lines[before].set_drawstyle(STEPS[t["step"]])
        _whiskers(child, t, f"inset-{letter}-{item['index'] + 1}", item["x"], item["y"], item["lower"], item["upper"], item["wide"])
    limits = []
    for which, name in (("x", "x"), ("y", inset["axis"])):
        apply_axis(child, which, _zoomed(axes[name], inset[which]))
        getattr(child, f"set_{which}label")("")
        limits.append(sorted(getattr(child, f"get_{which}lim")()))
    family = [style["pub_relfont_family"], FALLBACK] if style.get("pub_text_mode") == "scientific" else style["pub_relfont_family"]
    child.tick_params(axis="both", which="both", labelsize=style["pub_rel_num_sz"] * .8, labelfontfamily=family, direction="in", length=2)
    for spine in child.spines.values():
        spine.set_linewidth(style.get("pub_axis_lw", .8) * .8)
    (x0, x1), (y0, y1) = limits
    frame = Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, edgecolor="#555555", linewidth=.6, linestyle=(0, (3, 2)), zorder=3)
    frame.set_gid(f"inset-frame-{letter}")
    target = twins.get(inset["axis"], ax)
    frame.set_transform(target.transData)
    target.add_artist(frame)


def draw(ax, snap, prepared, style, letter, series, style_axes):
    """Draw one panel on its axes. Returns {name: axes} of the additional Y axes, which share X."""
    axes, items = snap["axes"], prepared["items"]
    used = [n for n in SIDES if any(i["trace"]["axis"] == n for i in items)]
    twins = {}
    for name in used:
        if name != "y1":
            twins[name] = ax.twinx()
            fonts = style_axes(twins[name], style, "relaxation")
            twins[name].yaxis.label.set_fontproperties(font_manager.FontProperties(**fonts))
            twins[name].patch.set_visible(False)
            twins[name].xaxis.set_visible(False)
    for item in items:
        target, trace, key = twins.get(item["trace"]["axis"], ax), item["trace"], f"{letter}-{item['index'] + 1}"
        label = trace["label"] if trace.get("inLegend", True) else "_nolegend_"
        if "bars" in item:
            _draw_bars(target, item, trace, label, key)
        elif "edges" in item:
            full = item["counts"] > 0
            _patches(target, item, trace, label, key, item["left"][full] + item["wide"][full] / 2, item["wide"][full], item["start"][full],
                     item["end"][full], alpha=.55 if snap["histogram"]["arrangement"] == "overlay" and len(items) > 1 else 1.)
        else:
            before = len(target.lines)
            series(target, item["x"], item["y"], label, item["index"], style, trace=trace)
            line = target.lines[before]
            line.set_gid(f"curve-{key}")
            if trace.get("step"):
                line.set_drawstyle(STEPS[trace["step"]])
            _whiskers(target, trace, key, item["x"], item["y"], item["lower"], item["upper"], item["wide"])
    apply_axis(ax, "x", axes["x"])
    for name in used:
        apply_axis(twins.get(name, ax), "y", axes[name])
    if "y1" not in used:
        ax.yaxis.set_visible(False)
    if snap["x_mode"] == "category":
        category_ticks(ax, prepared["categories"], style, 1)
        if axes["x"].get("reverse"):
            ax.invert_xaxis()
    for name in used:
        _place(twins.get(name, ax), axes[name], name, bool(twins))
    for each in (ax, *twins.values()):
        each.tick_params(axis="both", which="both", labelsize=style["pub_rel_num_sz"], labelfontfamily=style["pub_relfont_family"])
    if snap.get("inset"):
        _draw_inset(ax, twins, snap, items, style, letter, series)
    return twins


def _patches(target, item, trace, label, key, centers, widths, starts, ends, alpha=1.):
    filled = trace.get("fill", "filled") == "filled"
    drawn = target.bar(centers, ends - starts, width=widths, bottom=starts, label=label, zorder=2, alpha=alpha,
                       color=trace["color"] if filled else "white", edgecolor="#222222" if filled else trace["color"],
                       linewidth=min(float(trace["width"]), 8.), hatch=HATCHES[trace.get("hatch", "none")])
    drawn.curve = item["index"]
    for k, patch in enumerate(drawn.patches):
        patch.set_gid(f"bar-{key}-{k + 1}")


def _draw_bars(target, item, trace, label, key):
    bars = item["bars"]
    pick = {k: np.array([b[k] for b in bars], dtype=float) for k in ("center", "width", "start", "end")}
    _patches(target, item, trace, label, key, pick["center"], pick["width"], pick["start"], pick["end"])
    errors = np.array([b["error"] or (np.nan, np.nan) for b in bars], dtype=float)
    _whiskers(target, {**trace, "color": "#222222"}, key, pick["center"], pick["end"], errors[:, 0], errors[:, 1], None)


def _whiskers(target, trace, key, x, y, lower, upper, wide):
    for side, low, high in (("y", lower, upper), ("x", wide, wide)):
        if high is None:
            continue
        good = np.isfinite(x) & np.isfinite(y) & np.isfinite(low) & np.isfinite(high)
        if not good.any():
            continue
        _, caps, lines = target.errorbar(x[good], y[good], fmt="none", ecolor=trace["color"], elinewidth=float(trace["width"]),
                                         capsize=float(trace.get("cap", 2.5)), capthick=float(trace["width"]), zorder=3,
                                         **{side + "err": np.vstack([low[good], high[good]])})
        for artist, part in [(c, "ends") for c in caps] + [(line, "bars") for line in lines]:
            artist.set_gid(f"error-{key}-{side}-{part}")


def _place(target, axis, name, several):
    side, color = axis.get("side", SIDES[name]), axis.get("color")
    if several or side != "left":
        target.yaxis.set_ticks_position(side)
        target.yaxis.set_label_position(side)
    if name != "y1":
        for where, spine in target.spines.items():
            spine.set_visible(where == side)
        if axis.get("offset"):
            _move(target, side, axis["offset"] * 72 / 25.4)
    if color:
        target.tick_params(axis="y", which="both", colors=color)
        target.yaxis.label.set_color(color)
        target.yaxis.get_offset_text().set_color(color)
        target.spines[side].set_edgecolor(color)


def _move(target, side, distance):
    """Set a Y axis apart from the plot area (pt). Its power of ten moves with it."""
    target.spines[side].set_position(("outward", distance))
    shift = ScaledTranslation((distance if side == "right" else -distance) / 72, 0, target.figure.dpi_scale_trans)
    target.yaxis.get_offset_text().set_transform(blended_transform_factory(target.transAxes + shift, IdentityTransform()))


def _labels_box(target, renderer):
    """Room taken by the ticks, numbers and title of a Y axis. Its power of ten stands above the plot area."""
    power = target.yaxis.get_offset_text()
    power.set_visible(False)
    try:
        return target.yaxis.get_tightbbox(renderer)
    finally:
        power.set_visible(True)


def _sides(ax, twins, axes):
    """Drawn Y axes of a panel by side, from the plot area outwards."""
    out = {"left": [], "right": []}
    for name in SIDES:
        target = ax if name == "y1" else twins.get(name)
        if target is not None and target.yaxis.get_visible():
            out[axes[name].get("side", SIDES[name])].append((name, target))
    return out


def separate(fig, panels):
    """Move Y axes on the same side apart, unless a person chose their distance. panels: (ax, twins, axes settings)."""
    crowded = [(p, side) for p in panels for side in _sides(*p).values() if len(side) > 1]
    if not crowded:
        return
    fig.canvas.draw()  # measured with the final labels
    renderer = fig.canvas.get_renderer()
    for (_, _, axes), side in crowded:
        reach = 0.
        for name, target in side:
            where = axes[name].get("side", SIDES[name])
            box, spine = _labels_box(target, renderer), target.spines[where].get_window_extent(renderer)
            wide = (box.x1 - spine.x1 if where == "right" else spine.x0 - box.x0) * 72 / fig.dpi if box else 0.
            at = axes[name]["offset"] * 72 / 25.4 if axes[name].get("offset") is not None else reach
            if at:
                _move(target, where, at)
            reach = max(reach, at + wide + GAP_PT)


def collisions(fig, ax, twins, axes):
    """Notes on Y axes that overlap. Call after the layout is final."""
    renderer, notes = fig.canvas.get_renderer(), []
    for side in _sides(ax, twins, axes).values():
        for (name, a), (other, b) in zip(side, side[1:]):
            one, two = _labels_box(a, renderer), _labels_box(b, renderer)
            if one and two and min(one.x1, two.x1) - max(one.x0, two.x0) > 1:
                notes.append(f"{AXIS_NAMES[name]} and {AXIS_NAMES[other]} axis overlap. Increase the distance or place one on the other side.")
    starts = {name: each.transData.transform((1, _base(axes[name], name)))[1] for name, each in {"y1": ax, **twins}.items()
              if any(getattr(c, "patches", None) for c in each.containers)}
    if starts and max(starts.values()) - min(starts.values()) > 1:
        notes.append("Bars on different Y axes start at different heights, so their lengths cannot be compared. Set limits that place the starts at one height.")
    return notes


def free_legend(fig, ax, twins):
    """Place an automatic legend where it hides the fewest points of all Y axes. Matplotlib looks at one axis only."""
    legend = ax.get_legend()
    if legend is None or not twins and not ax.child_axes and not ax.containers:
        return
    fig.canvas.draw()
    renderer, area = fig.canvas.get_renderer(), ax.get_window_extent()
    box, pad = legend.get_window_extent(renderer), 4 * fig.dpi / 72
    points, solid = [], []
    for each in (ax, *twins.values()):
        for line in each.lines:
            with np.errstate(all="ignore"):
                p = each.transData.transform(np.column_stack([np.asarray(v, dtype=float) for v in line.get_data(orig=False)]))
            if hasattr(line, "curve") and line.get_linestyle() not in ("None", "", " ") and len(p) > 1:
                p = np.column_stack(STEP_LOOKUP_MAP[line.get_drawstyle()](*p.T))
                p = np.concatenate([p[:-1] + (p[1:] - p[:-1]) * f for f in np.linspace(0, 1, 9)])
            points.append(p[np.isfinite(p).all(axis=1)])
        for bars in each.collections:  # error bars
            if isinstance(bars, LineCollection) and str(bars.get_gid()).startswith("error-"):
                for segment in bars.get_segments():
                    with np.errstate(all="ignore"):
                        a, b = bars.get_transform().transform(np.asarray(segment, dtype=float)[[0, -1]])
                    p = a + (b - a) * np.linspace(0, 1, 65)[:, None]
                    points.append(p[np.isfinite(p).all(axis=1)])
        solid += [patch.get_window_extent(renderer) for bars in each.containers if hasattr(bars, "curve") for patch in bars.patches]
    solid += [child.get_tightbbox(renderer) for each in (ax, *twins.values()) for child in each.child_axes]
    points = np.concatenate(points) if points else np.empty((0, 2))

    def hidden(place):
        vertical, horizontal = place.split()
        x = {"left": area.x0 + pad, "right": area.x1 - pad - box.width, "center": (area.x0 + area.x1 - box.width) / 2}[horizontal]
        y = area.y1 - pad - box.height if vertical == "upper" else area.y0 + pad
        inside = (points[:, 0] > x - pad) & (points[:, 0] < x + box.width + pad) & (points[:, 1] > y - pad) & (points[:, 1] < y + box.height + pad)
        covered = sum(max(0, min(b.x1, x + box.width) - max(b.x0, x)) * max(0, min(b.y1, y + box.height) - max(b.y0, y)) for b in solid)
        return inside.sum() + 100 * covered / (box.width * box.height)
    legend.set_loc(min(("upper right", "upper left", "lower left", "lower right", "upper center", "lower center"), key=hidden))


def legend_order(handles, names):
    """The order of the curve list, also across axes and between bars and lines."""
    order = sorted(range(len(handles)), key=lambda i: getattr(handles[i], "curve", len(handles)))
    return [handles[i] for i in order], [names[i] for i in order]
