"""CL-19: isolated integral-viscosity core for relaxation moduli.

PROPOSAL / PROTOTYPE, new file only. Not wired into the API, UI, schema or M1.
No standards claim and no choice of which viscosity defines a lab's "Tv"
(owner decision). Synthetic data only.

Definition. For a liquid-like relaxation modulus G(t) with G(infinity) = 0 the
zero-shear viscosity is the time integral

    eta = integral_0^infinity G(t) dt

Closed forms used here (mathematical identities, no fitting):

* Maxwell mode G0 exp(-t/tau):                       eta = G0 tau
* Sum of Maxwell modes:                              eta = sum_i G_i tau_i
* Stretched exponential G0 exp(-(t/tau)^beta):       eta = G0 tau Gamma(1 + 1/beta)
  (equivalently G0 <tau>, the mean relaxation time <tau> = tau Gamma(1/beta)/beta)

A finite plateau G(infinity) > 0 (solid-like) makes the integral infinite and
is refused. Shear vs tensile modulus are never converted silently: the caller
declares which modulus is passed and the result echoes it; Poisson-ratio or
E = 3G conversion is NOT done here.

``viscosity_threshold_temperature`` finds the temperature where an Arrhenius
line of ln(eta) versus 1/T reaches a stated viscosity (default 1e12 Pa s is a
literature convention, not a standard, and is a required explicit argument).
"""
from __future__ import annotations

import math
from numbers import Real

METHOD = "integral_viscosity_v1"
ALGORITHM_VERSION = "cl19-visc-1"
MODULUS_UNITS = {"Pa": 1.0, "MPa": 1.0e6}
MODULUS_KINDS = ("shear", "tensile")
QUANTITY = {"shear": "zero_shear_viscosity", "tensile": "tensile_type_integral_viscosity"}
MAX_COMPONENTS = 64
MAX_POINTS = 200_000
BETA_MAX = 2.0
GAS_CONSTANT_J_MOL_K = 8.314462618
KELVIN_OFFSET = 273.15


class ViscosityError(ValueError):
    """Refusal with an explicit reason; no number is produced."""


def _num(value, label: str, *, positive=False, nonnegative=False) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ViscosityError(f"{label} must be a real number (not bool/str)")
    try:
        v = float(value)
    except (OverflowError, ValueError, TypeError, ZeroDivisionError) as exc:
        raise ViscosityError(f"{label} is outside the representable float range") from exc
    if v == 0.0 and value != 0:
        raise ViscosityError(f"{label} is non-zero but underflows to 0.0 as a float; refused, not treated as zero")
    if not math.isfinite(v):
        raise ViscosityError(f"{label} must be finite")
    if positive and v <= 0:
        raise ViscosityError(f"{label} must be > 0")
    if nonnegative and v < 0:
        raise ViscosityError(f"{label} must be >= 0")
    return v


def _fsum(values) -> float:
    """math.fsum with overflow / inf-minus-inf turned into a typed refusal."""
    try:
        total = math.fsum(values)
    except (OverflowError, ValueError) as exc:
        raise ViscosityError("accumulation overflows the representable float range") from exc
    if not math.isfinite(total):
        raise ViscosityError("accumulation is not finite")
    return total


def _unit(modulus_unit, modulus_kind) -> float:
    if not isinstance(modulus_unit, str) or modulus_unit not in MODULUS_UNITS:
        raise ViscosityError("modulus_unit must be 'Pa' or 'MPa' (explicit, no default)")
    if not isinstance(modulus_kind, str) or modulus_kind not in MODULUS_KINDS:
        raise ViscosityError("modulus_kind must be 'shear' or 'tensile' (explicit, no default)")
    return MODULUS_UNITS[modulus_unit]


def _all_finite(result: dict) -> dict:
    """Every numeric scalar in the result must be finite (strict-JSON safe)."""
    def walk(v):
        if isinstance(v, float) and not math.isfinite(v):
            raise ViscosityError("a computed result is not finite")
        if isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, (list, tuple)):
            for x in v:
                walk(x)
    walk(result)
    return result


def _finite_result(value: float) -> float:
    if not math.isfinite(value) or value <= 0:
        raise ViscosityError("computed viscosity is outside the representable positive range")
    return value


def _component_eta_pa_s(c: dict, unit_factor: float, index: int) -> float:
    if not isinstance(c, dict):
        raise ViscosityError(f"component {index}: must be a dict")
    kind = c.get("kind")
    if kind == "maxwell":
        allowed = {"kind", "g", "tau_s"}
    elif kind == "kww":
        allowed = {"kind", "g", "tau_s", "beta"}
    else:
        raise ViscosityError(f"component {index}: kind must be 'maxwell' or 'kww'")
    if set(c) != allowed:
        raise ViscosityError(f"component {index}: fields must be exactly {sorted(allowed)}")
    g = _finite_result(_num(c["g"], f"component {index} g", positive=True) * unit_factor)
    tau = _num(c["tau_s"], f"component {index} tau_s", positive=True)
    if kind == "maxwell":
        return _finite_result(g * tau)
    beta = _num(c["beta"], f"component {index} beta", positive=True)
    if beta > BETA_MAX:
        raise ViscosityError(f"component {index}: beta must be in (0, {BETA_MAX}]")
    try:
        gamma = math.gamma(1.0 + 1.0 / beta)
    except OverflowError as exc:
        raise ViscosityError(f"component {index}: Gamma(1 + 1/beta) overflows") from exc
    return _finite_result(g * tau * gamma)


def integral_viscosity(components, *, modulus_unit: str, modulus_kind: str,
                       plateau_modulus, plateau_evidence: str) -> dict:
    """eta = sum of component integrals, in Pa s.

    ``components``: list of ``{"kind": "maxwell", "g", "tau_s"}`` or
    ``{"kind": "kww", "g", "tau_s", "beta"}`` (g in ``modulus_unit``, tau in s).
    ``plateau_modulus`` and ``plateau_evidence`` are REQUIRED (no default): the
    modulus must be exactly 0 (liquid-like) and the evidence a non-empty text
    saying where that comes from (for example the fit that returned it); a
    missing plateau is never assumed to be zero. A shear modulus gives the
    quantity ``zero_shear_viscosity``; a tensile modulus gives the DIFFERENT
    quantity ``tensile_type_integral_viscosity`` and is never called shear.
    """
    factor = _unit(modulus_unit, modulus_kind)
    if not isinstance(plateau_evidence, str) or not plateau_evidence.strip() or len(plateau_evidence) > 200:
        raise ViscosityError("plateau_evidence is required: 1-200 characters naming the source of the zero plateau")
    if isinstance(plateau_modulus, bool) or not isinstance(plateau_modulus, Real):
        raise ViscosityError("plateau_modulus must be a real number (not bool/str)")
    if plateau_modulus != 0:                  # exact comparison BEFORE any float conversion
        if plateau_modulus < 0:
            raise ViscosityError("plateau_modulus must be >= 0")
        raise ViscosityError("finite plateau modulus: the integral diverges (solid-like), no viscosity")
    if not isinstance(components, (list, tuple)) or not 1 <= len(components) <= MAX_COMPONENTS:
        raise ViscosityError(f"components must be a list of 1..{MAX_COMPONENTS} entries")
    parts = [_component_eta_pa_s(c, factor, i) for i, c in enumerate(components)]
    eta = _finite_result(_fsum(parts))
    return _all_finite({
        "method": METHOD,
        "algorithm_version": ALGORITHM_VERSION,
        "quantity": QUANTITY[modulus_kind],
        "plateau_modulus": 0.0,
        "plateau_evidence": plateau_evidence.strip(),
        "viscosity_pa_s": eta,
        "component_viscosity_pa_s": parts,
        "modulus_unit": modulus_unit,
        "modulus_kind": modulus_kind,
        "caveats": [
            "eta = integral of G(t) dt from 0 to infinity for the stated model; it is not a measured viscosity.",
            "Shear and tensile moduli are not converted here; a tensile-modulus eta is a tensile-type quantity.",
            "Model-derived: the value is only as good as the fit that produced the components.",
        ],
    })


def observed_window_integral(t_s, g, *, modulus_unit: str, modulus_kind: str) -> dict:
    """Trapezoid integral of the OBSERVED G(t) over its own time window.

    Descriptive only. It is **not** a bound on eta: the trapezoid rule
    over-estimates a convex decay, and [0, t_first] and [t_last, infinity) are
    unobserved. ``last_over_first`` shows how much decay the window contains.
    """
    factor = _unit(modulus_unit, modulus_kind)
    if (not hasattr(t_s, "__len__") or not hasattr(g, "__len__") or isinstance(t_s, (str, bytes))
            or isinstance(g, (str, bytes)) or len(t_s) != len(g) or not 3 <= len(t_s) <= MAX_POINTS):
        raise ViscosityError(f"t_s and g need the same length (3..{MAX_POINTS})")
    t = [_num(v, f"t_s[{i}]", nonnegative=True) for i, v in enumerate(t_s)]
    y = [_num(v, f"g[{i}]") * factor for i, v in enumerate(g)]
    if any(b <= a for a, b in zip(t, t[1:])):
        raise ViscosityError("time must be strictly increasing")
    area = _fsum((y[i] + y[i + 1]) * (t[i + 1] - t[i]) / 2.0 for i in range(len(t) - 1))
    warnings = []
    ratio = None
    if y[0] <= 0:
        warnings.append("last_over_first is null: the first observed modulus is not positive")
    else:
        ratio = y[-1] / y[0]
        if not math.isfinite(ratio):
            ratio = None
            warnings.append("last_over_first is null: the ratio overflows the float range")
    return _all_finite({
        "method": "observed_window_trapezoid_v1",
        "algorithm_version": ALGORITHM_VERSION,
        "window_integral_pa_s": area,
        "window_start_s": t[0], "window_end_s": t[-1],
        "last_over_first": ratio,
        "warnings": warnings,
        "quantity": "observed_window_integral_" + modulus_kind,
        "has_negative_modulus": any(v < 0 for v in y),
        "modulus_unit": modulus_unit, "modulus_kind": modulus_kind,
        "caveats": [
            "Not a bound and not eta: head [0, window start] and tail [window end, infinity) are unobserved.",
            "Trapezoid rule on the raw grid: no smoothing, interpolation or tail extrapolation.",
        ],
    })


def viscosity_threshold_temperature(temperatures_c, viscosities, *, quantity: str,
                                    threshold_pa_s: float, allow_extrapolation: bool = False) -> dict:
    """Temperature where the Arrhenius line ln(eta) = a + b/T reaches ``threshold_pa_s``.

    ``viscosities`` are plain numbers (Pa s) or result dicts of
    :func:`integral_viscosity`. ``quantity`` is REQUIRED and must be one of
    ``zero_shear_viscosity`` / ``tensile_type_integral_viscosity``; every dict
    input must carry exactly that quantity, so a tensile-type integral cannot
    be fed in as a shear viscosity (no automatic E = 3G). Plain numbers are the
    caller's explicit assertion of that quantity.

    Ordinary least squares of ln(eta) on 1/T (T in kelvin) over >= 3 distinct
    temperatures (replicates must be averaged explicitly beforehand; duplicate
    temperatures refuse). The slope must be positive. A root outside the
    measured window is refused unless ``allow_extrapolation`` is True; a root
    within 1e-9 of the window width (in 1/T) of an endpoint counts as that
    endpoint, which absorbs floating-point rounding only.
    """
    if quantity not in QUANTITY.values():
        raise ViscosityError("quantity must be 'zero_shear_viscosity' or 'tensile_type_integral_viscosity'")
    thr = _num(threshold_pa_s, "threshold_pa_s", positive=True)
    if not isinstance(allow_extrapolation, bool):
        raise ViscosityError("allow_extrapolation must be a bool")
    if (not hasattr(temperatures_c, "__len__") or not hasattr(viscosities, "__len__")
            or isinstance(temperatures_c, (str, bytes)) or isinstance(viscosities, (str, bytes))
            or len(temperatures_c) != len(viscosities) or not 3 <= len(temperatures_c) <= MAX_COMPONENTS):
        raise ViscosityError(f"need the same number (3..{MAX_COMPONENTS}) of temperatures and viscosities")
    etas = []
    for i, v in enumerate(viscosities):
        if isinstance(v, dict):
            if v.get("quantity") != quantity:
                raise ViscosityError(f"viscosity[{i}] is {v.get('quantity')!r}, not {quantity!r}: "
                                     "kinds are never mixed or converted")
            v = v.get("viscosity_pa_s")
        etas.append(_num(v, f"viscosity[{i}]", positive=True))
    tk = [_num(v, f"temperature[{i}]") + KELVIN_OFFSET for i, v in enumerate(temperatures_c)]
    if any(v <= 0 for v in tk):
        raise ViscosityError("temperature at or below absolute zero")
    if len(set(tk)) != len(tk):
        raise ViscosityError("temperatures must be distinct (average replicates first, explicitly)")
    ln_eta = [math.log(v) for v in etas]
    x = [1.0 / v for v in tk]
    n = len(x)
    mx, my = _fsum(x) / n, _fsum(ln_eta) / n
    sxx = _fsum((a - mx) ** 2 for a in x)
    if sxx == 0:
        raise ViscosityError("inverse temperatures are degenerate")
    b = _fsum((a - mx) * (c - my) for a, c in zip(x, ln_eta)) / sxx
    if not b > 0:
        raise ViscosityError("ln(eta) does not increase with 1/T; not an Arrhenius-type viscosity")
    a_int = my - b * mx
    ss_tot = _fsum((c - my) ** 2 for c in ln_eta)
    ss_res = _fsum((c - (a_int + b * a)) ** 2 for a, c in zip(x, ln_eta))
    r2 = 1.0 if ss_tot == 0 else 1.0 - ss_res / ss_tot
    root_x = mx + (math.log(thr) - my) / b                       # centred root: no large cancellation
    if not root_x > 0:
        raise ViscosityError("threshold lies beyond the line's 1/T = 0 asymptote")
    xmin, xmax = min(x), max(x)
    tol = 1e-9 * (xmax - xmin)
    strictly_inside = xmin <= root_x <= xmax
    inside = xmin - tol <= root_x <= xmax + tol
    if not inside and not allow_extrapolation:
        raise ViscosityError("threshold temperature is outside the measured window; extrapolation not enabled")
    tv_k = 1.0 / root_x
    return _all_finite({
        "method": "arrhenius_viscosity_threshold_v1",
        "algorithm_version": ALGORITHM_VERSION,
        "quantity": quantity,
        "threshold_temperature_k": tv_k,
        "threshold_temperature_c": tv_k - KELVIN_OFFSET,
        "threshold_pa_s": thr,
        "activation_energy_kj_mol": b * GAS_CONSTANT_J_MOL_K / 1000.0,
        "intercept_ln_pa_s": a_int, "slope_k": b, "r_squared": r2, "n_points": n,
        "extrapolated": not inside,
        "endpoint_within_rounding": inside and not strictly_inside,
        "window_c": [1.0 / xmax - KELVIN_OFFSET, 1.0 / xmin - KELVIN_OFFSET],
        "caveats": [
            "Operational temperature at which the fitted line reaches the stated viscosity; not a measured transition.",
            "The threshold value is a convention chosen by the caller; no uncertainty interval is claimed.",
            "Which viscosity defines Tv for the lab is an open owner decision; this is not promoted to Tv.",
        ],
    })
