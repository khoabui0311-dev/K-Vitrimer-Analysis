"""Same-sample independent temperature-window regressions, read-only."""
from __future__ import annotations

import csv
import io
import json
import math
from itertools import combinations

from .arrhenius_policy import MEAN_POLICY
from .comparison import compare_runs
from .comparison_points import _safe_cell
from .kinetic_prediction import _celsius, _interval_context, _reopen
from .qualification import NOTE, UNQUALIFIED, sample_status, unqualified_runs

VERSION = "saved-kinetic-windows-v1"
LIMITATIONS = [
    "Uses only the eligible fits retained by the saved comparison. Reopens its current regression engine; does not refit or modify stress-relaxation data.",
    "New Arrhenius windows weight exact stored temperature means of ln(tau) equally; VFT fits individual log-time observations. R² values with different data or weighting are not directly comparable model-selection scores.",
    "Arrhenius Ea intervals are conditional on the selected windows and fitted tau, without propagated tau-fit or window-selection uncertainty. No VFT parameter intervals.",
    "Windows are chosen by the researcher. Overlap reuses evidence; even non-overlapping windows do not establish independent specimens, a statistically significant slope difference, a change point or a chemical mechanism. No ranking or extrapolation.",
]


def compare_saved_windows(store, comparison_id, sample_id, windows):
    if not isinstance(sample_id, str) or not sample_id or len(sample_id) > 100:
        raise ValueError("Select a sample")
    if not isinstance(windows, list) or not 2 <= len(windows) <= 6:
        raise ValueError("Select two to six temperature windows")
    specs = []
    for w in windows:
        if not isinstance(w, dict) or set(w) != {"model", "min_c", "max_c"} or w["model"] not in ("Arrhenius", "VFT"):
            raise ValueError("Each window requires model, min_c and max_c")
        lo, hi = _celsius(w["min_c"]), _celsius(w["max_c"])
        if lo >= hi:
            raise ValueError("Window minimum must be strictly less than maximum")
        spec = {"model": w["model"], "min_c": lo, "max_c": hi}
        if spec in specs:
            raise ValueError("Duplicate window and model")
        specs.append(spec)

    session, parent = _reopen(store, comparison_id)
    sample = next((s for s in parent["samples"] if s["sample_id"] == sample_id), None)
    if sample is None or sample["n_distinct_temperatures"] < 2:
        raise ValueError("Select a sample with at least two retained distinct temperatures")
    bounds = sample["retained_temperature_range_c"]
    for w in specs:
        if not bounds[0] <= w["min_c"] < w["max_c"] <= bounds[1]:
            raise ValueError("Each window must lie inside the parent retained temperature range")
    exclusions = [e for e in parent["eligibility"]["excluded"] if e["sample_id"] == sample_id]
    sources = []
    def pin(row):
        record = store.get_analysis(row["run_id"])
        if not record["is_current"]:
            raise ValueError("A selected fit is stale after trimming")
        return {**row, "revision_id": record["revision_id"]}
    for row in sample["observations"]:
        sources.append(pin(row) | {"x_1000_per_k": 1000/(row["temperature_c"]+273.15),
                                   "ln_tau": math.log(row["tau_s"])})
    exclusions = [pin(row) for row in exclusions]
    source_ids = [row["run_id"] for row in sources]
    unqualified = unqualified_runs(parent)
    results = []
    for index, w in enumerate(specs, 1):
        model = w["model"]
        sub = compare_runs(store, source_ids, "kinetics", kinetic_model=model,
                           windows={sample_id: [w["min_c"], w["max_c"]]}, arrhenius_policy=MEAN_POLICY,
                           exploratory=[r for r in source_ids if r in unqualified])
        fitted = next(iter(sub["samples"]), None)
        included = set(sub["eligibility"]["included_run_ids"])
        excluded = {r["run_id"]: r["reason"] for r in sub["eligibility"]["excluded"]}
        member = [{"run_id": r["run_id"], "revision_id": r["revision_id"],
                   "included": r["run_id"] in included, "reason": excluded.get(r["run_id"])}
                  for r in sources]
        result = {"window_index": index, **w, "membership": member,
                  "arrhenius_policy": MEAN_POLICY if model == "Arrhenius" else None,
                  "r2_basis": "temperature_means" if model == "Arrhenius" else "individual_observations",
                  "n_observations": len(included), "n_distinct_temperatures": 0,
                  "retained_temperature_range_c": None, "fit_available": False, "fitted_curve": None,
                  "status": "no_eligible_observations", "warnings": [], "qualification": None,
                  "eligibility_warnings": sub["eligibility"]["warnings"],
                  "Ea_kj_mol": None, "Ea_ci95_kj_mol": None, "Ea_std_kj_mol": None,
                  "r2_regression": None, "r2_observations": None, "parameters": None,
                  "temperature_means": None}
        if fitted is None:
            result["warnings"].append(sub["warning"])
        else:
            result.update({k: fitted[k] for k in ("n_observations", "n_distinct_temperatures",
                           "retained_temperature_range_c", "fit_available")})
            result["status"] = "fit_unavailable"
            result["qualification"] = sample_status(fitted, unqualified)
            if result["qualification"] == UNQUALIFIED:
                result["warnings"].append(NOTE)
            if fitted.get("warning"):
                result["warnings"].append(fitted["warning"])
            if model == "Arrhenius":
                result["temperature_means"] = fitted["temperature_means"]
            if fitted["fit_available"] and fitted.get("fitted_curve"):
                result.update(status="available", fitted_curve=fitted["fitted_curve"])
                if model == "Arrhenius":
                    result.update({k: fitted.get(k) for k in ("Ea_kj_mol", "Ea_std_kj_mol",
                                  "Ea_ci95_kj_mol", "r2_regression", "r2_observations")})
                    slope, intercept = fitted["slope"], fitted["intercept"]
                    result["parameters"] = {"slope_k": slope, "intercept": intercept}
                    ctx, reason = _interval_context(fitted, sub, slope, intercept)
                    if ctx is None:
                        result.update(Ea_ci95_kj_mol=None, Ea_std_kj_mol=None)
                        result["warnings"].append(reason)
                    if slope <= 0:
                        result["warnings"].append("Nonpositive slope; slowing on cooling not established")
                else:
                    result.update(parameters=fitted["parameters"], r2_regression=fitted["r2"],
                                  r2_observations=fitted["r2"])
            else:
                result["fit_available"] = False
                if fitted["fit_available"]:
                    result["warnings"].append("Finite fitted curve unavailable")
        results.append(result)

    overlap = []
    for a, b in combinations(results, 2):
        if max(a["min_c"], b["min_c"]) <= min(a["max_c"], b["max_c"]):
            common = sorted({r["run_id"] for r in a["membership"] if r["included"]} &
                            {r["run_id"] for r in b["membership"] if r["included"]})
            overlap.append({"window_indices": [a["window_index"], b["window_index"]],
                            "shared_run_ids": common, "n_shared_runs": len(common)})
    # Fail closed if a parent fit was trimmed while the separate fits ran.
    for run_id in session["run_ids"]:
        if not store.get_analysis(run_id)["is_current"]:
            raise ValueError("A selected fit is stale after trimming")
    return {"version": VERSION, "comparison_id": session["id"], "comparison_name": session["name"],
            "parent_settings": session["settings"], "tau_definition": parent["tau_definition"],
            "sample_id": sample_id, "sample_name": sample["sample"], "project_name": sample["project"],
            "parent_retained_temperature_range_c": bounds, "sources": sources,
            "parent_excluded": exclusions, "parent_eligibility_warnings":
                [w for w in parent["eligibility"]["warnings"] if w["sample_id"] == sample_id],
            "windows": results, "overlaps": overlap, "limitations": LIMITATIONS}


def windows_csv(report):
    """Long-form rows: window summary, source membership, temperature means, fit curve.

    Parent-excluded rows appear separately exactly once; JSON is the full audit.
    """
    common = {k: report[k] for k in ("version", "comparison_id", "comparison_name",
              "sample_id", "sample_name", "project_name", "tau_definition")}
    cols = [*common, "row_kind", "window_index", "model", "min_c", "max_c",
            "arrhenius_policy", "r2_basis", "status", "n_observations", "n_distinct_temperatures",
            "retained_min_c", "retained_max_c", "Ea_kj_mol", "Ea_std_kj_mol",
            "Ea_ci95_lower_kj_mol", "Ea_ci95_upper_kj_mol", "r2_regression", "r2_observations",
            "parameters_json", "warnings_json", "qualification", "run_id", "revision_id", "temperature_c",
            "x_1000_per_k", "tau_s", "ln_tau", "n_replicates", "included", "reason"]
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=cols)
    writer.writeheader()
    def emit(kind, row):
        writer.writerow({k: _safe_cell(v) for k, v in (common | {"row_kind": kind} | row).items()})
    sources = {r["run_id"]: r for r in report["sources"]}
    for w in report["windows"]:
        wc = {k: w[k] for k in ("window_index", "model", "min_c", "max_c", "arrhenius_policy", "r2_basis", "qualification")}
        stats = {k: w[k] for k in ("status", "qualification", "n_observations", "n_distinct_temperatures",
                 "Ea_kj_mol", "Ea_std_kj_mol", "r2_regression", "r2_observations")}
        lo, hi = w["retained_temperature_range_c"] or [None, None]
        cl, ch = w["Ea_ci95_kj_mol"] or [None, None]
        emit("window_summary", wc | stats | {"retained_min_c": lo, "retained_max_c": hi,
             "Ea_ci95_lower_kj_mol": cl, "Ea_ci95_upper_kj_mol": ch,
             "parameters_json": json.dumps(w["parameters"], sort_keys=True),
             "warnings_json": json.dumps(w["warnings"], ensure_ascii=False)})
        for member in w["membership"]:
            s = sources[member["run_id"]]
            emit("source", wc | member | {k: s[k] for k in ("temperature_c", "x_1000_per_k", "tau_s", "ln_tau")})
        for m in w["temperature_means"] or []:
            emit("temperature_mean", wc | {"temperature_c": m["temperature_c"],
                 "x_1000_per_k": 1000/(m["temperature_c"]+273.15), "ln_tau": m["mean_ln_tau"],
                 "n_replicates": m["n_replicates"]})
        curve = w["fitted_curve"]
        if curve:
            for x, y in zip(curve["x_1000_per_k"], curve["ln_tau"]):
                emit("fit_line", wc | {"x_1000_per_k": x, "ln_tau": y})
    for e in report["parent_excluded"]:
        emit("parent_excluded", {k: e[k] for k in ("run_id", "revision_id", "temperature_c", "reason")})
    return buf.getvalue()
