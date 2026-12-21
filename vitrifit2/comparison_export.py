"""Reproducible, provenance-aware export of cross-sample analysis comparisons.

Exports all saved result fields as JSON (rather than guessing a common tau
definition across Maxwell/KWW models). CSV is suitable for spreadsheet import.
"""
from __future__ import annotations

import csv
from io import StringIO
import json

from .persistence import VitriFitStore
from can_relax.core.kinetic_inputs import kinetic_inputs
from .arrhenius_policy import MEAN_POLICY, fit_arrhenius, r2_diagnostics, temperature_means

COLUMNS = (
    "comparison_id", "comparison_name", "comparison_mode", "run_id",
    "project_id", "project_name", "sample_id", "sample_name",
    "curve_id", "source_curve_id", "temperature_c", "model",
    "tau_definition", "revision_id", "is_current",
    "config_json", "results_json", "kinetic_eligibility", "kinetic_reason", "kinetic_warning",
    "arrhenius_policy", "n_distinct_temperatures", "regression_df", "ci_df", "n_replicates_at_temperature", "mean_ln_tau",
    "temperature_grouping", "r2_basis", "r2_regression", "r2_observations",
)


def comparison_rows(store: VitriFitStore, comparison_id: str) -> list[dict]:
    """Return rows in saved run order, retaining stale analysis provenance.

    A stale run remains exportable but is marked is_current=False. Never
    silently replace it with a newer analysis, which would alter conclusions.
    """
    comparison = store.get_comparison(comparison_id)
    metadata = {run["id"]: run for run in store.list_analysis_runs()}
    included, excluded, warnings = set(), {}, {}
    invalid_reason = invalid_detail = ""
    policy = comparison["settings"].get("arrhenius_policy", "") if comparison["mode"] == "kinetics" and comparison["settings"].get("kinetic_model", "Arrhenius") == "Arrhenius" else ""
    regression_metadata = {}
    frozen = comparison["settings"].get("workbook_report") or comparison["settings"].get("project_report")
    if comparison["mode"] == "kinetics" and frozen:
        eligibility = frozen["eligibility"]
        included = set(eligibility["included_run_ids"])
        excluded = {item["run_id"]: item["reason"] for item in eligibility["excluded"]}
        warnings = {item["run_id"]: item["reason"] for item in eligibility["warnings"]}
        if policy:
            for sample in frozen["samples"]:
                means = {m["temperature_c"]: m for m in sample["temperature_means"]}
                for row in sample["observations"]:
                    mean = means[row["temperature_c"]]
                    regression_metadata[row["run_id"]] = {
                        **{k: sample.get(k) for k in ("n_distinct_temperatures", "temperature_grouping", "r2_basis",
                                                      "r2_regression", "r2_observations", "regression_df", "ci_df")},
                        "n_replicates_at_temperature": mean["n_replicates"], "mean_ln_tau": mean["mean_ln_tau"]}
    elif comparison["mode"] == "kinetics":
        selected = [metadata[key] for key in comparison["run_ids"]]
        try:
            groups, eligibility = kinetic_inputs(selected, "tau", comparison["settings"].get("windows"))
        except ValueError as exc:
            # Legacy saved selections were not always validated. Export all
            # pinned rows but never represent an invalid selection as fit-ready.
            ids = [run["curve_id"] for run in selected]
            invalid_reason = ("duplicate_curve" if len(ids) != len(set(ids))
                              else "eligibility_validation_failed")
            invalid_detail = f"Invalid saved selection: {exc}"
        else:
            included = set(eligibility["included_run_ids"])
            excluded = {item["run_id"]: item["reason"] for item in eligibility["excluded"]}
            warnings = {item["run_id"]: item["reason"] for item in eligibility["warnings"]}
            if policy:
                for sample, pairs in groups.items():
                    temps = [float(r["temperature_c"]) for r, _ in pairs]
                    taus = [v for _, v in pairs]
                    means = temperature_means(temps, taus)
                    # A CSV is still a record of pinned observations if a fit
                    # cannot be evaluated (e.g. numerically identical inverse T).
                    try:
                        fit = fit_arrhenius(temps, taus, policy)
                    except ValueError:
                        fit = None
                    diagnostics = r2_diagnostics(fit, temps, taus, policy)
                    by_temp = {m["temperature_c"]: m for m in means}
                    for run, _ in pairs:
                        m = by_temp[float(run["temperature_c"])]
                        regression_metadata[run["id"]] = {
                            "n_distinct_temperatures": len(means),
                            "temperature_grouping": "exact_stored_temperature_no_tolerance",
                            **diagnostics,
                            "regression_df": max(0, (len(means) if policy == MEAN_POLICY else len(pairs))-2),
                            "ci_df": max(0, len(means)-2),
                            "n_replicates_at_temperature": m["n_replicates"], "mean_ln_tau": m["mean_ln_tau"]}
    rows = []
    for run_id in comparison["run_ids"]:
        run = store.get_analysis(run_id)
        meta = metadata[run_id]
        rows.append({
            "comparison_id": comparison["id"],
            "comparison_name": comparison["name"],
            "comparison_mode": comparison["mode"],
            "run_id": run_id,
            "project_id": meta["project_id"],
            "project_name": meta["project_name"],
            "sample_id": meta["sample_id"],
            "sample_name": meta["sample_name"],
            "curve_id": run["curve_id"],
            "source_curve_id": meta["source_curve_id"],
            "temperature_c": meta["temperature_c"],
            "model": run["model"],
            "tau_definition": run["tau_definition"],
            "revision_id": run["revision_id"],
            "is_current": run["is_current"],
            "config_json": json.dumps(run["config"], sort_keys=True, allow_nan=False),
            "results_json": json.dumps(run["results"], sort_keys=True, allow_nan=False),
            "kinetic_eligibility": ("invalid" if invalid_reason else
                                    "included" if run_id in included else
                                    "excluded" if run_id in excluded else ""),
            "kinetic_reason": invalid_reason or excluded.get(run_id, ""),
            "kinetic_warning": invalid_detail or warnings.get(run_id, ""),
            "arrhenius_policy": policy,
            **regression_metadata.get(run_id, {}),
        })
    return rows


def comparison_csv(store: VitriFitStore, comparison_id: str) -> str:
    """CSV with explicit headers and JSON-preserved fitting parameters."""
    buffer = StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    # Sample and project names are user-controlled. Prevent spreadsheet apps
    # from interpreting them as formulas when the CSV is opened.
    def safe_cell(value):
        if isinstance(value, str) and value.lstrip().startswith(
                ("=", "+", "-", "@")):
            return "'" + value
        return value

    for row in comparison_rows(store, comparison_id):
        writer.writerow({key: safe_cell(value) for key, value in row.items()})
    return buffer.getvalue()
