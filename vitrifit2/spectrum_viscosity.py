"""CL-23: isolated discrete-spectrum (generalized-Maxwell) -> integral-viscosity bridge.

PROPOSAL / PROTOTYPE, new file only. Not wired into the API, UI, schema or M1.
No standards claim, no choice of which viscosity defines a lab's "Tv", no
shear/tensile conversion. Synthetic data only.

Input. A discrete relaxation spectrum, i.e. the N-mode generalized Maxwell form

    G(t) = G_eq + sum_j w_j exp(-t / tau_j)

as returned by ``can_relax.core.spectrum.SpectrumAnalyzer.compute_continuous_spectrum``
(``tau_grid``, ``H_values``; ``H_values`` are discrete weights in the INPUT
modulus unit, ``last_G_eq`` is the subtracted equilibrium modulus).

Output. With ``G_eq`` exactly 0, the zero-shear (or tensile-type) integral

    eta = integral_0^inf G dt = sum_j w_j tau_j          (CL-19 ``integral_viscosity``)

split in closed form over the observed window [t_first, t_last]:

    eta_head     = sum_j w_j tau_j (1 - exp(-t_first / tau_j))     before the first point
    eta_observed = sum_j w_j tau_j (exp(-t_first/tau_j) - exp(-t_last/tau_j))
    eta_tail     = sum_j w_j tau_j exp(-t_last / tau_j)            after the last point

Why the split is needed. The spectrum's tau grid runs to 5 * t_max, and modes
with tau_j > t_last are constrained by the data only through their nearly
constant contribution inside the window. Their share of ``sum w_j tau_j`` can
dominate eta while being essentially an extrapolation. ``eta_head + eta_tail``
is exactly the part of the model integral outside the data; the caller must
state the largest acceptable share (``max_extrapolated_fraction``, required,
no default: the limit is a policy choice) and a larger share is refused.

Plateau. ``G_eq > 0`` makes the integral diverge (solid-like) and is refused.
``G_eq == 0`` is accepted only with a declared source:

* ``"model_form_without_plateau"`` - the spectrum was computed without
  subtracting a plateau (``subtract_G_eq=False``), so G(inf) = 0 is a property
  of the model form, not data evidence;
* ``"subtracted_tail_estimate"`` - the spectrum's tail heuristic returned 0.
  That heuristic also returns 0 when the tail exceeds 90 % of G(0) (a strong
  plateau is then *ignored*, not removed), so 0 is not evidence of liquid-like
  behaviour; the result says so and the extrapolated-fraction guard applies.

Refusals (``SpectrumViscosityError``, no number): normalized weights (the caller
must rescale to absolute modulus first), time unit other than seconds, tau not
strictly increasing and positive, negative/non-finite weights, all-zero weights,
length mismatch or more than CL-19's ``MAX_COMPONENTS`` modes, invalid window,
nonzero G_eq, unknown G_eq source, extrapolated share above the declared limit.
"""
from __future__ import annotations

import math
from numbers import Real

from .integral_viscosity import (
    MAX_COMPONENTS,
    ViscosityError,
    _fsum,
    _num,
    _unit,
    integral_viscosity,
)

METHOD = "spectrum_integral_viscosity_v1"
ALGORITHM_VERSION = "cl23-spec-1"
WEIGHT_BASES = ("absolute_modulus", "normalized")
EQUILIBRIUM_SOURCES = {
    "model_form_without_plateau": (
        "discrete spectrum computed without plateau subtraction: G(inf) = 0 by model form, not data evidence"),
    "subtracted_tail_estimate": (
        "spectrum tail heuristic returned G_eq = 0; it also returns 0 when the tail exceeds 90% of G(0)"),
}


class SpectrumViscosityError(ViscosityError):
    """Refusal with an explicit reason and a stable ``code``; no number is produced."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code


def _as_list(values, label: str) -> list:
    if isinstance(values, (str, bytes, dict)) or values is None:
        raise SpectrumViscosityError("invalid_series", f"{label} must be a 1-D sequence of numbers")
    if hasattr(values, "ndim") and hasattr(values, "tolist"):   # numpy array without importing numpy
        if values.ndim != 1:
            raise SpectrumViscosityError("invalid_series", f"{label} must be 1-D")
        values = values.tolist()
    if not isinstance(values, (list, tuple)):
        raise SpectrumViscosityError("invalid_series", f"{label} must be a list, tuple or 1-D array")
    return list(values)


def _series(tau_s, weights) -> tuple[list[float], list[float]]:
    taus = _as_list(tau_s, "tau_s")
    ws = _as_list(weights, "weights")
    if len(taus) != len(ws):
        raise SpectrumViscosityError("length_mismatch", "tau_s and weights must have the same length")
    if not 1 <= len(taus) <= MAX_COMPONENTS:
        raise SpectrumViscosityError("mode_count", f"the spectrum must have 1..{MAX_COMPONENTS} modes")
    try:
        t = [_num(v, f"tau_s[{i}]", positive=True) for i, v in enumerate(taus)]
        w = [_num(v, f"weights[{i}]", nonnegative=True) for i, v in enumerate(ws)]
    except ViscosityError as exc:
        raise SpectrumViscosityError("invalid_number", str(exc)) from exc
    if any(b <= a for a, b in zip(t, t[1:])):
        raise SpectrumViscosityError("tau_not_increasing", "tau_s must be strictly increasing")
    if not any(x > 0 for x in w):
        raise SpectrumViscosityError("empty_spectrum", "all spectrum weights are zero")
    return t, w


def _window(observed_window_s) -> tuple[float, float]:
    if not isinstance(observed_window_s, (list, tuple)) or len(observed_window_s) != 2:
        raise SpectrumViscosityError("invalid_window", "observed_window_s must be (t_first, t_last) in s")
    try:
        lo = _num(observed_window_s[0], "t_first", nonnegative=True)
        hi = _num(observed_window_s[1], "t_last", positive=True)
    except ViscosityError as exc:
        raise SpectrumViscosityError("invalid_window", str(exc)) from exc
    if not lo < hi:
        raise SpectrumViscosityError("invalid_window", "t_first must be < t_last")
    return lo, hi


def _fraction(value) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise SpectrumViscosityError("invalid_fraction_limit", "max_extrapolated_fraction must be a real number")
    try:
        f = _num(value, "max_extrapolated_fraction", nonnegative=True)
    except ViscosityError as exc:
        raise SpectrumViscosityError("invalid_fraction_limit", str(exc)) from exc
    if f > 1.0:
        raise SpectrumViscosityError("invalid_fraction_limit", "max_extrapolated_fraction must be in [0, 1]")
    return f


def spectrum_integral_viscosity(tau_s, weights, *, weight_basis: str, time_unit: str, modulus_unit: str,
                                modulus_kind: str, equilibrium_modulus, equilibrium_source: str,
                                observed_window_s, max_extrapolated_fraction) -> dict:
    """eta of a discrete generalized-Maxwell spectrum, with the in/out-of-window split.

    Every argument is required (no scientific default). ``weights`` are in
    ``modulus_unit``; ``observed_window_s`` is the (first, last) time of the data
    the spectrum was fitted to. Returns the CL-19 result under ``viscosity`` plus
    the closed-form split and diagnostics; refusals raise ``SpectrumViscosityError``.
    """
    if not isinstance(weight_basis, str) or weight_basis not in WEIGHT_BASES:
        raise SpectrumViscosityError("invalid_weight_basis", "weight_basis must be 'absolute_modulus'")
    if weight_basis == "normalized":
        raise SpectrumViscosityError(
            "normalized_weights",
            "normalized weights (G/G0) have no modulus unit; multiply by the absolute G0 first")
    if time_unit != "s":
        raise SpectrumViscosityError("invalid_time_unit", "time_unit must be 's' (no implicit conversion)")
    try:
        _unit(modulus_unit, modulus_kind)
    except ViscosityError as exc:
        raise SpectrumViscosityError("invalid_modulus_declaration", str(exc)) from exc
    if not isinstance(equilibrium_source, str) or equilibrium_source not in EQUILIBRIUM_SOURCES:
        raise SpectrumViscosityError(
            "invalid_equilibrium_source", f"equilibrium_source must be one of {sorted(EQUILIBRIUM_SOURCES)}")
    if isinstance(equilibrium_modulus, bool) or not isinstance(equilibrium_modulus, Real):
        raise SpectrumViscosityError("invalid_equilibrium_modulus", "equilibrium_modulus must be a real number")
    if equilibrium_modulus != 0:                        # exact, before any float conversion
        raise SpectrumViscosityError(
            "nonzero_equilibrium_modulus",
            "G_eq != 0: the integral diverges (solid-like) or the value is invalid; no viscosity")
    taus, ws = _series(tau_s, weights)
    lo, hi = _window(observed_window_s)
    limit = _fraction(max_extrapolated_fraction)

    kept = [(t, w) for t, w in zip(taus, ws) if w > 0]
    components = [{"kind": "maxwell", "g": w, "tau_s": t} for t, w in kept]
    visc = integral_viscosity(components, modulus_unit=modulus_unit, modulus_kind=modulus_kind,
                              plateau_modulus=0, plateau_evidence=EQUILIBRIUM_SOURCES[equilibrium_source])
    eta = visc["viscosity_pa_s"]
    parts = visc["component_viscosity_pa_s"]
    # Closed-form split; expm1 keeps short-tau / small-t terms accurate.
    head = _fsum(p * -math.expm1(-lo / t) for p, (t, _) in zip(parts, kept))
    tail = _fsum(p * math.exp(-hi / t) for p, (t, _) in zip(parts, kept))
    observed = _fsum(p * (math.exp(-lo / t) - math.exp(-hi / t)) for p, (t, _) in zip(parts, kept))
    extrapolated = (head + tail) / eta
    beyond = _fsum(p for p, (t, _) in zip(parts, kept) if t > hi) / eta
    g0 = _fsum(w for _, w in kept)
    residual = _fsum(w * math.exp(-hi / t) for t, w in kept) / g0
    if extrapolated > limit:
        raise SpectrumViscosityError(
            "extrapolation_dominated",
            f"{extrapolated:.3g} of eta lies outside the observed window (limit {limit:g}); "
            "the data do not determine this viscosity")
    caveats = [
        "Model-derived from a regularized discrete spectrum; eta depends on the regularization and tau grid.",
        "Modes with tau > t_last are fixed by the data only through their near-constant level in the window.",
        "Shear and tensile moduli are not converted; the declared kind is echoed.",
    ]
    if equilibrium_source == "subtracted_tail_estimate":
        caveats.append("G_eq = 0 from the tail heuristic is not evidence of liquid-like behaviour.")
    return {
        "method": METHOD,
        "algorithm_version": ALGORITHM_VERSION,
        "viscosity": visc,
        "modulus_unit": modulus_unit,
        "modulus_kind": modulus_kind,
        "weight_basis": weight_basis,
        "equilibrium_source": equilibrium_source,
        "observed_window_s": [lo, hi],
        "modes_total": len(taus),
        "modes_nonzero": len(kept),
        "eta_head_pa_s": head,
        "eta_observed_pa_s": observed,
        "eta_tail_pa_s": tail,
        "extrapolated_fraction": extrapolated,
        "max_extrapolated_fraction": limit,
        "fraction_from_modes_beyond_window": beyond,
        "residual_modulus_fraction_at_t_last": residual,
        "loading_origin_modulus": g0,
        "caveats": caveats,
    }

