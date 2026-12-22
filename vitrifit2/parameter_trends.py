"""Read-only, revision-verified relaxation-fit diagnostics over temperature."""
from __future__ import annotations

import csv
import io
import json
import math

from can_relax.core.kinetic_inputs import kinetic_inputs
from can_relax.core.models import PRONY, TAU_INDICES

from .comparison_points import _safe_cell
from .fit_reliability import EVIDENCE_VERSION
from .model_comparison import _verify_fit
from .qualification import saved_choice, status as qualification_status, unqualified_runs

VERSION = "saved-relaxation-parameter-trends-v1"
MAX_RUNS = 500
METRICS = [
    ("tau_selected_s", "Selected fitted relaxation time", "s", True),
    ("beta", "Single KWW exponent", "1", False),
    ("tau_fast_s", "Fast fitted characteristic time", "s", True),
    ("tau_slow_s", "Slow fitted characteristic time", "s", True),
    ("beta_fast", "Dual KWW fast exponent", "1", False),
    ("beta_slow", "Dual KWW slow exponent", "1", False),
    ("fast_fraction", "Fast branch fraction at model time origin", "1", False),
    ("reference_modulus_mpa", "Modulus at retained reference observation", "MPa", True),
    ("plateau_mpa", "Declared/fitted plateau modulus", "MPa", False),
    ("plateau_over_reference", "Plateau / reference modulus", "1", False),
    ("r2_excluding_reference", "Descriptive R² excluding normalization reference", "1", False),
    ("rmse_normalized", "Normalized RMSE excluding normalization reference", "1", False),
]
METRIC_KEYS = [m[0] for m in METRICS]
LIMITATIONS = [
    "Only source runs retained by the saved comparison's tau eligibility policy are candidates; unresolved or out-of-window tau runs stay excluded for every metric. These are not an unbiased selection of all modulus or beta measurements.",
    "Every plotted point is a verified saved fit, not a new measurement or regression. Stored fit parameters, saved normalized predictions and retained revision observations must agree. No raw instrument file hash is independently verified.",
    "Historical or inconsistent evidence is listed with a reason but never plotted. The stored parent tau is audit-only when verification fails. A missing beta is not zero or one; Maxwell has no fitted KWW exponent.",
    "Groups distinguish sample identity, relaxation model, plateau convention and fixed plateau value. Reference modulus is at the retained reference time, not necessarily the instantaneous or rubbery modulus. Fixed/zero plateau is a model assumption.",
    "Fast/slow denote ordered characteristic time parameters, not tracked modes or chemical processes across temperatures. Loading-origin fractions are model-dependent; they are not normalized fractions at the retained reference time. Fit flags remain visible. No local covariance error bars, averages, interpolation, ranking or mechanism inference.",
]


def _finite_number(v):
    try:
        return type(v) in (int, float) and math.isfinite(v)
    except OverflowError:
        return False


def _snapshot(store, record, row):
    evidence = record["results"].get("reliability")
    if not isinstance(evidence, dict) or evidence.get("schema") != EVIDENCE_VERSION:
        return "unverified_fit", "Missing versioned fit evidence", None, None
    try:
        revision = store.get_curve_revision(record["curve_id"], record["revision_id"])
        verified, _, _, _, _, ref_t, ref_g = _verify_fit(record, revision)
        model = record["model"]
        params = verified["parameters"]
        indices = TAU_INDICES[model]
        component = record["config"].get("component")
        if (component not in (("characteristic",) if len(indices) == 1 else ("fast", "slow"))
                or record["tau_definition"] != f"fit:{model}:{component}"):
            raise ValueError("Saved model and selected tau definition disagree")
        tau = params[indices[0 if component != "slow" else -1]]
        actual = record["results"].get("tau_s")
        if not _finite_number(actual) or actual <= 0 or actual != tau or row["saved_tau_s"] != tau:
            raise ValueError("Saved selected tau differs from verified parameter vector")
        if model in ("Dual_KWW", PRONY):
            if params[indices[0]] > params[indices[-1]]:
                raise ValueError("Fast/slow parameter order is inconsistent")
        betas = [params[1]] if model == "Single_KWW" else [params[2],params[4]] if model == "Dual_KWW" else []
        if any(not 0.1 <= beta <= 1 for beta in betas):
            raise ValueError("KWW exponent outside the saved engine bounds")
        if model == "Single_KWW" and (not _finite_number(record["results"].get("beta"))
                                      or record["results"]["beta"] != params[1]):
            raise ValueError("Saved beta differs from verified parameter vector")
        metrics = dict.fromkeys(METRIC_KEYS)
        plateau = verified["plateau_mpa"]
        metrics.update(tau_selected_s=tau, reference_modulus_mpa=ref_g,
                       plateau_mpa=plateau, plateau_over_reference=plateau/ref_g,
                       r2_excluding_reference=verified["r2_excluding_reference"],
                       rmse_normalized=verified["rmse_normalized"])
        if model == "Single_KWW":
            metrics.update(beta=params[1])
        if model in (PRONY, "Dual_KWW"):
            metrics.update(tau_fast_s=params[indices[0]], tau_slow_s=params[indices[-1]],
                           fast_fraction=params[0])
        if model == "Dual_KWW":
            metrics.update(beta_fast=params[2], beta_slow=params[4])
        if any(v is not None and not _finite_number(v) for v in metrics.values()):
            raise ValueError("Nonfinite verified diagnostic")
        convention = verified["plateau_mode"]
        identity = (row["sample_id"], model, convention, float(record["config"]["fixed_plateau_mpa"]) if convention == "Fixed" else None)
        group = {"sample_id":row["sample_id"],"sample_name":row["sample_name"],"project_name":row["project_name"],
                 "model":model,"plateau_mode":convention,"fixed_plateau_mpa":identity[-1]}
        return "verified", None, {"values":metrics,"reference_time_s":ref_t,"group":group}, identity
    except (ValueError, KeyError, TypeError, IndexError, OverflowError, FloatingPointError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else "Malformed or inconsistent saved fit evidence"
        return "unverified_fit", reason[:250], None, None


def saved_parameter_trends(store, comparison_id):
    saved = store.get_comparison(comparison_id)
    ids = saved["run_ids"]
    if saved["mode"] != "kinetics":
        raise ValueError("Select a saved kinetics comparison")
    if not 2 <= len(ids) <= MAX_RUNS or len(set(ids)) != len(ids):
        raise ValueError("Select 2–500 distinct saved source fits")
    catalog = {r["id"]: r for r in store.list_analysis_runs()}
    if any(r not in catalog for r in ids):
        raise KeyError("Missing selected analysis run")
    selected = [catalog[r] for r in ids]
    if any(not r["is_current"] for r in selected):
        raise ValueError("A selected fit is stale after trimming")
    definitions = {r["tau_definition"] for r in selected}
    if len(definitions) != 1:
        raise ValueError("Comparisons require one relaxation-time definition")
    _, eligibility = kinetic_inputs(selected, "tau", saved["settings"].get("windows") or {},
                                    saved_choice(saved["settings"]))
    unqualified = unqualified_runs({"eligibility": eligibility})
    included = {r["run_id"]:r for r in eligibility["included"]}
    excluded = {r["run_id"]:r for r in eligibility["excluded"]}
    warnings = {}
    for w in eligibility["warnings"]:
        warnings.setdefault(w["run_id"], []).append(w["reason"])
    rows, groups, group_ids = [], [], {}
    for source in selected:
        run_id = source["id"]
        record = store.get_analysis(run_id)
        if not record["is_current"] or record["revision_id"] != source["revision_id"]:
            raise ValueError("A selected fit is stale after trimming")
        result = record["results"]
        flags = result.get("flags")
        flags = [f for f in flags if isinstance(f, str)] if isinstance(flags, list) else []
        row = {k:source[k] for k in ("curve_id","revision_id","sample_id","sample_name","project_name",
                "model","tau_definition","original_filename","source_curve_id")}
        row.update(run_id=run_id,temperature_c=float(source["temperature_c"]),
                   x_1000_per_k=1000/(float(source["temperature_c"])+273.15),
                   saved_tau_s=included[run_id]["value"] if run_id in included else None,
                   eligibility_warnings=warnings.get(run_id, []),fit_flags=flags,
                   qualification=qualification_status([run_id], unqualified) if run_id in included else None,
                   status="parent_excluded",reason=excluded.get(run_id,{}).get("reason"),
                   group_id=None,reference_time_s=None,plateau_mode=None,values=dict.fromkeys(METRIC_KEYS))
        if run_id in included:
            status, reason, snapshot, identity = _snapshot(store, record, row)
            row.update(status=status,reason=reason)
            if snapshot is not None:
                if identity not in group_ids:
                    gid = "g"+str(len(groups)+1)
                    group_ids[identity] = gid
                    groups.append(snapshot["group"] | {"group_id":gid})
                row.update(group_id=group_ids[identity],reference_time_s=snapshot["reference_time_s"],
                           plateau_mode=snapshot["group"]["plateau_mode"],values=snapshot["values"])
        rows.append(row)
    # Recheck the entire saved selection, including excluded/unverified fits.
    if any(not store.get_analysis(r)["is_current"] for r in ids):
        raise ValueError("A selected fit is stale after trimming")
    return {"version":VERSION,"comparison_id":saved["id"],"comparison_name":saved["name"],
            "parent_settings":saved["settings"],"tau_definition":next(iter(definitions)),
            "metrics":[{"key":key,"label":label,"unit":unit,"positive_log_axis":log}
                       for key,label,unit,log in METRICS],
            "groups":groups,"rows":rows,"limitations":LIMITATIONS}


def parameter_trends_csv(report):
    """One row per selected run, including invalid/excluded provenance."""
    common = {k:report[k] for k in ("version","comparison_id","comparison_name")}
    common["parent_settings_json"]=json.dumps(report["parent_settings"],sort_keys=True)
    cols = [*common,"run_id","curve_id","revision_id","sample_id","sample_name","project_name",
            "original_filename","source_curve_id","temperature_c","x_1000_per_k","model","tau_definition",
            "status","reason","qualification","saved_tau_s","group_id","plateau_mode","reference_time_s",
            *METRIC_KEYS,"fit_flags_json","eligibility_warnings_json"]
    buf=io.StringIO(newline="")
    writer=csv.DictWriter(buf,fieldnames=cols)
    writer.writeheader()
    for row in report["rows"]:
        values = {k:v for k,v in row.items() if k not in ("values","fit_flags","eligibility_warnings")}
        values.update(row["values"])
        values.update(fit_flags_json=json.dumps(row["fit_flags"],ensure_ascii=False),
                      eligibility_warnings_json=json.dumps(row["eligibility_warnings"],ensure_ascii=False))
        writer.writerow({k:_safe_cell(v) for k,v in (common | values).items()})
    return buf.getvalue()
