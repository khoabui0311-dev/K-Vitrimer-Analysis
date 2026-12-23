"""Workbook selection adapter for the existing comparison and CSV engines.

Quick points are temporary. Saving a comparison accepts only verified, library-backed runs.
The frozen inputs and numerical report live in the existing comparison settings.
"""
from __future__ import annotations

from . import numeric_relaxation as nr
from .arrhenius_policy import MEAN_POLICY
from .comparison import compare_records
from .kinetic_plot_export import report_csv
from .qualification import unqualified_runs


def _saved_records(store, run_ids):
    catalog = {r["id"]: r for r in store.list_analysis_runs()}
    records = []
    for key in run_ids:
        fit = nr.get_fit(store, key)
        r = catalog[key]
        records.append({**r, "workbook_id": fit["workbook_id"], "dataset_id": fit["dataset_id"],
                        "dataset_sha256": fit["dataset_sha256"], "source_sha256": fit["source_sha256"],
                        "plateau_mode": fit["mapping"]["plateau_mode"],
                        "results": {k: r["results"].get(k) for k in ("tau_s", "flags", "flag_codes", "mode_resolution", "r2")}})
    return records


def _quick_record(point):
    # No library write can consume these browser previews.
    key = point["workbook_id"]
    model, component = point["model"], point["component"]
    if model not in nr.WORKBOOK_MODELS or ((model in nr.MODELS) != (component == "characteristic")):
        raise ValueError("Choose compatible fitted relaxation-time components")
    return {"id": key, "curve_id": key, "workbook_id": key, "revision_id": "", "is_current": True,
            "sample_id": "quick", "sample_name": "Quick series", "project_name": "Quick Analysis",
            "source_curve_id": key, "original_filename": point["title"], "temperature_c": point["temperature_c"],
            "model": model, "plateau_mode": point["plateau_mode"], "tau_definition": f"fit:{model}:{component}",
            "results": {k: point.get(k) for k in ("tau_s", "flags", "flag_codes", "mode_resolution", "r2")}}


def kinetics(store, *, kinetic_model, arrhenius_policy=MEAN_POLICY, run_ids=(), previews=(), name=None,
             capture=False, preview_id=None, exploratory_run_ids=()):
    if bool(run_ids) == bool(previews):
        raise ValueError("Select either saved runs or a quick series")
    if name is not None and (previews or not name.strip()):
        raise ValueError("Name the analysis and save all selected fits first")
    records = _saved_records(store, run_ids) if run_ids else [_quick_record(p) for p in previews]
    if len({r["workbook_id"] for r in records}) != len(records):
        raise ValueError("Use only one fit per workbook dataset, including earlier revisions")
    if len({r["sample_id"] for r in records}) != 1:
        raise ValueError("Select a single sample for each temperature series")
    if len({r["plateau_mode"] for r in records}) != 1:
        raise ValueError("Select a consistent plateau policy for this series")
    report = compare_records(records, "kinetics", kinetic_model=kinetic_model, arrhenius_policy=arrhenius_policy,
                             capture=capture and name is None, preview_id=preview_id, exploratory=exploratory_run_ids)
    inputs = {r["id"]: r for r in records}
    report["weighting"] = report["arrhenius_policy"] or "individual_observations_vft"
    session = {"id": "", "name": name or "Preview", "run_ids": list(inputs)}
    if name is not None:
        if not any(s["fit_available"] for s in report["samples"]):
            raise ValueError("No eligible regression to save")
        settings = {"kinetic_model": kinetic_model, "arrhenius_policy": arrhenius_policy,
                    "workbook_report": report, "workbook_inputs": inputs,
                    "exploratory_run_ids": list(unqualified_runs(report))}
        session["id"] = store.save_comparison(name.strip(), "kinetics", run_ids, settings)
    return {**session, "report": report, "inputs": inputs, "unqualified": unqualified_runs(report), "csv": report_csv(session, report, inputs)}


def reopen(store, key):
    session = store.get_comparison(key)
    settings = session["settings"]
    if session["mode"] != "kinetics" or "workbook_report" not in settings:
        raise ValueError("This comparison does not contain a frozen workbook regression")
    report, inputs = settings["workbook_report"], settings["workbook_inputs"]
    for run_id in session["run_ids"]:
        fit = nr.get_fit(store, run_id)
        if any(fit[k] != inputs[run_id][k] for k in ("revision_id", "dataset_id", "dataset_sha256", "source_sha256")):
            raise ValueError("The saved comparison no longer matches its input revisions")
    return {"id": key, "name": session["name"], "run_ids": session["run_ids"],
            "report": report, "inputs": inputs, "unqualified": unqualified_runs(report), "csv": report_csv(session, report, inputs)}


def list_saved(store, sample_id):
    sessions = []
    for row in store.list_comparisons():
        if row["mode"] == "kinetics":
            cfg = store.get_comparison(row["id"])["settings"]
            inputs = cfg.get("workbook_inputs")
            if inputs and all(r["sample_id"] == sample_id for r in inputs.values()):
                sessions.append({**row, "model": cfg["kinetic_model"], "count": len(inputs),
                                 "unqualified_count": len(unqualified_runs(cfg["workbook_report"]))})
    return sessions
