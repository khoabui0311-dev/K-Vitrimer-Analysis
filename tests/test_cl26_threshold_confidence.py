"""CL-26: Fieller interval for the Arrhenius threshold temperature, synthetic only.

Oracles: ``scipy.stats.t`` for the stdlib t quantile; an independent construction
of the confidence set {x : |ln eta* - (a + b x)| <= q s sqrt(1/n + (x - xbar)^2/Sxx)}
by SciPy ``brentq``; Monte-Carlo coverage on noisy synthetic Arrhenius data.
"""
from __future__ import annotations

import ast
import json
import math
import pathlib

import numpy as np
import pytest
from scipy import stats
from scipy.optimize import brentq

from vitrifit2 import threshold_confidence as tc
from vitrifit2.integral_viscosity import ViscosityError, viscosity_threshold_temperature
from vitrifit2.threshold_confidence import (
    ThresholdConfidenceError,
    student_t_cdf,
    student_t_quantile,
    threshold_confidence_interval,
)

R = 8.314462618
EA = 90_000.0
T_ROOT_K = 423.15
TEMPS = [130.0, 138.0, 146.0, 154.0, 162.0, 170.0]
NOISE = [0.12, -0.08, 0.05, -0.15, 0.09, -0.03]


def eta(t_c, eps=0.0):
    return 1.0e12 * math.exp(EA / R * (1.0 / (t_c + 273.15) - 1.0 / T_ROOT_K) + eps)


def noisy(temps=TEMPS, noise=NOISE):
    return [eta(t, e) for t, e in zip(temps, noise)]


KW = dict(quantity="zero_shear_viscosity", threshold_pa_s=1.0e12, confidence=0.95, allow_extrapolation=False)


def run(temps, etas, **over):
    return threshold_confidence_interval(temps, etas, **{**KW, **over})


def code(*a, **k):
    with pytest.raises(ThresholdConfidenceError) as exc:
        run(*a, **k)
    assert isinstance(exc.value, ViscosityError)
    return exc.value.code


# ---- t distribution ---------------------------------------------------------------

@pytest.mark.parametrize("df", [1, 2, 3, 4, 5, 8, 15, 30, 120])
@pytest.mark.parametrize("p", [0.6, 0.9, 0.975, 0.995, 0.9995])
def test_t_quantile_matches_scipy(df, p):
    assert student_t_quantile(p, df) == pytest.approx(stats.t.ppf(p, df), rel=1e-10)


@pytest.mark.parametrize("t", [-30.0, -2.0, -0.3, 0.0, 0.7, 4.0, 50.0])
@pytest.mark.parametrize("df", [1, 3, 10])
def test_t_cdf_matches_scipy(t, df):
    assert student_t_cdf(t, df) == pytest.approx(stats.t.cdf(t, df), rel=1e-12, abs=1e-15)


@pytest.mark.parametrize("p,df,c", [(0.4, 3, "invalid_probability"), (1.0, 3, "invalid_probability"),
                                    (0.9, 0, "invalid_df"), (0.9, 2.0, "invalid_df"), (0.9, True, "invalid_df")])
def test_t_quantile_refusals(p, df, c):
    with pytest.raises(ThresholdConfidenceError) as exc:
        student_t_quantile(p, df)
    assert exc.value.code == c


# ---- interval against an independent construction -------------------------------

def _oracle(temps, etas, thr, conf):
    x = np.array([1.0 / (t + 273.15) for t in temps])
    y = np.log(etas)
    n = len(x)
    res = stats.linregress(x, y)
    s = math.sqrt(np.sum((y - (res.intercept + res.slope * x)) ** 2) / (n - 2))
    q = stats.t.ppf(0.5 + conf / 2, n - 2)
    sxx = np.sum((x - x.mean()) ** 2)
    y0 = math.log(thr)

    def f(xx):
        return abs(y0 - (res.intercept + res.slope * xx)) - q * s * math.sqrt(1 / n + (xx - x.mean()) ** 2 / sxx)

    x0 = (y0 - res.intercept) / res.slope
    lo = brentq(f, x0 - 1e-2, x0, xtol=1e-16)
    hi = brentq(f, x0, x0 + 1e-2, xtol=1e-16)
    return 1.0 / hi - 273.15, 1.0 / lo - 273.15


@pytest.mark.parametrize("conf", [0.8, 0.9, 0.95, 0.99])
def test_interval_matches_independent_confidence_set(conf):
    r = run(TEMPS, noisy(), confidence=conf)
    lo, hi = _oracle(TEMPS, noisy(), 1.0e12, conf)
    assert r["interval_c"][0] == pytest.approx(lo, abs=1e-7)
    assert r["interval_c"][1] == pytest.approx(hi, abs=1e-7)
    assert r["interval_c"][0] < r["point"]["threshold_temperature_c"] < r["interval_c"][1]
    json.dumps(r, allow_nan=False)


def test_point_is_cl19_unchanged():
    r = run(TEMPS, noisy())
    p = viscosity_threshold_temperature(TEMPS, noisy(), quantity="zero_shear_viscosity",
                                        threshold_pa_s=1.0e12, allow_extrapolation=False)
    assert r["point"] == p


def test_interval_widens_with_confidence_and_is_asymmetric():
    w = [run(TEMPS, noisy(), confidence=c)["interval_c"] for c in (0.8, 0.95, 0.99)]
    widths = [hi - lo for lo, hi in w]
    assert widths[0] < widths[1] < widths[2]
    r = run(TEMPS, noisy(), threshold_pa_s=eta(132.0))      # root near the window edge
    lo, hi = r["interval_c"]
    pt = r["point"]["threshold_temperature_c"]
    assert not math.isclose(pt - lo, hi - pt, rel_tol=1e-3)


def test_exact_data_zero_width_flagged():
    r = run(TEMPS, [eta(t) for t in TEMPS])
    lo, hi = r["interval_c"]
    assert hi - lo == pytest.approx(0.0, abs=1e-9)
    assert any("not certainty" in w for w in r["warnings"])


def test_three_points_wide_and_flagged():
    temps = [130.0, 150.0, 170.0]
    r = run(temps, noisy(temps, [0.05, -0.05, 0.05]))
    assert r["degrees_of_freedom"] == 1 and r["t_quantile"] == pytest.approx(12.7062047, rel=1e-6)
    assert any("1 degree of freedom" in w for w in r["warnings"])


def test_unbounded_refused():
    temps = [130.0, 150.0, 170.0]
    assert code(temps, noisy(temps, [1.5, -1.0, 0.8]), allow_extrapolation=True) in (
        "interval_unbounded", "point_refused")
    # Shallow but positive slope with large scatter: point exists, confidence set unbounded.
    temps = [130.0, 140.0, 150.0, 160.0]
    etas = [1.0e12 * math.exp(e) for e in (0.9, -0.6, 0.4, -0.5)]
    p = viscosity_threshold_temperature(temps, etas, quantity="zero_shear_viscosity",
                                        threshold_pa_s=1.0e12, allow_extrapolation=True)
    assert p["slope_k"] > 0
    assert code(temps, etas, allow_extrapolation=True) == "interval_unbounded"


def test_interval_outside_window_flagged():
    r = run(TEMPS, noisy(), threshold_pa_s=eta(131.0))
    assert r["interval_c"][0] < 130.0
    assert any("outside the measured temperature window" in w for w in r["warnings"])


def test_tensile_quantity_passes_through():
    vis = [{"quantity": "tensile_type_integral_viscosity", "viscosity_pa_s": v} for v in noisy()]
    r = run(TEMPS, vis, quantity="tensile_type_integral_viscosity")
    assert r["quantity"] == "tensile_type_integral_viscosity"
    assert code(TEMPS, vis) == "point_refused"            # declared shear, rows tensile


# ---- coverage -----------------------------------------------------------------------

def test_monte_carlo_coverage_95():
    rng = np.random.default_rng(20261130)
    hits, trials = 0, 3000
    for _ in range(trials):
        eps = rng.normal(0.0, 0.25, len(TEMPS))
        r = run(TEMPS, noisy(noise=eps), allow_extrapolation=True)
        lo, hi = r["interval_k"]
        hits += lo <= T_ROOT_K <= hi
    cover = hits / trials
    # binomial SE at 0.95, n = 3000: 0.004; allow ~3.5 SE
    assert abs(cover - 0.95) < 0.014, cover


# ---- refusals ----------------------------------------------------------------------

@pytest.mark.parametrize("over,c", [
    ({"confidence": None}, "invalid_confidence"),
    ({"confidence": True}, "invalid_confidence"),
    ({"confidence": 0.0}, "invalid_confidence"),
    ({"confidence": 1.0}, "invalid_confidence"),
    ({"confidence": 95}, "invalid_confidence"),
    ({"confidence": math.nan}, "invalid_confidence"),
    ({"confidence": "0.95"}, "invalid_confidence"),
    ({"allow_extrapolation": None}, "invalid_flag"),
    ({"allow_extrapolation": 1}, "invalid_flag"),
    ({"quantity": "viscosity"}, "point_refused"),
    ({"threshold_pa_s": -1.0}, "point_refused"),
    ({"threshold_pa_s": 1.0e20}, "point_refused"),     # far outside window, extrapolation off
])
def test_declaration_refusals(over, c):
    assert code(TEMPS, noisy(), **over) == c


def test_data_refusals_from_cl19():
    assert code(TEMPS[:2], noisy()[:2]) == "point_refused"
    dup = list(TEMPS)
    dup[1] = dup[0]
    assert code(dup, noisy()) == "point_refused"
    assert code(TEMPS, [-1.0] + noisy()[1:]) == "point_refused"


def test_module_imports_stdlib_and_cl19_only():
    tree = ast.parse(pathlib.Path(tc.__file__).read_text(encoding="utf-8"))
    mods = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            mods.add("." * node.level + (node.module or ""))
    assert mods <= {"__future__", "math", ".integral_viscosity"}
