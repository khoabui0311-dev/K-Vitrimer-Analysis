"""CL-43: independent Python oracle for the FTIR wavenumber -> measured-point selection.

The production helper is TypeScript (``vitrifit2/web/src/ftirWavenumberSelection.ts``,
checked by ``validation/js/ftir_wavenumber_selection_smoke.cjs``). This file states the
same rules independently, by brute force over every point with exact ``Fraction``
arithmetic, and checks the shared golden file both implementations must match:

* hand-written cases with literal expectations, written before running either code;
* seeded random cases (ascending/descending, uneven steps, exact midpoints, end
  half-steps, out-of-range bounds) whose expectations come from this oracle.

Synthetic data only. Run ``python tests/test_cl43_ftir_wavenumber_selection.py --write``
to regenerate the golden file after an intentional rule change.
"""
from __future__ import annotations

import json
import random
import re
import sys
from fractions import Fraction
from pathlib import Path

GOLDEN = Path(__file__).resolve().parents[1] / "docs" / "v2" / "acceptance" / "fixtures" / "cl43" / "wavenumber_selection_cases.json"
_DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", re.ASCII)


def _exact_number(x):
    # repr(float) is the shortest round-trip decimal, as JavaScript's String(x).
    return Fraction(repr(float(x))) if not isinstance(x, int) else Fraction(x)


def _input(v):
    if isinstance(v, bool):
        return None, "input_missing"
    if isinstance(v, (int, float)):
        if v != v or v in (float("inf"), float("-inf")):
            return None, "input_not_a_number"
        return _exact_number(v), None
    if not isinstance(v, str) or not v.strip():
        return None, "input_missing"
    t = v.strip()
    if len(t) > 40 or not _DECIMAL.fullmatch(t):
        return None, "input_not_a_number"
    return Fraction(t), None


def oracle(axis, a, b, min_points):
    if type(min_points) is not int or min_points < 1:
        return {"ok": False, "code": "invalid_option"}
    if len(axis) < 2:
        return {"ok": False, "code": "axis_too_short"}
    for i, v in enumerate(axis):
        if not isinstance(v, (int, float)) or isinstance(v, bool) or v != v or abs(v) == float("inf"):
            return {"ok": False, "code": "axis_not_finite", "row": i}
        if not v > 0:
            return {"ok": False, "code": "axis_not_positive", "row": i}
    x = [_exact_number(v) for v in axis]
    if x[1] == x[0]:
        return {"ok": False, "code": "axis_repeated_value", "row": 1}
    asc = x[1] > x[0]
    for i in range(1, len(x)):
        if x[i] == x[i - 1]:
            return {"ok": False, "code": "axis_repeated_value", "row": i}
        if (x[i] > x[i - 1]) != asc:
            return {"ok": False, "code": "axis_not_monotonic", "row": i}
    wa, ea = _input(a)
    if ea:
        return {"ok": False, "code": ea}
    wb, eb = _input(b)
    if eb:
        return {"ok": False, "code": eb}
    if wa == wb:
        return {"ok": False, "code": "zero_width_range"}
    low, high = sorted([wa, wb])
    lo_x, hi_x = min(x), max(x)
    n = len(x)

    def pick(w, bound):
        if w < lo_x or w > hi_x:
            end_row = x.index(lo_x if w < lo_x else hi_x)
            neighbour = x[end_row + 1] if end_row == 0 else x[end_row - 1]
            if abs(w - x[end_row]) <= abs(x[end_row] - neighbour) / 2:
                return end_row, "end_half_step"
            return None, bound
        d = [abs(w - v) for v in x]
        best = min(d)
        rows = [i for i in range(n) if d[i] == best]
        if best == 0:
            return rows[0], "exact"
        if len(rows) == 1:
            return rows[0], "nearest"
        assert len(rows) == 2
        # inside the requested range: the larger wavenumber for the low bound, the smaller for the high bound
        inside = max(rows, key=lambda i: x[i]) if bound == "low" else min(rows, key=lambda i: x[i])
        return inside, "tie_inward"

    rl, hl = pick(low, "low")
    if rl is None:
        return {"ok": False, "code": "out_of_range", "bound": "low"}
    rh, hh = pick(high, "high")
    if rh is None:
        return {"ok": False, "code": "out_of_range", "bound": "high"}
    points = sum(1 for v in x if x[rl] <= v <= x[rh])
    if points < min_points:
        return {"ok": False, "code": "too_few_points"}
    return {"ok": True, "rows": [min(rl, rh), max(rl, rh)], "points": points,
            "orientation": "ascending" if asc else "descending",
            "low": {"row": rl, "wavenumber": axis[rl], "how": hl},
            "high": {"row": rh, "wavenumber": axis[rh], "how": hh}}


# Hand-written expectations (literals; not produced by either implementation).
ASC = [1690.0, 1700.5, 1710.0, 1720.0, 1730.25, 1740.0, 1750.0]
DESC = list(reversed(ASC))
FLOATY = [0.1, 0.2, 0.3, 0.4]
HAND = [
    ("asc_nearest", ASC, "1701", "1739", 3, {"ok": True, "rows": [1, 5], "points": 5, "orientation": "ascending",
        "low": {"row": 1, "wavenumber": 1700.5, "how": "nearest"}, "high": {"row": 5, "wavenumber": 1740.0, "how": "nearest"}}),
    ("desc_same_window_file_order", DESC, "1701", "1739", 3, {"ok": True, "rows": [1, 5], "points": 5, "orientation": "descending",
        "low": {"row": 5, "wavenumber": 1700.5, "how": "nearest"}, "high": {"row": 1, "wavenumber": 1740.0, "how": "nearest"}}),
    ("reversed_input_order", ASC, "1739", "1701", 3, {"ok": True, "rows": [1, 5], "points": 5, "orientation": "ascending",
        "low": {"row": 1, "wavenumber": 1700.5, "how": "nearest"}, "high": {"row": 5, "wavenumber": 1740.0, "how": "nearest"}}),
    ("exact_hits", ASC, "1710", "1730.25", 3, {"ok": True, "rows": [2, 4], "points": 3, "orientation": "ascending",
        "low": {"row": 2, "wavenumber": 1710.0, "how": "exact"}, "high": {"row": 4, "wavenumber": 1730.25, "how": "exact"}}),
    ("ties_resolve_inward", ASC, "1715", "1735.125", 2, {"ok": True, "rows": [3, 4], "points": 2, "orientation": "ascending",
        "low": {"row": 3, "wavenumber": 1720.0, "how": "tie_inward"}, "high": {"row": 4, "wavenumber": 1730.25, "how": "tie_inward"}}),
    ("ties_inward_descending", DESC, "1715", "1735.125", 2, {"ok": True, "rows": [2, 3], "points": 2, "orientation": "descending",
        "low": {"row": 3, "wavenumber": 1720.0, "how": "tie_inward"}, "high": {"row": 2, "wavenumber": 1730.25, "how": "tie_inward"}}),
    ("tie_inward_too_narrow", ASC, "1715", "1716", 3, {"ok": False, "code": "too_few_points"}),
    ("end_half_step_accepted", ASC, "1686", "1754.5", 3, {"ok": True, "rows": [0, 6], "points": 7, "orientation": "ascending",
        "low": {"row": 0, "wavenumber": 1690.0, "how": "end_half_step"}, "high": {"row": 6, "wavenumber": 1750.0, "how": "end_half_step"}}),
    ("end_exactly_half_step", ASC, "1684.75", "1755", 3, {"ok": True, "rows": [0, 6], "points": 7, "orientation": "ascending",
        "low": {"row": 0, "wavenumber": 1690.0, "how": "end_half_step"}, "high": {"row": 6, "wavenumber": 1750.0, "how": "end_half_step"}}),
    ("below_range", ASC, "1684.7", "1720", 3, {"ok": False, "code": "out_of_range", "bound": "low"}),
    ("above_range_desc", DESC, "1700", "1755.01", 3, {"ok": False, "code": "out_of_range", "bound": "high"}),
    # 0.15 is the exact decimal midpoint of 0.1 and 0.2; binary floats would say 0.1 is nearer.
    ("exact_midpoint_despite_float_noise", FLOATY, "0.15", "0.4", 2, {"ok": True, "rows": [1, 3], "points": 3, "orientation": "ascending",
        "low": {"row": 1, "wavenumber": 0.2, "how": "tie_inward"}, "high": {"row": 3, "wavenumber": 0.4, "how": "exact"}}),
    ("numbers_accepted", ASC, 1700.5, 1720, 3, {"ok": True, "rows": [1, 3], "points": 3, "orientation": "ascending",
        "low": {"row": 1, "wavenumber": 1700.5, "how": "exact"}, "high": {"row": 3, "wavenumber": 1720.0, "how": "exact"}}),
    ("scientific_text", ASC, "1.7e3", "1.72E3", 2, {"ok": True, "rows": [1, 3], "points": 3, "orientation": "ascending",
        "low": {"row": 1, "wavenumber": 1700.5, "how": "nearest"}, "high": {"row": 3, "wavenumber": 1720.0, "how": "exact"}}),
    ("band_needs_three", ASC, "1700.5", "1710", 3, {"ok": False, "code": "too_few_points"}),
    ("anchors_two_ok", ASC, "1700.5", "1710", 2, {"ok": True, "rows": [1, 2], "points": 2, "orientation": "ascending",
        "low": {"row": 1, "wavenumber": 1700.5, "how": "exact"}, "high": {"row": 2, "wavenumber": 1710.0, "how": "exact"}}),
    ("same_point_after_snap", ASC, "1719", "1721", 2, {"ok": False, "code": "too_few_points"}),
    ("zero_width", ASC, "1720", "1720.0", 2, {"ok": False, "code": "zero_width_range"}),
    ("comma_decimal", ASC, "1720,5", "1730", 2, {"ok": False, "code": "input_not_a_number"}),
    ("word", ASC, "C=O", "1730", 2, {"ok": False, "code": "input_not_a_number"}),
    ("unit_suffix", ASC, "1720 cm-1", "1730", 2, {"ok": False, "code": "input_not_a_number"}),
    ("empty", ASC, "  ", "1730", 2, {"ok": False, "code": "input_missing"}),
    ("repeated_axis", [1700.0, 1710.0, 1710.0, 1720.0], "1700", "1720", 2, {"ok": False, "code": "axis_repeated_value", "row": 2}),
    ("non_monotonic_axis", [1700.0, 1710.0, 1705.0, 1720.0], "1700", "1720", 2, {"ok": False, "code": "axis_not_monotonic", "row": 2}),
    ("non_positive_axis", [0.0, 10.0, 20.0], "5", "15", 2, {"ok": False, "code": "axis_not_positive", "row": 0}),
    ("short_axis", [1700.0], "1690", "1710", 1, {"ok": False, "code": "axis_too_short"}),
    ("bad_min_points", ASC, "1700", "1720", 0, {"ok": False, "code": "invalid_option"}),
]


def random_cases(seed=43, count=300):
    rng = random.Random(seed)
    out = []
    for k in range(count):
        n = rng.randint(2, 30)
        start = Fraction(rng.randint(40000, 400000), 100)
        steps = [Fraction(rng.choice([25, 50, 75, 100, 125, 200, 250, 482, 1000]), 100) for _ in range(n - 1)]
        vals = [start]
        for s in steps:
            vals.append(vals[-1] + s)
        axis_q = vals if rng.random() < 0.5 else list(reversed(vals))
        axis = [float(v) for v in axis_q]
        lo, hi = min(vals), max(vals)

        def bound():
            r = rng.random()
            if r < 0.25:  # exact midpoint between neighbours
                i = rng.randrange(len(vals) - 1)
                q = (vals[i] + vals[i + 1]) / 2
            elif r < 0.4:  # exactly a measured value
                q = rng.choice(vals)
            elif r < 0.55:  # beyond an end, sometimes within half a step
                end, nb = (lo, vals[1]) if rng.random() < 0.5 else (hi, vals[-2])
                q = end + (end - nb) * Fraction(rng.choice([1, 2, 3, 4, 5, 8]), 8)
            else:
                q = lo + (hi - lo) * Fraction(rng.randint(-50, 1050), 1000)
            q = Fraction(round(q * 1000), 1000)
            return format(float(q), ".3f").rstrip("0").rstrip(".") if q.denominator != 1 else str(q.numerator)
        a, b = bound(), bound()
        mp = rng.choice([2, 3])
        out.append({"name": f"random_{k:03d}", "axis": axis, "a": a, "b": b, "minPoints": mp,
                    "expect": oracle(axis, a, b, mp)})
    return out


def golden():
    hand = [{"name": n, "axis": ax, "a": a, "b": b, "minPoints": mp, "expect": e} for n, ax, a, b, mp, e in HAND]
    return {"schema": "vitrifit-cl43-wavenumber-selection-v1",
            "rules": "nearest measured point; exact decimal comparison; exact midpoint -> inside the range; "
                     "beyond the axis end refused unless within half the end step; file-order rows",
            "cases": hand + random_cases()}


def test_hand_cases_match_oracle():
    for name, axis, a, b, mp, expect in HAND:
        assert oracle(axis, a, b, mp) == expect, name


def test_committed_golden_matches_oracle():
    data = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert data == json.loads(json.dumps(golden())), "regenerate with --write only after an intentional rule change"
    for case in data["cases"]:
        assert oracle(case["axis"], case["a"], case["b"], case["minPoints"]) == case["expect"], case["name"]


def test_random_cases_cover_every_outcome():
    hows = set()
    codes = set()
    for c in random_cases():
        e = c["expect"]
        if e["ok"]:
            hows |= {e["low"]["how"], e["high"]["how"]}
            assert set(range(e["rows"][0], e["rows"][1] + 1)) and e["points"] == e["rows"][1] - e["rows"][0] + 1
        else:
            codes.add(e["code"])
    assert hows == {"exact", "nearest", "tie_inward", "end_half_step"}
    assert {"out_of_range", "too_few_points"} <= codes


def test_float_arithmetic_would_break_the_midpoint_case():
    # Documents why the comparison is exact: in binary64 the two distances differ.
    assert (0.15 - 0.1) < (0.2 - 0.15)


def test_rows_feed_the_existing_band_analysis_unchanged():
    """The selected rows are the existing file-order inputs of analyze_band: the same
    cm^-1 request on ascending and descending files gives the same band result."""
    from vitrifit2.ftir_band_analysis import analyze_band
    axis = [1650 + 5 * i for i in range(29)]                       # 1650..1790 cm^-1
    signal = ["0.51" if v == 1720 else "0.26" if v in (1715, 1725) else "0.01" for v in axis]
    results = []
    for ax, sig in ((axis, signal), (axis[::-1], signal[::-1])):
        fax = [float(v) for v in ax]
        anchors = oracle(fax, "1681", "1759", 2)                   # nearest -> 1680 and 1760
        band = oracle(fax, "1702.5", "1737.5", 3)                  # exact midpoints -> inward 1705 and 1735
        assert anchors["ok"] and band["ok"]
        assert (anchors["low"]["wavenumber"], anchors["high"]["wavenumber"]) == (1680.0, 1760.0)
        assert (band["low"]["how"], band["high"]["how"]) == ("tie_inward", "tie_inward")
        assert (band["low"]["wavenumber"], band["high"]["wavenumber"]) == (1705.0, 1735.0)
        r = analyze_band([str(v) for v in ax], sig, anchors=anchors["rows"], band=band["rows"],
                         signal_type="absorbance", axis_unit="cm^-1", relative_tolerance="0")
        results.append((r["peak_wavenumber_cm_inv"], r["peak_height"], r["signed_area"]))
    assert results[0] == results[1]
    assert results[0][0]["exact"] == "1720" and results[0][1]["exact"] == "1/2"


def test_selection_does_not_touch_the_spectrum():
    axis = list(DESC)
    snapshot = list(axis)
    oracle(axis, "1701", "1739", 3)
    assert axis == snapshot


if __name__ == "__main__" and "--write" in sys.argv:
    GOLDEN.parent.mkdir(parents=True, exist_ok=True)
    g = golden()
    lines = [json.dumps(c, separators=(",", ":")) for c in g["cases"]]
    head = json.dumps({k: v for k, v in g.items() if k != "cases"})[:-1]
    GOLDEN.write_text(head + ',"cases":[\n' + ",\n".join(lines) + "\n]}\n", encoding="utf-8")
    print(f"wrote {GOLDEN}")
