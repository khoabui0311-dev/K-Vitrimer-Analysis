"""Saved TTS candidates and nonnegative relaxation spectra on immutable data.

TTS uses the existing fit-derived shift convention, not unconstrained curve
alignment. Neither an overlap metric nor a regularized spectrum proves a
relaxation mechanism. All plotted values are from pinned retained observations.
"""
from __future__ import annotations

import csv
import io
import math

import numpy as np
import scipy
import sklearn

from can_relax.core.kinetic_inputs import kinetic_inputs
from can_relax.core.models import TAU_INDICES
from can_relax.core.tts import TTSEngine
from can_relax.vendor.kpa_rel_tts import overlap as _overlap, _supported_interpolation
from can_relax.io.analysis_report import PARAMETERS, plain
from can_relax.version import VERSION
from .qualification import NOTE, status
from .timing import retained_indices
from .spectrum_solver import SOLVER_ID, solve_spectrum

MAX_CURVES = 40
MAX_POINTS = 20_000
MAX_TTS_TOTAL_POINTS = 100_000
MIN_POINTS = 8


def _source(store, run_id):
    run = store.get_analysis_context(run_id)
    rev = store.get_curve_revision(run["curve_id"], run["revision_id"])
    mask = np.asarray(rev["mask"], dtype=bool)
    # Original identities. Positions in a compressed workbook import hide exclusions.
    indices = np.asarray(retained_indices(rev), dtype=int)
    if np.any(np.diff(indices) <= 0):
        raise ValueError(f"Run {run_id}: original row identities are not increasing")
    t = np.asarray(rev["time_s"], dtype=float)[mask]
    g = np.asarray(rev["modulus_mpa"], dtype=float)[mask]
    if (not MIN_POINTS <= len(t) <= MAX_POINTS or not np.all(np.isfinite(t))
            or not np.all(np.isfinite(g)) or np.any(t < 0)
            or np.any(np.diff(t) <= 0) or np.any(g <= 0)):
        raise ValueError(f"Run {run_id}: requires {MIN_POINTS}–{MAX_POINTS} retained finite, "
                         "strictly increasing nonnegative times and positive moduli")
    meta = {key: run[key] for key in ("curve_id", "revision_id", "sample_id",
            "sample_name", "project_name", "temperature_c", "source_curve_id",
            "original_filename", "model", "tau_definition")}
    meta.update(run_id=run_id, row_identity=store.row_identity(run["curve_id"]), retained_points=len(t), reference_time_s=t[0],
                reference_modulus_mpa=g[0], fit_flags=run["results"].get("flags", []))
    return run, meta, t, g, indices


def _engine():
    return {"software_version": VERSION, "numpy_version": np.__version__,
            "scipy_version": scipy.__version__, "sklearn_version": sklearn.__version__}


def build_tts(store, run_ids, reference_run_id, normalization="observed", exploratory=()):
    if not 2 <= len(run_ids) <= MAX_CURVES or len(set(run_ids)) != len(run_ids):
        raise ValueError(f"Select 2–{MAX_CURVES} distinct saved fits")
    if reference_run_id not in run_ids:
        raise ValueError("Select an explicit reference from the chosen fits")
    if normalization not in ("observed", "absolute"):
        raise ValueError("Use observed-reference normalization or absolute modulus")
    inputs = []
    total = 0
    for run_id in run_ids:
        item = _source(store, run_id)
        total += len(item[2])
        if total > MAX_TTS_TOTAL_POINTS:
            raise ValueError(f"TTS exceeds {MAX_TTS_TOTAL_POINTS:,} retained points per session; select fewer curves. No points were discarded.")
        inputs.append(item)
    runs = [item[0] for item in inputs]
    if len({r["sample_id"] for r in runs}) != 1:
        raise ValueError("TTS requires one sample; do not combine materials")
    if len({r["temperature_c"] for r in runs}) < 2:
        raise ValueError("TTS requires at least two distinct temperatures")
    if len({r["tau_definition"] for r in runs}) != 1:
        raise ValueError("Choose fits with the same model and tau component")
    if len({r["config"].get("plateau_mode") for r in runs}) != 1 or runs[0]["config"].get("plateau_mode") not in ("Zero", "Fit", "Fixed"):
        raise ValueError("Choose fits with the same plateau policy")
    if len({r["model"] for r in runs}) != 1:
        raise ValueError("Choose fits with the same model")
    _, eligibility = kinetic_inputs(runs, exploratory=exploratory)
    unqualified = {r["run_id"]: r["reason"] for r in eligibility["unqualified"]}
    reasons = eligibility["excluded"] + [r for r in eligibility["warnings"] if r["reason"] != unqualified.get(r["run_id"])]
    if reasons:
        raise ValueError("TTS requires verified in-window tau for every source: " +
                         "; ".join(f"{r['run_id']}: {r['reason']}" for r in reasons))
    records = []
    component = runs[0]["config"].get("component")
    for run, meta, t, g, _ in inputs:
        res = run["results"]
        model = run["model"]
        params = np.asarray(res.get("parameters", []), dtype=float)
        indices = TAU_INDICES.get(model)
        expected = ("characteristic",) if indices and len(indices) == 1 else ("fast", "slow")
        if (not indices or component not in expected or run["config"].get("component") != component
                or run["tau_definition"] != f"fit:{model}:{component}"
                or params.shape != (len(PARAMETERS[model]),) or not np.all(np.isfinite(params))):
            raise ValueError("Saved fit does not contain matching parameter provenance")
        tau = params[indices[0 if component == "fast" else -1]]
        if (tau != res["tau_s"] or res.get("reference_modulus_mpa") != g[0]
                or res.get("reference_time_s") != t[0]):
            raise ValueError("Saved fit and pinned measurement provenance disagree")
        with np.errstate(over="ignore", invalid="ignore"):
            normalized = g/g[0]
        if not np.all(np.isfinite(normalized)) or np.any(normalized <= 0):
            raise ValueError("Observed normalization exceeds numerical range")
        fit_t = np.asarray(res.get("fit_time_s", []), dtype=float)
        fit_g = np.asarray(res.get("fit_normalized_observed", []), dtype=float)
        if (fit_t.ndim != 1 or fit_t.shape != fit_g.shape or len(fit_t) < MIN_POINTS
                or not np.all(np.isfinite(fit_t)) or np.any(np.diff(fit_t) <= 0)):
            raise ValueError("Saved fit lacks valid measured observations; create an explicit new fit")
        positions = np.searchsorted(t, fit_t)
        if (np.any(positions >= len(t)) or not np.array_equal(t[positions], fit_t)
                or not np.array_equal(normalized[positions], fit_g)
                or fit_t[0] != t[0]):
            raise ValueError("Saved fit observations do not match the pinned revision")
        meta.update(tau_s=float(tau), plateau_mode=run["config"]["plateau_mode"],
                    fixed_plateau_mpa=run["config"].get("fixed_plateau_mpa"),
                    unqualified_reason=unqualified.get(run["id"]),
                    fit_parameters=params, fit_r2=res.get("r2"),
                    fit_engine=run["config"].get("engine_identity"))
        records.append({"Curve_ID": run["id"], "Temp": run["temperature_c"],
                        "Valid": True, "Best_Model": model,
                        "Fits": {model: {"success": True, "popt": params}},
                        "Raw": {"t": t, "g": normalized, "G0": g[0]}})
    with np.errstate(over="ignore", under="ignore", invalid="ignore", divide="ignore"):
        master = TTSEngine().generate_mastercurve(
            records, ref_curve_id=reference_run_id, normalization=normalization,
            component="fast" if component == "fast" else "slow")
    curves = []
    shifted = {}
    for run, meta, t, g, indices in inputs:
        a = float(master["Shifts"][run["id"]])
        with np.errstate(over="ignore", under="ignore", divide="ignore"):
            x = t/a
            y = g if normalization == "absolute" else g/g[0]
        if (not math.isfinite(a) or a <= 0 or not np.all(np.isfinite(x))
                or np.any(x[t > 0] <= 0) or np.any(np.diff(x) <= 0)):
            raise ValueError("Shift factor or shifted time exceeds numerical range")
        shifted[run["id"]] = (x, y, indices)
        curves.append({"run_id": run["id"], "temperature_c": meta["temperature_c"],
                       "shift_factor": a, "log10_shift_factor": math.log10(a),
                       "time_s": t, "shifted_time_s": x, "modulus": y,
                       "retained_row_indices": indices})
    # Compare all pairs, not just the reference; non-overlapping reference
    # curves may still form a connected chain across intermediate temperatures.
    overlaps = []
    for i, a in enumerate(curves):
        for b in curves[i+1:]:
            overlaps.append({"run_a": a["run_id"], "run_b": b["run_id"],
                             **_overlap(shifted[a["run_id"]], shifted[b["run_id"]])})
    master_t = np.concatenate([c["shifted_time_s"] for c in curves])
    master_g = np.concatenate([c["modulus"] for c in curves])
    order = np.argsort(master_t, kind="stable")
    return plain({"schema": "v2-tts-1", "engine": _engine(),
                  "sources": [v[1] for v in inputs],
                  "qualification": status(run_ids, unqualified),
                  "settings": {"normalization": normalization,
                               "reference_run_id": reference_run_id,
                               "reference_temperature_c": master["T_ref"],
                               "reference_tau_s": master["Tau_ref"],
                               "shift_method": "a_T = tau(T)/tau(ref); t_shifted = t/a_T",
                               "overlap_method": "128 log-time grid points per pair; no extrapolation or bridging excluded rows; relative RMSE scaled by maximum modulus in supported overlap"},
                  "curves": curves, "overlaps": overlaps,
                  "master_time_s": master_t[order], "master_modulus": master_g[order],
                  "limitations": ([NOTE] if unqualified else []) + ["Candidate master curve, not a validation of thermorheological simplicity.",
                                  "Shifts are fit-derived; no extra horizontal or vertical optimization.",
                                  "Observed normalization uses each first retained modulus, not an extrapolated zero-time modulus; different reference times can affect overlap.",
                                  "Replicates remain individual; pairwise overlap metrics are descriptive, not acceptance thresholds."]})


def build_spectrum(store, run_id, modes=50, alpha=0.1, subtract_tail=False):
    if not isinstance(modes, int) or not 10 <= modes <= 100:
        raise ValueError("Choose 10–100 relaxation time bins")
    if not math.isfinite(alpha) or not 1e-6 <= alpha <= 100:
        raise ValueError("Choose regularization alpha between 1e-6 and 100")
    _, meta, t, g, indices = _source(store, run_id)
    solved = solve_spectrum(t, g, modes, alpha, subtract_tail)
    tau, weights, reconstruction = solved["tau_s"], solved["weights"], solved["reconstruction"]
    residual = g - reconstruction
    with np.errstate(over="ignore", invalid="ignore"):
        total = float(np.sum(weights))
    if not np.all(np.isfinite(residual)) or not math.isfinite(total):
        raise ValueError("Spectrum total exceeds numerical range")
    return plain({"schema": "v2-spectrum-1", "engine": _engine(), "sources": [meta],
                  "settings": {"modes": modes, "alpha": alpha, "subtract_tail": subtract_tail,
                               "method": "nonnegative ridge on discrete exponential weights",
                               "solver": SOLVER_ID},
                  "solver_diagnostics": solved["diagnostics"],
                  "tail_provenance": {**solved["tail_provenance"],
                                      "slow_modal_weight_fraction": float(np.sum(weights[tau > t.max()]/total)) if total > 0 else None},
                  "tau_s": tau, "modal_weights_mpa": weights, "time_s": t,
                  "observed_mpa": g, "reconstructed_mpa": reconstruction,
                  "retained_row_indices": indices, "residual_mpa": residual,
                  "estimated_plateau_mpa": solved["estimated_plateau"],
                  "relative_rmse": solved["relative_rmse"],
                  "total_modal_weight_mpa": total,
                  "weighted_geometric_tau_s": float(10**np.average(np.log10(tau), weights=weights/total)) if total > 0 else None,
                  "within_observed_time_window": (tau >= t[t>0].min()) & (tau <= t.max()),
                  "limitations": ["Discrete modal weights (MPa), not density per log-time bin.",
                                  "Regularized inverse problem; peaks and out-of-window bins are not proof of distinct molecular processes.",
                                  "Tail subtraction, if selected, is a heuristic, not proof of equilibrium; alpha and grid choice influence the distribution.",
                                  "A zero applied tail offset is not evidence of zero equilibrium modulus. This spectrum and its geometric mean do not establish finite zero-shear viscosity or Tv.",
                                  "Ridge uses the unscaled observation-count loss; identical alpha is not directly comparable across unequal sampling density or point count.",
                                  "Uses measured absolute modulus and original elapsed time, independent of the saved fit parameters."]})


def row_lineage(report):
    """Row-index basis per source. Sessions saved before it was recorded are never given one."""
    return {s["run_id"]: s.get("row_identity", "not_recorded") for s in report["sources"]}


def tts_unqualified(report):
    """Reason per source. Sessions saved before the label existed are read, not rewritten."""
    return {s["run_id"]: reason for s in report["sources"]
            if (reason := s.get("unqualified_reason") or ("legacy_mode_resolution_unverified"
                if s["model"] == "Dual_KWW" else None))}


def advanced_csv(session, section):
    report = session["report"]
    lineage = row_lineage(report)
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    if session["kind"] == "tts" and section == "points":
        unit = "MPa" if report["settings"]["normalization"] == "absolute" else "G/Gref"
        writer.writerow(["run_id", "curve_id", "revision_id", "temperature_c", "a_T",
                         "raw_row_index", "time_s", "shifted_time_s", "modulus_"+unit, "row_identity", "qualification"])
        unqualified = tts_unqualified(report)
        qualification = status([c["run_id"] for c in report["curves"]], unqualified)
        sources = {s["run_id"]: s for s in report["sources"]}
        for c in report["curves"]:
            s = sources[c["run_id"]]
            for row in zip(c["retained_row_indices"], c["time_s"], c["shifted_time_s"], c["modulus"]):
                writer.writerow([c["run_id"], s["curve_id"], s["revision_id"], c["temperature_c"], c["shift_factor"], *row, lineage[c["run_id"]], qualification])
    elif session["kind"] == "tts" and section == "overlap":
        keys = ["run_a", "run_b", "overlap_decades", "grid_points", "supported_fraction", "rmse", "relative_rmse"]
        writer.writerow([*keys, "qualification"])
        unqualified = tts_unqualified(report)
        writer.writerows([*(r[k] for k in keys), status([r["run_a"], r["run_b"]], unqualified)] for r in report["overlaps"])
    elif session["kind"] == "spectrum" and section == "weights":
        writer.writerow(["tau_s", "modal_weight_mpa", "within_observed_time_window"])
        writer.writerows(zip(report["tau_s"], report["modal_weights_mpa"], report["within_observed_time_window"]))
    elif session["kind"] == "spectrum" and section == "diagnostics":
        writer.writerow(["metric", "value"])
        provenance = report.get("tail_provenance")
        if provenance is None:
            writer.writerow(["status", "not_recorded_in_historical_session"])
        else:
            for key in ("status", "point_count", "measured_fraction_of_first",
                        "applied_fraction_of_first", "heuristic_limit_fraction",
                        "slow_modal_weight_fraction"):
                writer.writerow([key, provenance[key]])
        writer.writerow(["estimated_plateau_mpa", report["estimated_plateau_mpa"]])
        writer.writerow(["interpretation", "Applied offset is not proof of equilibrium modulus or finite viscosity"])
    elif session["kind"] == "spectrum" and section == "points":
        writer.writerow(["raw_row_index", "time_s", "observed_mpa", "reconstructed_mpa", "residual_mpa", "row_identity"])
        basis = lineage[report["sources"][0]["run_id"]]
        writer.writerows((*row, basis) for row in zip(report["retained_row_indices"], report["time_s"], report["observed_mpa"], report["reconstructed_mpa"], report["residual_mpa"]))
    else:
        raise ValueError("Unsupported CSV section")
    return buf.getvalue()
