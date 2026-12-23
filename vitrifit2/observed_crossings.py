"""Read-only observed vs fitted normalized-modulus threshold diagnostics.

Thresholds refer to the first *retained* measured modulus, not the relaxing
part after subtraction of plateau and not a reset of model physical time.
"""
from __future__ import annotations

import csv
import io
import json

from can_relax.vendor.kpa_rel_crossings import (
    THRESHOLDS, _blank, _finite, retained as _retained, observed_crossing as _observed,
    model_crossing,
)

from can_relax.core.kinetic_inputs import kinetic_inputs
from can_relax.core.models import TAU_INDICES

from .comparison_points import _safe_cell
from .model_comparison import _verify_fit
from .qualification import saved_choice, status, unqualified_runs

VERSION = "saved-relaxation-crossings-v1"
MAX_RUNS = 500
MAX_TOTAL_RAW_ROWS = 500_000
LIMITATIONS = [
    "Threshold = selected fraction of the first retained measured modulus; no plateau subtraction. Time interval = crossing time minus retained reference time. The model is evaluated in its original elapsed-time coordinate, using the same reference.",
    "Observed crossing is linearly interpolated in elapsed time and modulus between consecutive retained original rows (not a directly measured exact time). Multiple crossings or a subsequent rebound above threshold are ambiguous; a masked crossing bracket is refused. Other masked gaps can hide unobserved behavior.",
    "Not reached means no retained observation at or below the threshold, not a measured relaxation time or proof of an infinite time. Last retained duration is an observation-window marker, not an exact tau or an unconditional physical bound.",
    "Model crossings are roots of the verified full normalized model within the retained time span only. They can lie in a masked gap and are labeled accordingly. A plateau at/above the threshold has no finite modeled crossing. No extrapolation, refitting, rate inference or Tv.",
    "Checks the pinned parsed observation arrays and saved fit evidence, not the original instrument file byte hash. No original files or saved results are modified.",
    "Observed crossings do not depend on fitted-tau eligibility; unresolved fit times are withheld while measured crossings may still be shown. Parent temperature-window exclusions are honored for both. Historical/unverified fit evidence is withheld, but raw retained observations can still be analyzed.",
    "Intrinsic selected fitted tau and full-curve threshold interval generally represent different quantities (especially KWW after trimming, plateaus and multiple modes). Plot symbols and exports separate them; no automatic kinetic regression or comparison of mixed definitions.",
]


def _model_crossing(record, revision, t, g, fraction, indices):
    """Verified parameter extraction and bounded whole-model threshold root."""
    intrinsic = None
    plateau = None
    try:
        verified, _, _, _, _, ref_t, ref_g = _verify_fit(record, revision)
        model = record["model"]
        params = verified["parameters"]
        pos = TAU_INDICES[model]
        component = record["config"].get("component")
        if (component not in (("characteristic",) if len(pos)==1 else ("fast","slow"))
                or record["tau_definition"] != f"fit:{model}:{component}"):
            raise ValueError("Tau definition and selected fit component disagree")
        intrinsic = params[pos[-1 if component=="slow" else 0]]
        stored = record["results"].get("tau_s")
        if not _finite(stored) or intrinsic != stored or intrinsic <= 0:
            raise ValueError("Selected tau differs from verified parameter vector")
        if len(pos)==2 and params[pos[0]] > params[pos[1]]:
            raise ValueError("Fast/slow characteristic-time order is inconsistent")
        betas = [params[1]] if model=="Single_KWW" else [params[2],params[4]] if model=="Dual_KWW" else []
        if any(not .1 <= beta <= 1 for beta in betas):
            raise ValueError("KWW exponent outside saved engine bounds")
        if ref_t != t[0] or ref_g != g[0]:
            raise ValueError("Fit reference differs from retained observation")
        plateau = verified["plateau_mpa"]/ref_g
    except (ValueError, KeyError, TypeError, IndexError, OverflowError, FloatingPointError) as exc:
        return _blank("unverified_fit", str(exc)[:250] if isinstance(exc, ValueError) else "Malformed fit evidence"),None,None
    return model_crossing(model, params, t, fraction, indices, plateau, intrinsic)


def saved_crossing_comparison(store, comparison_id, threshold="one_over_e"):
    if not isinstance(threshold,str) or threshold not in THRESHOLDS:
        raise ValueError("Select one of the explicit normalized-modulus thresholds")
    fraction,label=THRESHOLDS[threshold]
    saved=store.get_comparison(comparison_id)
    ids=saved["run_ids"]
    if saved["mode"]!="kinetics" or not 2<=len(ids)<=MAX_RUNS or len(set(ids))!=len(ids):
        raise ValueError("Select a saved kinetics comparison with 2–500 distinct source fits")
    catalog={r["id"]:r for r in store.list_analysis_runs()}
    if any(r not in catalog for r in ids):
        raise KeyError("Missing selected analysis run")
    selected=[catalog[r] for r in ids]
    if any(not r["is_current"] for r in selected):
        raise ValueError("A selected fit is stale after trimming")
    definitions={r["tau_definition"] for r in selected}
    if len(definitions)!=1:
        raise ValueError("Comparisons require one relaxation-time definition")
    _,eligibility=kinetic_inputs(selected,"tau",saved["settings"].get("windows") or {},
                                 saved_choice(saved["settings"]))
    unqualified=unqualified_runs({"eligibility":eligibility})
    excluded={r["run_id"]:r["reason"] for r in eligibility["excluded"]}
    warnings={}
    for w in eligibility["warnings"]:
        warnings.setdefault(w["run_id"],[]).append(w["reason"])
    rows=[]
    raw_count=0
    for source in selected:
        run_id=source["id"]
        record=store.get_analysis(run_id)
        if not record["is_current"] or record["revision_id"]!=source["revision_id"]:
            raise ValueError("A selected fit is stale after trimming")
        reason=excluded.get(run_id)
        flags=record["results"].get("flags")
        row={k:source[k] for k in ("curve_id","revision_id","sample_id","sample_name","project_name",
                            "model","tau_definition","original_filename","source_curve_id")}
        row.update(run_id=run_id,temperature_c=float(source["temperature_c"]),
                   x_1000_per_k=1000/(float(source["temperature_c"])+273.15),
                   parent_exclusion=reason,eligibility_warnings=warnings.get(run_id,[]),
                   qualification=status([run_id],unqualified) if reason is None else None,
                   fit_flags=[v for v in flags if isinstance(v,str)] if isinstance(flags,list) else [],
                   reference_time_s=None,reference_modulus_mpa=None,threshold_modulus_mpa=None,
                   last_retained_time_s=None,retained_duration_s=None,retained_points=None,
                   internal_mask_gaps=None,intrinsic_tau_s=None,plateau_over_reference=None,fit_plateau_mode=None,
                   observed=_blank("outside_parent_window"),model_crossing=_blank("outside_parent_window"))
        if reason!="temperature_outside_window":
            revision=store.get_curve_revision(record["curve_id"],record["revision_id"])
            raw_count+=len(revision["time_s"])
            if raw_count>MAX_TOTAL_RAW_ROWS:
                raise ValueError("Crossing comparison exceeds 500,000 original observation rows; select fewer fits")
            try:
                indices,t,g=_retained(revision)
            except ValueError as exc:
                row.update(observed=_blank("invalid_observations",str(exc)),
                           model_crossing=_blank("invalid_observations",str(exc)))
            else:
                row.update(reference_time_s=t[0],reference_modulus_mpa=g[0],
                           threshold_modulus_mpa=g[0]*fraction,last_retained_time_s=t[-1],
                           retained_duration_s=t[-1]-t[0],retained_points=len(t),
                           internal_mask_gaps=sum(b!=a+1 for a,b in zip(indices,indices[1:])),
                           observed=_observed(indices,t,g,fraction))
                if reason:
                    row["model_crossing"]=_blank("parent_fit_excluded",reason)
                else:
                    model,intrinsic,plateau=_model_crossing(record,revision,t,g,fraction,indices)
                    row.update(model_crossing=model,intrinsic_tau_s=intrinsic,plateau_over_reference=plateau,
                               fit_plateau_mode=record["config"].get("plateau_mode") if intrinsic is not None else None)
        rows.append(row)
    if any(not store.get_analysis(r)["is_current"] for r in ids):
        raise ValueError("A selected fit is stale after trimming")
    return {"version":VERSION,"comparison_id":saved["id"],"comparison_name":saved["name"],
            "parent_settings":saved["settings"],"tau_definition":next(iter(definitions)),
            "threshold_id":threshold,"threshold_fraction":fraction,"threshold_label":label,
            "rows":rows,"limitations":LIMITATIONS}


def crossing_csv(report):
    common={k:report[k] for k in ("version","comparison_id","comparison_name","threshold_id",
                                "threshold_fraction","threshold_label")}
    common["parent_settings_json"]=json.dumps(report["parent_settings"],sort_keys=True)
    fields=[*common,"run_id","curve_id","revision_id","sample_id","sample_name","project_name",
            "model","tau_definition","original_filename","source_curve_id","temperature_c","x_1000_per_k",
            "parent_exclusion","qualification","reference_time_s","reference_modulus_mpa","threshold_modulus_mpa",
            "last_retained_time_s","retained_duration_s","retained_points","internal_mask_gaps",
            "intrinsic_tau_s","plateau_over_reference","fit_plateau_mode","eligibility_warnings_json","fit_flags_json"]
    crossing_fields=["status","reason","elapsed_interval_s","crossing_time_s","bracket_raw_indices",
                     "bracket_time_s","bracket_modulus_mpa"]
    cols=fields+[prefix+"_"+k for prefix in ("observed","model") for k in crossing_fields]
    buf=io.StringIO(newline="")
    writer=csv.DictWriter(buf,fieldnames=cols)
    writer.writeheader()
    for r in report["rows"]:
        row={k:v for k,v in r.items() if k not in ("observed","model_crossing","fit_flags","eligibility_warnings")}
        row.update(fit_flags_json=json.dumps(r["fit_flags"],ensure_ascii=False),
                   eligibility_warnings_json=json.dumps(r["eligibility_warnings"],ensure_ascii=False))
        for prefix,key in (("observed","observed"),("model","model_crossing")):
            for k,v in r[key].items():
                row[prefix+"_"+k]=json.dumps(v) if isinstance(v,list) else v
        writer.writerow({k:_safe_cell(v) for k,v in (common|row).items()})
    return buf.getvalue()
