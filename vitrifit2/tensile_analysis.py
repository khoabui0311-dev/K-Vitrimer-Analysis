"""Explicit-column tensile analysis for specimen-centred measurements.

Stress uses engineering force/initial area; true stress assumes homogeneous
incompressible uniaxial deformation and is reported as a conditional estimate.
"""
from __future__ import annotations

import math
import numpy as np


def analyze_tensile(displacement_mm, force_n, *, gauge_length_mm,
                    width_mm, thickness_mm, modulus_fit_strain_min=0.0005,
                    modulus_fit_strain_max=0.005, calculate_true=True):
    arrays = (np.asarray(displacement_mm, dtype=float),
              np.asarray(force_n, dtype=float))
    x, force = arrays
    if (x.ndim != 1 or force.ndim != 1 or x.shape != force.shape or len(x) < 4
            or not np.all(np.isfinite(x)) or not np.all(np.isfinite(force))):
        raise ValueError("Need at least four paired finite tensile observations")
    geometry = (gauge_length_mm, width_mm, thickness_mm)
    if any(not isinstance(v, (int, float)) or isinstance(v, bool)
           or not math.isfinite(v) or v <= 0 for v in geometry):
        raise ValueError("Positive initial gauge length, width and thickness required")
    fit_limits = (modulus_fit_strain_min, modulus_fit_strain_max)
    if (any(not isinstance(v, (int, float)) or isinstance(v, bool)
            or not math.isfinite(v) for v in fit_limits)
            or not 0 <= modulus_fit_strain_min < modulus_fit_strain_max):
        raise ValueError("Invalid modulus fit window")
    # Keep the legacy result contract for already integrated research clients,
    # but use the same tensile conversion and OLS engine as the new studio.
    from vitrifit_dma import tensile
    if not isinstance(calculate_true, bool):
        raise ValueError("calculate_true must be a boolean")
    input_data = dict(sample_id="legacy", label="legacy", row_ids=list(range(len(x))),
                      displacement=x.tolist(), force=force.tolist(),
                      geometry={"gauge_length_mm": gauge_length_mm, "width_mm": width_mm,
                                "thickness_mm": thickness_mm})
    trace = tensile.build_trace(**input_data)
    strain = np.asarray(trace["strain"])
    if np.any(strain <= -1):
        raise ValueError("Engineering strain <= -1 is physically invalid")
    stress_mpa = np.asarray(trace["stress_pa"]) / 1e6
    mask = (strain >= modulus_fit_strain_min) & (strain <= modulus_fit_strain_max)
    fit = tensile.young_modulus(trace, {"strain_low": modulus_fit_strain_min,
                                       "strain_high": modulus_fit_strain_max}, None)
    modulus = fit["value"] / 1e6 if fit["valid"] else None
    modulus_r2 = fit.get("r_squared")
    true = tensile.build_trace(**input_data, strain_measure="true", stress_measure="true") if calculate_true else None
    true_strain = np.asarray(true["strain"]) if true else None
    true_stress = np.asarray(true["stress_pa"]) / 1e6 if true else None
    return {
        "engineering_strain": strain.tolist(),
        "engineering_stress_mpa": stress_mpa.tolist(),
        "true_strain_estimate": None if true_strain is None else true_strain.tolist(),
        "true_stress_mpa_estimate": None if true_stress is None else true_stress.tolist(),
        "max_engineering_stress_mpa": float(np.max(stress_mpa)),
        "strain_at_max_stress": float(strain[int(np.argmax(stress_mpa))]),
        "last_recorded_engineering_strain": float(strain[-1]),
        "youngs_modulus_mpa": modulus,
        "modulus_fit_r2": modulus_r2,
        "modulus_fit_points": int(np.count_nonzero(mask)),
        "modulus_fit_window": [modulus_fit_strain_min, modulus_fit_strain_max],
        "engine_version": tensile.TENSILE_ENGINE_VERSION,
        "modulus_definition_id": fit["definition_id"],
        "warning": ("Crosshead displacement is not necessarily local gauge strain; "
                    "true stress assumes constant volume and uniform deformation. "
                    "Last recorded point is not necessarily fracture. "
                    "Modulus is omitted unless >=3 measured points occur in the specified fit window.")
    }

