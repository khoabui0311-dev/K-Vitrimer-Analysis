"""CL-20: isolated generalized-Maxwell core with loading-origin amplitudes.

PROPOSAL / PROTOTYPE, new file only. Not wired into the API, UI, schema or M1.
No standards claim, no choice of which viscosity defines a lab's "Tv", no
shear/tensile conversion. Synthetic data only.

Why this exists. A saved ``can_relax`` fit is a *normalized, conditional*
shape: ``conditional_relaxation`` predicts ``G(t)/G(t_ref)`` from loading-origin
decays ``F(t) = sum_i a_i exp(-(t/tau_i)^beta_i)`` with ``sum_i a_i = 1``. The
measured modulus at the reference time, ``G_ref``, is therefore

    G_ref = G0 * F(t_ref)        =>        G0 = G_ref / F(t_ref)

and the loading-origin component amplitudes are ``G_i = G0 * a_i``. Using
``G_ref`` itself as ``G0`` when ``t_ref > 0`` under-states every component by
the factor ``F(t_ref)``. This module recovers ``G0`` and the components, and
hands them to CL-19 ``integral_viscosity``.

Supported forms (exactly the four ``can_relax`` forms, parameters positional as
in ``can_relax.core.models``):

* ``Maxwell``              (tau)                       a = 1, beta = 1
* ``Single_KWW``           (tau, beta)                 a = 1
* ``Dual_KWW``             (A, tau1, beta1, tau2, beta2)   a = (A, 1 - A)
* ``Two-Maxwell (Prony)``  (fraction, tau_fast, tau_slow)  a = (f, 1 - f), beta = 1

Every supported form decays to zero (G(infinity) = 0 by construction). That is a
property of the *model form*, not evidence about the data: a real sample with a
plateau is not liquid-like because a zero-plateau form was fitted to it. The
result says so. The plateau evidence passed to ``integral_viscosity`` is
generated here from the model name, never accepted as caller text.

Refusals (no number): ``t_ref < 0``; non-positive or non-finite ``G_ref``;
time unit other than seconds (no implicit conversion); unknown model or wrong
parameter count; ``beta`` outside (0, 2]; weight outside [0, 1]; ``F(t_ref)``
below the caller's explicit ``min_reference_shape`` (required, no default: how
far a reference may sit in the decay before back-extrapolation is refused is a
policy choice); component amplitudes that overflow or underflow; a rebuilt
``G(t_ref)`` that disagrees with ``G_ref``.
"""
from __future__ import annotations

import math

from .integral_viscosity import ViscosityError, _num, _unit, integral_viscosity

METHOD = "generalized_maxwell_loading_origin_v1"
ALGORITHM_VERSION = "cl20-gmax-1"
PRONY = "Two-Maxwell (Prony)"
MODEL_PARAMS = {
    "Maxwell": ("tau",),
    "Single_KWW": ("tau", "beta"),
    "Dual_KWW": ("A", "tau1", "beta1", "tau2", "beta2"),
    PRONY: ("fraction", "tau_fast", "tau_slow"),
}
BETA_MAX = 2.0
RECONSTRUCTION_RTOL = 1e-9


class MaxwellFitError(ViscosityError):
    """Refusal with an explicit reason; no number is produced."""


def _weight(value, label: str) -> float:
    w = _num(value, label, nonnegative=True)
    if w > 1.0:
        raise MaxwellFitError(f"{label} must be in [0, 1]")
    return w


def _beta(value, label: str) -> float:
    b = _num(value, label, positive=True)
    if b > BETA_MAX:
        raise MaxwellFitError(f"{label} must be in (0, {BETA_MAX}]")
    return b


def _shape(model: str, params) -> list[tuple[float, float, float]]:
    """Normalized components ``[(a_i, tau_i, beta_i), ...]`` with ``sum a_i == 1``.

    Components whose weight is exactly 0 are dropped after every parameter has
    been validated, so a malformed unused parameter is still refused.
    """
    if not isinstance(model, str) or model not in MODEL_PARAMS:
        raise MaxwellFitError(f"model must be one of {sorted(MODEL_PARAMS)}")
    names = MODEL_PARAMS[model]
    if (not isinstance(params, (list, tuple)) or len(params) != len(names)):
        raise MaxwellFitError(f"{model}: parameters must be a list/tuple of {len(names)}: {', '.join(names)}")
    p = {n: v for n, v in zip(names, params)}
    if model == "Maxwell":
        comps = [(1.0, _num(p["tau"], "tau", positive=True), 1.0)]
    elif model == "Single_KWW":
        comps = [(1.0, _num(p["tau"], "tau", positive=True), _beta(p["beta"], "beta"))]
    elif model == "Dual_KWW":
        a = _weight(p["A"], "A")
        comps = [(a, _num(p["tau1"], "tau1", positive=True), _beta(p["beta1"], "beta1")),
                 (1.0 - a, _num(p["tau2"], "tau2", positive=True), _beta(p["beta2"], "beta2"))]
    else:
        f = _weight(p["fraction"], "fraction")
        comps = [(f, _num(p["tau_fast"], "tau_fast", positive=True), 1.0),
                 (1.0 - f, _num(p["tau_slow"], "tau_slow", positive=True), 1.0)]
    comps = [c for c in comps if c[0] > 0.0]
    if not comps:                                   # pragma: no cover - weights sum to 1
        raise MaxwellFitError("no component with positive weight")
    return comps


def _decay(t: float, tau: float, beta: float) -> float:
    """exp(-(t/tau)^beta); an overflowing exponent means the term is 0."""
    try:
        x = (t / tau) ** beta
    except OverflowError:
        return 0.0
    return math.exp(-x) if math.isfinite(x) else 0.0


def _shape_at(comps, t: float) -> float:
    return math.fsum(a * _decay(t, tau, beta) for a, tau, beta in comps)


def loading_origin_components(model: str, params, *, reference_time_s, reference_modulus,
                              modulus_unit: str, modulus_kind: str, time_unit: str,
                              min_reference_shape) -> dict:
    """Recover ``G0 = G_ref / F(t_ref)`` and the loading-origin components.

    ``reference_modulus`` is the modulus measured at ``reference_time_s`` in
    ``modulus_unit`` (``Pa`` or ``MPa``); ``modulus_kind`` is the declared
    ``shear`` or ``tensile`` (echoed, never converted). ``time_unit`` must be
    ``"s"``. ``min_reference_shape`` in (0, 1] is the smallest accepted
    ``F(t_ref)``; there is no default.
    """
    if not isinstance(time_unit, str) or time_unit != "s":
        raise MaxwellFitError("time_unit must be 's' (explicit; no implicit conversion)")
    # unit / kind validation shared with CL-19 (typed refusal, explicit, no default)
    _unit(modulus_unit, modulus_kind)
    comps = _shape(model, params)
    t_ref = _num(reference_time_s, "reference_time_s", nonnegative=True)
    g_ref = _num(reference_modulus, "reference_modulus", positive=True)
    floor = _num(min_reference_shape, "min_reference_shape", positive=True)
    if floor > 1.0:
        raise MaxwellFitError("min_reference_shape must be in (0, 1]")
    f_ref = _shape_at(comps, t_ref)
    if not math.isfinite(f_ref) or f_ref <= 0.0:
        raise MaxwellFitError("normalized shape at the reference time underflows to 0: no loading-origin amplitude")
    if f_ref > 1.0 + 1e-12:                          # pragma: no cover - sum a_i = 1, exp <= 1
        raise MaxwellFitError("normalized shape exceeds 1: inconsistent parameters")
    f_ref = min(f_ref, 1.0)
    if f_ref < floor:
        raise MaxwellFitError(
            f"reference sits too deep in the decay: F(t_ref) = {f_ref:.6g} < min_reference_shape = {floor:.6g}; "
            "back-extrapolation to the loading origin is refused")
    g0 = g_ref / f_ref
    if not math.isfinite(g0) or g0 <= 0.0:
        raise MaxwellFitError("loading-origin modulus is outside the representable range")
    out_components, weights = [], []
    for a, tau, beta in comps:
        g_i = g0 * a
        if not math.isfinite(g_i) or g_i <= 0.0:
            raise MaxwellFitError("a component amplitude overflows or underflows the representable range")
        if model in ("Maxwell", PRONY):
            out_components.append({"kind": "maxwell", "g": g_i, "tau_s": tau})
        else:
            out_components.append({"kind": "kww", "g": g_i, "tau_s": tau, "beta": beta})
        weights.append(a)
    rebuilt = math.fsum(c["g"] * _decay(t_ref, c["tau_s"], c.get("beta", 1.0)) for c in out_components)
    if not math.isclose(rebuilt, g_ref, rel_tol=RECONSTRUCTION_RTOL, abs_tol=0.0):
        raise MaxwellFitError("rebuilt G(t_ref) does not reproduce the reference modulus")
    return {
        "method": METHOD,
        "algorithm_version": ALGORITHM_VERSION,
        "model": model,
        "time_unit": "s",
        "reference": {"time_s": t_ref, "modulus": g_ref, "modulus_unit": modulus_unit, "modulus_kind": modulus_kind},
        "shape_at_reference": f_ref,
        "min_reference_shape": floor,
        "amplification_over_reference": g0 / g_ref,
        "loading_origin_modulus": g0,
        "weights": weights,
        "components": out_components,
        "plateau_modulus": 0.0,
        "plateau_evidence": f"model form {model} decays to zero by construction (not evidence about the data)",
        "caveats": [
            "G0 = G_ref / F(t_ref) assumes the fitted shape holds back to the loading origin; the data before t_ref are not observed here.",
            "The zero plateau is a property of the fitted model form, not a measurement; a solid-like sample is not made liquid-like by this fit.",
            "Shear and tensile moduli are not converted; the declared kind is echoed.",
        ],
    }


def relaxation_modulus(fit: dict, t_s) -> float:
    """G(t) in the fit's modulus unit from a :func:`loading_origin_components` result (descriptive)."""
    if not isinstance(fit, dict) or fit.get("method") != METHOD:
        raise MaxwellFitError("not a generalized-Maxwell result of this module")
    t = _num(t_s, "t_s", nonnegative=True)
    return math.fsum(c["g"] * _decay(t, c["tau_s"], c.get("beta", 1.0)) for c in fit["components"])


def viscosity_from_fit(model: str, params, *, reference_time_s, reference_modulus, modulus_unit: str,
                       modulus_kind: str, time_unit: str, min_reference_shape) -> dict:
    """Loading-origin components then CL-19 integral viscosity, in one call.

    The plateau modulus (exactly 0) and its evidence text are generated from the
    model form here; the caller cannot supply them.
    """
    fit = loading_origin_components(
        model, params, reference_time_s=reference_time_s, reference_modulus=reference_modulus,
        modulus_unit=modulus_unit, modulus_kind=modulus_kind, time_unit=time_unit,
        min_reference_shape=min_reference_shape)
    visc = integral_viscosity(fit["components"], modulus_unit=modulus_unit, modulus_kind=modulus_kind,
                              plateau_modulus=0, plateau_evidence=fit["plateau_evidence"])
    return {"fit": fit, "viscosity": visc}
