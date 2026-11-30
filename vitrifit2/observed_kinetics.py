"""Observed threshold interval Arrhenius diagnostics, independent of fitted tau."""
from __future__ import annotations

import csv
import io
import json
import math
import sys
from itertools import combinations

from scipy.stats import t as student_t

from can_relax.core.kinetic_inputs import require_unique_curves
from can_relax.core.kinetics import R_GAS
from .arrhenius_policy import temperature_means
from .comparison_points import _safe_cell
from .kinetic_prediction import _celsius
from .observed_crossings import THRESHOLDS, MAX_RUNS, MAX_TOTAL_RAW_ROWS, _retained, _observed, _blank

VERSION = "observed-threshold-arrhenius-v1"
POLICY = "equal_temperature_mean_ln_observed_interval_v1"
LIMITATIONS = [
    "Source selection is the saved comparison's unique current curve revisions and parent temperature windows only. No fitted tau, fitted-model prediction, fitted-tau eligibility flag or model parameter is used to calculate observed crossing times or regressions.",
    "An interval is time from the first retained measured modulus to the selected fraction of that modulus, with linear interpolation in a consecutive original-row bracket; no plateau subtraction or time-origin reset. Missing, rebound/ambiguous, invalid and masked-bracket results are excluded, not imputed.",
    "Unreached observations are not ordinary times and are not included in this slope (no survival/censoring model). Selective exclusion and different measurement windows can bias the slope; report coverage and exclusions.",
    "Only exact stored equal-temperature means of ln(interval/s) enter OLS, independent of replicate count. R² for means and individual scatter are different diagnostics. Conditional Ea uncertainty omits crossing interpolation, measurement, replicate heteroscedasticity, selection and window uncertainty. Two-temperature or nearly exact lines have no estimated CI.",
    "Operator confirms comparability of specimen/protocol/reference and explicitly chooses windows. Different retained reference times and internal masked gaps may affect the results. Overlapping windows reuse evidence; no automatic breakpoint, mechanistic inference, significance test, fitted-tau comparison, viscosity, Tv or extrapolation.",
]


def _selection(store, comparison_id):
    saved=store.get_comparison(comparison_id)
    ids=saved["run_ids"]
    if saved["mode"]!="kinetics" or not 2<=len(ids)<=MAX_RUNS or len(set(ids))!=len(ids):
        raise ValueError("Select a saved kinetics comparison with 2–500 distinct source runs")
    catalog={r["id"]:r for r in store.list_analysis_runs()}
    if any(r not in catalog for r in ids):
        raise KeyError("Missing selected analysis run")
    sources=[catalog[r] for r in ids]
    require_unique_curves(sources)
    if any(not r["is_current"] for r in sources):
        raise ValueError("A selected fit is stale after trimming")
    parent_windows=saved["settings"].get("windows") or {}
    if not isinstance(parent_windows,dict):
        raise ValueError("Saved temperature windows are invalid")
    rows=[]
    for s in sources:
        try:
            temp=float(s["temperature_c"])
        except (ValueError,TypeError,OverflowError) as exc:
            raise ValueError("Saved temperatures must be finite and above absolute zero") from exc
        if not math.isfinite(temp) or temp<=-273.15:
            raise ValueError("Saved temperatures must be finite and above absolute zero")
        bounds=parent_windows.get(s["sample_id"])
        outside=False
        if bounds is not None:
            try:
                lo,hi=map(float,bounds)
                valid=math.isfinite(lo) and math.isfinite(hi) and lo<=hi
            except (ValueError,TypeError,OverflowError):
                valid=False
            if not valid:
                raise ValueError("Saved temperature window is invalid")
            outside=not lo<=temp<=hi
        row={k:s[k] for k in ("curve_id","revision_id","sample_id","sample_name","project_name",
                              "original_filename","source_curve_id")}
        rows.append(row|{"run_id":s["id"],"temperature_c":temp,"x_1000_per_k":1000/(temp+273.15),
                         "parent_excluded":outside})
    return saved,rows


def _catalog(rows):
    samples={}
    for row in rows:
        s=samples.setdefault(row["sample_id"],{"sample_id":row["sample_id"],"sample_name":row["sample_name"],
              "project_name":row["project_name"],"n_parent_selected":0,"parent_temperatures_c":[]})
        s["n_parent_selected"]+=1
        if not row["parent_excluded"]:
            s["parent_temperatures_c"].append(row["temperature_c"])
    for s in samples.values():
        temps=sorted(set(s["parent_temperatures_c"]))
        s.update(parent_temperatures_c=temps,parent_temperature_range_c=[temps[0],temps[-1]] if temps else None)
    return list(samples.values())


def observed_kinetics_catalog(store, comparison_id):
    saved,rows=_selection(store,comparison_id)
    return {"comparison_id":saved["id"],"comparison_name":saved["name"],"samples":_catalog(rows),
            "thresholds":[{"id":key,"label":label,"fraction":fraction} for key,(fraction,label) in THRESHOLDS.items()]}


def _bounds(windows, allowed):
    if not isinstance(windows,list) or not 1<=len(windows)<=6:
        raise ValueError("Select one to six temperature windows")
    specs=[]
    for w in windows:
        if not isinstance(w,dict) or set(w)!={"min_c","max_c"}:
            raise ValueError("Each window requires min_c and max_c")
        lo,hi=_celsius(w["min_c"]),_celsius(w["max_c"])
        if not allowed[0]<=lo<hi<=allowed[1]:
            raise ValueError("Every window must have min < max inside the selected parent's temperature range")
        if (lo,hi) in specs:
            raise ValueError("Duplicate temperature window")
        specs.append((lo,hi))
    return specs


def _raw_rows(store, rows, fraction):
    raw_count=0
    output=[]
    for row in rows:
        record=store.get_analysis(row["run_id"])
        if not record["is_current"] or record["revision_id"]!=row["revision_id"]:
            raise ValueError("A selected fit is stale after trimming")
        result=dict(row,reference_time_s=None,reference_modulus_mpa=None,threshold_modulus_mpa=None,
                    retained_duration_s=None,internal_mask_gaps=None,observed=_blank("outside_parent_window"),
                    ln_interval=None)
        if not row["parent_excluded"]:
            rev=store.get_curve_revision(row["curve_id"],row["revision_id"])
            raw_count+=len(rev["time_s"])
            if raw_count>MAX_TOTAL_RAW_ROWS:
                raise ValueError("Observed kinetics exceeds 500,000 original rows; select fewer runs")
            try:
                indices,t,g=_retained(rev)
            except ValueError as exc:
                result["observed"]=_blank("invalid_observations",str(exc))
            else:
                observed=_observed(indices,t,g,fraction)
                result.update(reference_time_s=t[0],reference_modulus_mpa=g[0],
                              threshold_modulus_mpa=g[0]*fraction,retained_duration_s=t[-1]-t[0],
                              internal_mask_gaps=sum(b!=a+1 for a,b in zip(indices,indices[1:])),
                              observed=observed)
                if observed["status"]=="observed_interpolation":
                    result["ln_interval"]=math.log(observed["elapsed_interval_s"])
        output.append(result)
    return output


def _fit_window(rows, lo, hi, index):
    membership=[]
    points=[]
    for r in rows:
        if r["parent_excluded"]:
            reason="outside_parent_window"
        elif not lo<=r["temperature_c"]<=hi:
            reason="outside_selected_window"
        elif r["observed"]["status"]!="observed_interpolation":
            reason=r["observed"]["status"]
        else:
            reason=None
            points.append(r)
        membership.append({"run_id":r["run_id"],"revision_id":r["revision_id"],
                           "included":reason is None,"reason":reason})
    temps=[p["temperature_c"] for p in points]
    times=[p["observed"]["elapsed_interval_s"] for p in points]
    raw_means=temperature_means(temps,times)
    means=[{"temperature_c":m["temperature_c"],"x_1000_per_k":1000/(m["temperature_c"]+273.15),
            "mean_ln_interval":m["mean_ln_tau"],"n_replicates":m["n_replicates"]} for m in raw_means]
    n=len(means)
    refs=[p["reference_time_s"] for p in points]
    warnings=[]
    result={"window_index":index,"min_c":lo,"max_c":hi,"membership":membership,
            "n_observations":len(points),"n_distinct_temperatures":n,
            "retained_temperature_range_c":[min(temps),max(temps)] if temps else None,
            "reference_time_range_s":[min(refs),max(refs)] if refs else None,
            "temperature_means":means,"status":"insufficient_distinct_temperatures",
            "Ea_kj_mol":None,"Ea_std_kj_mol":None,"Ea_ci95_kj_mol":None,"ci_df":None,
            "slope_k":None,"intercept":None,"r2_temperature_means":None,"r2_observations":None,
            "fitted_curve":None,"warnings":warnings}
    if len(set(refs))>1:
        warnings.append("Different retained reference times among included curves; the interval is not an intrinsic tau.")
    if any(p["internal_mask_gaps"] for p in points):
        warnings.append("Included curves contain other masked gaps; hidden events cannot be ruled out.")
    no_reach=sum(m["reason"]=="not_reached" for m in membership)
    if no_reach:
        warnings.append(f"{no_reach} selected curve(s) did not reach threshold; complete-case slope may be selection-biased.")
    if n<2:
        return result
    xs=[m["x_1000_per_k"] for m in means]
    ys=[m["mean_ln_interval"] for m in means]
    xbar=math.fsum(xs)/n
    ybar=math.fsum(ys)/n
    dx=[x-xbar for x in xs]
    dy=[y-ybar for y in ys]
    sxx=math.fsum(v*v for v in dx)
    if sxx<=0 or not math.isfinite(sxx):
        result["status"]="numerically_unavailable"
        warnings.append("Inverse-temperature predictor has no resolved variation.")
        return result
    beta=math.fsum(x*y for x,y in zip(dx,dy))/sxx  # slope vs 1000/T
    slope=1000*beta
    ea=beta*R_GAS  # R in J/mol/K; x=1000/T gives Ea in kJ/mol
    intercept=ybar-beta*xbar
    if not all(math.isfinite(v) for v in (beta,slope,ea,intercept)):
        result["status"]="numerically_unavailable"
        warnings.append("Regression parameters are outside numeric range.")
        return result
    prediction=lambda x:ybar+beta*(x-xbar)
    residuals=[y-prediction(x) for x,y in zip(xs,ys)]
    sse=math.fsum(v*v for v in residuals)
    grid=[min(xs)+(max(xs)-min(xs))*i/99 for i in range(100)]
    grid[0],grid[-1]=min(xs),max(xs)
    pred=[prediction(x) for x in grid]
    if not all(math.isfinite(v) for v in pred+[sse]):
        result["status"]="numerically_unavailable"
        return result
    result.update(status="available",Ea_kj_mol=ea,slope_k=slope,intercept=intercept,
                  fitted_curve={"x_1000_per_k":grid,"ln_interval":pred,
                    "measured_window_c":[min(temps),max(temps)],"extrapolated":False})
    if beta<=0:
        warnings.append("Nonpositive slope; slowing on cooling not established.")
    if n==2:
        warnings.append("Two-temperature slope only; R² and conditional Ea uncertainty withheld.")
        return result
    sst=math.fsum(v*v for v in dy)
    raw_y=[p["ln_interval"] for p in points]
    ym=math.fsum(raw_y)/len(raw_y)
    obs_sst=math.fsum((y-ym)**2 for y in raw_y)
    obs_sse=math.fsum((p["ln_interval"]-prediction(p["x_1000_per_k"]))**2 for p in points)
    def r2(err,total):
        score=1-err/total if total>0 else None
        return score if score is not None and math.isfinite(score) else None
    result.update(r2_temperature_means=r2(sse,sst),r2_observations=r2(obs_sse,obs_sst))
    if n==3:
        warnings.append("Only one residual degree of freedom; conditional interval is weak evidence.")
    floor=64*sys.float_info.epsilon*max(1.,*(abs(y) for y in ys))
    if max(map(abs,residuals))<=floor:
        warnings.append("Residual variation is not numerically resolved; no conditional Ea interval.")
        return result
    se=R_GAS*math.sqrt((sse/(n-2))/sxx)
    margin=float(student_t.ppf(.975,n-2))*se
    ends=[ea-margin,ea+margin]
    if math.isfinite(se) and all(math.isfinite(v) for v in ends) and se>0:
        result.update(Ea_std_kj_mol=se,Ea_ci95_kj_mol=ends,ci_df=n-2)
    else:
        warnings.append("Conditional Ea interval numerically unavailable.")
    return result


def observed_kinetics(store, comparison_id, sample_id, threshold, windows, confirmed_comparable):
    if confirmed_comparable is not True:
        raise ValueError("Confirm comparable specimen/protocol and retained reference convention")
    if not isinstance(threshold,str) or threshold not in THRESHOLDS:
        raise ValueError("Select an explicit normalized-modulus threshold")
    saved,rows=_selection(store,comparison_id)
    sample=next((s for s in _catalog(rows) if s["sample_id"]==sample_id),None)
    if sample is None or len(sample["parent_temperatures_c"])<2:
        raise ValueError("Select a sample with at least two distinct parent-window temperatures")
    specs=_bounds(windows,sample["parent_temperature_range_c"])
    fraction,label=THRESHOLDS[threshold]
    sources=_raw_rows(store,[r for r in rows if r["sample_id"]==sample_id],fraction)
    results=[_fit_window(sources,lo,hi,i) for i,(lo,hi) in enumerate(specs,1)]
    overlap=[]
    for a,b in combinations(results,2):
        if max(a["min_c"],b["min_c"])<=min(a["max_c"],b["max_c"]):
            common=sorted({m["run_id"] for m in a["membership"] if m["included"]}&
                          {m["run_id"] for m in b["membership"] if m["included"]})
            overlap.append({"window_indices":[a["window_index"],b["window_index"]],
                            "n_shared_runs":len(common),"shared_run_ids":common})
    if any(not store.get_analysis(r["run_id"])["is_current"] for r in rows):
        raise ValueError("A selected fit is stale after trimming")
    return {"version":VERSION,"policy":POLICY,"comparison_id":saved["id"],"comparison_name":saved["name"],
            "parent_temperature_windows_c":saved["settings"].get("windows") or {},
            "sample_id":sample_id,"sample_name":sample["sample_name"],"project_name":sample["project_name"],
            "parent_temperature_range_c":sample["parent_temperature_range_c"],
            "threshold_id":threshold,"threshold_label":label,"threshold_fraction":fraction,
            "confirmed_comparable":True,"quantity":"observed_reference_relative_threshold_interval_s",
            "sources":sources,"windows":results,"overlaps":overlap,"limitations":LIMITATIONS}


def observed_kinetics_csv(report):
    common={k:report[k] for k in ("version","policy","comparison_id","comparison_name","sample_id",
                "sample_name","project_name","threshold_id","threshold_label","threshold_fraction",
                "confirmed_comparable","quantity")}
    common["parent_temperature_windows_json"]=json.dumps(report["parent_temperature_windows_c"],sort_keys=True)
    cols=[*common,"row_kind","window_index","min_c","max_c","status","n_observations",
          "n_distinct_temperatures","Ea_kj_mol","Ea_std_kj_mol","Ea_ci95_lower_kj_mol",
          "Ea_ci95_upper_kj_mol","ci_df","slope_k","intercept","r2_temperature_means","r2_observations",
          "retained_min_c","retained_max_c","ref_min_s","ref_max_s","warnings_json","run_id",
          "curve_id","revision_id","original_filename","source_curve_id","temperature_c","x_1000_per_k",
          "reference_time_s","reference_modulus_mpa","threshold_modulus_mpa","retained_duration_s",
          "internal_mask_gaps","observed_status","observed_reason","elapsed_interval_s","crossing_time_s",
          "bracket_raw_indices_json","bracket_time_s_json","bracket_modulus_mpa_json",
          "included","reason","ln_interval","n_replicates"]
    buf=io.StringIO(newline="")
    writer=csv.DictWriter(buf,fieldnames=cols);writer.writeheader()
    sources={r["run_id"]:r for r in report["sources"]}
    def emit(kind,row):
        writer.writerow({k:_safe_cell(v) for k,v in (common|{"row_kind":kind}|row).items()})
    for w in report["windows"]:
        wc={k:w[k] for k in ("window_index","min_c","max_c")}
        summary={k:w[k] for k in ("status","n_observations","n_distinct_temperatures","Ea_kj_mol",
                   "Ea_std_kj_mol","ci_df","slope_k","intercept","r2_temperature_means","r2_observations")}
        lo,hi=w["retained_temperature_range_c"] or [None,None]
        reflo,refhi=w["reference_time_range_s"] or [None,None]
        ci1,ci2=w["Ea_ci95_kj_mol"] or [None,None]
        emit("window_summary",wc|summary|{"retained_min_c":lo,"retained_max_c":hi,"ref_min_s":reflo,
            "ref_max_s":refhi,"Ea_ci95_lower_kj_mol":ci1,"Ea_ci95_upper_kj_mol":ci2,
            "warnings_json":json.dumps(w["warnings"])})
        for m in w["membership"]:
            r=sources[m["run_id"]];o=r["observed"]
            keys=("run_id","curve_id","revision_id","original_filename","source_curve_id","temperature_c",
                  "x_1000_per_k","reference_time_s","reference_modulus_mpa","threshold_modulus_mpa",
                  "retained_duration_s","internal_mask_gaps","ln_interval")
            evidence={k:r[k] for k in keys}
            evidence.update(observed_status=o["status"],observed_reason=o["reason"],
                            elapsed_interval_s=o["elapsed_interval_s"],crossing_time_s=o["crossing_time_s"])
            for k in ("bracket_raw_indices","bracket_time_s","bracket_modulus_mpa"):
                evidence[k+"_json"]=json.dumps(o[k]) if o[k] is not None else None
            emit("source",wc|m|evidence)
        for m in w["temperature_means"]:
            emit("temperature_mean",wc|{"temperature_c":m["temperature_c"],"x_1000_per_k":m["x_1000_per_k"],
                 "ln_interval":m["mean_ln_interval"],"n_replicates":m["n_replicates"]})
        curve=w["fitted_curve"]
        if curve:
            for x,y in zip(curve["x_1000_per_k"],curve["ln_interval"]):
                emit("fit_line",wc|{"x_1000_per_k":x,"ln_interval":y})
    return buf.getvalue()
