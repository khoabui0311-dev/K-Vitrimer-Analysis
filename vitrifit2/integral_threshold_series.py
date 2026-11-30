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
ALGORITHM_VERSION = "cl25-series-1"
ROW_KEYS = frozenset({"temperature_c", "model", "params", "reference_time_s", "reference_modulus"})
MIN_ROWS = 3


class ThresholdSeriesError(ViscosityError):
    """Refusal with an explicit reason and a stable ``code``; no number is produced."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code


def integral_threshold_from_fits(rows, *, modulus_unit: str, modulus_kind: str, time_unit: str,
                                 min_reference_shape, threshold_pa_s, allow_mixed_models,
                                 allow_extrapolation) -> dict:
    """Integral-viscosity threshold temperature from per-temperature saved fits.

    Every keyword is required; refusals raise :class:`ThresholdSeriesError`.
    """
    if not isinstance(allow_mixed_models, bool):
        raise ThresholdSeriesError("invalid_flag", "allow_mixed_models must be True or False (explicit)")
    if not isinstance(allow_extrapolation, bool):
        raise ThresholdSeriesError("invalid_flag", "allow_extrapolation must be True or False (explicit)")
    try:
        _unit(modulus_unit, modulus_kind)
    except ViscosityError as exc:
        raise ThresholdSeriesError("invalid_modulus_declaration", str(exc)) from exc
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
        try:
            t_c = _num(row["temperature_c"], f"row {i} temperature_c")
            res = viscosity_from_fit(
                model, row["params"], reference_time_s=row["reference_time_s"],
                reference_modulus=row["reference_modulus"], modulus_unit=modulus_unit,
                modulus_kind=modulus_kind, time_unit=time_unit, min_reference_shape=min_reference_shape)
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
            "loading_origin_modulus": res["fit"]["loading_origin_modulus"],
            "shape_at_reference": res["fit"]["shape_at_reference"],
            "viscosity_pa_s": visc["viscosity_pa_s"],
        })

    mixed = len(set(models)) > 1
    if mixed and not allow_mixed_models:
        raise ThresholdSeriesError(
            "mixed_models", f"model forms differ between temperatures ({sorted(set(models))}); "
            "set allow_mixed_models=True only as an explicit choice")

    quantity = QUANTITY[modulus_kind]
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
    if thr["extrapolated"]:
        warnings.append("threshold temperature lies outside the measured window (extrapolated)")
    return {
        "method": METHOD,
        "algorithm_version": ALGORITHM_VERSION,
        "analysis": "integral",
        "quantity": quantity,
        "modulus_unit": modulus_unit,
        "modulus_kind": modulus_kind,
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
            "Which viscosity defines the lab's Tv is an open owner decision.",
        ],
    }
