"""CL-18: tga_onset_tangent_at_max_dtg_v1 against synthetic data only.

Expected values come from the independent CX-15 oracle (Codex,
validation/science_contract_oracles.py at c28e688, 13 TGA cases) and the CL-11 v3
packet (44b27ba, fixtures tga_onset_maxdtg_*.csv, copied inline below). No
private data. The oracle module is not imported: values are restated here.
"""

from __future__ import annotations

import ast
import inspect
import pathlib
from fractions import Fraction as F

import pytest

from vitrifit2 import tga_maxdtg_onset as mod
from vitrifit2.tga_maxdtg_onset import DEFINITION_ID, tga_onset_at_max_dtg
from vitrifit2.tga_onset_core import tga_onset_two_window

CX15 = "after_baseline_end_before_peak"
CL11V3 = "baseline_start_before_peak"

T = list(range(100, 541, 20))
MASS = ["10", "9.99", "9.98", "9.97", "9.96", "9.95", "9.94", "9.93", "9.92", "9.91",
        "9.90", "9.89", "9.88", "9.60", "8.55", "7.45", "6.50", "6.30", "6.20", "6.15",
        "6.14", "6.135", "6.130"]
GAS = ["N2"] * len(T)


def run(t=None, mass=None, gas=None, **kw):
    args = dict(baseline_rows=(0, 11), dtg_window_rows=(12, 21), temperature_unit="C", mass_unit="mg",
                tie_relative_tolerance="1e-9", onset_bounds=CX15)
    args.update(kw)
    return tga_onset_at_max_dtg(T if t is None else t, MASS if mass is None else mass,
                                GAS if gas is None else gas, **args)


def dec(f: F) -> str:
    """Exact finite decimal text of a Fraction (test helper)."""
    for p in range(0, 30):
        v = f * 10**p
        if v.denominator == 1:
            s = str(abs(v.numerator)).zfill(p + 1)
            out = s if p == 0 else s[:-p] + "." + s[-p:]
            return ("-" if f < 0 else "") + out
    raise ValueError(f)


def refused(r, code):
    assert r["valid"] is False, r
    assert r["code"] == code, r
    assert r["definition_id"] == DEFINITION_ID
    for key in ("onset_temperature_c", "peak_temperature_c", "dtg_at_peak"):
        assert key not in r


# ---------------------------------------------------------------- CX-15 valid cases

@pytest.mark.parametrize("bounds", [CX15, CL11V3])
def test_cx15_main(bounds):
    r = run(onset_bounds=bounds)
    assert r["valid"], r
    assert r["onset_temperature_c"] == F(75700, 213)
    assert r["peak_row"] == 14 and r["peak_temperature_c"] == 380
    assert r["dtg_at_peak"] == F(-43, 800)
    assert r["peak_mass_observed"] == F("8.55")
    assert r["baseline_fit"]["slope"] == F(-1, 2000)
    assert r["baseline_fit"]["intercept"] == F(201, 20)
    assert r["tangent_intercept"] == F(1159, 40)
    assert r["dtg_unit"] == "mg per C" and r["smoothing"] == "none"
    assert r["onset_bounds"] == bounds
    assert r["neighbour_rows"] == (13, 15) and r["local_spacing_c"] == (20, 20)


def test_distinct_from_two_window_onset():
    two = tga_onset_two_window(T, MASS, GAS, baseline_rows=(0, 11), loss_rows=(12, 15),
                               temperature_unit="C", mass_unit="mg")
    mx = run()
    assert two["valid"] and mx["valid"]
    assert two["definition_id"] != mx["definition_id"]
    assert two["onset_temperature_c"] != mx["onset_temperature_c"]


def test_cx15_kelvin_percent_rescaled():
    tk = [dec(F(v) + F("273.15")) for v in T]
    mp = [dec(F(v) * 10) for v in MASS]
    r = run(t=tk, mass=mp, temperature_unit="K", mass_unit="percent", percent_reference_mg="10")
    assert r["valid"], r
    assert r["onset_temperature_c"] == F(75700, 213)
    assert r["peak_temperature_c"] == 380 and r["peak_row"] == 14
    assert r["dtg_at_peak"] == F(-43, 80)
    assert r["dtg_unit"] == "percent per C"
    assert r["mass_basis"]["percent_reference_mg"] == "10"
    assert r["temperature"]["declared_unit"] == "K"


def test_cx15_irregular_grid():
    t = T.copy()
    t[13], t[15] = 355, 410
    r = run(t=t)
    assert r["valid"], r
    assert r["onset_temperature_c"] == F(364450, 959)
    assert r["peak_temperature_c"] == 410 and r["peak_row"] == 15
    assert r["dtg_at_peak"] == F(-193, 2400)
    assert r["local_spacing_c"] == (30, 10)


# ---------------------------------------------------------------- CX-15 refusals

def test_cx15_tied_negative_gradient():
    refused(run(mass=[dec(F(10) - F(i, 100)) for i in range(len(T))]), "tied_minima")


def test_cx15_switch_between_windows():
    refused(run(gas=["N2"] * 12 + ["air"] * (len(T) - 12)), "gas_changes")


def test_cx15_gap_gas_switch():
    gas = GAS.copy()
    gas[10] = "air"
    r = run(baseline_rows=(0, 9), gas=gas)
    refused(r, "gas_changes")
    assert r["row"] == 10


def test_cx15_gap_temperature_reset():
    t = T.copy()
    t[10] = t[9] - 1
    r = run(baseline_rows=(0, 9), t=t)
    refused(r, "not_single_heating_pass")
    assert r["row"] == 10


def test_gap_rows_valid_when_continuous():
    # Same gap layout without defects: accepted, baseline differs from main case.
    r = run(baseline_rows=(0, 9))
    assert r["valid"] and r["peak_row"] == 14


def test_cx15_percent_missing_basis():
    refused(run(mass_unit="percent"), "percent_reference_required")


def test_cx15_unknown_temperature_unit():
    refused(run(temperature_unit="unknown"), "temperature_unit_required")


def test_cx15_negative_window():
    refused(run(baseline_rows=(-1, 11)), "invalid_window")


def test_cx15_short_dtg_window():
    refused(run(dtg_window_rows=(12, 15)), "too_few_points")


def test_cx15_overlapping_window():
    refused(run(baseline_rows=(0, 13)), "windows_overlap")


def test_cx15_nonfinite_mass():
    refused(run(mass=MASS[:14] + ["NaN"] + MASS[15:]), "nonfinite")


def test_cx15_no_loss():
    refused(run(mass=[dec(F(10) + F(i, 100)) for i in range(len(T))]), "no_mass_loss")


# ---------------------------------------------------------------- CL-11 v3 fixtures

GENTLE = ["20.0000", "19.8000", "19.6000", "19.4000", "19.2000", "19.0000", "18.8000",
          "18.7600", "18.6800", "18.5400", "18.4800", "18.4400", "18.4200"]
OUT_LOW = ["20.0000", "19.9900", "19.9800", "19.9700", "19.9600", "19.9500", "19.6500",
           "19.6380", "19.6240", "19.6060", "19.5940", "19.5840", "19.5740", "19.5640"]
AFTER = ["20.0000", "19.9900", "19.9800", "19.9700", "19.9600", "19.9500", "20.2500",
         "20.2380", "20.2240", "20.2060", "20.1940", "20.1840", "20.1740", "20.1640"]


def fixture(mass, bounds):
    t = list(range(100, 100 + 20 * len(mass), 20))
    return tga_onset_at_max_dtg(t, mass, ["N2"] * len(mass), baseline_rows=(0, 5), dtg_window_rows=(6, 12),
                                temperature_unit="C", mass_unit="mg", tie_relative_tolerance="1e-9",
                                onset_bounds=bounds)


@pytest.mark.parametrize("bounds", [CX15, CL11V3])
def test_cl11_gentle_tangent_not_steeper(bounds):
    r = fixture(GENTLE, bounds)
    refused(r, "tangent_not_steeper")
    assert "-11/2000" in r["reason"] and "-1/100" in r["reason"]


@pytest.mark.parametrize("bounds", [CX15, CL11V3])
def test_cl11_outside_low(bounds):
    r = fixture(OUT_LOW, bounds)
    refused(r, "onset_outside_bounds")
    assert r["onset_candidate_c"] == F(-2180, 3)


@pytest.mark.parametrize("bounds", [CX15, CL11V3])
def test_cl11_after_peak(bounds):
    r = fixture(AFTER, bounds)
    refused(r, "onset_outside_bounds")
    assert r["onset_candidate_c"] == F(3820, 3)


def test_cl11_short_baseline_and_tied_propagation():
    refused(run(baseline_rows=(9, 11)), "too_few_points")
    tied_t = list(range(100, 300, 20))
    tied_m = ["10.0", "10.0", "10.0", "10.0", "9.0", "8.0", "7.0", "6.0", "5.0", "5.0"]
    r = tga_onset_at_max_dtg(tied_t, tied_m, ["N2"] * 10, baseline_rows=(0, 3), dtg_window_rows=(4, 9),
                             temperature_unit="C", mass_unit="mg", tie_relative_tolerance="1e-9", onset_bounds=CX15)
    # tga_dtg_tied.csv shifted: interior DTG -1/20 at rows 5-7 -> tie.
    refused(r, "tied_minima")


# ---------------------------------------------------------------- bounds policy

DISC_T = [100, 120, 140, 160, 180, 200, 220, 240, 260, 280, 300, 320]
DISC_M = ["10", "10", "10", "10", "10", "10", "9.5", "9.47", "9.36", "9.3", "9.28", "9.27"]


def disc(bounds):
    return tga_onset_at_max_dtg(DISC_T, DISC_M, ["N2"] * 12, baseline_rows=(0, 5), dtg_window_rows=(6, 11),
                                temperature_unit="C", mass_unit="mg", tie_relative_tolerance="1e-9",
                                onset_bounds=bounds)


def test_bounds_policies_differ_inside_baseline_window():
    # Onset 1860/17 C (~109.4) lies inside the baseline window 100-200 C:
    # CL-11 v3 accepts it, the conservative CX-15 proposal refuses it.
    a = disc(CL11V3)
    assert a["valid"] and a["onset_temperature_c"] == F(1860, 17) and a["peak_row"] == 8
    assert a["dtg_at_peak"] == F(-17, 4000)
    b = disc(CX15)
    refused(b, "onset_outside_bounds")
    assert b["onset_candidate_c"] == F(1860, 17)


@pytest.mark.parametrize("bounds", [None, "", "default", "cx15"])
def test_bounds_policy_required(bounds):
    refused(run(onset_bounds=bounds), "onset_bounds_required")


def test_bounds_policy_has_no_default():
    with pytest.raises(TypeError):
        tga_onset_at_max_dtg(T, MASS, GAS, baseline_rows=(0, 11), dtg_window_rows=(12, 21),
                             temperature_unit="C", mass_unit="mg", tie_relative_tolerance="1e-9")


def test_onset_equal_to_baseline_start_is_inclusive_only_for_cl11v3():
    # Flat baseline at 10 (rows 0-5, 100-200 C). Peak row 8 (260 C), slope (9.3-9.47)/40 = -17/4000,
    # observed mass 9.32 = 10 - 160*17/4000, so the tangent meets the baseline exactly at 100 C.
    t = DISC_T
    m = ["10", "10", "10", "10", "10", "10", "9.48", "9.47", "9.32", "9.3", "9.28", "9.27"]
    kw = dict(baseline_rows=(0, 5), dtg_window_rows=(6, 11), temperature_unit="C", mass_unit="mg",
              tie_relative_tolerance="1e-9")
    a = tga_onset_at_max_dtg(t, m, ["N2"] * 12, onset_bounds=CL11V3, **kw)
    assert a["valid"], a
    assert a["peak_row"] == 8 and a["dtg_at_peak"] == F(-17, 4000)
    assert a["onset_temperature_c"] == 100
    refused(tga_onset_at_max_dtg(t, m, ["N2"] * 12, onset_bounds=CX15, **kw), "onset_outside_bounds")


# ---------------------------------------------------------------- input rules (CL-14 inheritance)

def test_tie_tolerance_required_and_bounded():
    refused(run(tie_relative_tolerance=None), "tie_tolerance_required")
    refused(run(tie_relative_tolerance="1"), "invalid_tie_tolerance")
    refused(run(tie_relative_tolerance="-0.1"), "invalid_tie_tolerance")
    refused(run(tie_relative_tolerance="NaN"), "nonfinite")


def test_mass_unit_required_and_reference_rules():
    refused(run(mass_unit=None), "mass_unit_required")
    refused(run(percent_reference_mg="10"), "unexpected_percent_reference")
    refused(run(mass_unit="percent", percent_reference_mg="0"), "invalid_percent_reference")


def test_absolute_zero_and_number_grammar():
    refused(run(t=[-274] + T[1:]), "temperature_not_above_absolute_zero")
    refused(run(t=[0] + T[1:], temperature_unit="K"), "temperature_not_above_absolute_zero")
    refused(run(mass=["1_0"] + MASS[1:]), "invalid_number")
    refused(run(mass=["10,0"] + MASS[1:]), "invalid_number")
    refused(run(mass=[True] + MASS[1:]), "invalid_number")


def test_negative_mass_and_length_mismatch_and_missing_gas():
    refused(run(mass=["-1"] + MASS[1:]), "negative_mass")
    refused(run(mass=MASS[:-1]), "invalid_input")
    gas = GAS.copy()
    gas[5] = ""
    refused(run(gas=gas), "gas_not_declared")


def test_row_outside_selected_span_is_not_checked():
    # A gas change AFTER the DTG window end is outside the analysed span.
    gas = GAS.copy()
    gas[22] = "air"
    assert run(gas=gas)["valid"]


def test_float_window_index_refused():
    refused(run(baseline_rows=(0.0, 11)), "invalid_window")


def test_exact_arithmetic_uses_decimal_text():
    # 9.6 is 96/10 exactly, not the binary float: result is an exact rational.
    r = run()
    assert isinstance(r["onset_temperature_c"], F)
    assert r["peak_mass_observed"] == F(855, 100)


def test_module_imports_only_stdlib_and_cl14_core():
    engine = inspect.getsourcefile(mod.tga_onset_at_max_dtg)
    tree = ast.parse(pathlib.Path(engine).read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.add((node.module or "").split(".")[0])
    assert names <= {"__future__", "decimal", "fractions", "math", "numbers", "re", "typing"}, names
    # One engine file holds both onset methods and the shared derivative.
    assert engine == inspect.getsourcefile(tga_onset_two_window)
    src = inspect.getsource(mod.tga_onset_at_max_dtg)
    assert "smooth" not in src.split('"""', 2)[2].replace('"smoothing": "none"', "")


# ------------------------------------------------- CL-18B: malformed selectors (QA-CL18 7273976363)

class _AmbiguousTruth:
    """Array-like whose equality has no single truth value (like a NumPy array)."""
    __hash__ = None

    def __eq__(self, other):
        raise ValueError("The truth value of an array with more than one element is ambiguous")


MALFORMED = [[], {}, set(), (), None, 1, 1.5, b"C", [[]], {"a": 1}, frozenset(), _AmbiguousTruth()]


@pytest.mark.parametrize("bad", MALFORMED, ids=lambda v: type(v).__name__)
def test_malformed_onset_bounds_is_a_structured_refusal(bad):
    refused(run(onset_bounds=bad), "onset_bounds_required")


@pytest.mark.parametrize("bad", MALFORMED, ids=lambda v: type(v).__name__)
def test_malformed_inherited_units_are_structured_refusals(bad):
    refused(run(temperature_unit=bad), "temperature_unit_required")
    refused(run(mass_unit=bad), "mass_unit_required")
    two = tga_onset_two_window(T, MASS, GAS, baseline_rows=(0, 11), loss_rows=(12, 15),
                               temperature_unit=bad, mass_unit="mg")
    assert two["valid"] is False and two["code"] == "temperature_unit_required"
    two = tga_onset_two_window(T, MASS, GAS, baseline_rows=(0, 11), loss_rows=(12, 15),
                               temperature_unit="C", mass_unit=bad)
    assert two["valid"] is False and two["code"] == "mass_unit_required"


def test_required_policy_still_has_no_default_and_valid_selectors_still_work():
    with pytest.raises(TypeError):
        tga_onset_at_max_dtg(T, MASS, GAS, baseline_rows=(0, 11), dtg_window_rows=(12, 21),
                             temperature_unit="C", mass_unit="mg", tie_relative_tolerance="1e-9")
    refused(run(onset_bounds="whatever"), "onset_bounds_required")
    assert run(onset_bounds=CX15)["valid"] and run(onset_bounds=CL11V3)["valid"]


def test_fraction_outputs_serialise_to_exact_text_only():
    from fractions import Fraction
    from vitrifit2.tga_onset_core import to_jsonable
    import json
    r = to_jsonable(run())
    text = json.dumps(r, allow_nan=False)           # strict JSON, no float leaked
    assert r["onset_temperature_c"] == "75700/213"
    assert Fraction(r["onset_temperature_c"]) == F(75700, 213)
    assert not any(isinstance(v, float) for v in _walk(r))


def _walk(v):
    if isinstance(v, dict):
        for x in v.values():
            yield from _walk(x)
    elif isinstance(v, (list, tuple)):
        for x in v:
            yield from _walk(x)
    else:
        yield v
