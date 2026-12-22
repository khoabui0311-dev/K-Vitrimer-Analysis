"""Compare saved relaxation models on identical, revision-pinned observations.

No optimizer, new fit, persistence change or kinetic comparison is performed.
Conditional information criteria here are explicitly separate from the
historical fitter's stored scores and are descriptive under stated assumptions.
"""
from __future__ import annotations

import math
import numpy as np

from can_relax.core.models import PRONY, conditional_relaxation
from can_relax.io.analysis_report import PARAMETERS
from .fit_reliability import EVIDENCE_VERSION, SUPPORTED_POLICIES
from .persistence import VitriFitStore

MAX_MODELS = 12
POLICY = "same_sample_conditional_residual_comparison_v1"
LIMITATIONS = (
    "Scores use only identical sampled observations (not all retained raw rows). "
    "The first normalized reference is fixed at 1 and excluded from residual scores. "
    "AICc/BIC are conditional Gaussian independent, equal-variance diagnostics "
    "with k = free mean-model parameters + 1 residual-variance parameter. "
    "Normalization shares a measured reference, and adjacent errors may be correlated; "
    "these are not calibrated model probabilities or proof of physical mechanisms. "
    "Bounded or weakly identifiable models complicate information criteria. "
    "A fixed plateau is counted as zero extra parameters only if externally fixed; "
    "a data-chosen plateau or model-selection process is not accounted for. "
    "No saved scores or relaxation-time definitions are modified."
)


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _array(values, label):
    _require(isinstance(values, list) and all(type(v) in (int, float) for v in values),
             f"Missing or invalid {label}")
    try:
        data = np.asarray(values, dtype=float)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"Invalid {label}") from exc
    _require(data.ndim == 1 and np.all(np.isfinite(data)), f"Nonfinite {label}")
    return data


def _scalar(value, label):
    return float(_array([value], label)[0])


def _verify_fit(record, revision):
    result, cfg = record["results"], record["config"]
    evidence = result.get("reliability")
    _require(isinstance(evidence, dict) and evidence.get("schema") == EVIDENCE_VERSION,
             "Saved fit lacks versioned optimizer evidence")
    engine = evidence.get("engine")
    _require(isinstance(engine, dict) and engine.get("policy") in SUPPORTED_POLICIES
             and cfg.get("engine_identity") == engine,
             "Saved fit engine identity is unsupported or inconsistent")
    _require(result.get("revision_id") == revision["revision_id"]
             and record["revision_id"] == revision["revision_id"]
             and cfg.get("preprocessing") == "manual_per_curve_mask"
             and cfg.get("origin") == "original_elapsed_time",
             "Saved fit does not identify its original revision and normalization policy")
    raw_t, raw_g = (_array(revision[k], k) for k in ("time_s", "modulus_mpa"))
    mask = revision["mask"]
    _require(len(mask) == len(raw_t) == len(raw_g), "Revision observation lengths differ")
    full_t, full_g = raw_t[mask], raw_g[mask]
    _require(len(full_t) >= 8 and full_t[0] >= 0 and np.all(np.diff(full_t) > 0)
             and np.all(full_g > 0), "Pinned retained observations are invalid")
    time = _array(result.get("fit_time_s"), "fit times")
    observed = _array(result.get("fit_normalized_observed"), "fit observations")
    prediction = _array(result.get("fit_normalized_prediction"), "fit predictions")
    _require(len(time) >= 8 and len(time) == len(observed) == len(prediction)
             and np.all(np.diff(time) > 0), "Saved fit vectors are not aligned")
    ref_t = _scalar(result.get("reference_time_s"), "reference time")
    ref_g = _scalar(result.get("reference_modulus_mpa"), "reference modulus")
    _require(ref_g > 0 and ref_g == full_g[0] and ref_t == full_t[0] == time[0],
             "Saved fit reference does not match pinned observations")
    idx = np.searchsorted(full_t, time)
    _require(np.all(idx < len(full_t)), "Saved fit times are outside the retained revision")
    _require(np.array_equal(full_t[idx], time) and np.array_equal(full_g[idx]/ref_g, observed),
             "Saved fit observations do not match the pinned revision")
    prep = evidence.get("preprocessing") or {}
    _require(prep.get("selection") == "explicit_revision_mask"
             and prep.get("automatic_preprocessing") is False
             and prep.get("retained_points_before_downsampling") == len(full_t)
             and prep.get("retained_points") == len(time)
             and result.get("retained_points") == len(full_t),
             "Saved sampling provenance is inconsistent")

    model = record["model"]
    names = PARAMETERS.get(model)
    _require(names is not None, "Unknown saved relaxation model")
    params = _array(result.get("parameters"), "fit parameters")
    _require(len(params) == len(names), "Saved parameter count is inconsistent")
    # Positive characteristic times/exponents; mixture fraction in [0,1].
    if model in (PRONY, "Dual_KWW"):
        _require(0 <= params[0] <= 1 and np.all(params[1:] > 0),
                 "Saved relaxation parameters are invalid")
    else:
        _require(np.all(params > 0), "Saved relaxation parameters are invalid")
    plateau_mode = cfg.get("plateau_mode")
    _require(plateau_mode in ("Zero", "Fit", "Fixed") and evidence.get("plateau_mode") == plateau_mode
             and (model != "Dual_KWW" or plateau_mode == "Zero"),
             "Saved plateau policy is inconsistent")
    plateau = _scalar(evidence.get("plateau_mpa"), "plateau modulus")
    _require(0 <= plateau < ref_g, "Saved plateau is outside reference bounds")
    if plateau_mode == "Zero":
        _require(plateau == 0, "Zero plateau policy has nonzero plateau")
    if plateau_mode == "Fixed":
        _require(math.isclose(plateau, _scalar(cfg.get("fixed_plateau_mpa"), "fixed plateau"),
                              rel_tol=1e-12, abs_tol=0), "Fixed plateau does not match its declaration")
    p = len(names) + (plateau_mode == "Fit")
    _require(evidence.get("covariance_parameter_names") ==
             names + (["G∞/G(ref)"] if plateau_mode == "Fit" else []),
             "Saved free-parameter provenance is inconsistent")
    # Verify saved predictions rather than fitting or fabricating new ones.
    q = plateau/ref_g
    with np.errstate(over="ignore", under="ignore", invalid="ignore", divide="ignore"):
        check = q+(1-q)*conditional_relaxation(model, time, params, ref_t)
    _require(np.all(np.isfinite(check)) and np.allclose(check, prediction, rtol=1e-10, atol=1e-12)
             and observed[0] == 1 and math.isclose(float(prediction[0]), 1, abs_tol=1e-12, rel_tol=0),
             "Saved predictions do not match saved model parameters and normalization")
    residual = observed-prediction
    saved_residual = _array(evidence.get("residuals_normalized"), "residual evidence")
    _require(saved_residual.shape == residual.shape and np.array_equal(saved_residual, residual),
             "Saved residual evidence does not match observed minus predicted")

    # The reference is not an independent error observation, so remove it for
    # these new descriptive scores; do not rewrite historical fitter metrics.
    err = residual[1:]
    n = len(err)
    rss = float(np.dot(err, err))
    _require(math.isfinite(rss), "Residual score is nonfinite")
    rmse = math.sqrt(rss/n)
    rmse_mpa = rmse*ref_g
    _require(math.isfinite(rmse_mpa), "Dimensional residual score is nonfinite")
    k = p+1
    # The existing fitter floors RSS at 1e-15; do not pretend that a
    # numerical-floor result yields meaningful finite likelihood ranking.
    aicc = bic = None
    if rss <= 1e-15:
        score_status = "residual_numerical_floor"
    else:
        base = n*math.log(rss/n)
        bic = base+k*math.log(n)
        if n > k+1:
            aicc = base+2*k+2*k*(k+1)/(n-k-1)
            score_status = "available"
        else:
            score_status = "insufficient_observations_for_aicc"
    mean = float(np.mean(observed[1:]))
    centered = observed[1:]-mean
    sst = float(np.dot(centered,centered))
    r2 = 1-rss/sst if sst > 0 and math.isfinite(sst) else None
    if r2 is not None and not math.isfinite(r2):
        r2 = None
    return {
        "run_id": record["id"], "model": model, "tau_definition": record["tau_definition"],
        "is_current": record["is_current"], "parameters": params.tolist(),
        "parameter_names": names, "plateau_mode": plateau_mode, "plateau_mpa": plateau,
        "free_mean_parameters": int(p), "likelihood_parameters": int(k),
        "rss_normalized": rss, "rmse_normalized": rmse, "rmse_mpa": rmse_mpa,
        "r2_excluding_reference": r2, "conditional_aicc": aicc, "conditional_bic": bic,
        "score_status": score_status, "delta_aicc": None,
        "flags": result.get("flags") or [], "prediction": prediction.tolist(),
        "residuals_normalized": residual.tolist(),
    }, time, observed, engine, len(full_t), ref_t, ref_g


def compare_saved_models(store: VitriFitStore, run_ids: list[str]) -> dict:
    _require(2 <= len(run_ids) <= MAX_MODELS and len(set(run_ids)) == len(run_ids),
             f"Select 2–{MAX_MODELS} distinct saved analysis runs")
    records = [store.get_analysis(r) for r in run_ids]
    first = records[0]
    _require(all(r["curve_id"] == first["curve_id"] and r["revision_id"] == first["revision_id"]
                 for r in records), "Compare only saved fits of the same curve and exact processing revision")
    revision = store.get_curve_revision(first["curve_id"], first["revision_id"])
    verified = [_verify_fit(r, revision) for r in records]
    _, time, observed, engine, retained_count, ref_t, ref_g = verified[0]
    _require(all(np.array_equal(t, time) and np.array_equal(g, observed) and e == engine
                 for _, t, g, e, _, _, _ in verified),
             "Saved models must share identical sampled data and engine identity")
    rows = [v[0] for v in verified]
    if all(row["conditional_aicc"] is not None for row in rows):
        minimum = min(row["conditional_aicc"] for row in rows)
        for row in rows:
            row["delta_aicc"] = row["conditional_aicc"]-minimum
        comparison_status = "comparable_conditional_scores"
    else:
        comparison_status = "delta_aicc_unavailable_for_selection"
    return {
        "policy": POLICY, "curve_id": first["curve_id"], "revision_id": first["revision_id"],
        "temperature_c": revision["temperature_c"], "engine": engine,
        "historical_revision": not all(r["is_current"] for r in records),
        "reference_time_s": ref_t, "reference_modulus_mpa": ref_g,
        "retained_observations": retained_count, "sampled_observations": len(time),
        "score_observations": len(time)-1, "time_s": time.tolist(),
        "normalized_observed": observed.tolist(), "rows": rows,
        "comparison_status": comparison_status, "limitations": LIMITATIONS,
    }
