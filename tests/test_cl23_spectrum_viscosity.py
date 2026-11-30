"""CL-23: discrete-spectrum -> integral-viscosity bridge, synthetic data only.

Independent oracles: hand arithmetic, SciPy quadrature of G(t) over each
sub-interval, and the app's own ``SpectrumAnalyzer`` on synthetic Maxwell data.
"""
from __future__ import annotations

import ast
import json
import math
import pathlib

import numpy as np
import pytest
from scipy.integrate import quad

from vitrifit2 import spectrum_viscosity as sv
from vitrifit2.integral_viscosity import ViscosityError
from vitrifit2.spectrum_viscosity import SpectrumViscosityError, spectrum_integral_viscosity

KW = dict(weight_basis="absolute_modulus", time_unit="s", modulus_unit="Pa", modulus_kind="shear",
          equilibrium_modulus=0, equilibrium_source="model_form_without_plateau",
          observed_window_s=(0.0, 100.0), max_extrapolated_fraction=0.05)


def run(taus, ws, **over):
    return spectrum_integral_viscosity(taus, ws, **{**KW, **over})


def refused(code, taus=(10.0,), ws=(1.0e6,), **over):
    with pytest.raises(SpectrumViscosityError) as exc:
        run(list(taus), list(ws), **over)
    assert exc.value.code == code
    assert isinstance(exc.value, ViscosityError)
    return exc.value


# ---- hand arithmetic -------------------------------------------------------

def test_single_mode_hand_arithmetic():
    r = run([10.0], [1.0e6])
    assert r["viscosity"]["viscosity_pa_s"] == pytest.approx(1.0e7, rel=1e-15)
    assert r["viscosity"]["quantity"] == "zero_shear_viscosity"
    assert r["eta_head_pa_s"] == 0.0
    assert r["eta_tail_pa_s"] == pytest.approx(1.0e7 * math.exp(-10.0), rel=1e-14)
    assert r["extrapolated_fraction"] == pytest.approx(math.exp(-10.0), rel=1e-12)
    assert r["residual_modulus_fraction_at_t_last"] == pytest.approx(math.exp(-10.0), rel=1e-12)
    assert r["fraction_from_modes_beyond_window"] == 0.0
    assert r["loading_origin_modulus"] == 1.0e6


def test_two_mode_sum_and_split_sum_to_eta():
    r = run([1.0, 50.0], [3.0e5, 7.0e5], observed_window_s=(0.5, 400.0))
    eta = 3.0e5 * 1.0 + 7.0e5 * 50.0
    assert r["viscosity"]["viscosity_pa_s"] == pytest.approx(eta, rel=1e-15)
    total = r["eta_head_pa_s"] + r["eta_observed_pa_s"] + r["eta_tail_pa_s"]
    assert total == pytest.approx(eta, rel=1e-14)
    head = 3.0e5 * (1 - math.exp(-0.5)) + 7.0e5 * 50.0 * (1 - math.exp(-0.01))
    assert r["eta_head_pa_s"] == pytest.approx(head, rel=1e-13)


def test_mpa_and_tensile_echo():
    r = run([10.0], [1.0], modulus_unit="MPa", modulus_kind="tensile")
    assert r["viscosity"]["viscosity_pa_s"] == pytest.approx(1.0e7, rel=1e-15)
    assert r["viscosity"]["quantity"] == "tensile_type_integral_viscosity"
    assert r["modulus_kind"] == "tensile" and r["loading_origin_modulus"] == 1.0


def test_zero_weight_modes_dropped_after_validation():
    r = run([1.0, 10.0, 100.0], [0.0, 1.0e6, 0.0], observed_window_s=(0.0, 1000.0))
    assert r["modes_total"] == 3 and r["modes_nonzero"] == 1
    assert r["viscosity"]["viscosity_pa_s"] == pytest.approx(1.0e7)
    refused("invalid_number", taus=(1.0, 10.0), ws=(-1e-3, 1.0e6))


# ---- SciPy quadrature oracle on each sub-interval ---------------------------

@pytest.mark.parametrize("window", [(0.0, 30.0), (0.2, 30.0), (1.0, 500.0)])
def test_split_matches_quadrature(window):
    taus, ws = [0.3, 4.0, 60.0], [2.0e5, 5.0e5, 3.0e5]
    r = run(taus, ws, observed_window_s=window, max_extrapolated_fraction=1.0)

    def g(t):
        return sum(w * math.exp(-t / tau) for tau, w in zip(taus, ws))

    lo, hi = window
    head = quad(g, 0.0, lo)[0] if lo > 0 else 0.0
    obs = quad(g, lo, hi, limit=200)[0]
    tail = quad(g, hi, math.inf, limit=200)[0]
    assert r["eta_head_pa_s"] == pytest.approx(head, rel=1e-8, abs=1e-6)
    assert r["eta_observed_pa_s"] == pytest.approx(obs, rel=1e-8)
    assert r["eta_tail_pa_s"] == pytest.approx(tail, rel=1e-8)
    assert r["viscosity"]["viscosity_pa_s"] == pytest.approx(head + obs + tail, rel=1e-8)


# ---- the traps this module exists for ---------------------------------------

def test_short_window_is_refused_as_extrapolation_dominated():
    # Single Maxwell observed only up to t = tau: exp(-1) = 37 % of eta is after the data.
    e = refused("extrapolation_dominated", observed_window_s=(0.0, 10.0), max_extrapolated_fraction=0.1)
    assert "0.368" in str(e)
    r = run([10.0], [1.0e6], observed_window_s=(0.0, 10.0), max_extrapolated_fraction=0.4)
    assert r["extrapolated_fraction"] == pytest.approx(math.exp(-1.0), rel=1e-12)


def test_long_grid_mode_dominates_eta():
    # A small weight at tau = 5 * t_max (the spectrum grid's upper end) carries most of eta.
    taus, ws = [5.0, 500.0], [1.0e6, 2.0e4]
    r = run(taus, ws, max_extrapolated_fraction=1.0)
    assert r["fraction_from_modes_beyond_window"] == pytest.approx(1.0e7 / (5.0e6 + 1.0e7), rel=1e-12)
    assert r["extrapolated_fraction"] > 0.5
    refused("extrapolation_dominated", taus=taus, ws=ws, max_extrapolated_fraction=0.5)


def test_app_spectrum_on_synthetic_maxwell():
    pytest.importorskip("sklearn")
    from can_relax.core.spectrum import SpectrumAnalyzer

    t = np.linspace(0.05, 100.0, 400)
    g = 1.0e6 * np.exp(-t / 10.0)
    an = SpectrumAnalyzer()
    tau_grid, h = an.compute_continuous_spectrum(t, g, num_modes=40, alpha=1e-6, subtract_G_eq=False)
    assert an.last_G_eq == 0.0
    r = run(tau_grid, h, observed_window_s=(float(t[0]), float(t[-1])), max_extrapolated_fraction=0.05)
    # Ridge-regularized inversion: recovers the exact 1e7 Pa s within a few percent, not exactly.
    assert r["viscosity"]["viscosity_pa_s"] == pytest.approx(1.0e7, rel=0.05)
    assert r["modes_total"] == 40


def test_app_spectrum_tail_heuristic_plateau_is_refused():
    pytest.importorskip("sklearn")
    from can_relax.core.spectrum import SpectrumAnalyzer

    t = np.linspace(0.05, 100.0, 400)
    g = 2.0e5 + 8.0e5 * np.exp(-t / 10.0)          # solid-like: 20 % plateau
    an = SpectrumAnalyzer()
    tau_grid, h = an.compute_continuous_spectrum(t, g, num_modes=40, alpha=1e-6, subtract_G_eq=True)
    assert an.last_G_eq > 0
    refused("nonzero_equilibrium_modulus", taus=tau_grid, ws=h, equilibrium_modulus=an.last_G_eq,
            equilibrium_source="subtracted_tail_estimate")


def test_app_spectrum_ignored_plateau_caught_by_extrapolation_guard():
    pytest.importorskip("sklearn")
    from can_relax.core.spectrum import SpectrumAnalyzer

    t = np.linspace(0.05, 100.0, 400)
    g = 9.5e5 + 5.0e4 * np.exp(-t / 10.0)          # 95 % plateau: heuristic resets G_eq to 0
    an = SpectrumAnalyzer()
    tau_grid, h = an.compute_continuous_spectrum(t, g, num_modes=40, alpha=1e-6, subtract_G_eq=True)
    assert an.last_G_eq == 0.0
    e = refused("extrapolation_dominated", taus=tau_grid, ws=h, equilibrium_modulus=an.last_G_eq,
                equilibrium_source="subtracted_tail_estimate", observed_window_s=(float(t[0]), float(t[-1])),
                max_extrapolated_fraction=0.2)
    assert "outside the observed window" in str(e)


# ---- declarations and refusals ----------------------------------------------

@pytest.mark.parametrize("over,code", [
    ({"weight_basis": "normalized"}, "normalized_weights"),
    ({"weight_basis": None}, "invalid_weight_basis"),
    ({"weight_basis": ["absolute_modulus"]}, "invalid_weight_basis"),
    ({"time_unit": "min"}, "invalid_time_unit"),
    ({"modulus_unit": "kPa"}, "invalid_modulus_declaration"),
    ({"modulus_kind": None}, "invalid_modulus_declaration"),
    ({"equilibrium_source": "user"}, "invalid_equilibrium_source"),
    ({"equilibrium_source": None}, "invalid_equilibrium_source"),
    ({"equilibrium_modulus": 1e-300}, "nonzero_equilibrium_modulus"),
    ({"equilibrium_modulus": -1.0}, "nonzero_equilibrium_modulus"),
    ({"equilibrium_modulus": math.nan}, "nonzero_equilibrium_modulus"),
    ({"equilibrium_modulus": False}, "invalid_equilibrium_modulus"),
    ({"equilibrium_modulus": "0"}, "invalid_equilibrium_modulus"),
    ({"equilibrium_modulus": None}, "invalid_equilibrium_modulus"),
    ({"observed_window_s": (5.0, 5.0)}, "invalid_window"),
    ({"observed_window_s": (-1.0, 5.0)}, "invalid_window"),
    ({"observed_window_s": (0.0, math.inf)}, "invalid_window"),
    ({"observed_window_s": 100.0}, "invalid_window"),
    ({"observed_window_s": (0.0, 1.0, 2.0)}, "invalid_window"),
    ({"max_extrapolated_fraction": None}, "invalid_fraction_limit"),
    ({"max_extrapolated_fraction": True}, "invalid_fraction_limit"),
    ({"max_extrapolated_fraction": 1.5}, "invalid_fraction_limit"),
    ({"max_extrapolated_fraction": -0.1}, "invalid_fraction_limit"),
    ({"max_extrapolated_fraction": math.nan}, "invalid_fraction_limit"),
])
def test_declaration_refusals(over, code):
    refused(code, **over)


@pytest.mark.parametrize("taus,ws,code", [
    ((), (), "mode_count"),
    (tuple(float(i + 1) for i in range(65)), (1.0,) * 65, "mode_count"),
    ((1.0, 2.0), (1.0,), "length_mismatch"),
    ((2.0, 1.0), (1.0, 1.0), "tau_not_increasing"),
    ((1.0, 1.0), (1.0, 1.0), "tau_not_increasing"),
    ((0.0, 1.0), (1.0, 1.0), "invalid_number"),
    ((1.0, math.inf), (1.0, 1.0), "invalid_number"),
    ((1.0,), (math.nan,), "invalid_number"),
    ((1.0,), (True,), "invalid_number"),
    ((1.0,), ("1e6",), "invalid_number"),
    ((1.0, 2.0), (0.0, 0.0), "empty_spectrum"),
])
def test_series_refusals(taus, ws, code):
    refused(code, taus=taus, ws=ws)


@pytest.mark.parametrize("bad", ["1,2", b"12", {"a": 1}, None, 3.0])
def test_non_sequence_refused(bad):
    with pytest.raises(SpectrumViscosityError) as exc:
        run(bad, [1.0])
    assert exc.value.code == "invalid_series"


def test_2d_array_refused_and_1d_array_accepted():
    with pytest.raises(SpectrumViscosityError):
        run(np.array([[10.0]]), np.array([[1.0e6]]))
    r = run(np.array([10.0]), np.array([1.0e6]))
    assert r["viscosity"]["viscosity_pa_s"] == pytest.approx(1.0e7)


def test_overflowing_eta_refused():
    with pytest.raises(ViscosityError):
        run([1.0e300], [1.0e300], observed_window_s=(0.0, 1.0e305), max_extrapolated_fraction=1.0)


def test_zero_limit_refuses_any_extrapolation():
    refused("extrapolation_dominated", max_extrapolated_fraction=0.0)


# ---- output hygiene ----------------------------------------------------------

def test_result_is_strict_json_and_caveated():
    r = run([1.0, 50.0], [3.0e5, 7.0e5], equilibrium_source="subtracted_tail_estimate",
            observed_window_s=(0.0, 1000.0))
    json.dumps(r, allow_nan=False)
    assert r["method"] == sv.METHOD and r["viscosity"]["method"] == "integral_viscosity_v1"
    assert any("not evidence of liquid-like" in c for c in r["caveats"])
    assert "tail heuristic" in r["viscosity"]["plateau_evidence"]
    assert "zero_shear_viscosity" not in json.dumps({k: v for k, v in r.items() if k != "viscosity"})


def test_module_imports_stdlib_and_cl19_only():
    tree = ast.parse(pathlib.Path(sv.__file__).read_text(encoding="utf-8"))
    mods = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            mods.add("." * node.level + (node.module or ""))
    assert mods <= {"__future__", "math", "numbers", ".integral_viscosity"}
