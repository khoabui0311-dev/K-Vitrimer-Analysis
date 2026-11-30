"""CL-25: integral-viscosity threshold series from per-temperature fits, synthetic only.

Oracles: exact Arrhenius construction (root 150 C, Ea 90 kJ/mol at 1e12 Pa s),
closed-form KWW integral, SciPy quadrature of one row, and CL-19 on plain numbers.
"""
from __future__ import annotations

import ast
import json
import math
import pathlib

import pytest
from scipy.integrate import quad

from vitrifit2 import integral_threshold_series as its
from vitrifit2.integral_viscosity import ViscosityError, viscosity_threshold_temperature
from vitrifit2.integral_threshold_series import ThresholdSeriesError, integral_threshold_from_fits

R = 8.314462618
EA = 90_000.0
T_ROOT_K = 150.0 + 273.15
G0 = 1.0e6
TEMPS = [130.0, 140.0, 150.0, 160.0, 170.0]


def eta_true(t_c):
    return 1.0e12 * math.exp(EA / R * (1.0 / (t_c + 273.15) - 1.0 / T_ROOT_K))


def maxwell_rows(temps=TEMPS):
    return [{"temperature_c": t, "model": "Maxwell", "params": [eta_true(t) / G0],
             "reference_time_s": 0.0, "reference_modulus": G0} for t in temps]


def kww_rows(beta=0.5, t_ref=50.0, temps=TEMPS):
    rows = []
    for t in temps:
        tau = eta_true(t) / (G0 * math.gamma(1.0 + 1.0 / beta))
        g_ref = G0 * math.exp(-((t_ref / tau) ** beta))
        rows.append({"temperature_c": t, "model": "Single_KWW", "params": [tau, beta],
                     "reference_time_s": t_ref, "reference_modulus": g_ref})
    return rows


KW = dict(modulus_unit="Pa", modulus_kind="shear", modulus_source="relaxation_fit_reference",
          tensile_to_shear=None, time_unit="s", min_reference_shape=0.01, threshold_pa_s=1.0e12,
          allow_mixed_models=False, allow_extrapolation=False, glass_transition_c=None)


def run(rows, **over):
    return integral_threshold_from_fits(rows, **{**KW, **over})


def code(rows, **over):
    with pytest.raises(ThresholdSeriesError) as exc:
        run(rows, **over)
    assert isinstance(exc.value, ViscosityError)
    return exc.value.code


# ---- exact constructions -----------------------------------------------------

def test_maxwell_series_recovers_root_and_ea():
    r = run(maxwell_rows())
    assert r["threshold"]["threshold_temperature_c"] == pytest.approx(150.0, abs=1e-9)
    assert r["threshold"]["activation_energy_kj_mol"] == pytest.approx(90.0, rel=1e-10)
    assert r["max_abs_ln_residual"] < 1e-10
    assert r["quantity"] == "zero_shear_viscosity" and r["analysis"] == "integral"
    assert r["threshold"]["extrapolated"] is False
    json.dumps(r, allow_nan=False)


def test_kww_series_with_late_reference_uses_loading_origin():
    rows = kww_rows(t_ref=2000.0)            # first point 2000 s after loading: F(t_ref) 0.89..0.97
    r = run(rows)
    assert r["threshold"]["threshold_temperature_c"] == pytest.approx(150.0, abs=1e-6)
    for row, out in zip(rows, r["rows"]):
        assert out["loading_origin_modulus"] == pytest.approx(G0, rel=1e-12)
        assert out["viscosity_pa_s"] == pytest.approx(eta_true(row["temperature_c"]), rel=1e-12)
    # Naive: G_ref used as G0 under-states eta row by row and shifts the root.
    naive = [row["reference_modulus"] * row["params"][0] * math.gamma(3.0) for row in rows]
    for n, out in zip(naive, r["rows"]):
        assert n / out["viscosity_pa_s"] == pytest.approx(out["shape_at_reference"], rel=1e-12)
    shifted = viscosity_threshold_temperature(TEMPS, naive, quantity="zero_shear_viscosity",
                                              threshold_pa_s=1.0e12, allow_extrapolation=True)
    assert 150.0 - shifted["threshold_temperature_c"] > 1.0            # 148.90 C


def test_kww_row_matches_quadrature():
    row = kww_rows(temps=[130.0])[0]
    tau, beta = row["params"]
    r = run(kww_rows(), allow_extrapolation=True)
    # substitute u = t / tau so quad works on an O(1) scale
    val = G0 * tau * quad(lambda u: math.exp(-(u ** beta)), 0.0, math.inf, limit=400)[0]
    assert r["rows"][0]["viscosity_pa_s"] == pytest.approx(val, rel=1e-6)


def test_differs_from_maxwell_equivalent_g_tau():
    # Maxwell-equivalent G0 * tau ignores Gamma(1 + 1/beta) = 2 for beta = 0.5: a different quantity.
    # G*tau is half the integral, so it reaches 1e12 Pa s at a LOWER temperature (138.84 vs 150 C).
    rows = kww_rows()
    g_tau = [G0 * row["params"][0] for row in rows]
    me = viscosity_threshold_temperature(TEMPS, g_tau, quantity="zero_shear_viscosity",
                                         threshold_pa_s=1.0e12, allow_extrapolation=True)
    integral = run(rows)
    assert integral["threshold"]["threshold_temperature_c"] - me["threshold_temperature_c"] > 10.0


def test_tensile_quantity_echoed_and_mpa_without_conversion():
    rows = maxwell_rows()
    for row in rows:
        row["reference_modulus"] = 1.0                  # 1 MPa
    r = run(rows, modulus_unit="MPa", modulus_kind="tensile")
    assert r["quantity"] == "tensile_type_integral_viscosity"
    assert r["threshold"]["quantity"] == "tensile_type_integral_viscosity"
    assert r["threshold"]["threshold_temperature_c"] == pytest.approx(150.0, abs=1e-9)


def test_curvature_visible_in_residuals():
    rows = maxwell_rows()
    rows[2]["params"] = [rows[2]["params"][0] * 3.0]   # bump one temperature
    r = run(rows, allow_extrapolation=True)
    assert r["max_abs_ln_residual"] > 0.5
    assert r["rms_ln_residual"] > 0.0


# ---- mixed models ------------------------------------------------------------

def test_mixed_models_require_explicit_flag():
    rows = maxwell_rows()[:2] + kww_rows()[2:]
    assert code(rows) == "mixed_models"
    r = run(rows, allow_mixed_models=True)
    assert r["mixed_models"] is True
    assert any("model form changes" in w for w in r["warnings"])
    assert r["threshold"]["threshold_temperature_c"] == pytest.approx(150.0, abs=1e-6)


@pytest.mark.parametrize("flag", [None, 1, "yes"])
def test_flags_must_be_bool(flag):
    assert code(maxwell_rows(), allow_mixed_models=flag) == "invalid_flag"
    assert code(maxwell_rows(), allow_extrapolation=flag) == "invalid_flag"


# ---- refusals ----------------------------------------------------------------

def test_extrapolation_opt_in():
    rows = maxwell_rows([160.0, 165.0, 170.0])
    assert code(rows) == "threshold_refused"
    r = run(rows, allow_extrapolation=True)
    assert r["threshold"]["extrapolated"] is True
    assert r["threshold"]["threshold_temperature_c"] == pytest.approx(150.0, abs=1e-6)
    assert any("extrapolated" in w for w in r["warnings"])


@pytest.mark.parametrize("over,c", [
    ({"threshold_pa_s": None}, "threshold_required"),
    ({"threshold_pa_s": -1.0}, "threshold_refused"),
    ({"threshold_pa_s": math.inf}, "threshold_refused"),
    ({"modulus_unit": "kPa"}, "invalid_modulus_declaration"),
    ({"modulus_kind": None}, "invalid_modulus_declaration"),
    ({"time_unit": "min"}, "invalid_time_unit"),
    ({"min_reference_shape": None}, "row_refused"),
    ({"min_reference_shape": 0.99}, "row_refused"),
])
def test_declaration_refusals(over, c):
    rows = kww_rows() if "min_reference_shape" in over else maxwell_rows()
    assert code(rows, **over) == c


def test_row_shape_refusals():
    assert code(maxwell_rows()[:2]) == "row_count"
    assert code(maxwell_rows() * 13) == "row_count"
    assert code("rows") == "invalid_rows"
    assert code({"a": 1}) == "invalid_rows"
    rows = maxwell_rows()
    rows[0]["viscosity_pa_s"] = 1.0                    # caller eta never accepted
    assert code(rows) == "invalid_row"
    rows = maxwell_rows()
    del rows[1]["reference_time_s"]
    assert code(rows) == "invalid_row"
    rows = maxwell_rows()
    rows[1] = None
    assert code(rows) == "invalid_row"


@pytest.mark.parametrize("model", ["maxwell", "KWW", None, 3])
def test_unknown_model(model):
    rows = maxwell_rows()
    rows[0]["model"] = model
    assert code(rows) == "unknown_model"


@pytest.mark.parametrize("field,value", [
    ("temperature_c", "150"), ("temperature_c", math.nan), ("temperature_c", True),
    ("params", [1.0, 2.0]), ("params", [-1.0]), ("reference_time_s", -1.0), ("reference_modulus", 0.0),
])
def test_row_value_refusals(field, value):
    rows = maxwell_rows()
    rows[0][field] = value
    assert code(rows) == "row_refused"


def test_duplicate_temperature_and_negative_slope():
    rows = maxwell_rows()
    rows[1]["temperature_c"] = rows[0]["temperature_c"]
    assert code(rows) == "threshold_refused"
    rows = maxwell_rows()[::-1]
    for r, t in zip(rows, TEMPS):                       # eta increasing with T: not Arrhenius-type
        r["temperature_c"] = t
    assert code(rows, allow_extrapolation=True) == "threshold_refused"


def test_below_absolute_zero_refused():
    rows = maxwell_rows()
    rows[0]["temperature_c"] = -300.0
    assert code(rows) == "threshold_refused"


# ---- CL-25B: owner conventions 7275269041 -------------------------------------------

def tau_series(tau_root, g_pa, beta=None, temps=TEMPS, unit_scale=1.0):
    """tau(T) Arrhenius with Ea 90 kJ/mol, equal to tau_root at 150 C."""
    rows = []
    for t in temps:
        tau = tau_root * math.exp(EA / R * (1.0 / (t + 273.15) - 1.0 / T_ROOT_K))
        model, params = ("Maxwell", [tau]) if beta is None else ("Single_KWW", [tau, beta])
        rows.append({"temperature_c": t, "model": model, "params": params,
                     "reference_time_s": 0.0, "reference_modulus": g_pa / unit_scale})
    return rows


def test_owner_fixture_tensile_3mpa_e_over_3_equals_direct_shear_1mpa():
    # E'_p = 3 MPa, explicit isotropic incompressible E/3 -> G = 1 MPa -> Maxwell tau_target = 1e6 s.
    tensile = run(tau_series(1.0e6, 3.0e6, unit_scale=1e6), modulus_unit="MPa", modulus_kind="tensile",
                  tensile_to_shear="isotropic_incompressible_E_over_3")
    shear = run(tau_series(1.0e6, 1.0e6, unit_scale=1e6), modulus_unit="MPa")
    shear_pa = run(tau_series(1.0e6, 1.0e6))
    for r in (tensile, shear, shear_pa):
        assert r["quantity"] == "zero_shear_viscosity"
        assert r["threshold"]["threshold_temperature_c"] == pytest.approx(150.0, abs=1e-9)
    assert tensile["modulus_basis"]["effective_kind"] == "shear"
    assert tensile["rows"][0]["loading_origin_modulus"] == pytest.approx(1.0, rel=1e-15)   # MPa
    assert any("E/3" in w for w in tensile["warnings"])
    assert shear["modulus_basis"]["tensile_to_shear"] is None


def test_owner_fixture_kww_half_reaches_threshold_at_half_tau():
    # beta = 0.5: integral time = 2 tau, so tau = 5e5 s reaches 1e12 Pa s with G = 1 MPa.
    r = run(tau_series(5.0e5, 1.0e6, beta=0.5))
    assert r["threshold"]["threshold_temperature_c"] == pytest.approx(150.0, abs=1e-9)
    maxwell_same_tau = run(tau_series(5.0e5, 1.0e6), allow_extrapolation=True)
    assert maxwell_same_tau["threshold"]["threshold_temperature_c"] < 150.0 - 1.0


def test_kww_beta_one_is_maxwell():
    a = run(tau_series(1.0e6, 1.0e6, beta=1.0))
    b = run(tau_series(1.0e6, 1.0e6))
    for ra, rb in zip(a["rows"], b["rows"]):
        assert ra["viscosity_pa_s"] == pytest.approx(rb["viscosity_pa_s"], rel=1e-15)
    assert a["threshold"]["threshold_temperature_c"] == pytest.approx(
        b["threshold"]["threshold_temperature_c"], abs=1e-12)


def test_closed_form_root_and_independent_brentq():
    from scipy.optimize import brentq

    rows = kww_rows(t_ref=2000.0)
    rows[1]["params"] = [rows[1]["params"][0] * 1.3, 0.5]        # some scatter
    r = run(rows)
    m, b = r["threshold"]["slope_k"], r["threshold"]["intercept_ln_pa_s"]
    tv_k = m / (math.log(1.0e12) - b)                              # owner formula
    assert r["threshold"]["threshold_temperature_k"] == pytest.approx(tv_k, rel=1e-13)
    root = brentq(lambda tk: b + m / tk - math.log(1.0e12), 300.0, 600.0, xtol=1e-13)
    assert r["threshold"]["threshold_temperature_k"] == pytest.approx(root, abs=1e-9)


def test_double_conversion_and_bad_conversion_refused():
    assert code(maxwell_rows(), tensile_to_shear="isotropic_incompressible_E_over_3") == "double_conversion"
    assert code(maxwell_rows(), modulus_kind="tensile", tensile_to_shear="E/3") == "invalid_conversion"
    assert code(maxwell_rows(), modulus_kind="tensile", tensile_to_shear=True) == "invalid_conversion"


def test_storage_modulus_proxy_labelled_and_origin_only():
    r = run(maxwell_rows(), modulus_source="declared_storage_modulus_proxy")
    assert r["modulus_basis"]["source"] == "declared_storage_modulus_proxy"
    assert "PROXY" in r["modulus_basis"]["source_description"]
    assert any("proxy" in w for w in r["warnings"])
    assert r["threshold"]["threshold_temperature_c"] == pytest.approx(150.0, abs=1e-9)
    assert code(kww_rows(), modulus_source="declared_storage_modulus_proxy") == "proxy_requires_origin"
    rows = maxwell_rows()
    rows[0]["reference_time_s"] = False
    assert code(rows, modulus_source="declared_storage_modulus_proxy") == "proxy_requires_origin"


@pytest.mark.parametrize("src", [None, "storage", "relaxation"])
def test_modulus_source_required(src):
    assert code(maxwell_rows(), modulus_source=src) == "invalid_modulus_source"


def test_tg_check():
    assert run(maxwell_rows())["tg_check"] == "not_declared"
    above = run(maxwell_rows(), glass_transition_c=60.0)
    assert above["tg_check"] == "at_or_above_tg" and above["glass_transition_c"] == 60.0
    below = run(maxwell_rows(), glass_transition_c=160.0)
    assert below["tg_check"] == "below_tg"
    assert any("below the declared Tg" in w for w in below["warnings"])
    for bad in ("60", math.nan, True, -400.0):
        assert code(maxwell_rows(), glass_transition_c=bad) == "invalid_tg"


def test_distance_outside_window():
    assert run(maxwell_rows())["distance_outside_window_c"] == 0.0
    r = run(maxwell_rows([160.0, 165.0, 170.0]), allow_extrapolation=True)
    assert r["distance_outside_window_c"] == pytest.approx(10.0, abs=1e-6)
    assert any("10 C outside" in w for w in r["warnings"])


def test_positive_plateau_gives_no_finite_tv():
    # No model form here carries a plateau; a caller-supplied eta or plateau field is rejected outright.
    rows = maxwell_rows()
    rows[0]["plateau_modulus"] = 1.0e5
    assert code(rows) == "invalid_row"


def test_module_imports_stdlib_and_cl19_cl20_only():
    tree = ast.parse(pathlib.Path(its.__file__).read_text(encoding="utf-8"))
    mods = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            mods.add("." * node.level + (node.module or ""))
    assert mods <= {"__future__", "math", ".generalized_maxwell", ".integral_viscosity"}
