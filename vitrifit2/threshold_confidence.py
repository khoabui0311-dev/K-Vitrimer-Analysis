"""CL-26: isolated confidence interval for the Arrhenius viscosity-threshold temperature.

PROPOSAL / PROTOTYPE, new file only. Not wired into the API, UI, schema or M1.
No standards claim, no Tv convention. Synthetic data only.

Model (as CL-19 ``viscosity_threshold_temperature``): ordinary least squares of
y = ln(eta) on x = 1/T (T in K), y = a + b x, over n >= 3 distinct temperatures.
The threshold root is x0 = (ln(eta*) - a) / b and T* = 1 / x0.

Interval (Fieller / inverse-regression calibration interval, Draper & Smith):
with residual variance s^2 = SSres / (n - 2), Sxx = sum (x - xbar)^2,
q = t_{(1+c)/2, n-2} the Student-t quantile for two-sided confidence c,

    d = x0 - xbar,   g = q^2 s^2 / (b^2 Sxx)

    x_{lo,hi} = xbar + [ d -/+ (q s / b) sqrt( (1 - g)/n + d^2/Sxx ) ] / (1 - g)

valid as a finite interval only when g < 1 (the slope differs from zero at the
stated confidence). For g >= 1 the confidence set is unbounded or the whole line;
it is refused, never replaced by a finite number. The x bounds map to T = 1/x,
which reverses their order. A bound with x <= 0 (T infinite) is refused.

What it covers: scatter of ln(eta) about the Arrhenius line only, assuming the
line is the right model and residuals are independent with equal variance. It
does NOT include the fit uncertainty of each eta, model-form error, temperature
calibration error or non-Arrhenius curvature. The point estimate is delegated to
CL-19 and checked to be identical.
"""
from __future__ import annotations

import math

from .integral_viscosity import (
    KELVIN_OFFSET,
    ViscosityError,
    _all_finite,
    _fsum,
    _num,
    viscosity_threshold_temperature,
)

METHOD = "arrhenius_threshold_fieller_interval_v1"
ALGORITHM_VERSION = "cl26-ci-1"
POINT_MATCH_RTOL = 1e-12


class ThresholdConfidenceError(ViscosityError):
    """Refusal with an explicit reason and a stable ``code``; no number is produced."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code


# ---- Student-t quantile (stdlib only) -----------------------------------------

def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction for the regularized incomplete beta (modified Lentz)."""
    tiny, eps = 1e-300, 1e-15
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 10_000):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            return h
    raise ThresholdConfidenceError("numerical_failure", "incomplete beta did not converge")  # pragma: no cover


def _betainc(a: float, b: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    ln_front = (math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                + a * math.log(x) + b * math.log1p(-x))
    front = math.exp(ln_front)
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b


def student_t_cdf(t: float, df: int) -> float:
    """P(T <= t) for Student's t with ``df`` degrees of freedom."""
    x = df / (df + t * t)
    tail = 0.5 * _betainc(df / 2.0, 0.5, x)
    return 1.0 - tail if t >= 0 else tail


def student_t_quantile(p: float, df: int) -> float:
    """Quantile for 0.5 <= p < 1 by bisection on the CDF (monotone)."""
    if type(df) is not int or df < 1:
        raise ThresholdConfidenceError("invalid_df", "degrees of freedom must be a positive integer")
    if not 0.5 <= p < 1.0:
        raise ThresholdConfidenceError("invalid_probability", "p must be in [0.5, 1)")
    if p == 0.5:
        return 0.0
    lo, hi = 0.0, 1.0
    while student_t_cdf(hi, df) < p:
        hi *= 2.0
        if hi > 1e12:
            raise ThresholdConfidenceError("numerical_failure", "t quantile out of range")
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if student_t_cdf(mid, df) < p:
            lo = mid
        else:
            hi = mid
        if hi - lo <= 1e-14 * hi:
            break
    return 0.5 * (lo + hi)


# ---- interval -------------------------------------------------------------------

def threshold_confidence_interval(temperatures_c, viscosities, *, quantity: str, threshold_pa_s,
                                  confidence, allow_extrapolation) -> dict:
    """CL-19 point estimate plus a two-sided Fieller interval for the threshold temperature.

    Arguments as CL-19 ``viscosity_threshold_temperature`` plus ``confidence``
    in (0, 1) (explicit, no default). ``allow_extrapolation`` is required here.
    """
    if not isinstance(allow_extrapolation, bool):
        raise ThresholdConfidenceError("invalid_flag", "allow_extrapolation must be True or False (explicit)")
    if isinstance(confidence, bool) or confidence is None:
        raise ThresholdConfidenceError("invalid_confidence", "confidence is required, a number in (0, 1)")
    try:
        conf = _num(confidence, "confidence", positive=True)
    except ViscosityError as exc:
        raise ThresholdConfidenceError("invalid_confidence", str(exc)) from exc
    if not conf < 1.0:
        raise ThresholdConfidenceError("invalid_confidence", "confidence must be in (0, 1)")
    try:
        point = viscosity_threshold_temperature(temperatures_c, viscosities, quantity=quantity,
                                                threshold_pa_s=threshold_pa_s,
                                                allow_extrapolation=allow_extrapolation)
    except ViscosityError as exc:
        raise ThresholdConfidenceError("point_refused", str(exc)) from exc

    # Re-derive the same regression from CL-19's validated inputs.
    etas = [v["viscosity_pa_s"] if isinstance(v, dict) else float(v) for v in viscosities]
    x = [1.0 / (float(t) + KELVIN_OFFSET) for t in temperatures_c]
    y = [math.log(v) for v in etas]
    n = len(x)
    df = n - 2
    mx, my = _fsum(x) / n, _fsum(y) / n
    sxx = _fsum((a - mx) ** 2 for a in x)
    b = _fsum((a - mx) * (c - my) for a, c in zip(x, y)) / sxx
    a_int = my - b * mx
    ss_res = _fsum((c - (a_int + b * a)) ** 2 for a, c in zip(x, y))
    s = math.sqrt(ss_res / df)
    x0 = mx + (math.log(point["threshold_pa_s"]) - my) / b
    if not math.isclose(1.0 / x0, point["threshold_temperature_k"], rel_tol=POINT_MATCH_RTOL):
        raise ThresholdConfidenceError("point_mismatch", "re-derived root differs from CL-19")  # pragma: no cover

    q = student_t_quantile(0.5 + conf / 2.0, df)
    g = (q * s / b) ** 2 / sxx
    if not g < 1.0:
        raise ThresholdConfidenceError(
            "interval_unbounded",
            f"g = {g:.3g} >= 1: the slope is not distinguishable from zero at confidence {conf:g}; "
            "the confidence set for the threshold temperature is unbounded")
    d = x0 - mx
    half = (q * s / b) * math.sqrt((1.0 - g) / n + d * d / sxx)
    x_lo = mx + (d - half) / (1.0 - g)
    x_hi = mx + (d + half) / (1.0 - g)
    if not x_lo > 0.0:
        raise ThresholdConfidenceError("interval_unbounded", "upper temperature bound is infinite (1/T <= 0)")
    t_lo_k, t_hi_k = 1.0 / x_hi, 1.0 / x_lo
    warnings = []
    if s <= 1e-12 * max(1.0, max(abs(v) for v in y)):     # rounding-level scatter
        warnings.append("residual scatter at rounding level: the interval has ~zero width; this is not certainty")
    if df == 1:
        warnings.append("only 3 temperatures (1 degree of freedom): the interval is very wide by construction")
    xmin, xmax = min(x), max(x)
    if x_lo < xmin or x_hi > xmax:
        warnings.append("part of the interval lies outside the measured temperature window")
    return _all_finite({
        "method": METHOD,
        "algorithm_version": ALGORITHM_VERSION,
        "quantity": point["quantity"],
        "point": point,
        "confidence": conf,
        "degrees_of_freedom": df,
        "t_quantile": q,
        "residual_sd_ln": s,
        "g": g,
        "interval_k": [t_lo_k, t_hi_k],
        "interval_c": [t_lo_k - KELVIN_OFFSET, t_hi_k - KELVIN_OFFSET],
        "warnings": warnings,
        "caveats": [
            "Covers scatter of ln(eta) about the Arrhenius line only, assuming independent equal-variance residuals.",
            "Excludes per-temperature fit uncertainty of eta, model-form error and temperature calibration error.",
            "Fieller interval: asymmetric in T; refused when the confidence set is unbounded.",
            "Which viscosity defines the lab's Tv is an open owner decision.",
        ],
    })
