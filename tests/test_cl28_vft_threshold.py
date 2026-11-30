"""CL-28: VFT viscosity threshold, synthetic only.

Oracles: exact VFT construction (closed-form root), SciPy ``curve_fit`` on
noisy VFT data, ``brentq`` on the fitted curve, and the Arrhenius limit.
"""
from __future__ import annotations

import ast
import json
import math
import pathlib

import numpy as np
import pytest
from scipy.optimize import brentq, curve_fit

from vitrifit2 import vft_threshold as vm
from vitrifit2.integral_viscosity import ViscosityError
from vitrifit2.vft_threshold import VftError, vft_threshold_temperature

A, B, T0 = -12.0, 3000.0, 300.0                     # ln(Pa s), K, K
THR = 1.0e12
TV_K = T0 + B / (math.log(THR) - A)                  # closed form, ~ 381.2 K
TEMPS_C = [90.0, 100.0, 110.0, 125.0, 140.0, 160.0]


def ln_eta(tk):
    return A + B / (tk - T0)


def etas(temps_c=TEMPS_C, noise=None):
    noise = noise or [0.0] * len(temps_c)
    return [math.exp(ln_eta(t + 273.15) + e) for t, e in zip(temps_c, noise)]


KW = dict(quantity="zero_shear_viscosity", threshold_pa_s=THR, allow_extrapolation=False, glass_transition_c=None)


def run(temps=TEMPS_C, vis=None, **over):
    kw = {**KW, **over}
    if "t0_mode" not in kw:
        kw.update(t0_mode="declared", t0_k=T0)
    return vft_threshold_temperature(temps, etas(temps) if vis is None else vis, **kw)


def code(*a, **k):
    with pytest.raises(VftError) as exc:
        run(*a, **k)
    assert isinstance(exc.value, ViscosityError)
    return exc.value.code


# ---- exact constructions ---------------------------------------------------------

def test_declared_t0_recovers_closed_form():
    r = run()
    assert r["a_ln_pa_s"] == pytest.approx(A, abs=1e-9)
    assert r["b_k"] == pytest.approx(B, rel=1e-12)
    assert r["threshold_temperature_k"] == pytest.approx(TV_K, abs=1e-9)
    assert r["residual_sum_squares_ln_vft"] < 1e-20
    assert r["residual_sum_squares_ln_arrhenius"] > 1e-3          # curvature Arrhenius cannot follow
    json.dumps(r, allow_nan=False)


def test_fitted_t0_recovers_exact_parameters():
    r = run(t0_mode="fitted", min_gap_k=1.0)
    assert r["t0_k"] == pytest.approx(T0, abs=1e-4)
    assert r["b_k"] == pytest.approx(B, rel=1e-5)
    assert r["threshold_temperature_k"] == pytest.approx(TV_K, abs=1e-5)
    assert r["t0_search"]["grid_points"] == vm.GRID_POINTS


def test_fitted_matches_curve_fit_on_noisy_data():
    noise = [0.08, -0.05, 0.03, -0.07, 0.06, -0.02]
    vis = etas(noise=noise)
    r = run(vis=vis, t0_mode="fitted", min_gap_k=1.0)
    tk = np.array(TEMPS_C) + 273.15
    (a, b, t0), _ = curve_fit(lambda t, a, b, t0: a + b / (t - t0), tk, np.log(vis), p0=[A, B, T0 - 20], maxfev=20000)
    assert r["t0_k"] == pytest.approx(t0, abs=1e-3)
    assert r["b_k"] == pytest.approx(b, rel=1e-4)
    root = brentq(lambda t: a + b / (t - t0) - math.log(THR), t0 + 1e-6, 2000.0)
    assert r["threshold_temperature_k"] == pytest.approx(root, abs=1e-3)


def test_arrhenius_data_t0_not_identifiable():
    ea_r = 10_000.0
    vis = [THR * math.exp(ea_r * (1 / (t + 273.15) - 1 / 381.15)) for t in TEMPS_C]
    assert code(vis=vis, t0_mode="fitted", min_gap_k=1.0) == "t0_not_identifiable"
    # but a declared T0 = 0 reduces VFT exactly to Arrhenius
    r = run(vis=vis, t0_mode="declared", t0_k=0.0)
    assert r["threshold_temperature_c"] == pytest.approx(108.0, abs=1e-9)
    assert r["residual_sum_squares_ln_vft"] == pytest.approx(r["residual_sum_squares_ln_arrhenius"], abs=1e-20)


def test_tensile_quantity_dicts_and_mismatch():
    rows = [{"quantity": "tensile_type_integral_viscosity", "viscosity_pa_s": v} for v in etas()]
    r = run(vis=rows, quantity="tensile_type_integral_viscosity")
    assert r["quantity"] == "tensile_type_integral_viscosity"
    assert code(vis=rows) == "quantity_mismatch"


# ---- window, Tg, extrapolation ---------------------------------------------------

def test_extrapolation_opt_in_with_distance():
    temps = [125.0, 140.0, 160.0]
    assert code(temps=temps) == "outside_window"
    r = run(temps=temps, allow_extrapolation=True)
    assert r["extrapolated"] is True
    assert r["distance_outside_window_k"] == pytest.approx(125.0 + 273.15 - TV_K, abs=1e-9)
    assert r["threshold_temperature_k"] == pytest.approx(TV_K, abs=1e-9)


def test_tg_check():
    assert run()["tg_check"] == "not_declared"
    assert run(glass_transition_c=60.0)["tg_check"] == "at_or_above_tg"
    r = run(glass_transition_c=120.0)
    assert r["tg_check"] == "below_tg" and any("below the declared Tg" in w for w in r["warnings"])


def test_four_points_fitted_warns_one_dof():
    temps = [90.0, 110.0, 130.0, 160.0]
    r = run(temps=temps, t0_mode="fitted", min_gap_k=1.0)
    assert any("1 residual degree" in w for w in r["warnings"])


# ---- refusals ---------------------------------------------------------------------

@pytest.mark.parametrize("over,c", [
    ({"t0_mode": None}, "invalid_t0_mode"),
    ({"t0_mode": "auto"}, "invalid_t0_mode"),
    ({"t0_mode": "declared", "t0_k": None}, "invalid_t0_arguments"),
    ({"t0_mode": "declared", "t0_k": T0, "min_gap_k": 1.0}, "invalid_t0_arguments"),
    ({"t0_mode": "fitted"}, "invalid_t0_arguments"),
    ({"t0_mode": "fitted", "min_gap_k": 1.0, "t0_k": T0}, "invalid_t0_arguments"),
    ({"t0_mode": "fitted", "min_gap_k": 0.0}, "invalid_search"),
    ({"t0_mode": "fitted", "min_gap_k": 500.0}, "invalid_search"),
    ({"t0_mode": "declared", "t0_k": 363.15}, "t0_not_below_data"),
    ({"t0_mode": "declared", "t0_k": -1.0}, "invalid_t0"),
    ({"t0_mode": "declared", "t0_k": "300"}, "invalid_t0"),
    ({"threshold_pa_s": None}, "threshold_required"),
    ({"threshold_pa_s": 0.0}, "invalid_threshold"),
    ({"threshold_pa_s": 1e-6}, "no_root_above_t0"),
    ({"allow_extrapolation": None}, "invalid_flag"),
    ({"glass_transition_c": "60"}, "invalid_tg"),
    ({"quantity": "viscosity"}, "invalid_quantity"),
])
def test_declaration_refusals(over, c):
    assert code(**over) == c


def test_data_refusals():
    assert code(temps=TEMPS_C[:2], vis=etas()[:2]) == "invalid_series"
    assert code(temps=TEMPS_C[:3], t0_mode="fitted", min_gap_k=1.0) == "too_few_points"
    dup = list(TEMPS_C); dup[1] = dup[0]
    assert code(temps=dup, vis=etas()) == "duplicate_temperature"
    assert code(temps=[-300.0] + TEMPS_C[1:], vis=etas()) == "below_absolute_zero"
    assert code(vis=[0.0] + etas()[1:]) == "invalid_number"
    assert code(vis=etas()[::-1]) == "nonpositive_b"                  # eta rising with T
    assert code(temps="90,100", vis=etas()) == "invalid_series"


def test_module_imports_stdlib_and_cl19_only():
    tree = ast.parse(pathlib.Path(vm.__file__).read_text(encoding="utf-8"))
    mods = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            mods.add("." * node.level + (node.module or ""))
    assert mods <= {"__future__", "math", ".integral_viscosity"}
