"""Results as CSV. Every row names its curve, and measured values keep the row number of their file."""
from __future__ import annotations

import csv
import io

from vitrifit2.comparison_points import _safe_cell
from vitrifit2.qualification import NOT_FLAGGED

from .document import Relaxation


def _csv(header, rows):
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(header)
    w.writerows([["" if v is None else _safe_cell(v) for v in row] for row in rows])
    return out.getvalue()


def _parameters(f):
    return "; ".join(f"{n}={v!r}" for n, v in zip(f["results"]["reliability"]["covariance_parameter_names"], f["results"]["parameters"]))


def fits_csv(a: Relaxation, source_names: dict) -> str:
    fits = a.current()
    header = ["series", "curve", "source_file", "sheet", "source_sha256", "temperature_c", "model", "tau_definition", "plateau_mode",
              "plateau_mpa", "window_start_s", "window_end_s", "points", "excluded_file_rows", "tau_s", "beta", "r2", "aicc", "bic",
              "reference_modulus_mpa", "tau_1e_observed_s", "parameters", "flags", "warnings", "qualification", "engine", "fit_digest"]
    rows = []
    for c in a.curves:
        f = fits.get(c.id)
        if not f:
            continue
        r, m = f["results"], f["mapping"]
        rows.append([c.series, c.name, source_names.get(c.pick.source), c.pick.sheet, c.pick.source, m["temperature_c"], m["model"],
                     f["tau_definition"], m["plateau_mode"], r["reliability"]["plateau_mpa"], m["start_s"], m["end_s"],
                     f["selection"]["count"], " ".join(map(str, c.excluded_rows)), r["tau_s"], r["beta"], r["r2"], r["aicc"], r["bic"],
                     r["reference_modulus_mpa"], r["raw_1e"]["tau_s"], _parameters(f), "; ".join(r["flags"]), "; ".join(r["warnings"]),
                     f["unqualified"] or NOT_FLAGGED, f["config"]["scientific_engine"], f["fit_digest"]])
    if not rows:
        raise ValueError("There is no current fit to export")
    return _csv(header, rows)


def points_csv(a: Relaxation) -> str:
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
    return _csv(["series", "curve", "temperature_c", "file_row", "time_s", "modulus_mpa", "fit_modulus_mpa", "normalized_modulus",
                 "fit_normalized_modulus"], rows)
