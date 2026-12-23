"""Immutable v2 fit evidence and controlled sensitivity reviews.

A review reads the pinned revision and original fit; it never refits or
replaces the primary analysis. Old records without evidence require an
explicit new fit rather than an invented optimizer history.
"""
from __future__ import annotations

import numpy as np
import scipy

from can_relax.core.models import PRONY
from can_relax.core.reliability import check_prony_stability
from can_relax.io.analysis_report import PARAMETERS, plain
from can_relax.version import VERSION

EVIDENCE_VERSION = "v2-fit-evidence-1"
ENGINE_POLICY = "retained-mask-conditional-multistart-scan-v3"
# Saved v1 fits keep their numbers and stay readable. Their Dual_KWW search used
# one start and their covariance omitted noise in the reference point.
# The v2 Dual_KWW search could miss weak modes and pass the mode screens.
SUPPORTED_POLICIES = (ENGINE_POLICY, "retained-mask-conditional-multistart-reference-noise-v2",
                      "retained-mask-conditional-multistart-prony-v1")


def engine_identity():
    return {"policy": ENGINE_POLICY, "software_version": VERSION,
            "numpy_version": np.__version__, "scipy_version": scipy.__version__}


def fit_evidence(model, analyzed, fit):
    """Serialize exact optimizer evidence and local covariance, including nulls."""
    names = list(PARAMETERS[model])
    full_names = names + (["G∞/G(ref)"] if fit["plateau_mode"] == "Fit" else [])
    covariance = np.asarray(fit["full_covariance"], dtype=float)
    diagonal = np.diag(covariance)
    local_se = [float(np.sqrt(v)) if np.isfinite(v) and v >= 0 else None for v in diagonal]
    preprocessing = dict(analyzed["Preprocessing"])
    # fit_one_temp delegates to the selection processor, not the legacy auto trim.
    preprocessing.update(automatic_preprocessing=False, selection="explicit_revision_mask")
    return plain({
        "schema": EVIDENCE_VERSION, "engine": engine_identity(),
        "optimizer": fit.get("optimization"),
        "optimizer_method": ("deterministic multi-start bounded least squares" if fit.get("optimization")
                             else "bounded least squares (single start)"),
        "residual_diagnostics": fit.get("residual_diagnostics"),
        "residuals_normalized": fit["residuals"],
        "uncertainty": fit.get("uncertainty"), "mode_resolution": fit.get("mode_resolution"),
        "covariance": covariance, "covariance_parameter_names": full_names,
        "local_standard_errors": local_se,
        "plateau_mode": fit["plateau_mode"],
        "plateau_mpa": fit["G_inf"], "plateau_local_se_mpa": fit["G_inf_std"],
        "mode_moduli_mpa": fit.get("mode_moduli_MPa"),
        "preprocessing": preprocessing,
        "limitations": ("Local covariance assumes the fitted model and residual assumptions; "
                        "multi-start spread and window sensitivity are descriptive, not confidence intervals "
                        "or proof of physically identifiable modes."),
    })


def review_saved_fit(store, run_id):
    """Reconstruct exact baseline without re-fitting; save append-only review."""
    run = store.get_analysis(run_id)
    if run["model"] != PRONY:
        raise ValueError("Window sensitivity is available for Two-Maxwell (Prony) fits")
    result = run["results"]
    evidence = result.get("reliability")
    if not evidence or evidence.get("schema") != EVIDENCE_VERSION:
        raise ValueError("Historical run lacks optimizer provenance; create an explicit new fit")
    if evidence["engine"]["policy"] not in SUPPORTED_POLICIES:
        raise ValueError("This saved fit uses a different analysis policy; create an explicit new fit")
    revision = store.get_curve_revision(run["curve_id"], run["revision_id"])
    mask = np.asarray(revision["mask"], dtype=bool)
    full_t = np.asarray(revision["time_s"], dtype=float)[mask]
    full_g = np.asarray(revision["modulus_mpa"], dtype=float)[mask]
    t = np.asarray(result["fit_time_s"], dtype=float)
    g = np.asarray(result["fit_normalized_observed"], dtype=float)
    g0 = float(result["reference_modulus_mpa"])
    if (len(full_t) < 8 or len(t) < 8 or t.shape != g.shape
            or not np.all(np.isfinite(full_t)) or not np.all(np.isfinite(full_g))
            or np.any(np.diff(full_t) <= 0) or np.any(full_g <= 0)
            or not np.isfinite(g0) or g0 <= 0 or full_g[0] != g0
            or t[0] != result["reference_time_s"] or full_t[0] != t[0]):
        raise ValueError("Saved fit and pinned revision reference do not agree")
    normalized = full_g/g0
    indices = np.searchsorted(full_t, t)
    if (np.any(indices >= len(full_t)) or np.any(np.diff(indices) <= 0)
            or not np.array_equal(full_t[indices], t)
            or not np.array_equal(normalized[indices], g)):
        raise ValueError("Saved observations do not match the pinned revision")
    baseline = {
        "success": True, "popt": np.asarray(result["parameters"], dtype=float),
        "r2": result["r2"], "flags": result["flags"], "plateau_mode": evidence["plateau_mode"],
        "G_inf": evidence["plateau_mpa"], "optimization": evidence["optimizer"],
        "mode_moduli_MPa": np.asarray(evidence["mode_moduli_mpa"], dtype=float),
    }
    record = {"Curve_ID": run["curve_id"], "Temp": revision["temperature_c"],
              "Raw": {"t": t, "g": g, "full_t": full_t, "full_g": normalized, "G0": g0},
              "Fits": {PRONY: baseline}, "Preprocessing": evidence["preprocessing"]}
    report = plain(check_prony_stability(record))
    report.update({"run_id": run_id, "revision_id": run["revision_id"],
                   "baseline_engine": evidence["engine"], "review_engine": engine_identity()})
    return store.save_fit_reliability_review(run_id, report)
