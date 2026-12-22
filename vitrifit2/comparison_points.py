"""Long-form, revision-pinned export of saved stress-relaxation comparisons.

All observations are canonical parsed measurements (seconds, MPa), not
physical instrument-file line numbers. Never interpolate, refit or drop rows.
"""
from __future__ import annotations

import csv
import hashlib
from io import StringIO
import math

from .comparison import _absolute_fit
from .persistence import VitriFitStore
from .timing import validate_indices

MAX_EXPORT_ROWS = 100_000
POINT_COLUMNS = (
    "comparison_id", "comparison_name", "series_ordinal", "run_id",
    "project_id", "project_name", "sample_id", "sample_name", "experiment_id",
    "curve_id", "source_curve_id", "original_filename", "source_sha256",
    "temperature_c", "model", "tau_definition", "revision_id", "is_current",
    "original_row_index", "included", "time_s", "observed_modulus_mpa",
    "normalized_modulus", "reference_time_s", "reference_modulus_mpa",
    "fit_normalized_prediction", "fit_absolute_prediction_mpa", "fit_absolute_status",
    "row_identity",
)


def _number(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def _safe_cell(value):
    # Protect spreadsheet text fields, but preserve actual negative numbers.
    if isinstance(value, str) and (value.lstrip().startswith(("=", "+", "-", "@"))
                                   or value.startswith(("\t", "\r", "\n"))):
        return "'" + value
    return value


def comparison_points_csv(store: VitriFitStore, comparison_id: str) -> str:
    """Export the saved session, including historically excluded observations.

    Missing/unverified fit pins leave BOTH fit columns blank. Observations
    remain available. An unavailable raw source, invalid observation/reference,
    or row-limit breach refuses the complete export rather than truncating it.
    """
    comparison = store.get_comparison(comparison_id)
    if comparison["mode"] != "curves":
        raise ValueError("Point CSV is available only for saved curve comparisons")
    catalog = {r["id"]: r for r in store.list_analysis_runs()}
    digests = {}
    prepared = []
    total = 0
    for ordinal, run_id in enumerate(comparison["run_ids"], 1):
        record = catalog[run_id]
        curve = store.get_curve_revision(record["curve_id"], record["revision_id"])
        times, moduli, mask = (curve[key] for key in ("time_s", "modulus_mpa", "mask"))
        if not (len(times) == len(moduli) == len(mask)):
            raise ValueError("Saved curve observations are not row-aligned")
        total += len(times)
        if total > MAX_EXPORT_ROWS:
            raise ValueError(f"Point CSV exceeds {MAX_EXPORT_ROWS:,} rows; save a smaller comparison")
        if (not all(_number(t) and t >= 0 for t in times)
                or not all(_number(g) for g in moduli)):
            raise ValueError("Saved curve contains invalid observations")
        retained = [(t, g) for t, g, keep in zip(times, moduli, mask) if keep]
        if not retained or retained[0][1] <= 0:
            raise ValueError("Point CSV requires a positive first retained reference modulus")
        t0, g0 = retained[0]
        normalized = [g / g0 for g in moduli]
        if not all(math.isfinite(g) for g in normalized):
            raise ValueError("Saved curve normalization is nonfinite")
        fit_absolute, status, fit_indices = _absolute_fit(record, retained)
        if status == "available":
            fit_normalized = record["results"]["fit_normalized_prediction"]
            fits = dict(zip(fit_indices, zip(fit_normalized, fit_absolute)))
        else:
            fits = {}
        exp = curve["experiment_id"]
        if exp not in digests:
            try:
                # get_original_file verifies the stored digest before returning.
                digests[exp] = hashlib.sha256(store.get_original_file(exp)).hexdigest()
            except OSError as exc:
                raise ValueError("Original source unavailable or failed integrity verification; no CSV exported") from exc
        meta = tuple(_safe_cell(v) for v in (
            comparison_id, comparison["name"], ordinal, run_id,
            record["project_id"], record["project_name"], record["sample_id"],
            record["sample_name"], exp, record["curve_id"], record["source_curve_id"],
            record["original_filename"], digests[exp], record["temperature_c"],
            record["model"], record["tau_definition"], record["revision_id"], record["is_current"],
        ))
        rows = curve.get("raw_indices", range(len(times)))
        validate_indices(rows, len(times))
        prepared.append((meta, rows, store.row_identity(record["curve_id"]), times, moduli, mask, normalized, t0, g0, fits, status))
    if not prepared:
        raise ValueError("Saved comparison has no curves")
    buffer = StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(POINT_COLUMNS)
    for meta, rows, identity, times, moduli, mask, normalized, t0, g0, fits, status in prepared:
        retained_index = 0
        for idx, t, g, keep, norm in zip(rows, times, moduli, mask, normalized):
            # Excluded rows may even share a timestamp with a retained row.
            # Map by the verified retained row ordinal, not time alone.
            prediction = fits.get(retained_index, ("", "")) if keep else ("", "")
            if keep:
                retained_index += 1
            writer.writerow((*meta, idx, keep, t, g, norm, t0, g0, *prediction, status, identity))
    return buffer.getvalue()
