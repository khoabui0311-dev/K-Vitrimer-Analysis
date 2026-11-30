"""CL-19 synthetic tests for the isolated integral-viscosity core (no data, no network)."""
import math
from fractions import Fraction as F

import pytest

from vitrifit2.integral_viscosity import (
    ALGORITHM_VERSION,
    GAS_CONSTANT_J_MOL_K,
    ViscosityError,
    integral_viscosity,
    observed_window_integral,
    viscosity_threshold_temperature,
)

KW = dict(modulus_unit="Pa", modulus_kind="shear")


def mx(g, tau):
    return {"kind": "maxwell", "g": g, "tau_s": tau}


def kww(g, tau, beta):
    return {"kind": "kww", "g": g, "tau_s": tau, "beta": beta}


def eta(*c, **over):
    return integral_viscosity(list(c), **{**KW, **over})


def test_single_maxwell_is_g_times_tau():
    r = eta(mx(1.0e6, 100.0))
    assert r["viscosity_pa_s"] == 1.0e8 and r["algorithm_version"] == ALGORITHM_VERSION
    assert r["modulus_kind"] == "shear" and r["modulus_unit"] == "Pa"


def test_mpa_unit_scales_exactly_by_1e6():
    assert eta(mx(1.0, 100.0), modulus_unit="MPa")["viscosity_pa_s"] == 1.0e8


def test_sum_of_modes_matches_exact_rational_sum():
    modes = [(F(5, 4), F(3, 7)), (F(2, 3), F(11, 5)), (F(1, 8), F(40))]
    exact = sum(g * t for g, t in modes)                 # exact rational reference
    r = eta(*[mx(float(g), float(t)) for g, t in modes])
    assert r["viscosity_pa_s"] == pytest.approx(float(exact), rel=1e-14)
    assert r["component_viscosity_pa_s"] == pytest.approx([float(g * t) for g, t in modes], rel=1e-15)


@pytest.mark.parametrize("beta, gamma_factor", [
    (1.0, 1.0),                        # Gamma(2) = 1: reduces to Maxwell
    (0.5, 2.0),                        # Gamma(3) = 2
    (0.25, 24.0),                      # Gamma(5) = 24
    (2.0, math.sqrt(math.pi) / 2),     # Gamma(3/2)
])
def test_kww_closed_form_with_exact_gamma_values(beta, gamma_factor):
    assert eta(kww(3.0, 5.0, beta))["viscosity_pa_s"] == pytest.approx(3.0 * 5.0 * gamma_factor, rel=1e-13)


@pytest.mark.parametrize("beta", [0.3, 0.5, 0.8, 1.0, 1.4])
def test_kww_closed_form_matches_numerical_quadrature(beta):
    quad = pytest.importorskip("scipy.integrate").quad
    g0, tau = 2.0e5, 7.0
    # integrate in u = t/tau so the infinite range and the stretched tail are well scaled
    val, err = quad(lambda u: math.exp(-(u ** beta)), 0, math.inf, epsabs=0, epsrel=1e-10, limit=500)
    assert eta(kww(g0, tau, beta))["viscosity_pa_s"] == pytest.approx(g0 * tau * val, rel=1e-7)


def test_mixed_components_are_the_sum_of_their_integrals():
    r = eta(mx(1.0e3, 10.0), kww(2.0e3, 4.0, 0.5))
    assert r["viscosity_pa_s"] == pytest.approx(1.0e3 * 10.0 + 2.0e3 * 4.0 * 2.0, rel=1e-14)


@pytest.mark.parametrize("comps, over, match", [
    ([mx(1, 1)], dict(plateau_modulus=1e-9), "plateau"),
    ([mx(1, 1)], dict(modulus_unit="kPa"), "modulus_unit"),
    ([mx(1, 1)], dict(modulus_kind="bulk"), "modulus_kind"),
    ([], {}, "components"),
    ([mx(0, 1)], {}, "g must be > 0"),
    ([mx(-1, 1)], {}, "g must be > 0"),
    ([mx(1, 0)], {}, "tau_s must be > 0"),
    ([mx(1, float("nan"))], {}, "finite"),
    ([mx(1, float("inf"))], {}, "finite"),
    ([mx(True, 1)], {}, "real number"),
    ([mx("1", 1)], {}, "real number"),
    ([kww(1, 1, 0)], {}, "beta"),
    ([kww(1, 1, 2.5)], {}, "beta must be"),
    ([kww(1, 1, 0.004)], {}, "overflows"),
    ([{"kind": "maxwell", "g": 1, "tau_s": 1, "beta": 1}], {}, "fields must be exactly"),
    ([{"kind": "kww", "g": 1, "tau_s": 1}], {}, "fields must be exactly"),
    ([{"kind": "prony", "g": 1, "tau_s": 1}], {}, "kind must be"),
    (["x"], {}, "must be a dict"),
    ([mx(1e300, 1e300)], {}, "representable"),
])
def test_refusals(comps, over, match):
    with pytest.raises(ViscosityError, match=match):
        integral_viscosity(comps, **{**KW, **over})


def test_modulus_kind_is_echoed_not_converted():
    a = eta(mx(3.0e6, 10.0), modulus_kind="tensile")
    b = eta(mx(3.0e6, 10.0), modulus_kind="shear")
    assert a["viscosity_pa_s"] == b["viscosity_pa_s"] == 3.0e7          # no E = 3G applied
    assert a["modulus_kind"] == "tensile"


def test_observed_window_integral_hand_arithmetic_and_flags():
    # t = 0, 1, 2, 4 ; G = 8, 4, 2, 1 : 6 + 3 + 3 = 12
    r = observed_window_integral([0, 1, 2, 4], [8, 4, 2, 1], **KW)
    assert r["window_integral_pa_s"] == 12.0 and r["last_over_first"] == 0.125
    assert r["window_start_s"] == 0.0 and r["window_end_s"] == 4.0 and r["has_negative_modulus"] is False
    # the trapezoid over-estimates this convex decay (exact integral of 8 exp(-t ln2): 8/ln2*(1-1/16) ~ 10.8)
    assert r["window_integral_pa_s"] > 8 / math.log(2) * (1 - 2 ** -4)
    r = observed_window_integral([0, 1, 2], [3, -1, 2], **KW)
    assert r["has_negative_modulus"] is True


@pytest.mark.parametrize("t, g, match", [
    ([0, 1], [1, 1], "3"), ([0, 1, 1], [1, 1, 1], "strictly"), ([0, 2, 1], [1, 1, 1], "strictly"),
    ([-1, 1, 2], [1, 1, 1], ">= 0"), ([0, 1, 2], [1, float("nan"), 1], "finite"),
    ([0, 1, 2], [1, 1], "same length"), ("abc", [1, 1, 1], "same length"),
])
def test_observed_integral_refusals(t, g, match):
    with pytest.raises(ViscosityError, match=match):
        observed_window_integral(t, g, **KW)


def _arrhenius(ea_j_mol, eta0, temps_c):
    return [eta0 * math.exp(ea_j_mol / (GAS_CONSTANT_J_MOL_K * (t + 273.15))) for t in temps_c]


def test_threshold_temperature_matches_the_analytic_root():
    ea, eta0 = 100_000.0, 1.0e-9
    temps = [140.0, 150.0, 160.0, 170.0, 180.0]
    etas = _arrhenius(ea, eta0, temps)
    thr = math.sqrt(etas[0] * etas[1])                   # geometric mean: root inside the window, between 140 and 150
    r = viscosity_threshold_temperature(temps, etas, threshold_pa_s=thr)
    analytic_k = ea / (GAS_CONSTANT_J_MOL_K * math.log(thr / eta0))
    assert r["threshold_temperature_k"] == pytest.approx(analytic_k, rel=1e-12)
    assert r["activation_energy_kj_mol"] == pytest.approx(100.0, rel=1e-12)
    assert r["r_squared"] == pytest.approx(1.0, abs=1e-12) and r["extrapolated"] is False
    assert 140.0 < r["threshold_temperature_c"] < 150.0


def test_threshold_extrapolation_is_refused_unless_enabled_and_then_flagged():
    temps = [140.0, 150.0, 160.0, 170.0]
    etas = _arrhenius(100_000.0, 1.0e-9, temps)
    with pytest.raises(ViscosityError, match="outside the measured window"):
        viscosity_threshold_temperature(temps, etas, threshold_pa_s=1.0e12)
    r = viscosity_threshold_temperature(temps, etas, threshold_pa_s=1.0e12, allow_extrapolation=True)
    assert r["extrapolated"] is True and r["threshold_temperature_c"] < 140.0
    analytic_k = 100_000.0 / (GAS_CONSTANT_J_MOL_K * math.log(1.0e12 / 1.0e-9))
    assert r["threshold_temperature_k"] == pytest.approx(analytic_k, rel=1e-12)


@pytest.mark.parametrize("temps, etas, thr, match", [
    ([140, 150], [1e3, 1e2], 1e2, "3"),
    ([140, 150, 150], [1e4, 1e3, 1e2], 1e3, "distinct"),
    ([140, 150, 160], [1e2, 1e3, 1e4], 1e3, "not an Arrhenius"),        # viscosity rising with T
    ([140, 150, 160], [1e4, 1e3, 0], 1e3, "> 0"),
    ([140, 150, 160], [1e4, 1e3, 1e2], 0, "> 0"),
    ([140, 150, 160], [1e4, 1e3, 1e2], float("nan"), "finite"),
    ([-300, 150, 160], [1e4, 1e3, 1e2], 1e3, "absolute zero"),
    ([140, 150, 160], [1e4, 1e3], 1e3, "same number"),
    ([140, 150, True], [1e4, 1e3, 1e2], 1e3, "real number"),
])
def test_threshold_refusals(temps, etas, thr, match):
    with pytest.raises(ViscosityError, match=match):
        viscosity_threshold_temperature(temps, etas, threshold_pa_s=thr)


def test_threshold_extrapolation_flag_must_be_bool():
    with pytest.raises(ViscosityError, match="bool"):
        viscosity_threshold_temperature([140, 150, 160], [1e4, 1e3, 1e2], threshold_pa_s=1e3, allow_extrapolation=1)
