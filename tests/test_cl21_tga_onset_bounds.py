"""CL-21: explicit, separately labelled onset-bounds policy for the two-window onset (synthetic only)."""
from __future__ import annotations

from fractions import Fraction as F

import pytest

from vitrifit2.tga_onset_core import (
    LEGACY_TWO_WINDOW_BOUNDS,
    TWO_WINDOW_BOUNDS,
    tga_onset_two_window,
    to_jsonable,
)

CONSERVATIVE = "after_baseline_end_to_loss_end"
T = list(range(100, 541, 20))
MASS = ["10", "9.99", "9.98", "9.97", "9.96", "9.95", "9.94", "9.93", "9.92", "9.91",
        "9.90", "9.89", "9.88", "9.60", "8.55", "7.45", "6.50", "6.30", "6.20", "6.15",
        "6.14", "6.135", "6.130"]
GAS = ["N2"] * len(T)


def run(t=T, m=MASS, g=GAS, baseline=(0, 11), loss=(12, 15), **kw):
    return tga_onset_two_window(t, m, g, baseline_rows=baseline, loss_rows=loss,
                                temperature_unit="C", mass_unit="mg", **kw)


def test_default_is_the_legacy_policy_and_keeps_every_cl14_key():
    r = run()
    assert r["valid"] and r["bounds_policy"] == LEGACY_TWO_WINDOW_BOUNDS
    assert r["bounds_rule"] == "lowest baseline-window T <= onset <= highest loss-window T"
    assert r["bounds_c"] == (100, 400)
    assert r == run(onset_bounds=LEGACY_TWO_WINDOW_BOUNDS)           # explicit legacy == omitted
    for key in ("definition_id", "algorithm_version", "onset_temperature_c", "baseline_fit", "loss_fit",
                "slope_unit", "gas", "temperature", "mass_basis", "baseline_rows", "loss_rows"):
        assert key in r


def test_conservative_policy_accepts_the_same_ordinary_case_with_the_same_number():
    a, b = run(), run(onset_bounds=CONSERVATIVE)
    assert b["valid"] and b["onset_temperature_c"] == a["onset_temperature_c"]
    assert b["bounds_policy"] == CONSERVATIVE and b["bounds_c"] == (320, 400)
    assert b["bounds_rule"] == "highest baseline-window T < onset <= highest loss-window T"


def test_onset_inside_the_baseline_window_range_differs_by_policy():
    # long loss window pulls the loss line back to ~300 C, before the baseline ends at 320 C
    legacy = run(loss=(12, 22))
    assert legacy["valid"] and 300 < float(legacy["onset_temperature_c"]) < 301
    cons = run(loss=(12, 22), onset_bounds=CONSERVATIVE)
    assert cons["valid"] is False and cons["code"] == "onset_outside_windows"
    assert cons["bounds_policy"] == CONSERVATIVE and cons["onset_candidate_c"] == legacy["onset_temperature_c"]
    assert "onset_temperature_c" not in cons


def _exact_case(slope_anchor):
    """Flat baseline at 10 mg (100-160 C); loss line of slope -0.005 mg/C through (slope_anchor, 10)."""
    t = [100, 120, 140, 160, 200, 220, 240, 260]
    base = ["10"] * 4
    loss = [str(float(F(10) + F(5, 1000) * (slope_anchor - x))) for x in t[4:]]
    return t, base + loss, ["N2"] * 8


def test_onset_exactly_at_baseline_end_is_refused_by_the_strict_lower_bound_only():
    t, m, g = _exact_case(160)
    legacy = tga_onset_two_window(t, m, g, baseline_rows=(0, 3), loss_rows=(4, 7), temperature_unit="C", mass_unit="mg")
    assert legacy["valid"] and legacy["onset_temperature_c"] == 160
    cons = tga_onset_two_window(t, m, g, baseline_rows=(0, 3), loss_rows=(4, 7), temperature_unit="C",
                                mass_unit="mg", onset_bounds=CONSERVATIVE)
    assert cons["valid"] is False and cons["onset_candidate_c"] == 160


def test_onset_exactly_at_loss_end_is_accepted_by_both_policies():
    t, m, g = _exact_case(260)
    for kw in ({}, {"onset_bounds": CONSERVATIVE}):
        r = tga_onset_two_window(t, m, g, baseline_rows=(0, 3), loss_rows=(4, 7), temperature_unit="C",
                                 mass_unit="mg", **kw)
        assert r["valid"] and r["onset_temperature_c"] == 260, r


class _AmbiguousTruth:
    __hash__ = None

    def __eq__(self, other):
        raise ValueError("ambiguous truth value")


@pytest.mark.parametrize("bad", ["", "legacy", "AFTER_BASELINE_END_TO_LOSS_END", [], {}, 1, b"x", _AmbiguousTruth()])
def test_unknown_or_malformed_policy_is_a_structured_refusal(bad):
    r = run(onset_bounds=bad)
    assert r["valid"] is False and r["code"] == "onset_bounds_invalid"
    assert "onset_temperature_c" not in r


def test_policy_labels_are_distinct_and_documented():
    assert set(TWO_WINDOW_BOUNDS) == {LEGACY_TWO_WINDOW_BOUNDS, CONSERVATIVE}
    assert TWO_WINDOW_BOUNDS[LEGACY_TWO_WINDOW_BOUNDS] != TWO_WINDOW_BOUNDS[CONSERVATIVE]


def test_results_stay_strict_json_serialisable_with_the_policy_fields():
    import json
    json.dumps(to_jsonable(run(onset_bounds=CONSERVATIVE)), allow_nan=False)
    json.dumps(to_jsonable(run(loss=(12, 22), onset_bounds=CONSERVATIVE)), allow_nan=False)


def test_owner_approved_default_for_new_analyses_is_the_conservative_policy():
    from vitrifit2 import tga_maxdtg_onset as mx
    from vitrifit2 import tga_onset_core as core
    assert core.DEFAULT_POLICY_FOR_NEW_ANALYSES == CONSERVATIVE and CONSERVATIVE in core.TWO_WINDOW_BOUNDS
    assert mx.DEFAULT_POLICY_FOR_NEW_ANALYSES == "after_baseline_end_before_peak" in mx.ONSET_BOUNDS or \
        mx.DEFAULT_POLICY_FOR_NEW_ANALYSES in mx.ONSET_BOUNDS
    assert run()["bounds_policy"] == LEGACY_TWO_WINDOW_BOUNDS           # old calls are never reinterpreted
