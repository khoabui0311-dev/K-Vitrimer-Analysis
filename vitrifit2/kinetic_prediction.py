"""Read-only forecasts using the exact selection of a saved kinetic comparison.

Use the pinned regression when available. Older selections are recalculated
from their saved fit/revision IDs and settings. Forecasts are not measurements, and a
Maxwell-equivalent viscosity threshold is not integral viscosity.
"""
from __future__ import annotations

import csv
import io
import json
import math
import sys

from scipy.stats import t as student_t

from .arrhenius_policy import MEAN_POLICY
from .comparison import compare_runs
from .comparison_points import _safe_cell

VERSION = "saved-kinetic-prediction-v2"
MAX_TEMPERATURES = 100
MAX_RUNS = 500
THRESHOLD_PA_S = 1e12
LIMITATIONS = [
    "Recalculated from the saved selection and current regression engine, not a frozen regression snapshot; saved relaxation fits are not changed.",
    "Predictions are model estimates of the selected tau definition, not new measurements or a time to complete relaxation. Extrapolation can fail across glass transition, degradation or mechanism changes.",
    "Arrhenius intervals are conditional 95% confidence intervals for the fitted mean log-time at equal-weight temperature means; they omit individual fit uncertainty, replicate variance and model-selection uncertainty. They are not prediction intervals for new specimens.",
    "VFT and legacy-policy intervals and Tv uncertainty are not implemented. Two-temperature or numerically exact/near-exact Arrhenius lines have no estimated interval; a zero residual is not certainty.",
    "Maxwell-equivalent Tv solves G*tau = 10^12 Pa s using an explicitly confirmed constant rubbery shear modulus. E/3 is an isotropic incompressible approximation. Tv is restricted to the Maxwell characteristic relaxation-time definition; KWW and multi-mode forecasts do not yield this proxy. It does not establish a measured topology transition or chemical mechanism.",
]


def _number(value, name, *, positive=False):
    if type(value) not in (float, int):
        raise ValueError(f"{name} must be a finite number")
    try:
        value = float(value)
    except OverflowError as exc:
        raise ValueError(f"{name} must be a finite number") from exc
    if not math.isfinite(value) or (positive and value <= 0):
        raise ValueError(f"{name} must be {'positive and ' if positive else ''}finite")
    return value


def _celsius(value):
    value = _number(value, "Temperature (°C)")
    if value <= -273.15 or not math.isfinite(value+273.15):
        raise ValueError("Temperature must be above absolute zero")
    return value


def _reopen(store, comparison_id):
    session = store.get_comparison(comparison_id)
    if session["mode"] != "kinetics":
        raise ValueError("Select a saved kinetics comparison")
    if len(session["run_ids"]) > MAX_RUNS:
        raise ValueError("Prediction supports at most 500 saved source fits; select fewer")
    settings = session["settings"]
    frozen = settings.get("project_report") or settings.get("workbook_report")
    if frozen:
        current = {row["id"] for row in store.list_analysis_runs() if row["is_current"]}
        if not current.issuperset(session["run_ids"]):
            raise ValueError("A selected fit is stale after trimming; re-fit or explicitly restore its revision")
        return session, frozen
    report = compare_runs(store, session["run_ids"], "kinetics",
                          kinetic_model=settings.get("kinetic_model", "Arrhenius"),
                          windows=settings.get("windows") or {},
                          arrhenius_policy=settings.get("arrhenius_policy", MEAN_POLICY))
    return session, report


def prediction_catalog(store, comparison_id):
    session, report = _reopen(store, comparison_id)
    return {"comparison_id": session["id"], "comparison_name": session["name"],
            "kinetic_model": report["kinetic_model"], "tau_definition": report["tau_definition"],
            "samples": [{k: s.get(k) for k in ("sample_id", "sample", "project", "fit_available",
                 "n_distinct_temperatures", "retained_temperature_range_c", "warning")}
                        for s in report["samples"]], "warning": report["warning"]}


def _exp(log_value):
    try:
        value = math.exp(log_value)
    except OverflowError:
        return None
    return value if math.isfinite(value) and value > 0 else None


def _interval_context(sample, report, slope, intercept):
    if report["kinetic_model"] != "Arrhenius":
        return None, "VFT conditional interval unavailable"
    if report["arrhenius_policy"] != MEAN_POLICY:
        return None, "Historical regression policy: interval unavailable"
    means = sample["temperature_means"]
    n = len(means)
    if n <= 2:
        return None, "Two-temperature slope has no residual degrees of freedom"
    xs = [1/(m["temperature_c"]+273.15) for m in means]
    ys = [m["mean_ln_tau"] for m in means]
    xbar = math.fsum(xs)/n
    sxx = math.fsum((x-xbar)**2 for x in xs)
    residuals = [y-(slope*x+intercept) for x,y in zip(xs,ys)]
    # Guard nearly exact synthetic/quantized lines; a zero-width numerical
    # interval is not evidence of certainty.
    floor = 64*sys.float_info.epsilon*max(1., *(abs(y) for y in ys))
    if sxx <= 0 or not math.isfinite(sxx) or max(map(abs,residuals)) <= floor:
        return None, "Residual variation not numerically resolved; no conditional interval"
    residual_std = math.sqrt(math.fsum(r*r for r in residuals)/(n-2))
    critical = float(student_t.ppf(.975,n-2))
    if not math.isfinite(residual_std*critical):
        return None, "Conditional interval numerically unavailable"
    return (n,xbar,sxx,residual_std,critical), None


def _interval(context, temperature_k, ln_tau):
    if context is None:
        return None
    n,xbar,sxx,std,critical = context
    delta = 1/temperature_k-xbar
    half_width = critical*std*math.sqrt(1/n+delta*delta/sxx)
    ends = [ln_tau-half_width,ln_tau+half_width]
    if not all(math.isfinite(v) for v in ends):
        return None
    return {"ln_tau": ends, "tau_s": [_exp(v) for v in ends], "df": n-2,
            "kind": "conditional_mean_log_tau_ci95"}


def _domain(temp, measured_range):
    return "within_measured_window" if measured_range[0] <= temp <= measured_range[1] else "extrapolated"


def _tv_input(tv):
    if not isinstance(tv, dict):
        raise ValueError("Specify explicit Tv mode")
    mode = tv.get("mode")
    if mode == "none" and set(tv)=={"mode"}:
        return None
    if mode not in ("shear", "tensile_incompressible") or set(tv)!={"mode","modulus_mpa","confirmed"} or tv["confirmed"] is not True:
        raise ValueError("Confirm the constant rubbery modulus and complete-relaxation assumptions for Tv")
    modulus = _number(tv["modulus_mpa"], "Rubbery modulus (MPa)", positive=True)
    shear = modulus if mode=="shear" else modulus/3
    if shear <= 0:
        raise ValueError("Converted shear modulus is outside numeric range")
    # Compute log target without first multiplying or dividing huge floats.
    target = math.log(THRESHOLD_PA_S)-math.log(1e6)-math.log(shear)
    return {"modulus_mode":mode,"declared_modulus_mpa":modulus,"shear_modulus_mpa":shear,
            "threshold_pa_s":THRESHOLD_PA_S,"target_ln_tau":target,"target_tau_s":_exp(target),
            "definition":"maxwell_equivalent_constant_shear_modulus_v1","tv_c":None,
            "domain":None,"ci95":None,"confirmed":True}


def _plateau_source(record):
    cfg = record["config"]
    mode = cfg.get("plateau_mode")
    evidence = record["results"].get("reliability")
    if isinstance(evidence,dict) and evidence.get("plateau_mode") != mode:
        return "unverified"
    if mode == "Zero":
        # Explicitly pinned zero fit is a convention, not physical proof.
        if isinstance(evidence,dict) and evidence.get("plateau_mpa") != 0:
            return "unverified"
        return "zero_model"
    if mode == "Fixed":
        value = cfg.get("fixed_plateau_mpa")
        return "fixed_zero" if type(value) in (float,int) and value == 0 and (not isinstance(evidence,dict) or evidence.get("plateau_mpa")==0) else "nonzero_or_unverified"
    if mode == "Fit" and isinstance(evidence,dict):
        value = evidence.get("plateau_mpa")
        return "fitted_zero" if type(value) in (float,int) and value == 0 else "nonzero_or_unverified"
    return "unverified"


def predict_saved_kinetics(store, comparison_id, sample_id, temperatures_c, allow_extrapolation, tv):
    if type(allow_extrapolation) is not bool or not isinstance(sample_id,str) or not sample_id or len(sample_id)>100:
        raise ValueError("Select a sample and explicit extrapolation permission")
    if not isinstance(temperatures_c,list) or not 1 <= len(temperatures_c) <= MAX_TEMPERATURES:
        raise ValueError("Enter 1–100 forecast temperatures")
    temps = [_celsius(v) for v in temperatures_c]
    if len(set(temps)) != len(temps):
        raise ValueError("Duplicate forecast temperatures")
    tv_result = _tv_input(tv)
    session, report = _reopen(store, comparison_id)
    limitations = LIMITATIONS
    if "project_report" in session["settings"] or "workbook_report" in session["settings"]:
        limitations = ["Forecast uses the original pinned regression. Saved fits remain unchanged.",
                       *LIMITATIONS[1:]]
    sample = next((s for s in report["samples"] if s["sample_id"]==sample_id),None)
    if sample is None or not sample["fit_available"]:
        raise ValueError("Selected sample has no available kinetic regression in this saved comparison")
    model = report["kinetic_model"]
    measured_range = sample["retained_temperature_range_c"]
    if model=="Arrhenius":
        slope = _number(sample["slope"],"Arrhenius slope")
        intercept = _number(sample["intercept"],"Arrhenius intercept")
        params = {"slope_k":slope,"intercept":intercept}
        context, ci_reason = _interval_context(sample,report,slope,intercept)
    else:
        raw = sample["parameters"]
        A,B,T0 = (_number(raw[k],"VFT "+k) for k in ("A","B","T0"))
        if B < 0 or T0 < 0 or T0 >= measured_range[0]+273.15:
            raise ValueError("Invalid VFT domain in recalculated regression")
        params = {"A":A,"B_k":B,"T0_k":T0}
        context, ci_reason = None, "VFT conditional interval unavailable"
    source = []
    for observation in sample["observations"]:
        run = store.get_analysis(observation["run_id"])
        if not run["is_current"]:
            raise ValueError("A selected fit is stale after trimming")
        source.append({**observation,"revision_id":run["revision_id"],"plateau_status":_plateau_source(run)})
    warnings = list(filter(None,[sample.get("warning"),ci_reason]))
    if model=="Arrhenius" and slope<=0:
        warnings.append("Nonpositive Arrhenius slope; slowing on cooling is not established.")
    if model=="Arrhenius" and len(sample["temperature_means"])==3:
        warnings.append("Only one residual degree of freedom; conditional interval is weak evidence.")
    points = []
    for temp in temps:
        kelvin=temp+273.15
        domain=_domain(temp,measured_range)
        p={"temperature_c":temp,"domain":domain,"status":"available","ln_tau":None,"tau_s":None,"ci95":None}
        if model=="VFT" and kelvin<=T0:
            p["status"]="outside_vft_domain"
        elif domain=="extrapolated" and not allow_extrapolation:
            p["status"]="extrapolation_not_confirmed"
        else:
            ln_tau = slope/kelvin+intercept if model=="Arrhenius" else A+B/(kelvin-T0)
            if not math.isfinite(ln_tau):
                p["status"]="log_time_outside_numeric_range"
            else:
                p["ln_tau"]=ln_tau
                p["tau_s"]=_exp(ln_tau)
                if p["tau_s"] is None:
                    p["status"]="log_time_only"
                p["ci95"]=_interval(context,kelvin,ln_tau)
        points.append(p)
    if tv_result is not None:
        tv_result["status"]="unavailable"
        if report["tau_definition"] != "fit:Maxwell:characteristic" or any(r["model"] != "Maxwell" for r in source):
            tv_result["reason"]="Maxwell-equivalent Tv requires Maxwell characteristic tau; other time definitions cannot be multiplied by total modulus as Maxwell viscosity"
        elif any(r["plateau_status"] not in ("zero_model","fixed_zero","fitted_zero") for r in source):
            tv_result["reason"]="Nonzero or unverified equilibrium plateau in included fit; Tv proxy withheld"
        elif (model=="Arrhenius" and slope<=0) or (model=="VFT" and B<=0):
            tv_result["reason"]="No positive relaxation-slowing slope"
        else:
            target=tv_result["target_ln_tau"]
            denominator=target-(intercept if model=="Arrhenius" else A)
            if denominator<=0:
                tv_result["reason"]="No physical positive-temperature cooling root"
            else:
                kelvin=(slope/denominator if model=="Arrhenius" else T0+B/denominator)
                celsius=kelvin-273.15
                if not math.isfinite(celsius) or celsius<=-273.15 or (model=="VFT" and kelvin<=T0):
                    tv_result["reason"]="Root outside physical/numeric model domain"
                else:
                    domain=_domain(celsius,measured_range)
                    tv_result["domain"]=domain
                    if domain=="extrapolated" and not allow_extrapolation:
                        tv_result["reason"]="Tv outside measured window; explicit extrapolation permission required"
                    else:
                        tv_result.update(status="available",tv_c=celsius,reason=None)
    return {"version":VERSION,"comparison_id":session["id"],"comparison_name":session["name"],
            "settings":session["settings"],"sample_id":sample_id,"sample_name":sample["sample"],
            "project_name":sample["project"],"kinetic_model":model,"arrhenius_policy":report["arrhenius_policy"],
            "tau_definition":report["tau_definition"],"parameters":params,
            "retained_temperature_range_c":measured_range,"allow_extrapolation":allow_extrapolation,
            "n_distinct_temperatures":sample["n_distinct_temperatures"],"sources":source,
            "excluded": [e for e in report["eligibility"]["excluded"] if e["sample_id"]==sample_id],
            "eligibility_warnings":[e for e in report["eligibility"]["warnings"] if e["sample_id"]==sample_id],
            "predictions":points,"tv":tv_result,"warnings":warnings,"limitations":limitations}


def prediction_csv(report):
    """One row per requested temperature, plus a distinct Tv row if requested.

    All numbers are machine precision; JSON is the complete source audit.
    """
    common = {k: report[k] for k in ("version", "comparison_id", "comparison_name", "sample_id",
                "sample_name", "project_name", "kinetic_model", "arrhenius_policy", "tau_definition",
                "allow_extrapolation", "n_distinct_temperatures")}
    common.update(window_min_c=report["retained_temperature_range_c"][0],
                  window_max_c=report["retained_temperature_range_c"][1],
                  parameters_json=json.dumps(report["parameters"],sort_keys=True),
                  included_run_revision_json=json.dumps([[r["run_id"],r["revision_id"]] for r in report["sources"]]),
                  excluded_run_ids_json=json.dumps([r["run_id"] for r in report["excluded"]]))
    cols = [*common,"row_kind","temperature_c","domain","status","ln_tau","tau_s","ci95_ln_lower",
            "ci95_ln_upper","ci95_tau_lower_s","ci95_tau_upper_s","ci_df","tv_c","tv_definition",
            "modulus_mode","declared_modulus_mpa","shear_modulus_mpa","threshold_pa_s","target_ln_tau",
            "target_tau_s","tv_reason"]
    buf=io.StringIO(newline="")
    writer=csv.DictWriter(buf,fieldnames=cols)
    writer.writeheader()
    for p in report["predictions"]:
        row=common | {"row_kind":"forecast"} | {k:p[k] for k in ("temperature_c","domain","status","ln_tau","tau_s")}
        ci=p["ci95"]
        if ci:
            row.update(ci95_ln_lower=ci["ln_tau"][0],ci95_ln_upper=ci["ln_tau"][1],
                       ci95_tau_lower_s=ci["tau_s"][0],ci95_tau_upper_s=ci["tau_s"][1],ci_df=ci["df"])
        writer.writerow({k:_safe_cell(v) for k,v in row.items()})
    tv=report["tv"]
    if tv is not None:
        row=common | {"row_kind":"tv_proxy","tv_definition":tv["definition"],"tv_reason":tv["reason"]} | {
            k:tv[k] for k in ("domain","status","tv_c","modulus_mode","declared_modulus_mpa","shear_modulus_mpa",
                            "threshold_pa_s","target_ln_tau","target_tau_s")}
        writer.writerow({k:_safe_cell(v) for k,v in row.items()})
    return buf.getvalue()
