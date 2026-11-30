"""CL-28: isolated Vogel-Fulcher-Tammann (VFT) viscosity-threshold analysis.

PROPOSAL / PROTOTYPE, new file only. Not wired into the API, UI, schema or M1.
No standards claim; the threshold (1e12 Pa s by the owner's historical
convention) is an explicit argument and a conventional crossover, not proof of
a physical transition. Synthetic data only.

Form (T in kelvin):

    ln(eta / Pa s) = A + B / (T - T0),     B > 0,  T0 < min(T)

    Tv = T0 + B / (ln(eta*) - A)           requires ln(eta*) > A  (root above T0)

``t0_mode`` (explicit, no default):

* ``"declared"`` - T0 is given (kelvin); A and B by ordinary least squares of
  ln(eta) on x = 1/(T - T0). Needs >= 3 distinct temperatures.
* ``"fitted"`` - T0 by profile least squares: for each trial T0 the linear fit
  is exact, and the residual sum S(T0) is minimised over
  T0 in (0 K, min T - min_gap_k) (``min_gap_k`` required). Needs >= 4
  temperatures (3 parameters + 1 residual degree of freedom). If the minimum
  lies at either end of the search interval (typically T0 -> 0, the Arrhenius
  limit), T0 is not identifiable from the data and the fit is refused.

The Arrhenius residual sum on the same data is reported next to the VFT one;
no model is chosen automatically. Extrapolation beyond the measured window is
opt-in and its distance is reported; a declared Tg (or explicit None) is
checked. Viscosity inputs follow CL-19: numbers asserted as the declared
quantity, or CL-19 result dicts whose quantity must match exactly.
"""
from __future__ import annotations

import math

from .integral_viscosity import (
    KELVIN_OFFSET,
    MAX_COMPONENTS,
    QUANTITY,
    ViscosityError,
    _all_finite,
    _fsum,
    _num,
)

METHOD = "vft_viscosity_threshold_v1"
ALGORITHM_VERSION = "cl28-vft-1"
T0_MODES = ("declared", "fitted")
GRID_POINTS = 400
GOLDEN_ITERATIONS = 200
BOUNDARY_GRID_CELLS = 1        # optimum within this many grid cells of an end => not identifiable


class VftError(ViscosityError):
    """Refusal with an explicit reason and a stable ``code``; no number is produced."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code


def _wrap(fn, code, *a, **k):
    try:
        return fn(*a, **k)
    except VftError:
        raise
    except ViscosityError as exc:
        raise VftError(code, str(exc)) from exc


def _inputs(temperatures_c, viscosities, quantity):
    if not isinstance(quantity, str) or quantity not in QUANTITY.values():
        raise VftError("invalid_quantity", f"quantity must be one of {sorted(QUANTITY.values())}")
    if (isinstance(temperatures_c, (str, bytes)) or isinstance(viscosities, (str, bytes))
            or not isinstance(temperatures_c, (list, tuple)) or not isinstance(viscosities, (list, tuple))
            or len(temperatures_c) != len(viscosities) or not 3 <= len(temperatures_c) <= MAX_COMPONENTS):
        raise VftError("invalid_series", f"need equal-length lists of 3..{MAX_COMPONENTS} temperatures and viscosities")
    etas = []
    for i, v in enumerate(viscosities):
        if isinstance(v, dict):
            if v.get("quantity") != quantity:
                raise VftError("quantity_mismatch", f"viscosity[{i}] is {v.get('quantity')!r}, not {quantity!r}")
            v = v.get("viscosity_pa_s")
        etas.append(_wrap(_num, "invalid_number", v, f"viscosity[{i}]", positive=True))
    tk = [_wrap(_num, "invalid_number", t, f"temperature[{i}]") + KELVIN_OFFSET for i, t in enumerate(temperatures_c)]
    if any(t <= 0 for t in tk):
        raise VftError("below_absolute_zero", "temperature at or below absolute zero")
    if len(set(tk)) != len(tk):
        raise VftError("duplicate_temperature", "temperatures must be distinct (average replicates explicitly)")
    return tk, [math.log(v) for v in etas]


def _ols(x, y):
    n = len(x)
    mx, my = _fsum(x) / n, _fsum(y) / n
    sxx = _fsum((a - mx) ** 2 for a in x)
    if not sxx > 0:
        raise VftError("degenerate", "transformed temperatures are degenerate")
    b = _fsum((a - mx) * (c - my) for a, c in zip(x, y)) / sxx
    a0 = my - b * mx
    ss = _fsum((c - (a0 + b * a)) ** 2 for a, c in zip(x, y))
    return a0, b, ss


def _fit_at(tk, y, t0):
    return _ols([1.0 / (t - t0) for t in tk], y)


def _profile_t0(tk, y, min_gap_k):
    hi = min(tk) - min_gap_k
    if not hi > 0:
        raise VftError("invalid_search", "min_gap_k leaves no admissible T0 above 0 K")
    # T0 = hi - d with d log-spaced from 1e-6*hi .. hi (T0 from just below hi down to ~0 K).
    d_lo, d_hi = math.log(hi * 1e-6), math.log(hi)
    grid = [hi - math.exp(d_lo + (d_hi - d_lo) * k / (GRID_POINTS - 1)) for k in range(GRID_POINTS)]
    ss = [_fit_at(tk, y, t0)[2] for t0 in grid]
    k = min(range(GRID_POINTS), key=ss.__getitem__)
    if k <= BOUNDARY_GRID_CELLS - 1 or k >= GRID_POINTS - BOUNDARY_GRID_CELLS:
        where = "T0 -> min(T) - min_gap_k" if k < GRID_POINTS // 2 else "T0 -> 0 K (Arrhenius limit)"
        raise VftError("t0_not_identifiable",
                       f"residual minimum at the search boundary ({where}); T0 is not determined by these data")
    # Golden-section refinement on the bracketing grid cells (unimodal locally).
    a, b = grid[k + 1], grid[k - 1]                     # grid decreases with k
    g = (math.sqrt(5.0) - 1.0) / 2.0
    c, d = b - g * (b - a), a + g * (b - a)
    fc, fd = _fit_at(tk, y, c)[2], _fit_at(tk, y, d)[2]
    for _ in range(GOLDEN_ITERATIONS):
        if fc < fd:
            b, d, fd = d, c, fc
            c = b - g * (b - a)
            fc = _fit_at(tk, y, c)[2]
        else:
            a, c, fc = c, d, fd
            d = a + g * (b - a)
            fd = _fit_at(tk, y, d)[2]
        if b - a <= 1e-12 * max(1.0, abs(b)):
            break
    return 0.5 * (a + b), {"search_k": [grid[-1], hi], "grid_points": GRID_POINTS}


def vft_threshold_temperature(temperatures_c, viscosities, *, quantity: str, threshold_pa_s, t0_mode: str,
                              t0_k=None, min_gap_k=None, allow_extrapolation, glass_transition_c) -> dict:
    """VFT fit and the temperature where it reaches ``threshold_pa_s``; raises :class:`VftError`.

    ``t0_mode="declared"`` requires ``t0_k`` and forbids ``min_gap_k``;
    ``t0_mode="fitted"`` requires ``min_gap_k`` (> 0 K) and forbids ``t0_k``.
    ``allow_extrapolation`` (bool) and ``glass_transition_c`` (C or None) are required.
    """
    if not isinstance(allow_extrapolation, bool):
        raise VftError("invalid_flag", "allow_extrapolation must be True or False (explicit)")
    if threshold_pa_s is None:
        raise VftError("threshold_required", "threshold_pa_s is required (no default)")
    thr = _wrap(_num, "invalid_threshold", threshold_pa_s, "threshold_pa_s", positive=True)
    if not isinstance(t0_mode, str) or t0_mode not in T0_MODES:
        raise VftError("invalid_t0_mode", f"t0_mode must be one of {T0_MODES} (explicit)")
    tg = None if glass_transition_c is None else _wrap(_num, "invalid_tg", glass_transition_c, "glass_transition_c")
    tk, y = _inputs(temperatures_c, viscosities, quantity)

    if t0_mode == "declared":
        if t0_k is None or min_gap_k is not None:
            raise VftError("invalid_t0_arguments", "declared mode needs t0_k and no min_gap_k")
        t0 = _wrap(_num, "invalid_t0", t0_k, "t0_k", nonnegative=True)
        if not t0 < min(tk):
            raise VftError("t0_not_below_data", "T0 must lie below every measured temperature")
        search = None
    else:
        if t0_k is not None or min_gap_k is None:
            raise VftError("invalid_t0_arguments", "fitted mode needs min_gap_k and no t0_k")
        if len(tk) < 4:
            raise VftError("too_few_points", "fitted T0 needs >= 4 temperatures (3 parameters + 1 dof)")
        gap = _wrap(_num, "invalid_search", min_gap_k, "min_gap_k", positive=True)
        t0, search = _profile_t0(tk, y, gap)

    a0, b, ss_vft = _fit_at(tk, y, t0)
    if not b > 0:
        raise VftError("nonpositive_b", "B <= 0: ln(eta) does not fall with temperature in VFT form")
    denom = math.log(thr) - a0
    if not denom > 0:
        raise VftError("no_root_above_t0", "ln(threshold) <= A: the VFT curve never reaches the threshold above T0")
    tv = t0 + b / denom
    if not (math.isfinite(tv) and tv > t0):
        raise VftError("no_root_above_t0", "threshold temperature is not finite above T0")
    lo, hi = min(tk), max(tk)
    distance = max(0.0, lo - tv, tv - hi)
    extrapolated = distance > 1e-9 * (hi - lo)
    if extrapolated and not allow_extrapolation:
        raise VftError("outside_window",
                       f"threshold temperature is {distance:.3g} K outside the measured window; extrapolation not enabled")
    _, _, ss_arr = _ols([1.0 / t for t in tk], y)
    warnings = []
    if extrapolated:
        warnings.append(f"threshold temperature lies {distance:.3g} K outside the measured window (extrapolated)")
    if tg is not None and tv - KELVIN_OFFSET < tg:
        warnings.append("threshold temperature is below the declared Tg: a mathematical root only")
    if t0_mode == "fitted" and len(tk) == 4:
        warnings.append("fitted T0 with 4 temperatures leaves 1 residual degree of freedom")
    return _all_finite({
        "method": METHOD,
        "algorithm_version": ALGORITHM_VERSION,
        "quantity": quantity,
        "t0_mode": t0_mode,
        "t0_k": t0,
        "a_ln_pa_s": a0,
        "b_k": b,
        "threshold_pa_s": thr,
        "threshold_temperature_k": tv,
        "threshold_temperature_c": tv - KELVIN_OFFSET,
        "window_c": [lo - KELVIN_OFFSET, hi - KELVIN_OFFSET],
        "extrapolated": extrapolated,
        "distance_outside_window_k": distance,
        "glass_transition_c": tg,
        "tg_check": "not_declared" if tg is None else ("below_tg" if tv - KELVIN_OFFSET < tg else "at_or_above_tg"),
        "n_points": len(tk),
        "residual_sum_squares_ln_vft": ss_vft,
        "residual_sum_squares_ln_arrhenius": ss_arr,
        "t0_search": search,
        "warnings": warnings,
        "caveats": [
            "VFT is an empirical form; a smaller residual sum than Arrhenius is not proof of a VFT mechanism.",
            "No automatic choice between VFT and Arrhenius; both residual sums are reported.",
            "The threshold is a conventional hypothetical viscosity crossover, not a measured transition.",
            "No uncertainty interval for T0 or the threshold temperature is claimed.",
        ],
    })
