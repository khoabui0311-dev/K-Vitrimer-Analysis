"""CL-20: generalized-Maxwell loading-origin core, synthetic data only.

Independent oracles: hand arithmetic, ``can_relax.core.models.conditional_relaxation``
(the app's own conditional definition) and SciPy quadrature of G(t).
"""
from __future__ import annotations

import ast
import json
import math
import pathlib

import pytest

from vitrifit2 import generalized_maxwell as gm
from vitrifit2.integral_viscosity import ViscosityError
from vitrifit2.generalized_maxwell import (
    MaxwellFitError,
    loading_origin_components,
    relaxation_modulus,
    viscosity_from_fit,
)

KW = dict(modulus_unit="Pa", modulus_kind="shear", time_unit="s", min_reference_shape=0.01)


def fit(model, params, t_ref, g_ref, **over):
    kw = {**KW, **over}
    return loading_origin_components(model, params, reference_time_s=t_ref, reference_modulus=g_ref, **kw)


def visc(model, params, t_ref, g_ref, **over):
    kw = {**KW, **over}
    return viscosity_from_fit(model, params, reference_time_s=t_ref, reference_modulus=g_ref, **kw)


def test_maxwell_at_origin_is_identity():
    r = visc("Maxwell", [10.0], 0, 1.0e6)
    assert r["fit"]["loading_origin_modulus"] == 1.0e6 and r["fit"]["shape_at_reference"] == 1.0
    assert r["viscosity"]["viscosity_pa_s"] == pytest.approx(1.0e7, rel=1e-14)


def test_maxwell_conditional_reference_recovers_loading_amplitude():
    g_ref = 1.0e6 * math.exp(-1.0)             # measured at t_ref = tau
    r = visc("Maxwell", [10.0], 10.0, g_ref)
    assert r["fit"]["loading_origin_modulus"] == pytest.approx(1.0e6, rel=1e-14)
    assert r["viscosity"]["viscosity_pa_s"] == pytest.approx(1.0e7, rel=1e-13)
    # using G_ref as G0 (the wrong shortcut) would under-state eta by F(t_ref) = 1/e
    naive = g_ref * 10.0
    assert naive == pytest.approx(1.0e7 * math.exp(-1.0), rel=1e-13)
    assert r["fit"]["amplification_over_reference"] == pytest.approx(math.e, rel=1e-14)


def test_single_kww_hand_arithmetic():
    # F(5) = exp(-(5/20)^0.5) = exp(-0.5); eta = G0 * tau * Gamma(1 + 1/0.5) = G0 * 20 * 2
    r = visc("Single_KWW", [20.0, 0.5], 5.0, 1.0e6)
    g0 = 1.0e6 * math.exp(0.5)
    assert r["fit"]["loading_origin_modulus"] == pytest.approx(g0, rel=1e-14)
    assert r["viscosity"]["viscosity_pa_s"] == pytest.approx(g0 * 40.0, rel=1e-13)
    assert r["viscosity"]["quantity"] == "zero_shear_viscosity"


def test_prony_hand_arithmetic_and_weights():
    f = 0.3
    r = visc(gm.PRONY, [f, 2.0, 50.0], 4.0, 5.0e5)
    shape = f * math.exp(-2.0) + (1 - f) * math.exp(-4.0 / 50.0)
    g0 = 5.0e5 / shape
    assert r["fit"]["shape_at_reference"] == pytest.approx(shape, rel=1e-14)
    assert r["fit"]["weights"] == [f, 1.0 - f]
    assert r["viscosity"]["viscosity_pa_s"] == pytest.approx(g0 * (f * 2.0 + (1 - f) * 50.0), rel=1e-13)


def test_dual_kww_hand_arithmetic():
    a, t1, b1, t2, b2 = 0.4, 3.0, 0.6, 80.0, 0.8
    r = visc("Dual_KWW", [a, t1, b1, t2, b2], 7.0, 2.0e6, modulus_unit="Pa")
    shape = a * math.exp(-(7 / t1) ** b1) + (1 - a) * math.exp(-(7 / t2) ** b2)
    g0 = 2.0e6 / shape
    eta = g0 * (a * t1 * math.gamma(1 + 1 / b1) + (1 - a) * t2 * math.gamma(1 + 1 / b2))
    assert r["viscosity"]["viscosity_pa_s"] == pytest.approx(eta, rel=1e-13)


def test_mpa_unit_scales_exactly():
    pa = visc("Maxwell", [10.0], 0, 1.0e6)["viscosity"]["viscosity_pa_s"]
    mpa = visc("Maxwell", [10.0], 0, 1.0, modulus_unit="MPa")["viscosity"]["viscosity_pa_s"]
    assert mpa == pytest.approx(pa, rel=1e-14)


def test_zero_weight_component_is_dropped_but_its_parameters_are_still_validated():
    r = fit("Dual_KWW", [1.0, 5.0, 0.7, 100.0, 0.9], 0, 1.0e6)
    assert len(r["components"]) == 1 and r["weights"] == [1.0]
    with pytest.raises(ViscosityError):
        fit("Dual_KWW", [1.0, 5.0, 0.7, -100.0, 0.9], 0, 1.0e6)       # dropped branch still checked
    r = fit(gm.PRONY, [0.0, 2.0, 50.0], 0, 1.0e6)
    assert len(r["components"]) == 1 and r["components"][0]["tau_s"] == 50.0


@pytest.mark.parametrize("model, params, t_ref", [
    ("Maxwell", [12.0], 5.0),
    ("Single_KWW", [30.0, 0.45], 9.0),
    ("Dual_KWW", [0.35, 4.0, 0.55, 120.0, 0.9], 15.0),
    (gm.PRONY, [0.6, 1.5, 40.0], 3.0),
])
def test_matches_the_apps_conditional_relaxation(model, params, t_ref):
    np = pytest.importorskip("numpy")
    models = pytest.importorskip("can_relax.core.models")
    g_ref = 3.0e6
    r = fit(model, params, t_ref, g_ref)
    ts = np.array([0.0, 0.5, 2.0, t_ref, 3 * t_ref + 1, 400.0])
    expected = g_ref * models.conditional_relaxation(model, ts, params, t_ref)
    got = np.array([relaxation_modulus(r, float(t)) for t in ts])
    np.testing.assert_allclose(got, expected, rtol=1e-12)
    assert relaxation_modulus(r, t_ref) == pytest.approx(g_ref, rel=1e-12)


def test_model_names_match_can_relax():
    models = pytest.importorskip("can_relax.core.models")
    assert gm.PRONY == models.PRONY
    assert set(gm.MODEL_PARAMS) == set(models.TAU_INDICES)


@pytest.mark.parametrize("model, params, t_ref", [
    ("Maxwell", [12.0], 5.0),
    ("Single_KWW", [30.0, 0.7], 9.0),
    ("Dual_KWW", [0.35, 4.0, 0.9, 120.0, 0.9], 15.0),
    (gm.PRONY, [0.6, 1.5, 40.0], 3.0),
])
def test_eta_equals_numerical_quadrature_of_g(model, params, t_ref):
    quad = pytest.importorskip("scipy.integrate").quad
    r = visc(model, params, t_ref, 3.0e6)
    comps = r["fit"]["components"]

    def g(t):
        return sum(c["g"] * math.exp(-(t / c["tau_s"]) ** c.get("beta", 1.0)) for c in comps)

    horizon = max(c["tau_s"] for c in comps) * 60
    total = 0.0
    edges = [0.0] + [horizon * 10 ** k for k in range(-6, 1)]
    for lo, hi in zip(edges, edges[1:]):
        total += quad(g, lo, hi, epsabs=0, epsrel=1e-12, limit=400)[0]
    assert r["viscosity"]["viscosity_pa_s"] == pytest.approx(total, rel=1e-6)


def test_plateau_evidence_is_generated_not_caller_text():
    r = visc("Maxwell", [10.0], 0, 1.0e6)
    assert "decays to zero by construction" in r["viscosity"]["plateau_evidence"]
    with pytest.raises(TypeError):
        viscosity_from_fit("Maxwell", [10.0], reference_time_s=0, reference_modulus=1e6, plateau_evidence="x", **KW)


@pytest.mark.parametrize("over, match", [
    (dict(time_unit="min"), "time_unit"),
    (dict(time_unit=None), "time_unit"),
    (dict(modulus_unit="kPa"), "modulus_unit"),
    (dict(modulus_kind="young"), "modulus_kind"),
    (dict(min_reference_shape=0), "> 0"),
    (dict(min_reference_shape=1.5), "min_reference_shape"),
    (dict(min_reference_shape=True), "real number"),
])
def test_declaration_refusals(over, match):
    with pytest.raises(ViscosityError, match=match):
        fit("Maxwell", [10.0], 0, 1.0e6, **over)


@pytest.mark.parametrize("model, params, t_ref, g_ref, match", [
    ("Maxwell", [10.0], -1.0, 1e6, ">= 0"),
    ("Maxwell", [10.0], 0, 0.0, "> 0"),
    ("Maxwell", [10.0], 0, -1e6, "> 0"),
    ("Maxwell", [10.0], 0, float("nan"), "finite|real"),
    ("Maxwell", [10.0], 0, "1e6", "real number"),
    ("Maxwell", [0.0], 0, 1e6, "> 0"),
    ("Maxwell", [10.0, 1.0], 0, 1e6, "parameters"),
    ("Maxwell", "10", 0, 1e6, "parameters"),
    ("Maxwell", [True], 0, 1e6, "real number"),
    ("Burgers", [10.0], 0, 1e6, "model must be"),
    ("Single_KWW", [10.0, 0.0], 0, 1e6, "> 0"),
    ("Single_KWW", [10.0, 2.5], 0, 1e6, "beta"),
    ("Dual_KWW", [1.2, 5.0, 0.7, 100.0, 0.9], 0, 1e6, "A must"),
    ("Dual_KWW", [-0.1, 5.0, 0.7, 100.0, 0.9], 0, 1e6, ">= 0"),
    (gm.PRONY, [1.5, 2.0, 50.0], 0, 1e6, "fraction"),
    ("Maxwell", [10.0], 200.0, 1e6, "too deep"),             # F = exp(-20) < 0.01
    ("Maxwell", [1e-300], 1.0, 1e6, "underflows"),            # F underflows to 0
    (gm.PRONY, [5e-324, 2.0, 50.0], 0, 1e-3, "underflows|overflows"),   # component amplitude underflows to 0
])
def test_refusals(model, params, t_ref, g_ref, match):
    with pytest.raises(ViscosityError, match=match):
        fit(model, params, t_ref, g_ref)


def test_viscosity_overflow_is_refused_not_inf():
    with pytest.raises(ViscosityError):
        visc("Maxwell", [10.0], 0, 1e308)


def test_floor_is_a_policy_not_a_default():
    with pytest.raises(TypeError):
        loading_origin_components("Maxwell", [10.0], reference_time_s=0, reference_modulus=1e6,
                                  modulus_unit="Pa", modulus_kind="shear", time_unit="s")
    # the same reference is accepted when the caller states a laxer floor
    assert fit("Maxwell", [10.0], 100.0, 1e6, min_reference_shape=1e-6)["shape_at_reference"] == pytest.approx(math.exp(-10.0), rel=1e-14)


class _AmbiguousTruth:
    __hash__ = None

    def __eq__(self, other):
        raise ValueError("ambiguous truth value")

    __ne__ = __eq__


@pytest.mark.parametrize("bad", [[], {}, None, 1, b"s", _AmbiguousTruth()])
def test_malformed_selectors_are_typed_refusals(bad):
    with pytest.raises(ViscosityError):
        fit("Maxwell", [10.0], 0, 1e6, time_unit=bad)
    with pytest.raises(ViscosityError):
        fit(bad, [10.0], 0, 1e6)
    with pytest.raises(ViscosityError):
        fit("Maxwell", [10.0], 0, 1e6, modulus_unit=bad)
    with pytest.raises(ViscosityError):
        fit("Maxwell", [10.0], 0, 1e6, modulus_kind=bad)


def test_tensile_kind_is_a_different_quantity_and_never_converted():
    s = visc("Maxwell", [10.0], 0, 1e6)["viscosity"]
    t = visc("Maxwell", [10.0], 0, 1e6, modulus_kind="tensile")["viscosity"]
    assert s["quantity"] == "zero_shear_viscosity" and t["quantity"] == "tensile_type_integral_viscosity"
    assert s["viscosity_pa_s"] == t["viscosity_pa_s"]      # no E = 3G factor


def test_result_is_strict_json_deterministic_and_inputs_untouched():
    params = [0.35, 4.0, 0.55, 120.0, 0.9]
    snapshot = list(params)
    a = visc("Dual_KWW", params, 15.0, 3.0e6)
    assert params == snapshot and a == visc("Dual_KWW", tuple(params), 15.0, 3.0e6)
    json.dumps(a, allow_nan=False)


def test_relaxation_modulus_refuses_foreign_dicts():
    with pytest.raises(ViscosityError):
        relaxation_modulus({"components": [{"kind": "maxwell", "g": 1.0, "tau_s": 1.0}]}, 1.0)


def test_module_imports_only_stdlib_and_cl19():
    src = pathlib.Path(gm.__file__).read_text(encoding="utf-8")
    names = set()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Import):
            names.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.add(("." * node.level) + (node.module or ""))
    assert names <= {"__future__", "math", ".integral_viscosity"}, names
