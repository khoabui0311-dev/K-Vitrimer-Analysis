"""Spreadsheet plot coordinates from an explicitly saved kinetic selection.

Saved regressions export their exact report. Historical selections without a
report require an explicit new calculation before model lines can be exported.
"""
from __future__ import annotations

import csv
from io import StringIO
import math

from .arrhenius_policy import MEAN_POLICY
from .comparison import compare_runs as compare_runs  # historical module export
from .comparison_points import _safe_cell
from .persistence import VitriFitStore
from .qualification import sample_status, status, unqualified_runs

MAX_ROWS = 100_000
KINETIC_COLUMNS = (
    "comparison_id", "comparison_name", "kinetic_model", "arrhenius_policy",
    "tau_definition", "sample_id", "sample_name", "project_name", "row_kind",
    "run_id", "curve_id", "revision_id", "original_filename", "source_curve_id",
    "relaxation_model", "inclusion_status", "exclusion_reason", "eligibility_warning",
    "temperature_c", "x_1000_per_k", "observed_tau_s", "ln_tau",
    "n_replicates_at_temperature", "selected_min_c", "selected_max_c",
    "retained_min_c", "retained_max_c", "fit_status", "fit_warning",
    "n_observations", "n_distinct_temperatures", "regression_df", "ci_df",
    "uncertainty_limitations", "Ea_kj_mol", "Ea_ci95_lower_kj_mol",
    "Ea_ci95_upper_kj_mol", "r2_regression", "r2_observations",
    "r2_basis", "slope_k", "intercept", "vft_A", "vft_B_k", "vft_T0_k",
    "qualification", "unqualified_reason",
)


def _positive(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if not isinstance(value, bool) and math.isfinite(number) and number > 0 else None


def kinetic_plot_csv(store: VitriFitStore, comparison_id: str) -> str:
    """Return distinct observation, temperature_mean and model_line row kinds.

    Every selected observation remains present, even if excluded by the
    eligibility policy; only eligible observations contribute to the fit.
    Stale selections are refused exactly as in the Comparison screen.
    """
    session = store.get_comparison(comparison_id)
    if session["mode"] != "kinetics":
        raise ValueError("Kinetic plot CSV is available only for saved kinetic comparisons")
    settings = session["settings"]
    ids = session["run_ids"]
    if len(ids) > MAX_ROWS:
        raise ValueError("Kinetic plot CSV exceeds row limit; save a smaller comparison")
    if "workbook_report" in settings:
        return report_csv(session, settings["workbook_report"], settings["workbook_inputs"])
    from .kinetic_provenance import check_report
    if "selection_only_reason" in settings:
        raise ValueError(settings["selection_only_reason"])
    report = check_report(settings.get("project_report"), ids, settings)
    catalog = {r["id"]: r for r in store.list_analysis_runs()}
    if any(not catalog[run_id]["is_current"] for run_id in ids):
        raise ValueError("A saved fit is stale after trimming; no kinetic plot CSV exported")
    return report_csv(session, report, catalog)


def report_csv(session, report, catalog):
    """Export a supplied report verbatim, including frozen workbook comparisons."""
    ids = session["run_ids"]
    eligibility = report["eligibility"]
    included = {r["run_id"]: r for r in eligibility["included"]}
    excluded = {r["run_id"]: r["reason"] for r in eligibility["excluded"]}
    warnings = {}
    for warning in eligibility["warnings"]:
        warnings.setdefault(warning["run_id"], []).append(warning["reason"])
    unqualified = unqualified_runs(report)
    fits = {s["sample_id"]: s for s in report["samples"]}
    common = {
        "comparison_id": session["id"], "comparison_name": session["name"],
        "kinetic_model": report["kinetic_model"],
        "arrhenius_policy": report["arrhenius_policy"],
        "tau_definition": report["tau_definition"],
    }

    def sample_metadata(record):
        sample = record["sample_id"]
        entry = fits.get(sample, {})
        bounds = report["windows_c"].get(sample)
        retained = entry.get("retained_temperature_range_c") or (None, None)
        ci = entry.get("Ea_ci95_kj_mol") or (None, None)
        params = entry.get("parameters") or {}
        return {
            **common, "qualification": sample_status(entry, unqualified) if entry else None, "sample_id": sample, "sample_name": record["sample_name"],
            "project_name": record["project_name"],
            "selected_min_c": float(bounds[0]) if bounds is not None else None,
            "selected_max_c": float(bounds[1]) if bounds is not None else None,
            "retained_min_c": retained[0], "retained_max_c": retained[1],
            "fit_status": ("available" if entry.get("fitted_curve") else
                           "line_unavailable" if entry.get("fit_available") else
                           "fit_unavailable" if entry else "no_eligible_observations"),
            "fit_warning": entry.get("warning") or ("No eligible observations for this sample" if not entry else ""),
            "n_observations": entry.get("n_observations", 0),
            "n_distinct_temperatures": entry.get("n_distinct_temperatures", 0),
            "regression_df": entry.get("regression_df"), "ci_df": entry.get("ci_df"),
            "uncertainty_limitations": entry.get("uncertainty_limitations"),
            "Ea_kj_mol": entry.get("Ea_kj_mol"),
            "Ea_ci95_lower_kj_mol": ci[0], "Ea_ci95_upper_kj_mol": ci[1],
            "r2_regression": entry.get("r2_regression") if report["kinetic_model"] == "Arrhenius" else entry.get("r2"),
            "r2_observations": entry.get("r2_observations"),
            "r2_basis": entry.get("r2_basis") if report["kinetic_model"] == "Arrhenius" else ("individual_observations" if entry.get("fit_available") else None),
            "slope_k": entry.get("slope"), "intercept": entry.get("intercept"),
            "vft_A": params.get("A"), "vft_B_k": params.get("B"), "vft_T0_k": params.get("T0"),
        }

    buffer = StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=KINETIC_COLUMNS, lineterminator="\r\n")
    writer.writeheader()
    count = 0

    def write(row):
        nonlocal count
        count += 1
        if count > MAX_ROWS:
            raise ValueError("Kinetic plot CSV exceeds row limit; save a smaller comparison")
        if any(isinstance(value, float) and not math.isfinite(value) for value in row.values()):
            raise ValueError("Nonfinite kinetic export value; no CSV exported")
        writer.writerow({k: _safe_cell(v) for k, v in row.items()})

    first_by_sample = {}
    for run_id in ids:
        rec = catalog[run_id]
        first_by_sample.setdefault(rec["sample_id"], rec)
        measured = included.get(run_id)
        temp = float(rec["temperature_c"])
        tau = measured["value"] if measured is not None else _positive(rec["results"].get("tau_s"))
        write({
            **sample_metadata(rec), "row_kind": "observation", "run_id": run_id,
            "qualification": status([run_id], unqualified) if measured is not None else None,
            "unqualified_reason": unqualified.get(run_id),
            "curve_id": rec["curve_id"], "revision_id": rec["revision_id"],
            "source_curve_id": rec["source_curve_id"], "original_filename": rec["original_filename"],
            "relaxation_model": rec["model"], "inclusion_status": "included" if measured is not None else "excluded",
            "exclusion_reason": excluded.get(run_id), "eligibility_warning": "; ".join(warnings.get(run_id, [])),
            "temperature_c": temp, "x_1000_per_k": 1000.0/(temp+273.15),
            "observed_tau_s": tau, "ln_tau": math.log(tau) if tau is not None else None,
        })

    for entry in report["samples"]:
        base = sample_metadata(first_by_sample[entry["sample_id"]])
        if entry.get("arrhenius_policy") == MEAN_POLICY:
            for mean in entry["temperature_means"]:
                temp = mean["temperature_c"]
                write({**base, "row_kind": "temperature_mean", "inclusion_status": "regression_input",
                       "temperature_c": temp, "x_1000_per_k": 1000.0/(temp+273.15),
                       "ln_tau": mean["mean_ln_tau"], "n_replicates_at_temperature": mean["n_replicates"]})
        line = entry.get("fitted_curve")
        if line is not None:
            x, y = line["x_1000_per_k"], line["ln_tau"]
            lo, hi = entry["retained_temperature_range_c"]
            low_x, high_x = 1000.0/(hi+273.15), 1000.0/(lo+273.15)
            if (line.get("extrapolated") is not False or len(x) != len(y) or not x
                    or any(v < low_x or v > high_x + 4*math.ulp(high_x) for v in x)):
                raise ValueError("Kinetic line is not aligned with its retained window")
            for xx, yy in zip(x, y):
                write({**base, "row_kind": "model_line", "inclusion_status": "model_prediction",
                       "x_1000_per_k": xx, "ln_tau": yy})
    return buffer.getvalue()
