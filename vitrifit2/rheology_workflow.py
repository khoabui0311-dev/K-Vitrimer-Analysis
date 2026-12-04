"""Explicit-column CSV import and persisted rheology analysis workflow.

This is a narrow, auditable adapter, not automatic instrument format detection.
Original bytes are stored first; derived results are versioned by source file.
"""
from __future__ import annotations

import csv
from io import StringIO
import json
import math
from uuid import uuid4

from .frequency_sweep import analyze_frequency_sweep
from .header_units import check_declared
from .lvr_screening import assess_oscillatory_lvr
from .sample_profile import (
    attach_measurement_file, ensure_sample_profile_schema, get_measurement_file,
)
from .persistence import _json, _now
from .record_immutability import trigger_sql


def _parse_columns(raw_bytes, columns, *, with_lines=False):
    if not isinstance(columns, dict) or not columns:
        raise ValueError("Explicit column mapping is required")
    if not isinstance(raw_bytes, bytes):
        raise TypeError("raw_bytes must be bytes")
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("CSV must be UTF-8 encoded") from exc
    reader = csv.DictReader(StringIO(text), strict=True)
    if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
        raise ValueError("Missing or duplicate CSV headers")
    if any(not isinstance(c, str) for c in columns.values()):
        raise ValueError("Mapped CSV columns must be strings")
    if len(set(columns.values())) != len(columns):
        raise ValueError("Duplicate mapped CSV columns")
    if any(c not in reader.fieldnames for c in columns.values()):
        raise ValueError("Mapped CSV columns missing")
    rows, lines = [], []
    try:
        for row in reader:
            rows.append(row)
            lines.append(reader.line_num)       # physical CSV line (header = line 1)
    except csv.Error as exc:
        raise ValueError("Malformed CSV rows") from exc
    if any(None in row for row in rows):
        raise ValueError("CSV row contains more fields than the header")
    if not rows:
        raise ValueError("CSV contains no observations")
    try:
        data = {name: [float(row[column]) for row in rows]
                for name, column in columns.items()}
    except (TypeError, ValueError, KeyError) as exc:
        raise ValueError("Non-numeric or missing mapped CSV values") from exc
    if any(not math.isfinite(v) for values in data.values() for v in values):
        raise ValueError("CSV contains NaN or infinite mapped observations")
    return (data, lines) if with_lines else data


def _ensure_analysis_schema(store):
    ensure_sample_profile_schema(store)
    with store._db() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS v2_measurement_analyses (
            id TEXT PRIMARY KEY,
            measurement_id TEXT NOT NULL REFERENCES v2_measurements(id),
            file_id TEXT NOT NULL REFERENCES v2_measurement_files(id),
            method TEXT NOT NULL,
            algorithm_version TEXT NOT NULL,
            config_json TEXT NOT NULL,
            results_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_v2_analyses_measurement
            ON v2_measurement_analyses(measurement_id);
        """ + trigger_sql("v2_measurement_analyses"))


FREQUENCY_UNITS = ("Hz", "rad/s")
MODULUS_UNITS = {"Pa": 1.0, "kPa": 1e3, "MPa": 1e6}
STRAIN_UNITS = {"%": 1.0, "fraction": 100.0}       # stored as strain_percent


def resolve_units(method, columns, *, frequency_unit, modulus_unit, strain_unit):
    """Explicit units only (CL-50 P1-1, P1-2, P2-3, P2-4); returns (units, declared headers).

    Frequency and modulus units must be chosen; they are never defaulted. Strain may be
    chosen, or confirmed by a header that declares percent (the only unit before CX-69).
    A header that declares a different unit from the choice is refused.
    """
    if modulus_unit in (None, ""):
        raise ValueError("Choose the modulus unit (Pa, kPa or MPa); it is never assumed.")
    if modulus_unit not in MODULUS_UNITS:
        raise ValueError("modulus_unit must be Pa, kPa or MPa")
    declared = {}
    for key in ("storage_modulus", "loss_modulus"):
        if key in columns:
            declared[columns[key]] = check_declared(columns[key], modulus_unit, "modulus")
    units = {"modulus_unit": modulus_unit, "frequency_unit": None, "strain_unit": None,
             "strain_unit_source": None}
    if method == "frequency_sweep":
        if frequency_unit in (None, ""):
            raise ValueError("Choose the frequency unit (Hz or rad/s); it is never assumed.")
        if frequency_unit not in FREQUENCY_UNITS:
            raise ValueError("frequency_unit must be Hz or rad/s")
        declared[columns["frequency"]] = check_declared(columns["frequency"], frequency_unit, "frequency")
        units["frequency_unit"] = frequency_unit
    else:
        header = columns["strain_percent"]
        if strain_unit in (None, ""):
            found = check_declared(header, "%", "strain")
            if found != "%":
                raise ValueError(f"Choose the strain unit (% or fraction) for column '{header}'; it is never assumed.")
            strain_unit, source = "%", "declared_header"
        else:
            if strain_unit not in STRAIN_UNITS:
                raise ValueError("strain_unit must be % or fraction")
            check_declared(header, strain_unit, "strain")
            source = "chosen"
        declared[header] = check_declared(header, strain_unit, "strain")
        units.update(strain_unit=strain_unit, strain_unit_source=source)
    return units, declared


def analyze_rheology_csv(store, measurement_id, filename, raw_bytes, *,
                         method, columns, frequency_unit=None,
                         modulus_unit=None, strain_unit=None, plateau_points=5,
                         departure_fraction=0.05, max_plateau_cv=0.03):
    """Validate/compute before committing file and analysis records.

    Method must match the existing measurement; units must be explicit.
    """
    _ensure_analysis_schema(store)
    required = ({"frequency", "storage_modulus", "loss_modulus"}
                if method == "frequency_sweep"
                else {"strain_percent", "storage_modulus"}
                if method == "amplitude_sweep" else None)
    if required is None or not isinstance(columns, dict) or set(columns) != required:
        raise ValueError("Unsupported rheology method or incomplete column mapping")
    with store._db() as db:
        measurement = store._require(db, "v2_measurements", measurement_id)
        if measurement["technique"] != "Rheology" or measurement["method"] != method:
            raise ValueError("Measurement technique/method mismatch")
    units, declared = resolve_units(method, columns, frequency_unit=frequency_unit,
                                    modulus_unit=modulus_unit, strain_unit=strain_unit)
    data, lines = _parse_columns(raw_bytes, columns, with_lines=True)
    if method == "frequency_sweep":
        result = analyze_frequency_sweep(
            data["frequency"], data["storage_modulus"], data["loss_modulus"],
            frequency_unit=units["frequency_unit"], modulus_unit=modulus_unit)
        # Stored arrays are in ascending frequency; map each point to its physical CSV line (P2-4).
        order = sorted(range(len(lines)), key=lambda i: data["frequency"][i])
        result["source_rows"] = [lines[i] for i in order]
        result["source_rows_convention"] = "csv_file_line_1based_header_is_line_1"
    else:
        scale = MODULUS_UNITS[modulus_unit]
        strain = [v * STRAIN_UNITS[units["strain_unit"]] for v in data["strain_percent"]]
        result = assess_oscillatory_lvr(
            strain, [v * scale for v in data["storage_modulus"]],
            plateau_points=plateau_points,
            departure_fraction=departure_fraction,
            max_plateau_cv=max_plateau_cv)
        # Preserve original observation order in analysis results for inspectable
        # browser plots. Raw bytes remain the authoritative immutable source.
        result["observations"] = {
            "strain_percent": strain,
            "storage_modulus_pa": [v * scale for v in data["storage_modulus"]],
            "source_rows": lines}
    config = {"columns": columns, **units,
              "declared_header_units": declared, "plateau_points": plateau_points,
              "departure_fraction": departure_fraction,
              "max_plateau_cv": max_plateau_cv}
    file_id = attach_measurement_file(store, measurement_id, filename, raw_bytes,
                                      {"adapter": "explicit_csv", "method": method})
    analysis_id = uuid4().hex
    with store._db() as db:
        db.execute("INSERT INTO v2_measurement_analyses VALUES (?,?,?,?,?,?,?,?)",
                   (analysis_id, measurement_id, file_id, method,
                    "rheology_csv_v2", _json(config), _json(result), _now()))
    return analysis_id


def get_rheology_analysis(store, analysis_id):
    _ensure_analysis_schema(store)
    with store._db() as db:
        row = store._require(db, "v2_measurement_analyses", analysis_id)
        if row["method"] not in ("amplitude_sweep", "frequency_sweep"):
            raise ValueError("Not a rheology analysis")
        file = store._require(db, "v2_measurement_files", row["file_id"])
    # Recheck raw-file integrity whenever reproducing an analysis.
    get_measurement_file(store, row["file_id"])
    return {"analysis_id": analysis_id, "measurement_id": row["measurement_id"],
            "file_id": row["file_id"], "source_sha256": file["sha256"],
            "method": row["method"], "algorithm_version": row["algorithm_version"],
            "config": json.loads(row["config_json"]),
            "results": json.loads(row["results_json"])}
