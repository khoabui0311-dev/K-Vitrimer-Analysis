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
ALGORITHM_VERSION = "cl22-meq-1"
QUANTITY_LABEL = "maxwell_equivalent_characteristic_viscosity"
SOURCE_MODEL = "Maxwell"


def _per_temperature(value, n: int, label: str):
    """Scalar -> n copies; a sequence must have n entries."""
    if isinstance(value, (list, tuple)):
        if len(value) != n:
            raise ViscosityError(f"{label} must be a scalar or have one entry per temperature")
        return list(value)
    return [value] * n


def maxwell_equivalent_threshold(temperatures_c, tau_s, *, moduli, modulus_unit: str, modulus_kind: str,
                                 time_unit: str, source_model, threshold_pa_s,
                                 allow_extrapolation: bool = False) -> dict:
    """Threshold temperature of the Arrhenius line through ``G_i * tau_i``.

    ``moduli`` is one modulus (same at every temperature, an explicit assumption
    echoed in the result) or one per temperature, in ``modulus_unit`` (Pa or MPa),
    of the declared ``modulus_kind`` (shear or tensile; echoed, never converted).
    ``source_model`` is ``"Maxwell"`` or a list of that, one per temperature.
    """
    factor = _unit(modulus_unit, modulus_kind)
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
    gs = [_finite_result(_num(v, f"moduli[{i}]", positive=True) * factor) for i, v in enumerate(g_list)]
    etas = [_finite_result(g * t) for g, t in zip(gs, taus)]
    res = viscosity_threshold_temperature(
        list(temperatures_c), etas, quantity=QUANTITY[modulus_kind], threshold_pa_s=threshold_pa_s,
        allow_extrapolation=allow_extrapolation)
    out = dict(res)
    out.update({
        "method": METHOD,
        "algorithm_version": ALGORITHM_VERSION,
        "quantity": QUANTITY_LABEL,
        "source_model": SOURCE_MODEL,
        "modulus_kind": modulus_kind,
        "modulus_unit": modulus_unit,
        "modulus_assumption": "same modulus at every temperature" if not isinstance(moduli, (list, tuple))
        else "one modulus per temperature",
        "per_temperature": [{"temperature_c": float(t), "tau_s": tau, "modulus_pa": g, "eta_pa_s": e}
                            for t, tau, g, e in zip(temperatures_c, taus, gs, etas)],
        "caveats": [
            "G*tau is the Maxwell characteristic viscosity of a single exponential mode; it is not the integral viscosity "
            "and is not interchangeable with it, and no equality of the two is implied.",
            "Operational temperature at which the fitted Arrhenius line reaches the stated value; not a measured transition.",
            "The threshold value is a convention chosen by the caller; no uncertainty interval is claimed.",
            "Shear and tensile moduli are not converted; the declared kind is echoed.",
            "A constant modulus across temperatures is an assumption unless one modulus per temperature is supplied.",
        ],
    })
    return _all_finite(out)
