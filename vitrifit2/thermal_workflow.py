"""Persistent thermal CSV analyses for DMA and DSC measurements."""
from __future__ import annotations

import csv
import hashlib
import json
import math
import re
from io import StringIO
from uuid import uuid4

import numpy as np

from .persistence import _json, _now
from .rheology_workflow import _ensure_analysis_schema, _parse_columns
from .sample_profile import attach_measurement_file, get_measurement_file
from .thermal_analysis import (
    MIDPOINT_METHOD, ONSET_METHOD, SEGMENTER_VERSION, WORKSPACE_ALGORITHM,
    analyze_dma_ramp, analyze_dsc_trace, analyze_dma_window, analyze_dsc_window,
    propose_segments,
)


def import_thermal_csv(store, measurement_id, filename, raw_bytes, *,
                       method, columns, modulus_unit="Pa",
                       heat_flow_unit="mW", heating_rate_c_min=None):
    _ensure_analysis_schema(store)
    expected = ({"temperature_c", "storage_modulus", "loss_modulus"}
                if method == "temperature_ramp"
                else {"temperature_c", "heat_flow"}
                if method == "calorimetry" else None)
    if not isinstance(columns, dict) or expected is None or set(columns) != expected:
        raise ValueError("Explicit complete DMA or DSC column mapping required")
    with store._db() as db:
        measurement = store._require(db, "v2_measurements", measurement_id)
        if (measurement["method"] != method or
                measurement["technique"] !=
                ("DMA" if method == "temperature_ramp" else "DSC")):
            raise ValueError("Technique/method mismatch")
    data = _parse_columns(raw_bytes, columns)
    if method == "temperature_ramp":
        results = analyze_dma_ramp(
            data["temperature_c"], data["storage_modulus"],
            data["loss_modulus"], modulus_unit=modulus_unit)
    else:
        results = analyze_dsc_trace(
            data["temperature_c"], data["heat_flow"],
            heat_flow_unit=heat_flow_unit,
            heating_rate_c_min=heating_rate_c_min)
    config = {"columns": columns, "modulus_unit": modulus_unit,
              "heat_flow_unit": heat_flow_unit,
              "heating_rate_c_min": heating_rate_c_min}
    file_id = attach_measurement_file(
        store, measurement_id, filename, raw_bytes,
        {"adapter": "explicit_thermal_csv", "method": method})
    aid = uuid4().hex
    with store._db() as db:
        db.execute("INSERT INTO v2_measurement_analyses VALUES (?,?,?,?,?,?,?,?)",
                   (aid, measurement_id, file_id, method, "thermal_csv_v1",
                    _json(config), _json(results), _now()))
    return aid


def get_thermal_analysis(store, analysis_id):
    _ensure_analysis_schema(store)
    with store._db() as db:
        row = store._require(db, "v2_measurement_analyses", analysis_id)
        if row["method"] not in ("temperature_ramp", "calorimetry"):
            raise ValueError("Not a thermal analysis")
        original = store._require(db, "v2_measurement_files", row["file_id"])
    get_measurement_file(store, row["file_id"])
    return {"analysis_id": row["id"], "measurement_id": row["measurement_id"],
            "file_id": row["file_id"], "source_sha256": original["sha256"],
            "method": row["method"], "algorithm_version": row["algorithm_version"],
            "config": json.loads(row["config_json"]),
            "results": json.loads(row["results_json"])}


def list_thermal_analyses(store, measurement_id):
    _ensure_analysis_schema(store)
    with store._db() as db:
        row = store._require(db, "v2_measurements", measurement_id)
        if row["technique"] not in ("DMA", "DSC"):
            raise ValueError("Not a thermal measurement")
        records = db.execute(
            "SELECT id FROM v2_measurement_analyses "
            "WHERE measurement_id=? AND method=? ORDER BY created_at,id",
            (measurement_id, row["method"])).fetchall()
    return [get_thermal_analysis(store, record["id"]) for record in records]


# ---------------------------------------------------------------------------
# Thermal workspace (``thermal_workspace_v1``).  Records live in their own
# append-only table; the legacy ``thermal_csv_v1`` rows, history and outputs
# above are never read or written by this code.
# ---------------------------------------------------------------------------
_COLUMNS = {"temperature_ramp": {"temperature_c", "storage_modulus", "loss_modulus"},
            "calorimetry": {"temperature_c", "heat_flow"}}


def _ensure_workspace_schema(store):
    _ensure_analysis_schema(store)
    with store._db() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS v2_thermal_workspace_analyses (
            id TEXT PRIMARY KEY,
            measurement_id TEXT NOT NULL REFERENCES v2_measurements(id),
            file_id TEXT NOT NULL REFERENCES v2_measurement_files(id),
            parent_id TEXT REFERENCES v2_thermal_workspace_analyses(id),
            method TEXT NOT NULL,
            algorithm_version TEXT NOT NULL,
            label TEXT,
            config_json TEXT NOT NULL,
            results_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_v2_thermal_ws_measurement
            ON v2_thermal_workspace_analyses(measurement_id);
        CREATE TRIGGER IF NOT EXISTS v2_thermal_ws_no_update
            BEFORE UPDATE ON v2_thermal_workspace_analyses
            BEGIN SELECT RAISE(ABORT, 'thermal workspace analyses are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS v2_thermal_ws_no_delete
            BEFORE DELETE ON v2_thermal_workspace_analyses
            BEGIN SELECT RAISE(ABORT, 'thermal workspace analyses are immutable'); END;
        """)


def _thermal_measurement(store, measurement_id):
    with store._db() as db:
        row = store._require(db, "v2_measurements", measurement_id)
    pair = (row["technique"], row["method"])
    if pair not in (("DMA", "temperature_ramp"), ("DSC", "calorimetry")):
        raise ValueError("Not a DMA temperature-ramp or DSC calorimetry measurement")
    return row


# Plain decimal or scientific notation only. Python's float() also accepts "1_0" (10.0), full-width
# digits and "nan"/"inf"; none of those may be silently read as a measurement.
_NUMBER = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", re.ASCII)


def _strict_float(cell):
    if not isinstance(cell, str) or not _NUMBER.fullmatch(cell.strip()):
        raise ValueError("Non-numeric or missing mapped CSV values")
    return float(cell)


KELVIN_OFFSET = 273.15
TEMPERATURE_UNITS = {"C": "identity_C", "K": "K_to_C_subtract_273.15"}
# Omitted is not an explicit declaration. Preserve the historical Celsius
# interpretation for existing callers/records without fabricating evidence.
_TEMPERATURE_UNDECLARED = object()


def _temperature_unit(unit):
    if not isinstance(unit, str) or unit not in TEMPERATURE_UNITS:
        raise ValueError("temperature_unit must be 'C' or 'K'; no other unit is converted")
    return unit


# Explicitly user-declared measurement conditions (CL-13 proposal). They are
# metadata pinned in the immutable config: never inferred from the trace,
# never defaulted, never inherited by a revision, and they do not change any
# computed value. Omitted fields stay unknown (absent), so records without a
# declaration keep their exact historical config shape.
CONDITIONS_VERSION = "thermal_conditions_v1"
DEFORMATION_MODES = ("tension", "compression", "shear", "single_cantilever",
                     "dual_cantilever", "three_point_bending")
_POSITIVE_NUMBER_FIELDS = {
    "temperature_ramp": ("heating_rate_c_min", "frequency_hz", "strain_amplitude_percent"),
    "calorimetry": (),
}
_CONDITION_FIELDS = {
    "temperature_ramp": _POSITIVE_NUMBER_FIELDS["temperature_ramp"] + ("deformation_mode",),
    "calorimetry": ("heating_cycle",),
}
_CONDITIONS_UNDECLARED = object()


def _measurement_conditions(conditions, method):
    """Validate a declaration and return its canonical stored form."""
    if not isinstance(conditions, dict) or not conditions:
        raise ValueError("measurement_conditions must be a non-empty object of declared fields; "
                         "omit it entirely when nothing is declared")
    allowed = _CONDITION_FIELDS[method]
    unknown = sorted(set(conditions) - set(allowed))
    if unknown:
        raise ValueError(f"measurement_conditions field(s) {', '.join(map(str, unknown))} do not apply "
                         f"to this method; allowed: {', '.join(allowed)}")
    out = {}
    for key in allowed:
        if key not in conditions:
            continue  # unknown stays absent; never filled in
        value = conditions[key]
        if key in _POSITIVE_NUMBER_FIELDS[method]:
            message = f"{key} must be a finite positive number (omit it if unknown)"
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(message)
            try:  # a huge JSON integer (e.g. 10**400) cannot become a float: refuse, never 500
                number = float(value)
            except OverflowError:
                raise ValueError(message) from None
            if not math.isfinite(number) or number <= 0:
                raise ValueError(message)
            out[key] = number
        elif key == "deformation_mode":
            if not isinstance(value, str) or value not in DEFORMATION_MODES:
                raise ValueError("deformation_mode must be one of " + ", ".join(DEFORMATION_MODES))
            out[key] = value
        elif key == "heating_cycle":
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError("heating_cycle must be a positive integer (1 = first heating); "
                                 "omit it if unknown")
            out[key] = value
    return {"version": CONDITIONS_VERSION, "source": "user_declared", **out}


def _stored_conditions(config, method):
    """Re-check a stored declaration on every recompute; absent means unknown."""
    if "measurement_conditions" not in config:
        return
    stored = config["measurement_conditions"]
    if (not isinstance(stored, dict) or stored.get("version") != CONDITIONS_VERSION
            or stored.get("source") != "user_declared"):
        raise ValueError("Stored measurement conditions are not a recognised declaration")
    fields = {k: v for k, v in stored.items() if k not in ("version", "source")}
    canonical = _measurement_conditions(fields, method)
    if json.dumps(canonical, sort_keys=True) != json.dumps(stored, sort_keys=True):  # 1 vs 1.0 too
        raise ValueError("Stored measurement conditions are not in canonical declared form")


TRAILING_EMPTY_MODES = ("refuse", "exclude")


def _trailing_empty_mode(mode):
    if mode not in TRAILING_EMPTY_MODES:
        raise ValueError("trailing_empty must be 'refuse' or 'exclude'")
    return mode


def _parse_trace(raw_bytes, columns, method, temperature_unit="C", trailing_empty="refuse"):
    """Explicitly mapped numeric columns plus the source line of every row.

    The mapped temperature is converted to degrees Celsius only when the user declares Kelvin;
    the raw bytes are never changed and the conversion is recorded in the analysis config.
    trailing_empty="exclude" (explicit, recorded) sets aside ONE contiguous block at the END of the file in
    which a mapped cell is empty and no mapped cell is non-numeric (spreadsheet column-padding); an empty cell
    anywhere else, or any non-numeric text, still refuses with its CSV line and column."""
    _trailing_empty_mode(trailing_empty)
    if (not isinstance(columns, dict) or set(columns) != _COLUMNS[method]
            or any(not isinstance(v, str) for v in columns.values())
            or len(set(columns.values())) != len(columns)):
        raise ValueError("Explicit complete column mapping with distinct CSV headers required")
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("CSV must be UTF-8 encoded") from exc
    reader = csv.DictReader(StringIO(text), strict=True)
    if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
        raise ValueError("Missing or duplicate CSV headers")
    if any(c not in reader.fieldnames for c in columns.values()):
        raise ValueError("Mapped CSV columns missing")
    data = {k: [] for k in columns}
    lines = []
    try:
        rows = []
        for row in reader:
            rows.append((reader.line_num, row))
    except csv.Error as exc:
        raise ValueError("Malformed CSV rows") from exc
    excluded = None
    if trailing_empty == "exclude":
        def _padding(row):
            cells = [row.get(c) for c in columns.values()]
            return (any(x is None or not x.strip() for x in cells)
                    and all(x is None or not x.strip() or (
                        _NUMBER.fullmatch(x.strip()) and math.isfinite(float(x))) for x in cells))
        keep = len(rows)
        while keep > 0 and None not in rows[keep - 1][1] and _padding(rows[keep - 1][1]):
            keep -= 1
        if keep < len(rows):
            excluded = {"first_csv_line": rows[keep][0], "last_csv_line": rows[-1][0],
                        "count": len(rows) - keep}
            rows = rows[:keep]
    for line, row in rows:
        if None in row:
            raise ValueError("CSV row contains more fields than the header")
        for k, c in columns.items():
            try:
                data[k].append(_strict_float(row[c]))
            except ValueError as exc:
                raise ValueError(f"Non-numeric or missing mapped CSV values "
                                 f"(CSV line {line}, column '{c}')") from exc
        lines.append(line)
    if not lines:
        raise ValueError("CSV contains no observations")
    if any(not math.isfinite(v) for vals in data.values() for v in vals):
        raise ValueError("CSV contains NaN or infinite mapped observations")
    data["csv_line"] = lines
    data["excluded_trailing_rows"] = excluded
    if _temperature_unit(temperature_unit) == "K":
        data["temperature_c"] = [v - KELVIN_OFFSET for v in data["temperature_c"]]
    return data


def attach_thermal_workspace_file(store, measurement_id, filename, raw_bytes):
    """Store the raw CSV once (content-addressed); nothing is analysed or changed."""
    _ensure_workspace_schema(store)
    _thermal_measurement(store, measurement_id)
    if isinstance(raw_bytes, bytes):
        try:
            head = csv.reader(StringIO(raw_bytes.decode("utf-8-sig")))
            if not next(head, None):
                raise ValueError
        except (UnicodeDecodeError, ValueError, csv.Error) as exc:
            raise ValueError("A UTF-8 CSV with a header row is required") from exc
    file_id = attach_measurement_file(store, measurement_id, filename, raw_bytes,
                                      {"adapter": "thermal_workspace_csv"})
    return {"file_id": file_id, "sha256": hashlib.sha256(raw_bytes).hexdigest(),
            "byte_count": len(raw_bytes), "filename": filename}


def _file_for(store, measurement_id, file_id):
    with store._db() as db:
        rec = store._require(db, "v2_measurement_files", file_id)
    if rec["measurement_id"] != measurement_id:
        raise ValueError("File does not belong to this measurement")
    return rec, get_measurement_file(store, file_id)


def open_thermal_workspace_trace(store, measurement_id, file_id, *, columns,
                                 reversal_threshold_c, temperature_unit=_TEMPERATURE_UNDECLARED,
                                 trailing_empty="refuse"):
    """Parse the stored bytes and propose segments; nothing is persisted."""
    _ensure_workspace_schema(store)
    method = _thermal_measurement(store, measurement_id)["method"]
    rec, raw = _file_for(store, measurement_id, file_id)
    declared = None if temperature_unit is _TEMPERATURE_UNDECLARED else _temperature_unit(temperature_unit)
    effective = declared or "C"
    data = _parse_trace(raw, columns, method, effective, trailing_empty)
    segments = propose_segments(data["temperature_c"], reversal_threshold_c=reversal_threshold_c)
    return {"measurement_id": measurement_id, "file_id": file_id, "method": method,
            "source_sha256": rec["sha256"], "n_rows": len(data["csv_line"]),
            "columns": columns, "temperature_unit": effective,
            "input_temperature_unit": declared,
            "temperature_conversion": TEMPERATURE_UNITS[declared] if declared else None,
            "trailing_empty": trailing_empty, "excluded_trailing_rows": data["excluded_trailing_rows"],
            "row_index": list(range(len(data["csv_line"]))),
            "csv_line": data["csv_line"],
            "trace": {k: v for k, v in data.items() if k not in ("csv_line", "excluded_trailing_rows")},
            "segmenter": {"version": SEGMENTER_VERSION, "reversal_threshold_c": reversal_threshold_c,
                          "note": "Proposal from the temperature column only; confirm or change before analysis."},
            "segments": segments}


def _compute(raw, method, config):
    _stored_conditions(config, method)
    if "temperature_unit" in config:
        declared = _temperature_unit(config["temperature_unit"])
        if config.get("temperature_conversion") != TEMPERATURE_UNITS[declared]:
            raise ValueError("Stored temperature conversion is inconsistent with the declared unit")
    elif "temperature_conversion" in config:
        raise ValueError("Temperature conversion without a declared input unit")
    data = _parse_trace(raw, config["columns"], method, config.get("temperature_unit", "C"),
                        config.get("trailing_empty", "refuse"))
    if config.get("trailing_empty") == "exclude" and (
            "excluded_trailing_rows" not in config
            or config["excluded_trailing_rows"] != data["excluded_trailing_rows"]):
        raise ValueError("Stored trailing-row exclusion does not match the raw source")
    w = config["window"]
    if method == "temperature_ramp":
        return analyze_dma_window(
            data["temperature_c"], data["storage_modulus"], data["loss_modulus"],
            modulus_unit=config["modulus_unit"], row_start=w["row_start"], row_end=w["row_end"],
            direction=w["direction"], reversal_threshold_c=config["reversal_threshold_c"],
            csv_lines=data["csv_line"], onset_windows=config.get("onset_windows"))
    return analyze_dsc_window(
        data["temperature_c"], data["heat_flow"], heat_flow_unit=config["heat_flow_unit"],
        row_start=w["row_start"], row_end=w["row_end"], direction=w["direction"],
        reversal_threshold_c=config["reversal_threshold_c"],
        scan_rate_c_min=config.get("scan_rate_c_min"), csv_lines=data["csv_line"],
        midpoint_windows=config.get("midpoint_windows"))


def _record(store, row):
    with store._db() as db:
        original = store._require(db, "v2_measurement_files", row["file_id"])
    get_measurement_file(store, row["file_id"])  # raw-byte integrity on every read
    return {"analysis_id": row["id"], "measurement_id": row["measurement_id"],
            "file_id": row["file_id"], "source_sha256": original["sha256"],
            "parent_id": row["parent_id"], "method": row["method"],
            "algorithm_version": row["algorithm_version"], "label": row["label"],
            "config": json.loads(row["config_json"]),
            "results": json.loads(row["results_json"]), "created_at": row["created_at"]}


def create_thermal_workspace_analysis(store, measurement_id, file_id, *, columns,
                                      reversal_threshold_c, window, modulus_unit="Pa",
                                      heat_flow_unit="mW", scan_rate_c_min=None,
                                      onset_windows=None, midpoint_windows=None, parent_id=None,
                                      label=None, temperature_unit=_TEMPERATURE_UNDECLARED,
                                      trailing_empty="refuse",
                                      measurement_conditions=_CONDITIONS_UNDECLARED):
    """Analyse one confirmed window as a NEW immutable record (never an update)."""
    _ensure_workspace_schema(store)
    method = _thermal_measurement(store, measurement_id)["method"]
    _file_for(store, measurement_id, file_id)
    if (not isinstance(window, dict) or set(window) != {"row_start", "row_end", "direction"}):
        raise ValueError("Window needs row_start, row_end and direction")
    if label is not None and (not isinstance(label, str) or not label.strip() or len(label) > 120):
        raise ValueError("Label must be 1-120 characters")
    if method == "calorimetry" and onset_windows is not None:
        raise ValueError("DSC takes midpoint_windows (pre/post baselines); onset and enthalpy "
                         "analysis is not implemented")
    if method == "temperature_ramp" and midpoint_windows is not None:
        raise ValueError("midpoint_windows applies to DSC only")
    if method == "temperature_ramp" and scan_rate_c_min is not None:
        raise ValueError("scan_rate_c_min applies to DSC only")
    declared = None if temperature_unit is _TEMPERATURE_UNDECLARED else _temperature_unit(temperature_unit)
    effective = declared or "C"
    conditions = (None if measurement_conditions is _CONDITIONS_UNDECLARED
                  else _measurement_conditions(measurement_conditions, method))
    if parent_id is not None:
        with store._db() as db:
            parent = store._require(db, "v2_thermal_workspace_analyses", parent_id)
        if parent["measurement_id"] != measurement_id or parent["file_id"] != file_id:
            raise ValueError("Parent analysis must use the same measurement and raw file")
        # A child may deliberately correct a unit only through an explicit
        # declaration. Never silently turn a declared K (or C) parent into
        # an undeclared historical-C interpretation.
        if "temperature_unit" in json.loads(parent["config_json"]) and declared is None:
            raise ValueError("Declare temperature_unit when revising a record with a declared unit")
    _trailing_empty_mode(trailing_empty)
    config = {"columns": columns, "reversal_threshold_c": reversal_threshold_c,
              "window": {k: window[k] for k in ("row_start", "row_end", "direction")},
              "numpy_version": np.__version__, "segmenter_version": SEGMENTER_VERSION}
    if declared is not None:
        config.update(temperature_unit=declared, temperature_conversion=TEMPERATURE_UNITS[declared])
    if conditions is not None:  # written only when declared; never copied from a parent
        config.update(measurement_conditions=conditions)
    if trailing_empty == "exclude":  # written only when chosen, so earlier records recompute identically
        config.update(trailing_empty="exclude", excluded_trailing_rows=_parse_trace(
            _file_for(store, measurement_id, file_id)[1], columns, method, effective,
            "exclude")["excluded_trailing_rows"])
    if method == "temperature_ramp":
        config.update(modulus_unit=modulus_unit, onset_windows=onset_windows,
                      onset_method=ONSET_METHOD if onset_windows else None)
    else:
        config.update(heat_flow_unit=heat_flow_unit, scan_rate_c_min=scan_rate_c_min)
        if midpoint_windows is not None:  # absent for old records so they still recompute exactly
            config.update(midpoint_windows=midpoint_windows, midpoint_method=MIDPOINT_METHOD)
    _, raw = _file_for(store, measurement_id, file_id)
    results = _compute(raw, method, config)  # validate everything before any write
    aid = uuid4().hex
    with store._db() as db:
        db.execute("INSERT INTO v2_thermal_workspace_analyses VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (aid, measurement_id, file_id, parent_id, method, WORKSPACE_ALGORITHM,
                    label, _json(config), _json(results), _now()))
    return get_thermal_workspace_analysis(store, aid)


def get_thermal_workspace_analysis(store, analysis_id):
    _ensure_workspace_schema(store)
    with store._db() as db:
        row = store._require(db, "v2_thermal_workspace_analyses", analysis_id)
    return _record(store, row)


def list_thermal_workspace_analyses(store, measurement_id):
    _ensure_workspace_schema(store)
    _thermal_measurement(store, measurement_id)
    with store._db() as db:
        rows = db.execute("SELECT * FROM v2_thermal_workspace_analyses WHERE measurement_id=? "
                          "ORDER BY created_at,id", (measurement_id,)).fetchall()
    return [_record(store, r) for r in rows]


def verify_thermal_workspace_analysis(store, analysis_id):
    """Recompute from the original bytes and compare with the stored result."""
    record = get_thermal_workspace_analysis(store, analysis_id)
    _, raw = _file_for(store, record["measurement_id"], record["file_id"])
    again = json.loads(_json(_compute(raw, record["method"], record["config"])))
    return {"analysis_id": analysis_id, "reproduced": again == record["results"],
            "source_sha256": record["source_sha256"], "algorithm_version": record["algorithm_version"],
            "numpy_version_recorded": record["config"].get("numpy_version"),
            "numpy_version_now": np.__version__}
