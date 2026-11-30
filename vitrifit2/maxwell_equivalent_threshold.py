"""CL-22: isolated Maxwell-equivalent (G * tau) viscosity-threshold temperature.

PROPOSAL / PROTOTYPE, new file only. Not wired into the API, UI, schema or M1.
No standards claim; the lab's own "Tv" convention is NOT selected here. Synthetic
data only.

Quantity. For a single exponential (Maxwell) relaxation, G(t) = G exp(-t/tau), the
characteristic viscosity is ``eta_M = G * tau`` (G in Pa). This module takes such
characteristic times at several temperatures, forms ``eta_M,i = G_i * tau_i``, fits
the Arrhenius line ``ln(eta_M) = a + b / T`` (T in kelvin) and reports the
temperature at which it reaches a caller-stated threshold.

It is a DIFFERENT quantity from the CL-19/CL-20 integral viscosity
``eta = integral G dt``. The two coincide only for one exponential mode whose
amplitude is the loading-origin modulus; for stretched or multimode relaxation
``G * tau`` is a characteristic-time proxy and is refused here: every temperature
must come from a source model declared exactly ``"Maxwell"`` (CX-23 finding F1).
Results are labelled ``maxwell_equivalent_characteristic_viscosity`` and never
reported as zero-shear or integral viscosity.

Refusals (no number): source model not ``Maxwell``; time unit not ``s``; modulus
unit/kind undeclared; non-positive or non-finite tau or modulus; fewer than three
distinct temperatures; non-increasing ``ln(eta_M)`` with 1/T; root outside the
measured window unless ``allow_extrapolation`` is True; threshold missing (no
default; 1e12 Pa s is a literature convention, not a standard).
"""
from __future__ import annotations

import math

from .integral_viscosity import (
    MODULUS_UNITS,
    QUANTITY,
    ViscosityError,
    _all_finite,
    _finite_result,
    _num,
    _unit,
    viscosity_threshold_temperature,
)

METHOD = "maxwell_equivalent_threshold_v1"
ALGORITHM_VERSION = "cl22-meq-2"
QUANTITY_LABEL = "maxwell_equivalent_characteristic_viscosity"
TENSILE_QUANTITY_LABEL = "maxwell_equivalent_tensile_type_characteristic_viscosity"
SOURCE_MODEL = "Maxwell"
# CL-22B (owner conventions, #6 7275269041)
MODULUS_SOURCES = {
    "loading_origin_amplitude": "loading-origin amplitude of the single Maxwell mode (e.g. CL-20 G0 = G_ref / F(t_ref))",
    "declared_storage_modulus_proxy": (
        "user-declared rubbery storage modulus used as the Maxwell amplitude (PROXY, not a measured G(0))"),
}
TENSILE_TO_SHEAR = {
    "isotropic_incompressible_E_over_3": "G = E / 3 (explicitly confirmed isotropic incompressible assumption)",
}


class MaxwellEquivalentError(ViscosityError):
    """Refusal with an explicit reason and a stable ``code``; no number is produced."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code


def _per_temperature(value, n: int, label: str):
    """Scalar -> n copies; a sequence must have n entries."""
    if isinstance(value, (list, tuple)):
        if len(value) != n:
            raise ViscosityError(f"{label} must be a scalar or have one entry per temperature")
        return list(value)
    return [value] * n


def maxwell_equivalent_threshold(temperatures_c, tau_s, *, moduli, modulus_unit: str, modulus_kind: str,
                                 modulus_source: str, tensile_to_shear, complete_relaxation_assumed,
                                 time_unit: str, source_model, threshold_pa_s, allow_extrapolation,
                                 glass_transition_c) -> dict:
    """Threshold temperature of the Arrhenius line through ``G_i * tau_i``.

    CL-22B (owner conventions): every keyword is required. ``complete_relaxation_assumed``
    must be ``True`` (the caller explicitly assumes a zero-plateau, fully relaxing
    single Maxwell mode). ``modulus_source`` names what ``moduli`` are
    (``loading_origin_amplitude`` or a labelled ``declared_storage_modulus_proxy``).
    ``tensile_to_shear`` is ``None`` or ``"isotropic_incompressible_E_over_3"`` (tensile
    only; a shear modulus is never converted again). ``glass_transition_c`` is a Tg in C
    or ``None`` (not declared). Refusals raise :class:`MaxwellEquivalentError` with a code.
    """
    try:
        return _threshold(temperatures_c, tau_s, moduli=moduli, modulus_unit=modulus_unit,
                          modulus_kind=modulus_kind, modulus_source=modulus_source,
                          tensile_to_shear=tensile_to_shear,
                          complete_relaxation_assumed=complete_relaxation_assumed, time_unit=time_unit,
                          source_model=source_model, threshold_pa_s=threshold_pa_s,
                          allow_extrapolation=allow_extrapolation, glass_transition_c=glass_transition_c)
    except MaxwellEquivalentError:
        raise
    except ViscosityError as exc:
        raise MaxwellEquivalentError("refused", str(exc)) from exc


def _threshold(temperatures_c, tau_s, *, moduli, modulus_unit, modulus_kind, modulus_source, tensile_to_shear,
               complete_relaxation_assumed, time_unit, source_model, threshold_pa_s, allow_extrapolation,
               glass_transition_c) -> dict:
    """Implementation; see :func:`maxwell_equivalent_threshold`.

    ``moduli`` is one modulus (same at every temperature, an explicit assumption
    echoed in the result) or one per temperature, in ``modulus_unit`` (Pa or MPa),
    of the declared ``modulus_kind`` (shear or tensile; echoed, never converted).
    ``source_model`` is ``"Maxwell"`` or a list of that, one per temperature.
    """
    factor = _unit(modulus_unit, modulus_kind)
    if complete_relaxation_assumed is not True:
        raise MaxwellEquivalentError(
            "complete_relaxation_not_assumed",
            "complete_relaxation_assumed must be True: G*tau is a viscosity only for a fully relaxing "
            "(zero-plateau) single Maxwell mode, and that is an explicit physical assumption")
    if not isinstance(modulus_source, str) or modulus_source not in MODULUS_SOURCES:
        raise MaxwellEquivalentError("invalid_modulus_source", f"modulus_source must be one of {sorted(MODULUS_SOURCES)}")
    if tensile_to_shear is not None:
        if not isinstance(tensile_to_shear, str) or tensile_to_shear not in TENSILE_TO_SHEAR:
            raise MaxwellEquivalentError("invalid_conversion",
                                         f"tensile_to_shear must be None or one of {sorted(TENSILE_TO_SHEAR)}")
        if modulus_kind != "tensile":
            raise MaxwellEquivalentError(
                "double_conversion", "tensile_to_shear applies only to a tensile modulus; a shear modulus is never converted")
    if not isinstance(allow_extrapolation, bool):
        raise MaxwellEquivalentError("invalid_flag", "allow_extrapolation must be a bool (explicit, no default)")
    tg = None if glass_transition_c is None else _num(glass_transition_c, "glass_transition_c")
    effective_kind = "shear" if tensile_to_shear else modulus_kind
    divisor = 3.0 if tensile_to_shear else 1.0
    if not isinstance(time_unit, str) or time_unit != "s":
        raise ViscosityError("time_unit must be 's' (explicit; no implicit conversion)")
    if (not isinstance(temperatures_c, (list, tuple)) or not isinstance(tau_s, (list, tuple))
            or len(temperatures_c) != len(tau_s) or not 3 <= len(tau_s) <= 64):
        raise ViscosityError("temperatures and tau need the same length (3..64), as list or tuple")
    n = len(tau_s)
    models = _per_temperature(source_model, n, "source_model")
    for i, m in enumerate(models):
        if not isinstance(m, str) or m != SOURCE_MODEL:
            raise ViscosityError(
                f"source_model[{i}] must be exactly 'Maxwell': G*tau is a Maxwell characteristic viscosity only "
                "for a single exponential decay; use the integral viscosity (CL-19/CL-20) for stretched or multimode fits")
    g_list = _per_temperature(moduli, n, "moduli")
    taus = [_num(v, f"tau_s[{i}]", positive=True) for i, v in enumerate(tau_s)]
    gs = [_finite_result(_num(v, f"moduli[{i}]", positive=True) * factor / divisor) for i, v in enumerate(g_list)]
    etas = [_finite_result(g * t) for g, t in zip(gs, taus)]
    res = viscosity_threshold_temperature(
        list(temperatures_c), etas, quantity=QUANTITY[effective_kind], threshold_pa_s=threshold_pa_s,
        allow_extrapolation=allow_extrapolation)
    out = dict(res)
    lo_c, hi_c = res["window_c"]
    tv_c = res["threshold_temperature_c"]
    distance = max(0.0, lo_c - tv_c, tv_c - hi_c)
    warnings = []
    if res["extrapolated"]:
        warnings.append(f"threshold temperature lies {distance:.3g} C outside the measured window (extrapolated)")
    if tg is not None and tv_c < tg:
        warnings.append("threshold temperature is below the declared Tg: a mathematical root only")
    if modulus_source == "declared_storage_modulus_proxy":
        warnings.append("Maxwell amplitude is a declared storage-modulus proxy, not a measured G(0)")
    if tensile_to_shear:
        warnings.append("shear modulus obtained as E/3 under an explicitly confirmed isotropic incompressible assumption")
    out.update({
        "method": METHOD,
        "algorithm_version": ALGORITHM_VERSION,
        "quantity": QUANTITY_LABEL if effective_kind == "shear" else TENSILE_QUANTITY_LABEL,
        "source_model": SOURCE_MODEL,
        "complete_relaxation_assumed": True,
        "modulus_basis": {
            "source": modulus_source,
            "source_description": MODULUS_SOURCES[modulus_source],
            "declared_kind": modulus_kind,
            "tensile_to_shear": tensile_to_shear,
            "conversion_description": TENSILE_TO_SHEAR[tensile_to_shear] if tensile_to_shear else None,
            "effective_kind": effective_kind,
        },
        "distance_outside_window_c": distance,
        "glass_transition_c": tg,
        "tg_check": "not_declared" if tg is None else ("below_tg" if tv_c < tg else "at_or_above_tg"),
        "warnings": warnings,
        "modulus_kind": modulus_kind,
        "modulus_unit": modulus_unit,
        "modulus_assumption": "same modulus at every temperature" if not isinstance(moduli, (list, tuple))
        else "one modulus per temperature",
        "per_temperature": [{"temperature_c": float(t), "tau_s": tau, "modulus_pa": g, "eta_pa_s": e,
                             "log10_tau_target_s": math.log10(res["threshold_pa_s"] / g)}
                            for t, tau, g, e in zip(temperatures_c, taus, gs, etas)],
        "caveats": [
            "G*tau is the Maxwell characteristic viscosity of a single exponential mode; it is not the integral viscosity "
            "and is not interchangeable with it, and no equality of the two is implied.",
            "Operational temperature at which the fitted Arrhenius line reaches the stated value; not a measured transition.",
            "The threshold value is a convention chosen by the caller; no uncertainty interval is claimed.",
            "No automatic shear/tensile conversion; E/3 only when explicitly requested, and the result is labelled.",
            "A constant modulus across temperatures is an assumption unless one modulus per temperature is supplied.",
        ],
    })
    return _all_finite(out)
