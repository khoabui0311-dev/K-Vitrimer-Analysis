"""Run existing scientific models on pinned, individually trimmed curve revisions.

Reuses CurveAnalyzer and original-row crossing diagnostics without its automatic global
trim. Original measured time origin and unnormalized modulus remain available.
"""
from __future__ import annotations

import numpy as np

from can_relax.core.analyzer import CurveAnalyzer
from can_relax.core.processing import DataProcessor
from can_relax.core.models import PRONY
from .timing import one_over_e, retained_indices
from can_relax.vendor.kpa_rel_fit import SelectionProcessor, analyze_selected
from .persistence import VitriFitStore
from .fit_reliability import fit_evidence, engine_identity


def fit_saved_curve(store: VitriFitStore, curve_id: str, model: str = "Single_KWW",
                    plateau_mode: str = "Zero", fixed_plateau_mpa: float = 0,
                    component: str = "characteristic") -> dict:
    """Persist an independent scientific fit, keyed by the current trim revision."""
    if model not in ("Maxwell", "Single_KWW", "Dual_KWW", PRONY):
        raise ValueError("Unknown model")
    if component not in ("characteristic", "fast", "slow"):
        raise ValueError("Unknown relaxation-time component")
    if model in ("Maxwell", "Single_KWW") and component != "characteristic":
        raise ValueError("Single-mode models have only characteristic tau")
    if model in ("Dual_KWW", PRONY) and component == "characteristic":
        raise ValueError("Select the fast or slow component for multi-mode models")

    curve = store.get_curve(curve_id)
    selected = retained_indices(curve)
    t = np.asarray(curve["time_s"], dtype=float)[curve["mask"]]
    g = np.asarray(curve["modulus_mpa"], dtype=float)[curve["mask"]]
    definition, result, config = fit_selected(t, g, curve["temperature_c"], model, plateau_mode,
                                              fixed_plateau_mpa, component, raw_indices=selected)
    result["revision_id"] = curve["active_revision_id"]
    run_id = store.save_analysis(curve_id, model, definition, config, result,
                                 revision_id=curve["active_revision_id"])
    return {"run_id": run_id, "model": model, "tau_definition": definition,
            "is_current": store.get_analysis(run_id)["is_current"], "results": result}


def fit_selected(t, g, temperature_c, model="Single_KWW", plateau_mode="Zero", fixed_plateau_mpa=0,
                 component="characteristic", *, raw_indices=None):
    """The saved-fit computation on already selected raw points (no store access, nothing written).

    Returns (tau_definition, result, config); the caller adds the pinned revision_id before saving.
    """
    def crossing(times, moduli):
        # Compute on all retained pairs, before the fitter samples a smaller grid.
        rows = range(len(times)) if raw_indices is None else raw_indices
        return one_over_e(rows, times, moduli)

    definition, tau, raw_crossing, analyzed = analyze_selected(
        t, g, temperature_c, model, plateau_mode, fixed_plateau_mpa, component,
        analyzer_type=CurveAnalyzer, crossing=crossing,
    )
    fit = analyzed["Fits"][model]
    params = np.asarray(fit["popt"], dtype=float)
    beta = float(params[1]) if model == "Single_KWW" else None
    fit_time = np.asarray(analyzed["Raw"]["t"], dtype=float)
    predicted = np.asarray(fit["curve"], dtype=float)
    result = {
        "tau_s": tau, "beta": beta,
        "r2": float(fit["r2"]), "aicc": float(fit["aic"]), "bic": float(fit["bic"]),
        "parameters": [float(v) for v in params],
        "flags": list(fit.get("flags", [])),
        "mode_resolution": fit["mode_resolution"],
        "flag_codes": list(fit["flag_codes"]), "warnings": list(analyzed.get("Warnings", [])),
        "raw_1e": {
            "status": "observed" if raw_crossing["status"] == "observed_interpolation" else raw_crossing["status"],
            "tau_s": raw_crossing["elapsed_interval_s"],
            "crossing_s": raw_crossing["crossing_time_s"],
            "bracket_raw_indices": raw_crossing["bracket_raw_indices"],
            "reason": raw_crossing["reason"],
        },
        "reference_time_s": float(fit_time[0]),
        "reference_modulus_mpa": float(analyzed["Raw"]["G0"]),
        "retained_points": len(t),
        "fit_time_s": fit_time.tolist(),
        "fit_normalized_observed": np.asarray(analyzed["Raw"]["g"], dtype=float).tolist(),
        "fit_normalized_prediction": predicted.tolist(),
        "reliability": fit_evidence(model, analyzed, fit),
    }
    config = {"plateau_mode": plateau_mode,
              "fixed_plateau_mpa": float(fixed_plateau_mpa),
              "component": component, "origin": "original_elapsed_time",
              "preprocessing": "manual_per_curve_mask", "scientific_engine": "can_relax.CurveAnalyzer",
              "engine_identity": engine_identity()}
    return definition, result, config


def suggest_automatic_trim(store: VitriFitStore, curve_id: str) -> dict:
    """Propose (but never apply) boundaries from the existing v1 algorithm.

    V1 also sorts, averages duplicate times, and filters invalid modulus.
    This returns only a contiguous range; internal artifact exclusions are not
    implied, and a manual fit still checks for nonpositive/duplicate data.
    """
    curve = store.get_curve(curve_id)
    original_t = np.asarray(curve["time_s"], dtype=float)
    original_g = np.asarray(curve["modulus_mpa"], dtype=float)
    proposed_t, _, _ = DataProcessor().trim_curve(original_t, original_g,
                                                  max_points=None)
    if proposed_t is None:
        raise ValueError("Automatic trim could not identify a valid measurement window")
    start, end = float(proposed_t[0]), float(proposed_t[-1])
    return {"curve_id": curve_id, "mode": "keep", "start_s": start,
            "end_s": end, "proposed_points": int(len(proposed_t)),
            "applied": False,
            "note": "Suggested using the legacy heuristic. Inspect and apply for this curve only; no points were changed."}
