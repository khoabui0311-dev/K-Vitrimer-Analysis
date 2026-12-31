"""Results as CSV. Every row names its curve, and measured values keep the row number of their file."""
from __future__ import annotations

from vitrifit2.advanced_relaxation import tts_unqualified
from vitrifit2.qualification import NOT_FLAGGED
from vitrifit3.tables import csv_text

from .advanced import current_spectra, master_request
from .curves import measured
from .kinetics import Relaxation, kinetic_request, report_text


def _parameters(f):
    return "; ".join(f"{n}={v!r}" for n, v in zip(f["results"]["reliability"]["covariance_parameter_names"], f["results"]["parameters"]))


def measured_csv(a: Relaxation, source_names: dict, sources: dict) -> str:
    """Every point of the chosen rows in seconds and MPa. Nothing is confirmed, fitted or left out for this."""
    rows, refused = [], []
    for c in a.curves:
        try:
            p = measured(c, sources)
        except ValueError as exc:
            refused.append(f"{c.name}: {exc}")
            continue
        out = set(c.excluded_rows)
        rows += [[c.series, c.name, source_names.get(c.pick.source), c.pick.sheet, c.pick.source, c.temperature, None if c.temperature is None else c.temperature_unit,
                  c.pick.time_zero, c.pick.time_unit, r, t, g, "yes" if r in out else "no", "yes" if c.confirmed else "no"]
                 for r, t, g in zip(p["rows"], p["time_s"], p["modulus_mpa"])]
    if refused:  # a table that lacks a curve would not say so
        raise ValueError(refused[0])
    if not rows:
        raise ValueError("There is no curve to export")
    return csv_text(["series", "curve", "source_file", "sheet", "source_sha256", "temperature", "temperature_unit", "time_zero_in_file", "time_unit_in_file",
                     "file_row", "time_s", "modulus_mpa", "removed_from_fit", "columns_confirmed"], rows)


def fits_csv(a: Relaxation, source_names: dict) -> str:
    fits = a.current()
    header = ["series", "curve", "source_file", "sheet", "source_sha256", "temperature_c", "model", "tau_definition", "plateau_mode",
              "plateau_mpa", "time_zero_in_file", "time_unit_in_file", "window_start_s", "window_end_s", "points", "excluded_file_rows", "tau_s", "beta", "r2", "aicc", "bic",
              "reference_modulus_mpa", "tau_1e_observed_s", "parameters", "flags", "warnings", "qualification", "engine", "fit_digest", "chosen_for_kinetics"]
    rows = []
    for c in a.curves:
        f = fits.get(c.id)
        if not f:
            continue
        r, m = f["results"], f["mapping"]
        rows.append([c.series, c.name, source_names.get(c.pick.source), c.pick.sheet, c.pick.source, m["temperature_c"], m["model"],
                     f["tau_definition"], m["plateau_mode"], r["reliability"]["plateau_mpa"], c.pick.time_zero, c.pick.time_unit, m["start_s"], m["end_s"],
                     f["selection"]["count"], " ".join(map(str, c.excluded_rows)), r["tau_s"], r["beta"], r["r2"], r["aicc"], r["bic"],
                     r["reference_modulus_mpa"], r["raw_1e"]["tau_s"], _parameters(f), "; ".join(r["flags"]), "; ".join(r["warnings"]),
                     f["unqualified"] or NOT_FLAGGED, f["config"]["scientific_engine"], f["fit_digest"], "yes" if c.in_kinetics else "no"])
    if not rows:
        raise ValueError("There is no current fit to export")
    return csv_text(header, rows)


def points_csv(a: Relaxation, source_names: dict) -> str:
    """The points inside each fit window in seconds and MPa, and the fitted value where the engine evaluated it."""
    fits, rows = a.current(), []
    for c in a.curves:
        f = fits.get(c.id)
        if not f:
            continue
        ref, fitted = f["results"]["reference_modulus_mpa"], dict(zip(f["grid"]["rows"], f["grid"]["absolute_mpa"]))
        for i, t, g in zip(f["mapping"]["source_rows"], f["time_s"], f["modulus_mpa"]):
            y = fitted.get(i)
            rows.append([c.series, c.name, f["mapping"]["temperature_c"], c.pick.first_row + i - 1, t, g, y, g / ref, None if y is None else y / ref])
    if not rows:
        raise ValueError("There is no current fit to export")
    return csv_text(["series", "curve", "temperature_c", "file_row", "time_s", "modulus_mpa", "fit_modulus_mpa", "normalized_modulus",
                     "fit_normalized_modulus"], rows)


def kinetics_csv(a: Relaxation, source_names: dict) -> str:
    if not a.kinetics or a.kinetics["request"] != kinetic_request(a):
        raise ValueError("Calculate the kinetics first")
    return report_text(a.kinetics)


def _master(a):
    if not a.master or a.master["request"] != master_request(a):
        raise ValueError("Calculate the master curve first")
    report = a.master["report"]
    return report, {s["run_id"]: s for s in report["sources"]}, tts_unqualified(report)


def master_csv(a: Relaxation, source_names: dict) -> str:
    report, sources, loose = _master(a)
    s = report["settings"]
    header = ["series", "curve", "temperature_c", "reference_temperature_c", "tau_s", "a_t", "log10_a_t", "file_row", "time_s", "reduced_time_s",
              "modulus_mpa" if s["normalization"] == "absolute" else "normalized_modulus", "qualification"]
    return csv_text(header, [[sources[c["run_id"]]["sample_name"], sources[c["run_id"]]["source_curve_id"], c["temperature_c"], s["reference_temperature_c"],
                              sources[c["run_id"]]["tau_s"], c["shift_factor"], c["log10_shift_factor"], *row, loose.get(c["run_id"]) or NOT_FLAGGED]
                             for c in report["curves"] for row in zip(c["retained_row_indices"], c["time_s"], c["shifted_time_s"], c["modulus"])])


def overlap_csv(a: Relaxation, source_names: dict) -> str:
    report, sources, loose = _master(a)
    keys = ["overlap_decades", "grid_points", "supported_fraction", "rmse", "relative_rmse"]
    return csv_text(["curve_a", "curve_b", *keys, "qualification"],
                    [[sources[p["run_a"]]["source_curve_id"], sources[p["run_b"]]["source_curve_id"], *(p[k] for k in keys),
                      loose.get(p["run_a"]) or loose.get(p["run_b"]) or NOT_FLAGGED] for p in report["overlaps"]])


def _spectra(a):
    found = current_spectra(a)
    if not found:
        raise ValueError("Calculate a spectrum first")
    return [([c.series, c.name, found[c.id]["report"]["sources"][0]["temperature_c"]], found[c.id]["report"]) for c in a.curves if c.id in found]


def spectrum_csv(a: Relaxation, source_names: dict) -> str:
    return csv_text(["series", "curve", "temperature_c", "modes", "alpha", "tail_subtracted", "tail_offset_mpa", "relative_rmse", "weighted_geometric_tau_s",
                     "tau_s", "modal_weight_mpa", "within_measured_times"],
                    [[*who, r["settings"]["modes"], r["settings"]["alpha"], r["settings"]["subtract_tail"], r["estimated_plateau_mpa"], r["relative_rmse"],
                      r["weighted_geometric_tau_s"], *row] for who, r in _spectra(a)
                     for row in zip(r["tau_s"], r["modal_weights_mpa"], r["within_observed_time_window"])])


def spectrum_points_csv(a: Relaxation, source_names: dict) -> str:
    return csv_text(["series", "curve", "temperature_c", "file_row", "time_s", "modulus_mpa", "rebuilt_modulus_mpa", "residual_mpa"],
                    [[*who, *row] for who, r in _spectra(a)
                     for row in zip(r["retained_row_indices"], r["time_s"], r["observed_mpa"], r["reconstructed_mpa"], r["residual_mpa"])])
