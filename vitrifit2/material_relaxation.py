"""Read-only relaxation-run adapter and conservative optional matrix kinetics."""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
import math

import numpy as np
from scipy.stats import t as student_t

from can_relax.core.kinetic_inputs import LEGACY_MODES_UNVERIFIED, MODES_UNRESOLVED, kinetic_inputs
from can_relax.core.models import TAU_INDICES
from .timing import one_over_e, retained_indices
from .arrhenius_policy import MEAN_POLICY, LIMITATIONS, fit_arrhenius, r2_diagnostics, temperature_means
from .persistence import _json

TECHNIQUE = "Stress relaxation"
NUMERIC_ORIGIN = "vitrifit-numeric-dataset-v1"
SOURCE_KEYS = {"dataset_id", "dataset_sha256", "source_sha256", "payload_sha256", "dataset_title", "mapping", "columns"}
AUDIT_KEYS = {
    "technique", "parser", "canonical_units", "curve_count", "curve_quality", "import_warnings",
    "import_requires_review", "preview_sha256", "preview_curve_count", "review_warnings_acknowledged",
}
RELAXATION_LIMITS = [
    "Relaxation columns are sample-level pinned curves, not identified specimen records. Conditions are only those recorded on import.",
    "Fitted tau, its model/component/plateau policy, and first-observation-relative 1/e crossing are distinct. Never pool them.",
    "Arrhenius is opt-in and conditional on the operator confirming experimental compatibility. Groups separate sample, exact fit configuration and recorded conditions.",
    "Only current-at-save fitted tau passing the window, pinned-observation and unresolved-mode checks enters a regression; other fit warnings still require review. At least three distinct temperatures are required; uncertainty is conditional on fitted tau.",
    LIMITATIONS,
]


def _finite(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _digest(obj):
    return hashlib.sha256(_json(obj).encode()).hexdigest()


def _comparable(config, conditions):
    """Fit method and experimental conditions, without what only identifies one source.

    A workbook fit records its dataset, column mapping (with temperature and rows) and digests. An import
    records when assumed units were acknowledged. None of these is a method or a condition of the test.
    """
    conditions = dict(conditions)
    if conditions.get("origin") == NUMERIC_ORIGIN:
        conditions = {k: v for k, v in conditions.items() if k not in SOURCE_KEYS}
        config = {k: v for k, v in config.items() if k not in SOURCE_KEYS}
    units = conditions.get("unit_assumptions")
    if isinstance(units, dict):
        conditions["unit_assumptions"] = {k: v for k, v in units.items() if k != "acknowledged_at"}
    return config, conditions


def relaxation_catalog(store):
    with store._db() as db:
        rows = db.execute("""
          SELECT a.id AS analysis_id,a.curve_id AS measurement_id,a.model,a.tau_definition,
                 a.revision_id,a.created_at,c.temperature_c,c.source_curve_id,
                 c.active_revision_id,e.original_filename AS source_filename,e.metadata_json,a.config_json,s.id AS sample_id,
                 s.name AS sample_name,p.name AS project_name
          FROM analysis_runs a JOIN curves c ON c.id=a.curve_id
          JOIN experiments e ON e.id=c.experiment_id JOIN samples s ON s.id=e.sample_id
          JOIN projects p ON p.id=s.project_id ORDER BY p.name,s.name,c.temperature_c,a.created_at,a.id
        """).fetchall()
    catalog = []
    for record in rows:
        row = dict(record)
        metadata = json.loads(row.pop("metadata_json"))
        config = json.loads(row.pop("config_json"))
        if not isinstance(metadata, dict) or not isinstance(config, dict):
            continue
        catalog.append({**row, "source_kind": "relaxation", "technique": TECHNIQUE,
                        "specimen_label": "Sample-level curve " + row["source_curve_id"],
                        "algorithm_version": "saved_relaxation_fit",
                        "is_current": row["revision_id"] == row["active_revision_id"],
                        "measurement_conditions": {k:v for k,v in metadata.items() if k not in AUDIT_KEYS},
                        "config": config})
    return catalog


def load_relaxation_source(store, run_id):
    run = store.get_analysis(run_id)
    revision = store.get_curve_revision(run["curve_id"], run["revision_id"])
    with store._db() as db:
        exp = store._require(db, "experiments", revision["experiment_id"])
        sample = store._require(db, "samples", exp["sample_id"])
        project = store._require(db, "projects", sample["project_id"])
        created = store._require(db, "analysis_runs", run_id)["created_at"]
    raw = store.get_original_file(exp["id"])
    metadata = json.loads(exp["metadata_json"])
    config = run["config"]
    result = run["results"]
    if not all(isinstance(obj, dict) for obj in (metadata, config, result)):
        raise ValueError("Saved relaxation provenance is invalid")
    conditions = {k: v for k, v in metadata.items() if k not in AUDIT_KEYS}
    evidence = result.get("reliability")
    evidence_summary = ({k: evidence.get(k) for k in ("schema", "engine", "plateau_mode", "plateau_mpa", "local_standard_errors", "uncertainty", "mode_resolution", "covariance_parameter_names", "limitations")} if isinstance(evidence, dict) else None)
    # Hash the actual frozen analysis and full revision, excluding the mutable
    # current-revision indicator. The original file digest alone is not enough.
    run_digest = _digest({k: v for k, v in run.items() if k != "is_current"})
    source = {
        "source_kind": "relaxation", "analysis_id": run_id, "created_at": created,
        "project_id": project["id"], "project_name": project["name"],
        "sample_id": sample["id"], "sample_name": sample["name"], "specimen_id": None,
        "specimen_label": "Sample-level curve " + revision["source_curve_id"],
        "specimen_metadata": {}, "measurement_id": run["curve_id"],
        "technique": TECHNIQUE, "method": "stress_relaxation", "algorithm_version": "saved_relaxation_fit",
        "measurement_conditions": conditions, "experiment_metadata": metadata,
        "source_file_id": exp["id"], "source_filename": exp["original_filename"],
        "source_sha256": hashlib.sha256(raw).hexdigest(), "source_byte_count": len(raw),
        "experiment_id": exp["id"], "curve_id": run["curve_id"],
        "source_curve_id": revision["source_curve_id"], "revision_id": run["revision_id"],
        "revision_sha256": _digest({k: v for k, v in revision.items() if k != "raw_indices"}), "run_sha256": run_digest,
        "is_current_at_save": run["is_current"], "temperature_c": revision["temperature_c"],
        "model": run["model"], "tau_definition": run["tau_definition"], "config": config,
        "fit_flags": result.get("flags", []), "fit_flag_codes": result.get("flag_codes"),
        "fit_reliability": evidence_summary,
    }
    return source, run, revision


def _policy_reason(source, run, time, modulus):
    r, config = run["results"], run["config"]
    component = config.get("component")
    model = run["model"]
    if not run["is_current"]:
        return "stale_revision"
    if model not in TAU_INDICES or component not in (
            ("characteristic",) if len(TAU_INDICES[model]) == 1 else ("fast", "slow")):
        return "unverified_model_component"
    if run["tau_definition"] != f"fit:{model}:{component}":
        return "unverified_tau_definition"
    if config.get("plateau_mode") not in ("Zero", "Fit", "Fixed"):
        return "unverified_plateau_policy"
    if model == "Dual_KWW" and config.get("plateau_mode") != "Zero":
        return "unverified_plateau_policy"
    if config.get("plateau_mode") == "Fixed" and (not _finite(config.get("fixed_plateau_mpa")) or not 0 <= config["fixed_plateau_mpa"] < modulus[0]):
        return "invalid_fixed_plateau"
    if config.get("origin") != "original_elapsed_time" or config.get("preprocessing") != "manual_per_curve_mask":
        return "unverified_time_origin"
    if not _finite(r.get("tau_s")) or r["tau_s"] <= 0:
        return "invalid_tau"
    if len(time) < 8 or not np.all(np.diff(time) > 0) or np.any(modulus <= 0):
        return "invalid_retained_time_window"
    try:
        _, meta = kinetic_inputs([{**run, "sample_id": source["sample_id"],
                                   "temperature_c": source["temperature_c"]}])
        reason = meta["excluded"][0]["reason"] if meta["excluded"] else None
        if reason == MODES_UNRESOLVED:
            return "unresolved_multimode_fit"
        if reason and reason != LEGACY_MODES_UNVERIFIED:
            return reason
        # An explicit flag on an older fit says more than its missing mode check.
        if len(TAU_INDICES[model]) > 1 and any(
                phrase in flag for flag in (r.get("flags") or []) for phrase in (
                    "modes may be unresolved", "component below 5% amplitude")):
            return "unresolved_multimode_fit"
        if reason:
            return reason
        if meta["warnings"]:
            return meta["warnings"][0]["reason"]
        fit_t = np.asarray(r["fit_time_s"], dtype=float)
        fit_g = np.asarray(r["fit_normalized_observed"], dtype=float)
        indices = np.searchsorted(time, fit_t)
        if (fit_t.ndim != 1 or len(fit_t) < 8 or fit_t.shape != fit_g.shape
                or not np.all(np.isfinite(fit_t)) or not np.all(np.isfinite(fit_g))
                or fit_t[0] != time[0] or fit_t[-1] != time[-1]
                or not np.all(np.diff(fit_t) > 0) or np.any(indices >= len(time))
                or r.get("reference_time_s") != time[0] or r.get("reference_modulus_mpa") != modulus[0]
                or r.get("revision_id") != run["revision_id"]
                or not np.array_equal(time[indices], fit_t)
                or not np.allclose(modulus[indices]/modulus[0], fit_g, rtol=1e-12, atol=0)):
            return "fit_revision_mismatch"
        params = r["parameters"]
        taus = [params[i] for i in TAU_INDICES[model]]
        if any(not _finite(t) or t <= 0 for t in taus):
            return "invalid_component_tau"
        selected = taus[-1] if component == "slow" else taus[0]
        if not math.isclose(selected, r["tau_s"], rel_tol=1e-10, abs_tol=0):
            return "inconsistent_selected_tau"
        if any(t < time[0] or t > time[-1] for t in taus):
            return "tau_outside_window"
        if len(taus) > 1 and taus[0] >= taus[-1]:
            return "unresolved_multimode_fit"
    except (ValueError, TypeError, KeyError, IndexError, OverflowError):
        return "unverified_fit_provenance"
    return None


def relaxation_rows(source, run, revision):
    r = run["results"]
    mask = np.asarray(revision["mask"], dtype=bool)
    t = np.asarray(revision["time_s"], dtype=float)[mask]
    g = np.asarray(revision["modulus_mpa"], dtype=float)[mask]
    temp = source["temperature_c"]
    if not _finite(temp) or temp <= -273.15 or not len(t) or not np.all(np.isfinite(t)) or not np.all(np.isfinite(g)):
        raise ValueError("Invalid saved relaxation observations")
    reason = _policy_reason(source, run, t, g)
    source["kinetic_eligibility"] = {"eligible": reason is None, "reason": reason}
    config = run["config"]
    policy = (f"{run['tau_definition']}; plateau: {config.get('plateau_mode', 'unknown')}"
              + (f" ({config.get('fixed_plateau_mpa')} MPa)" if config.get("plateau_mode") == "Fixed" else ""))
    # Segregate even differing hidden policies; group labels retain the explicit definition.
    signature = _digest({"model": run["model"], "definition": run["tau_definition"],
                         "config": _comparable(config, source["measurement_conditions"])[0]})
    policy += " · cfg " + signature[:8]
    rows = []

    def add(metric, label, unit, value, detail, status=None, index=None):
        available = _finite(value)
        rows.append({"analysis_id": source["analysis_id"], "metric": metric,
                     "label": label, "unit": unit, "value": float(value) if available else None,
                     "status": status or ("available" if available else "not_determined"),
                     "target_temperature_c": None, "actual_temperature_c": float(temp),
                     "temperature_offset_c": None, "observation_index": index, "detail": detail})

    tau = r.get("tau_s")
    add("relax_fit_tau:" + signature, "Fitted τ · " + policy, "s",
        tau if _finite(tau) and tau > 0 else None,
        "Stored fit, not a measured crossing. " + ("Kinetic exclusion: " + reason if reason else "Eligible under stored-fit window policy."),
        "kinetic_excluded" if reason and _finite(tau) and tau > 0 else None)
    add("relax_beta:" + signature, "KWW β · " + policy, "1",
        r.get("beta") if run["model"] == "Single_KWW" and _finite(r.get("beta")) and 0 < r["beta"] <= 1 else None,
        "Stored single-KWW stretch exponent; other models have no single β.")
    add("relax_r2:" + signature, "Fit R² · " + policy, "1", r.get("r2"), "Stored fit diagnostic, not proof of a physical mechanism.")
    evidence = source["fit_reliability"]
    add("relax_fit_plateau:" + signature, "Fitted plateau · " + policy, "MPa",
        evidence.get("plateau_mpa") if evidence and evidence.get("plateau_mode") == config.get("plateau_mode") and _finite(evidence.get("plateau_mpa")) and evidence["plateau_mpa"] >= 0 else None,
        "Saved model plateau; not verified equilibrium or rubbery plateau. Zero/Fixed may be imposed.")
    kept = retained_indices(revision)
    crossing = one_over_e(kept, t, g)
    crossing_detail = "Crossing status: " + crossing["status"]
    if crossing["bracket_raw_indices"]:
        left, right = crossing["bracket_raw_indices"]
        crossing_detail += f"; bracket original rows {left}–{right} (zero-based)."
    add("relax_raw_1e", "First-retained-observation 1/e interval", "s",
        crossing["elapsed_interval_s"],
        "Linear interpolation within a unique observed downward crossing; relative to first retained observation. Not fitted τ. "
        + crossing_detail,
        None if crossing["status"] == "observed_interpolation" else "not_captured")
    add("relax_reference_modulus", "First retained modulus (see conditions)", "MPa", float(g[0]),
        "First included measured modulus; not equilibrium modulus or rubbery plateau.", index=int(kept[0]))
    add("relax_final_modulus", "Last retained modulus (see conditions)", "MPa", float(g[-1]),
        "Last included measured value; not equilibrium modulus.", index=int(kept[-1]))
    add("relax_retained_duration", "Retained observation span", "s", float(t[-1]-t[0]) if np.all(np.diff(t)>0) else None,
        "Last included time minus first included time; gaps in mask may exist.")
    return rows


def arrhenius_groups(sources, rows):
    by_id = {r["analysis_id"]: r for r in rows if r["metric"].startswith("relax_fit_tau:")}
    buckets = defaultdict(list)
    for source in sources:
        if source.get("source_kind") == "relaxation":
            key = _json([source["sample_id"], source["model"], source["tau_definition"],
                         *_comparable(source["config"], source["measurement_conditions"])])
            buckets[key].append(source)
    groups = []
    for key, entries in sorted(buckets.items()):
        first = entries[0]
        config, conditions = _comparable(first["config"], first["measurement_conditions"])
        included, excluded = [], []
        for s in entries:
            row = by_id[s["analysis_id"]]
            if s["kinetic_eligibility"]["eligible"]:
                included.append({"run_id": s["analysis_id"], "temperature_c": s["temperature_c"],
                                 "tau_s": row["value"]})
            else:
                excluded.append({"run_id": s["analysis_id"], "temperature_c": s["temperature_c"],
                                 "reason": s["kinetic_eligibility"]["reason"]})
        temps = [r["temperature_c"] for r in included]
        taus = [r["tau_s"] for r in included]
        n = len(set(temps))
        group = {"group_id": hashlib.sha256(key.encode()).hexdigest(), "project_id": first["project_id"],
                 "project_name": first["project_name"], "sample_id": first["sample_id"],
                 "sample_name": first["sample_name"], "model": first["model"], "tau_definition": first["tau_definition"],
                 "config": config, "measurement_conditions": conditions,
                 "operator_confirmed_compatibility": True, "policy": MEAN_POLICY,
                 "included": included, "excluded": excluded, "n_distinct_temperatures": n,
                 "temperature_means": temperature_means(temps, taus),
                 "temperature_range_c": [min(temps), max(temps)] if temps else None,
                 "status": "insufficient_temperatures", "ea_kj_mol": None, "ea_ci95_kj_mol": None,
                 "r2_regression": None, "r2_observations": None,
                 "warning": "At least three distinct eligible measured temperatures required."}
        if n >= 3:
            try:
                fit = fit_arrhenius(temps, taus, MEAN_POLICY)
                ea, stderr = float(fit["Ea"]), float(fit["Ea_std"])
                margin = float(student_t.ppf(.975, n-2)) * stderr
                if not all(math.isfinite(v) for v in (ea, stderr, margin, ea-margin, ea+margin, float(fit["Params"]["slope"]), float(fit["Params"]["intercept"]))):
                    raise ValueError("Nonfinite regression")
                diag = r2_diagnostics(fit, temps, taus, MEAN_POLICY)
                if len({m["mean_ln_tau"] for m in group["temperature_means"]}) == 1:
                    diag["r2_regression"] = None
                group.update(status="available", ea_kj_mol=ea, ea_ci95_kj_mol=[ea-margin, ea+margin],
                             ea_std_kj_mol=stderr, slope= float(fit["Params"]["slope"]),
                             intercept=float(fit["Params"]["intercept"]), **diag,
                             warning="Conditional apparent Arrhenius slope; no mechanism or uncertainty of individual fitted τ established."
                             + (" Only three temperatures: weak CI (df=1)." if n == 3 else ""))
            except (ValueError, TypeError, OverflowError, FloatingPointError, ZeroDivisionError):
                group.update(status="regression_unavailable", warning="Regression could not be evaluated on these observations.")
        if not conditions or set(conditions) <= {"origin", "source_kind"}:
            group["warning"] += " Experimental conditions are not recorded; operator confirmation is not independent verification."
        groups.append(group)
    return groups


def verify_relaxation_source(store, source):
    try:
        current, _, _ = load_relaxation_source(store, source["analysis_id"])
    except (KeyError, ValueError) as exc:
        raise IOError("Pinned relaxation source is missing or invalid") from exc
    for key in ("run_sha256", "revision_sha256", "source_sha256", "source_file_id"):
        if current[key] != source[key]:
            raise IOError("Saved material matrix relaxation source integrity check failed")
