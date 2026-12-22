"""CL-14 tests: standalone TGA numerical core against the CL-11 v2 golden fixtures
plus the CX-12 / CX-15 validity probes. Synthetic data only; no app imports."""

from __future__ import annotations

import csv
import hashlib
import json
import math
from decimal import Decimal
from fractions import Fraction as F
from pathlib import Path

import pytest

from vitrifit2.tga_onset_core import (
    DTG_DEFINITION_ID,
    ONSET_DEFINITION_ID,
    exact_number,
    tga_dtg_three_point,
    tga_onset_two_window,
    three_point_derivative,
    to_jsonable,
)

FIXTURES = Path(__file__).resolve().parents[1] / "docs" / "v2" / "acceptance" / "fixtures" / "cl11"
RTOL = "0.000000001"  # CL-11 v2 OT-9 proposal, passed explicitly (no default in the core)


def load(name: str):
    with open(FIXTURES / name, newline="") as fh:
        rows = list(csv.reader(fh))
    body = rows[1:]
    return [r[0] for r in body], [r[1] for r in body], [r[2] for r in body]


def onset_mg(name, base, loss, **kw):
    t, m, g = load(name)
    return tga_onset_two_window(t, m, g, baseline_rows=base, loss_rows=loss, temperature_unit="C", mass_unit="mg", **kw)


def dtg_mg(name, win, **kw):
    t, m, g = load(name)
    kw.setdefault("tie_relative_tolerance", RTOL)
    return tga_dtg_three_point(t, m, g, window_rows=win, temperature_unit="C", mass_unit="mg", **kw)


# ------------------------------------------------------------ fixture integrity

def test_fixture_hashes_match_cl11_v2_expected():
    expected = json.loads((FIXTURES / "expected.json").read_text())["fixtures"]
    for name, spec in expected.items():
        # Fixtures are committed with LF; a Windows checkout with core.autocrlf turns
        # them into CRLF. Hash the committed (LF) form so the check is checkout-independent.
        raw = (FIXTURES / name).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(raw).hexdigest() == spec["sha256"], name


# ------------------------------------------------------- 11 canonical CL-11 cases

def test_canonical_01_main_onset():
    r = onset_mg("tga_onset_dtg_main.csv", (0, 11), (13, 16))
    assert r["valid"] and r["definition_id"] == ONSET_DEFINITION_ID
    assert r["onset_temperature_c"] == F(36510, 103)
    assert r["baseline_fit"]["slope"] == F(-1, 2000) and r["baseline_fit"]["intercept"] == F(201, 20)
    assert r["loss_fit"]["slope"] == F(-13, 250)
    assert r["baseline_fit"]["n"] == 12 and r["loss_fit"]["n"] == 4
    assert r["baseline_fit"]["residual_sum_squares"] == 0  # rows 0-11 lie exactly on the baseline


def test_canonical_02_main_dtg():
    r = dtg_mg("tga_onset_dtg_main.csv", (12, 21))
    assert r["valid"] and r["definition_id"] == DTG_DEFINITION_ID
    assert (r["peak_row"], r["peak_temperature_c"], r["dtg_min"]) == (14, F(380), F(-43, 800))
    assert r["peak_row"] + 2 == 16  # CSV line, header is line 1
    assert r["local_spacing_c"] == (F(20), F(20)) and r["smoothing"] == "none"


def test_canonical_03_percent_kelvin_onset_same_temperature():
    t, m, g = load("tga_onset_dtg_percent_kelvin.csv")
    r = tga_onset_two_window(t, m, g, baseline_rows=(0, 11), loss_rows=(13, 16),
                             temperature_unit="K", mass_unit="percent", percent_reference_mg="10.000")
    assert r["valid"]
    assert r["onset_temperature_c"] == F(1292889, 2060) - F("273.15") == F(36510, 103)
    assert r["temperature"]["declared_unit"] == "K"
    assert r["mass_basis"]["percent_reference_mg"] == "10"


def test_canonical_04_percent_kelvin_dtg():
    t, m, g = load("tga_onset_dtg_percent_kelvin.csv")
    r = tga_dtg_three_point(t, m, g, window_rows=(12, 21), temperature_unit="K", mass_unit="percent",
                            percent_reference_mg="10.000", tie_relative_tolerance=RTOL)
    assert r["valid"] and r["peak_row"] == 14
    assert r["peak_temperature_c"] == F(380) and r["dtg_min"] == F(-43, 80) and r["dtg_unit"] == "percent per C"


def test_canonical_05_tied_dtg_refused():
    r = dtg_mg("tga_dtg_tied.csv", (2, 8))
    assert not r["valid"] and r["code"] == "tied_minima" and r["rows"] == [3, 4, 5, 6]
    assert "dtg_min" not in r and "peak_temperature_c" not in r


def test_canonical_06_edge_dtg_refused():
    r = dtg_mg("tga_dtg_edge.csv", (0, 7))
    assert not r["valid"] and r["code"] == "minimum_not_interior" and r["rows"] == [6]
    assert dict(r["derivatives"])[6] == F(-13, 400)


def test_canonical_07_no_loss_dtg_refused():
    r = dtg_mg("tga_dtg_no_loss.csv", (0, 6))
    assert not r["valid"] and r["code"] == "no_mass_loss"
    assert min(v for _, v in r["derivatives"]) == F(1, 2000)


def test_canonical_08_parallel_onset_refused():
    r = onset_mg("tga_onset_parallel.csv", (0, 4), (6, 10))
    assert not r["valid"] and r["code"] == "loss_tangent_not_steeper"


def test_canonical_09_shallow_onset_refused():
    r = onset_mg("tga_onset_shallow.csv", (0, 5), (7, 11))
    assert not r["valid"] and r["code"] == "onset_outside_windows"
    assert r["onset_candidate_c"] == F(-100, 3)
    assert "onset_temperature_c" not in r


def test_canonical_10_three_point_loss_window_refused():
    r = onset_mg("tga_onset_dtg_main.csv", (0, 11), (13, 15))
    assert not r["valid"] and r["code"] == "too_few_points"


def test_canonical_11_irregular_grid_three_point_is_exact_for_quadratic():
    t = [F(v) for v in (0, 1, 2, 4, 7)]
    m = [10 - v * v / 100 for v in t]
    assert (m[3] - m[1]) / (t[3] - t[1]) == F(-1, 20)  # the secant the packet rejected
    assert three_point_derivative(t, m, 2) == F(-1, 25)
    for i in (1, 2, 3):  # exact everywhere for a quadratic
        assert three_point_derivative(t, m, i) == -2 * t[i] / 100


# -------------------------------------- CX-12 / CX-15 span and validity probes

def main_series():
    return load("tga_onset_dtg_main.csv")


def test_gas_switch_between_windows_refused():
    t, m, g = main_series()
    g = g[:13] + ["air"] * (len(g) - 13)  # loss rows 13-16 in air
    r = tga_onset_two_window(t, m, g, baseline_rows=(0, 11), loss_rows=(13, 16), temperature_unit="C", mass_unit="mg")
    assert not r["valid"] and r["code"] == "gas_changes" and r["row"] == 13


def test_gas_switch_only_in_gap_refused():
    t, m, g = main_series()
    g = list(g); g[12] = "air"  # row 12 is in neither window
    r = tga_onset_two_window(t, m, g, baseline_rows=(0, 11), loss_rows=(13, 16), temperature_unit="C", mass_unit="mg")
    assert not r["valid"] and r["code"] == "gas_changes" and r["row"] == 12


def test_temperature_reset_in_gap_refused():
    t, m, g = main_series()
    t = list(t); t[12] = "300"  # below row 11 (320): a reset between the windows
    r = tga_onset_two_window(t, m, g, baseline_rows=(0, 11), loss_rows=(13, 16), temperature_unit="C", mass_unit="mg")
    assert not r["valid"] and r["code"] == "not_single_heating_pass" and r["row"] == 12


def test_repeated_temperature_refused_in_onset_and_dtg():
    t, m, g = main_series()
    t = list(t); t[15] = t[14]
    r = tga_onset_two_window(t, m, g, baseline_rows=(0, 11), loss_rows=(13, 16), temperature_unit="C", mass_unit="mg")
    assert not r["valid"] and r["code"] == "not_single_heating_pass"
    r = tga_dtg_three_point(t, m, g, window_rows=(12, 21), temperature_unit="C", mass_unit="mg", tie_relative_tolerance=RTOL)
    assert not r["valid"] and r["code"] == "not_single_heating_pass"


def test_gas_change_inside_dtg_window_refused():
    t, m, g = main_series()
    g = list(g); g[18] = "air"
    r = tga_dtg_three_point(t, m, g, window_rows=(12, 21), temperature_unit="C", mass_unit="mg", tie_relative_tolerance=RTOL)
    assert not r["valid"] and r["code"] == "gas_changes"


def test_missing_gas_refused():
    t, m, g = main_series()
    g = list(g); g[5] = ""
    r = tga_onset_two_window(t, m, g, baseline_rows=(0, 11), loss_rows=(13, 16), temperature_unit="C", mass_unit="mg")
    assert not r["valid"] and r["code"] == "gas_not_declared"


def test_gap_rows_outside_span_do_not_matter():
    # Rows after the loss window are not part of the span: a later gas switch is irrelevant.
    t, m, g = main_series()
    g = list(g); g[20] = "air"
    r = tga_onset_two_window(t, m, g, baseline_rows=(0, 11), loss_rows=(13, 16), temperature_unit="C", mass_unit="mg")
    assert r["valid"] and r["onset_temperature_c"] == F(36510, 103)


def test_short_windows_refused():
    t, m, g = main_series()
    r = tga_onset_two_window(t, m, g, baseline_rows=(0, 2), loss_rows=(13, 16), temperature_unit="C", mass_unit="mg")
    assert r["code"] == "too_few_points"
    r = tga_dtg_three_point(t, m, g, window_rows=(12, 15), temperature_unit="C", mass_unit="mg", tie_relative_tolerance=RTOL)
    assert r["code"] == "too_few_points"


def test_overlapping_windows_refused():
    t, m, g = main_series()
    r = tga_onset_two_window(t, m, g, baseline_rows=(0, 13), loss_rows=(13, 16), temperature_unit="C", mass_unit="mg")
    assert r["code"] == "windows_overlap"
    r = tga_onset_two_window(t, m, g, baseline_rows=(13, 16), loss_rows=(0, 11), temperature_unit="C", mass_unit="mg")
    assert r["code"] == "windows_overlap"


@pytest.mark.parametrize("rows", [(-1, 11), (0, 23), (0, 99), (5, 2), (0.0, 11), (True, 11), (0,), "0-11", None])
def test_invalid_row_indices_refused(rows):
    t, m, g = main_series()
    r = tga_onset_two_window(t, m, g, baseline_rows=rows, loss_rows=(13, 16), temperature_unit="C", mass_unit="mg")
    assert not r["valid"] and r["code"] in ("invalid_window", "too_few_points")


@pytest.mark.parametrize("bad", ["NaN", "inf", "-Infinity", float("nan"), float("inf"), Decimal("NaN"), True, None, "", "9,60", "abc"])
def test_nonfinite_or_invalid_values_refused(bad):
    t, m, g = main_series()
    m = list(m); m[14] = bad
    r = tga_onset_two_window(t, m, g, baseline_rows=(0, 11), loss_rows=(13, 16), temperature_unit="C", mass_unit="mg")
    assert not r["valid"] and r["code"] in ("nonfinite", "invalid_number")
    r = tga_dtg_three_point(t, m, g, window_rows=(12, 21), temperature_unit="C", mass_unit="mg", tie_relative_tolerance=RTOL)
    assert not r["valid"] and r["code"] in ("nonfinite", "invalid_number")


def test_negative_mass_refused():
    t, m, g = main_series()
    m = list(m); m[3] = "-0.1"
    assert tga_onset_two_window(t, m, g, baseline_rows=(0, 11), loss_rows=(13, 16), temperature_unit="C", mass_unit="mg")["code"] == "negative_mass"


def test_length_mismatch_refused():
    t, m, g = main_series()
    assert tga_onset_two_window(t, m[:-1], g, baseline_rows=(0, 11), loss_rows=(13, 16), temperature_unit="C", mass_unit="mg")["code"] == "invalid_input"
    assert tga_onset_two_window(t, m, g[:-1], baseline_rows=(0, 11), loss_rows=(13, 16), temperature_unit="C", mass_unit="mg")["code"] == "invalid_input"


# ----------------------------------------- explicit settings, no silent defaults

@pytest.mark.parametrize("unit", [None, "", "c", "degC", "F", "unknown"])
def test_temperature_unit_must_be_declared(unit):
    t, m, g = main_series()
    r = tga_onset_two_window(t, m, g, baseline_rows=(0, 11), loss_rows=(13, 16), temperature_unit=unit, mass_unit="mg")
    assert r["code"] == "temperature_unit_required"


@pytest.mark.parametrize("unit", [None, "", "g", "%", "unknown"])
def test_mass_unit_must_be_declared(unit):
    t, m, g = main_series()
    r = tga_onset_two_window(t, m, g, baseline_rows=(0, 11), loss_rows=(13, 16), temperature_unit="C", mass_unit=unit)
    assert r["code"] == "mass_unit_required"


def test_percent_requires_explicit_instrument_reference():
    t, m, g = load("tga_onset_dtg_percent_kelvin.csv")
    r = tga_onset_two_window(t, m, g, baseline_rows=(0, 11), loss_rows=(13, 16), temperature_unit="K", mass_unit="percent")
    assert r["code"] == "percent_reference_required"
    for bad in ("0", "-10", "NaN"):
        r = tga_onset_two_window(t, m, g, baseline_rows=(0, 11), loss_rows=(13, 16), temperature_unit="K",
                                 mass_unit="percent", percent_reference_mg=bad)
        assert not r["valid"]
    t, m, g = main_series()
    r = tga_onset_two_window(t, m, g, baseline_rows=(0, 11), loss_rows=(13, 16), temperature_unit="C",
                             mass_unit="mg", percent_reference_mg="10")
    assert r["code"] == "unexpected_percent_reference"


@pytest.mark.parametrize("rtol", [None, "NaN", "1", "-1e-9", True])
def test_tie_tolerance_must_be_explicit_and_valid(rtol):
    r = dtg_mg("tga_onset_dtg_main.csv", (12, 21), tie_relative_tolerance=rtol)
    assert not r["valid"] and r["code"] in ("tie_tolerance_required", "invalid_tie_tolerance", "nonfinite", "invalid_number")


def test_near_tie_depends_only_on_the_declared_tolerance():
    # Rows 14 and 15 differ by a relative 1e-12: tied at 1e-9, distinct at 0.
    t = [str(100 + 20 * i) for i in range(8)]
    m = [F(10), F(10), F(9), F(8), F(7), F(6), F(6), F(6)]
    # derivative at 3 and 4: -1/20 each; make row 4 slightly steeper
    m[5] = m[5] - F(1, 10**12) * 40 / 20  # changes d4 by -1e-12/... and d5
    g = ["N2"] * 8
    tied = tga_dtg_three_point(t, m, g, window_rows=(0, 7), temperature_unit="C", mass_unit="mg", tie_relative_tolerance="1e-9")
    assert not tied["valid"] and tied["code"] == "tied_minima"
    strict = tga_dtg_three_point(t, m, g, window_rows=(0, 7), temperature_unit="C", mass_unit="mg", tie_relative_tolerance="0")
    assert strict["valid"] and strict["peak_row"] == 4
    assert strict["tie_relative_tolerance"] == 0


# ------------------------------------------------- irregular grid and invariance

def test_irregular_grid_moves_dtg_peak_like_cx15_oracle():
    # CX-15 oracle case "tga-irregular-grid": rows 13 and 15 moved to 355 and 410 C.
    t, m, g = main_series()
    t = list(t); t[13] = "355"; t[15] = "410"
    r = tga_dtg_three_point(t, m, g, window_rows=(12, 21), temperature_unit="C", mass_unit="mg", tie_relative_tolerance=RTOL)
    assert r["valid"] and r["peak_row"] == 15 and r["peak_temperature_c"] == 410
    assert r["dtg_min"] == F(-193, 2400)  # identical to the CX-15 independent value
    assert r["local_spacing_c"] == (F(30), F(10))


def test_three_point_formula_matches_cx15_local_slope_form():
    # CX-15 writes the same stencil as a spacing-weighted mean of the two one-sided slopes.
    t = [F(0), F(3), F(4), F(9), F(10)]
    y = [F(5), F(2), F("1.5"), F(-1), F(-3)]
    for i in (1, 2, 3):
        h1, h2 = t[i] - t[i - 1], t[i + 1] - t[i]
        weighted = (h2 * (y[i] - y[i - 1]) / h1 + h1 * (y[i + 1] - y[i]) / h2) / (h1 + h2)
        assert three_point_derivative(t, y, i) == weighted


def test_uniform_rescaling_of_mass_keeps_onset_and_peak_temperature():
    t, m, g = main_series()
    scaled = [F(v) * 10 for v in m]  # 10 mg = 100 %, declared reference
    a = tga_onset_two_window(t, m, g, baseline_rows=(0, 11), loss_rows=(13, 16), temperature_unit="C", mass_unit="mg")
    b = tga_onset_two_window(t, scaled, g, baseline_rows=(0, 11), loss_rows=(13, 16), temperature_unit="C",
                             mass_unit="percent", percent_reference_mg="10")
    assert a["onset_temperature_c"] == b["onset_temperature_c"]
    da = tga_dtg_three_point(t, m, g, window_rows=(12, 21), temperature_unit="C", mass_unit="mg", tie_relative_tolerance=RTOL)
    db = tga_dtg_three_point(t, scaled, g, window_rows=(12, 21), temperature_unit="C", mass_unit="percent",
                             percent_reference_mg="10", tie_relative_tolerance=RTOL)
    assert da["peak_row"] == db["peak_row"] and db["dtg_min"] == 10 * da["dtg_min"]


def test_float_numpy_style_input_gives_same_exact_result():
    t, m, g = main_series()
    r = tga_onset_two_window([float(v) for v in t], [float(v) for v in m], g, baseline_rows=(0, 11), loss_rows=(13, 16),
                             temperature_unit="C", mass_unit="mg")
    assert r["onset_temperature_c"] == F(36510, 103)
    assert math.isclose(float(r["onset_temperature_c"]), 354.4660194174757, rel_tol=0, abs_tol=1e-9)


# ---------------------------------------------------------------- misc contract

def test_exact_number_parsing():
    assert exact_number("9.6") == F(96, 10)
    assert exact_number(9.6) == F(96, 10)
    assert exact_number(" 1e-9 ") == F(1, 10**9)
    assert exact_number(Decimal("0.1")) == F(1, 10)


def test_refusal_never_reports_a_number_and_result_is_json_safe():
    r = onset_mg("tga_onset_parallel.csv", (0, 4), (6, 10))
    assert set(r) >= {"valid", "code", "reason", "definition_id", "algorithm_version"}
    assert "onset_temperature_c" not in r
    ok = onset_mg("tga_onset_dtg_main.csv", (0, 11), (13, 16))
    text = json.dumps(to_jsonable(ok), allow_nan=False)
    assert '"36510/103"' in text


def test_module_has_no_app_or_numpy_dependency():
    src = (Path(__file__).resolve().parents[1] / "vitrifit2" / "vendor" / "kpa_tga.py").read_text(encoding="utf-8")
    imports = [ln.split()[1] for ln in src.splitlines() if ln.startswith(("import ", "from "))]
    assert set(imports) <= {"__future__", "math", "re", "decimal", "fractions", "numbers", "typing"}, imports


# ------------------------------------- CX review 7263040716: absolute zero, grammar

def _shift(values, delta):
    return [str(Decimal(v) + Decimal(delta)) for v in values]


@pytest.mark.parametrize("unit,delta", [("C", "-1000"), ("K", "-1000")])
def test_trace_below_absolute_zero_refused_in_both_methods(unit, delta):
    t, m, g = main_series()
    t = _shift(t, delta)  # 100..>=0 C  ->  -900.. C (or K): physically impossible
    r = tga_onset_two_window(t, m, g, baseline_rows=(0, 11), loss_rows=(13, 16), temperature_unit=unit, mass_unit="mg")
    assert not r["valid"] and r["code"] == "temperature_not_above_absolute_zero"
    assert "onset_temperature_c" not in r and "onset_candidate_c" not in r
    r = tga_dtg_three_point(t, m, g, window_rows=(12, 21), temperature_unit=unit, mass_unit="mg", tie_relative_tolerance=RTOL)
    assert not r["valid"] and r["code"] == "temperature_not_above_absolute_zero"
    assert "peak_temperature_c" not in r and "dtg_min" not in r and "derivatives" not in r


@pytest.mark.parametrize("unit,value,ok", [
    ("C", "-273.15", False), ("C", "-273.16", False), ("C", "-273.149", True),
    ("K", "0", False), ("K", "-0.001", False), ("K", "0.001", True),
])
def test_absolute_zero_threshold_on_any_row(unit, value, ok):
    t, m, g = main_series()
    if unit == "K":
        t = _shift(t, "273.15")
    t = list(t); t[22] = value  # a row outside every window still makes the trace impossible
    r = tga_onset_two_window(t, m, g, baseline_rows=(0, 11), loss_rows=(13, 16), temperature_unit=unit, mass_unit="mg")
    if ok:
        assert r["valid"] and r["onset_temperature_c"] == F(36510, 103)
    else:
        assert not r["valid"] and r["code"] == "temperature_not_above_absolute_zero" and r["row"] == 22


def test_legitimate_subzero_celsius_trace_stays_valid():
    t, m, g = main_series()
    t = _shift(t, "-300")  # -200 C .. : cold but physical
    r = tga_onset_two_window(t, m, g, baseline_rows=(0, 11), loss_rows=(13, 16), temperature_unit="C", mass_unit="mg")
    assert r["valid"] and r["onset_temperature_c"] == F(36510, 103) - 300
    d = tga_dtg_three_point(t, m, g, window_rows=(12, 21), temperature_unit="C", mass_unit="mg", tie_relative_tolerance=RTOL)
    assert d["valid"] and d["peak_temperature_c"] == F(80) and d["peak_row"] == 14


@pytest.mark.parametrize("text", [
    "1_0", "1_000.5", "1,000.5", "1 000", "9,60", "1.2.3", "0x10", "1e", "e5", ".", "+", "--1",
    "١٢", "１", "1e5_0", "NaN", "sNaN", "-Infinity", "inf", "", "   ",
])
def test_number_text_grammar_is_strict(text):
    with pytest.raises(Exception) as info:
        exact_number(text)
    assert getattr(info.value, "code", None) in ("invalid_number", "nonfinite")


@pytest.mark.parametrize("text,value", [
    ("10", F(10)), ("-2.5", F(-5, 2)), ("+.5", F(1, 2)), ("5.", F(5)), ("1E3", F(1000)), (" 1e-9 ", F(1, 10**9)),
])
def test_plain_decimal_text_still_accepted(text, value):
    assert exact_number(text) == value


@pytest.mark.parametrize("bad", ["1e401", "1e-401", Decimal("1e999999"), "9" * 65])
def test_out_of_range_or_oversized_number_text_refused(bad):
    with pytest.raises(Exception) as info:
        exact_number(bad)
    assert getattr(info.value, "code", None) in ("number_out_of_range", "invalid_number")


def test_underscore_number_in_trace_refused_by_public_methods():
    t, m, g = main_series()
    m = list(m); m[14] = "9_6"
    r = tga_onset_two_window(t, m, g, baseline_rows=(0, 11), loss_rows=(13, 16), temperature_unit="C", mass_unit="mg")
    assert not r["valid"] and r["code"] == "invalid_number"
