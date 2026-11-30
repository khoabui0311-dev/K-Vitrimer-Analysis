"""CL-25: isolated integral-viscosity threshold series from per-temperature saved fits.

PROPOSAL / PROTOTYPE, new file only. Not wired into the API, UI, schema or M1.
No standards claim, no choice of which viscosity defines a lab's "Tv", no
shear/tensile conversion. Synthetic data only.

Pipeline, one row per temperature:

    saved fit (model, params, t_ref, G_ref)
        -> CL-20 loading_origin_components / viscosity_from_fit   (G0 = G_ref / F(t_ref))
        -> CL-19 integral_viscosity                                 (eta = integral G dt)
    all rows
        -> CL-19 viscosity_threshold_temperature                    (Arrhenius ln eta vs 1/T)

This is the INTEGRAL threshold analysis. It is deliberately separate from the
Maxwell-equivalent G*tau analysis (CL-22): the two agree only for a single
exponential at the loading-origin modulus and are never presented as equal.

Rules:

* Each row is a dict with exactly the keys ``temperature_c``, ``model``,
  ``params``, ``reference_time_s``, ``reference_modulus``. Viscosities are
  always rebuilt here; caller-supplied eta values or result dicts are not accepted.
* One modulus unit, modulus kind, time unit and ``min_reference_shape`` for the
  whole series (explicit, no default). Shear gives ``zero_shear_viscosity``;
  tensile gives ``tensile_type_integral_viscosity``; never converted.
* ``allow_mixed_models`` is required (no default). Switching model form between
  temperatures changes the definition of tau and can create an artificial
  break in ln(eta) vs 1/T, so it must be an explicit choice; mixed series are
  flagged even when allowed.
* ``threshold_pa_s`` is required (1e12 Pa s is only a literature convention).
  Extrapolation beyond the measured window is opt-in and flagged (CL-19 rule).
* CL-25B (owner conventions, #6 7275269041): explicit ``modulus_source`` (relaxation-fit
  reference or a labelled storage-modulus PROXY at the loading origin), explicit opt-in
  ``tensile_to_shear`` (E/3, isotropic incompressible, tensile only, never applied twice),
  declared Tg (or explicit None) with a below-Tg warning, distance outside the window.
* Per-row ln residuals to the fitted Arrhenius line are reported so curvature
  (non-Arrhenius behaviour) is visible; no WLF/VFT alternative is fitted.
"""
from __future__ import annotations

import math

from .generalized_maxwell import MODEL_PARAMS, MaxwellFitError, viscosity_from_fit
from .integral_viscosity import (
    KELVIN_OFFSET,
    MAX_COMPONENTS,
    QUANTITY,
    ViscosityError,
    _fsum,
    _num,
    _unit,
    viscosity_threshold_temperature,
)

METHOD = "integral_viscosity_threshold_series_v1"
ALGORITHM_VERSION = "cl25-series-2"
MODULUS_SOURCES = {
    "relaxation_fit_reference": "relaxation modulus G_ref at t_ref; loading-origin G0 = G_ref / F(t_ref) (CL-20)",
    "declared_storage_modulus_proxy": (
        "user-declared rubbery storage modulus used as the loading-origin amplitude (PROXY, not a "
        "measured G(0); t_ref = 0, no back-extrapolation)"),
}
TENSILE_TO_SHEAR = {
    "isotropic_incompressible_E_over_3": "G = E / 3 (explicitly confirmed isotropic incompressible assumption)",
}
ROW_KEYS = frozenset({"temperature_c", "model", "params", "reference_time_s", "reference_modulus"})
MIN_ROWS = 3


class ThresholdSeriesError(ViscosityError):
    """Refusal with an explicit reason and a stable ``code``; no number is produced."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code


def integral_threshold_from_fits(rows, *, modulus_unit: str, modulus_kind: str, modulus_source: str,
                                 tensile_to_shear, time_unit: str, min_reference_shape, threshold_pa_s,
                                 allow_mixed_models, allow_extrapolation, glass_transition_c) -> dict:
    """Integral-viscosity threshold temperature from per-temperature saved fits.

    Every keyword is required; refusals raise :class:`ThresholdSeriesError`.

    ``modulus_source``: ``relaxation_fit_reference`` (CL-20 loading-origin recovery) or
    ``declared_storage_modulus_proxy`` (labelled proxy; every row needs ``reference_time_s == 0``).
    ``tensile_to_shear``: ``None`` (no conversion; tensile stays a tensile-type quantity) or
    ``"isotropic_incompressible_E_over_3"``, allowed only for ``modulus_kind="tensile"``; a shear
    modulus is never converted again. ``glass_transition_c``: a declared Tg in C, or ``None`` meaning
    not declared (the Tg check is then reported as not performed).
    """
    if not isinstance(allow_mixed_models, bool):
        raise ThresholdSeriesError("invalid_flag", "allow_mixed_models must be True or False (explicit)")
    if not isinstance(allow_extrapolation, bool):
        raise ThresholdSeriesError("invalid_flag", "allow_extrapolation must be True or False (explicit)")
    try:
        _unit(modulus_unit, modulus_kind)
    except ViscosityError as exc:
        raise ThresholdSeriesError("invalid_modulus_declaration", str(exc)) from exc
    if not isinstance(modulus_source, str) or modulus_source not in MODULUS_SOURCES:
        raise ThresholdSeriesError("invalid_modulus_source", f"modulus_source must be one of {sorted(MODULUS_SOURCES)}")
    if tensile_to_shear is not None:
        if not isinstance(tensile_to_shear, str) or tensile_to_shear not in TENSILE_TO_SHEAR:
            raise ThresholdSeriesError("invalid_conversion", f"tensile_to_shear must be None or one of {sorted(TENSILE_TO_SHEAR)}")
        if modulus_kind != "tensile":
            raise ThresholdSeriesError(
                "double_conversion", "tensile_to_shear applies only to a tensile modulus; a shear modulus is never converted")
    effective_kind = "shear" if tensile_to_shear else modulus_kind
    divisor = 3.0 if tensile_to_shear else 1.0
    if glass_transition_c is not None:
        try:
            tg = _num(glass_transition_c, "glass_transition_c")
        except ViscosityError as exc:
            raise ThresholdSeriesError("invalid_tg", str(exc)) from exc
        if tg + KELVIN_OFFSET <= 0:
            raise ThresholdSeriesError("invalid_tg", "glass_transition_c is at or below absolute zero")
    else:
        tg = None
    if time_unit != "s":
        raise ThresholdSeriesError("invalid_time_unit", "time_unit must be 's' (no implicit conversion)")
    if threshold_pa_s is None:
        raise ThresholdSeriesError("threshold_required", "threshold_pa_s is required (no default)")
    if isinstance(rows, (str, bytes, dict)) or not isinstance(rows, (list, tuple)):
        raise ThresholdSeriesError("invalid_rows", "rows must be a list of per-temperature fit records")
    if not MIN_ROWS <= len(rows) <= MAX_COMPONENTS:
        raise ThresholdSeriesError("row_count", f"need {MIN_ROWS}..{MAX_COMPONENTS} temperatures")

    temps, etas, out_rows, models = [], [], [], []
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or set(row) != ROW_KEYS:
            raise ThresholdSeriesError("invalid_row", f"row {i}: keys must be exactly {sorted(ROW_KEYS)}")
        model = row["model"]
        if not isinstance(model, str) or model not in MODEL_PARAMS:
            raise ThresholdSeriesError("unknown_model", f"row {i}: model must be one of {sorted(MODEL_PARAMS)}")
        if modulus_source == "declared_storage_modulus_proxy" and (
                isinstance(row["reference_time_s"], bool) or row["reference_time_s"] != 0):
            raise ThresholdSeriesError(
                "proxy_requires_origin", f"row {i}: a storage-modulus proxy is a loading-origin amplitude; "
                "reference_time_s must be 0")
        try:
            t_c = _num(row["temperature_c"], f"row {i} temperature_c")
            declared = _num(row["reference_modulus"], f"row {i} reference_modulus", positive=True)
            res = viscosity_from_fit(
                model, row["params"], reference_time_s=row["reference_time_s"],
                reference_modulus=declared / divisor, modulus_unit=modulus_unit,
                modulus_kind=effective_kind, time_unit=time_unit, min_reference_shape=min_reference_shape)
        except (MaxwellFitError, ViscosityError) as exc:
            raise ThresholdSeriesError("row_refused", f"row {i}: {exc}") from exc
        visc = res["viscosity"]
        temps.append(t_c)
        etas.append(visc)
        models.append(model)
        out_rows.append({
            "index": i,
            "temperature_c": t_c,
            "model": model,
            "declared_modulus": declared,
            "loading_origin_modulus": res["fit"]["loading_origin_modulus"],
            "shape_at_reference": res["fit"]["shape_at_reference"],
            "viscosity_pa_s": visc["viscosity_pa_s"],
        })

    mixed = len(set(models)) > 1
    if mixed and not allow_mixed_models:
        raise ThresholdSeriesError(
            "mixed_models", f"model forms differ between temperatures ({sorted(set(models))}); "
            "set allow_mixed_models=True only as an explicit choice")

    quantity = QUANTITY[effective_kind]
    try:
        # Result dicts (not bare numbers) so CL-19 re-checks the quantity of every row.
        thr = viscosity_threshold_temperature(temps, etas, quantity=quantity, threshold_pa_s=threshold_pa_s,
                                              allow_extrapolation=allow_extrapolation)
    except ViscosityError as exc:
        raise ThresholdSeriesError("threshold_refused", str(exc)) from exc

    a, b = thr["intercept_ln_pa_s"], thr["slope_k"]
    for r in out_rows:
        r["ln_residual"] = math.log(r["viscosity_pa_s"]) - (a + b / (r["temperature_c"] + KELVIN_OFFSET))
    max_abs_residual = max(abs(r["ln_residual"]) for r in out_rows)
    warnings = []
    if mixed:
        warnings.append("model form changes between temperatures; tau definitions differ across rows")
    lo_c, hi_c = thr["window_c"]
    tv_c = thr["threshold_temperature_c"]
    distance = max(0.0, lo_c - tv_c, tv_c - hi_c)
    if thr["extrapolated"]:
        warnings.append(f"threshold temperature lies {distance:.3g} C outside the measured window (extrapolated)")
    if tg is None:
        tg_check = "not_declared"
    else:
        tg_check = "below_tg" if tv_c < tg else "at_or_above_tg"
        if tv_c < tg:
            warnings.append("threshold temperature is below the declared Tg: a mathematical root only")
    if modulus_source == "declared_storage_modulus_proxy":
        warnings.append("loading-origin amplitude is a declared storage-modulus proxy, not a measured G(0)")
    if tensile_to_shear:
        warnings.append("shear modulus obtained as E/3 under an explicitly confirmed isotropic incompressible assumption")
    return {
        "method": METHOD,
        "algorithm_version": ALGORITHM_VERSION,
        "analysis": "integral",
        "quantity": quantity,
        "modulus_unit": modulus_unit,
        "modulus_kind": modulus_kind,
        "modulus_basis": {
            "source": modulus_source,
            "source_description": MODULUS_SOURCES[modulus_source],
            "declared_kind": modulus_kind,
            "tensile_to_shear": tensile_to_shear,
            "conversion_description": TENSILE_TO_SHEAR.get(tensile_to_shear) if tensile_to_shear else None,
            "effective_kind": effective_kind,
        },
        "distance_outside_window_c": distance,
        "glass_transition_c": tg,
        "tg_check": tg_check,
        "models": models,
        "mixed_models": mixed,
        "rows": out_rows,
        "max_abs_ln_residual": max_abs_residual,
        "rms_ln_residual": math.sqrt(_fsum(r["ln_residual"] ** 2 for r in out_rows) / len(out_rows)),
        "threshold": thr,
        "warnings": warnings,
        "caveats": [
            "Integral viscosity from loading-origin components; not the Maxwell-equivalent G*tau (CL-22).",
            "Each eta is model-derived; the zero plateau is a property of the fitted model form.",
            "Arrhenius line only; residuals expose curvature but no WLF/VFT alternative is fitted.",
            "The 1e12 Pa s threshold is a conventional hypothetical crossover, not proof of a physical transition.",
        ],
    }
