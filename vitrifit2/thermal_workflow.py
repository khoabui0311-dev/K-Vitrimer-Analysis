"""Persistent thermal CSV analyses for DMA and DSC measurements."""
from __future__ import annotations

import csv
import hashlib
import json
import math
import re
from io import StringIO
from pathlib import Path
from uuid import uuid4

import numpy as np

from .actuation import _sheets, _table, MAX_ROWS, MAX_COLUMNS
from .text_encoding import decode_instrument_text
from .thermal_import_probe import suggest_thermal_layout
from .persistence import _json, _now
from .rheology_workflow import _ensure_analysis_schema, _parse_columns
from .sample_profile import attach_measurement_file, get_measurement_file
from .thermal_analysis import (
    MIDPOINT_METHOD, ONSET_METHOD, SEGMENTER_VERSION, WORKSPACE_ALGORITHM,
    analyze_dma_ramp, analyze_dsc_trace, analyze_dma_window, analyze_dsc_window,
    propose_segments,
)


def import_thermal_csv(store, measurement_id, filename, raw_bytes, *,
                       method, columns, modulus_unit="",
                       heat_flow_unit="", heating_rate_c_min=None):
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
        CREATE TABLE IF NOT EXISTS figure_composition_thermal_windows (
            figure_id TEXT NOT NULL REFERENCES figure_compositions(id),
            analysis_id TEXT NOT NULL REFERENCES v2_thermal_workspace_analyses(id),
            PRIMARY KEY(figure_id, analysis_id)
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


def _layout_kind(raw):
    if raw.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return ".xls"
    if raw.startswith(b"PK\x03\x04"):
        return ".xlsx"
    return ".csv"


_TEXT_ENCODINGS = ("utf-8-sig", "windows-1252", "utf-16")


def _decode_thermal_text(raw, encoding):
    if encoding not in _TEXT_ENCODINGS:
        raise ValueError("Choose UTF-8, Windows-1252 or UTF-16 (BOM required)")
    try:
        return decode_instrument_text(raw, encoding)
    except ValueError as exc:
        raise ValueError(f"Cannot decode thermal text as {encoding}; choose the correct encoding. {exc}") from exc


def _thermal_table(raw, kind, sheet, delimiter, encoding="utf-8-sig"):
    if kind != ".csv":
        if encoding != "utf-8-sig":
            raise ValueError("Text encoding does not apply to Excel workbooks")
        return _table(raw, kind, sheet, delimiter)
    # Decode strictly, then use the existing bounded reader. Original raw bytes
    # are always stored and hashed; this conversion exists only in memory.
    decoded = _decode_thermal_text(raw, encoding)
    return _table(raw if encoding == "utf-8-sig" else decoded.encode("utf-8"), kind, sheet, delimiter)


def _mapped_table(raw, columns, method, layout):
    keys = {"kind", "sheet", "first_row", "last_row", "delimiter", "decimal_mark"}
    if type(layout) is not dict or set(layout) not in (keys, keys | {"encoding"}):
        raise ValueError("Explicit table layout required")
    kind = _layout_kind(raw)
    if layout["kind"] != kind:
        raise ValueError("Declared format does not match original file")
    first, last = layout["first_row"], layout["last_row"]
    if type(first) is not int or type(last) is not int or not 1 <= first < last <= MAX_ROWS:
        raise ValueError("Choose a valid inclusive physical row range")
    decimal = layout["decimal_mark"]
    if decimal not in (".", ",") or (kind == ".csv" and layout["delimiter"] == decimal):
        raise ValueError("Choose a non-ambiguous decimal mark and separator")
    if kind != ".csv" and (decimal != "." or layout["delimiter"] != ","):
        raise ValueError("Excel numeric cells use the workbook values; choose dot and comma placeholders")
    if (not isinstance(columns, dict) or set(columns) != _COLUMNS[method]
            or any(not isinstance(v,str) or not re.fullmatch(r"(?:[1-9][0-9]?|100)",v) for v in columns.values())):
        raise ValueError("Choose one-based source column numbers")
    indices = {k:int(v)-1 for k,v in columns.items()}
    if len(set(indices.values()))!=len(indices) or max(indices.values())>=MAX_COLUMNS:
        raise ValueError("Mapped columns must be distinct and within 1–100")
    if kind != ".csv" and "encoding" in layout:
        raise ValueError("Text encoding does not apply to Excel workbooks")
    table = _thermal_table(raw, kind, layout["sheet"], layout["delimiter"], layout.get("encoding", "utf-8-sig"))
    selected = [(n, row) for n,row in table if first <= n <= last]
    if [n for n,_ in selected] != list(range(first,last+1)):
        raise ValueError("Selected physical rows missing; no interior rows are skipped")
    data = {k:[] for k in columns}
    for n,row in selected:
        for k,i in indices.items():
            v = row[i] if i<len(row) else None
            try:
                if type(v) in (int,float):
                    value=float(v)
                elif isinstance(v,str):
                    if decimal==",":
                        if "." in v:
                            raise ValueError
                        v=v.replace(",",".")
                    value=_strict_float(v)
                else:
                    raise ValueError
                if not math.isfinite(value):
                    raise ValueError
            except (ValueError, OverflowError) as exc:
                raise ValueError(f"Non-numeric or missing mapped value (physical row {n}, column {i+1})") from exc
            data[k].append(value)
    data["csv_line"]=[n for n,_ in selected]
    return data


def _parse_trace(raw_bytes, columns, method, layout=None):
    """Explicitly mapped numeric columns plus the physical source row of every observation."""
    if layout is not None:
        return _mapped_table(raw_bytes, columns, method, layout)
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
    return data


def attach_thermal_workspace_file(store, measurement_id, filename, raw_bytes):
    """Store the raw text or workbook once; nothing is analysed or changed."""
    _ensure_workspace_schema(store)
    _thermal_measurement(store, measurement_id)
    if not isinstance(raw_bytes, bytes) or not raw_bytes:
        raise ValueError("A nonempty source file is required")
    kind = _layout_kind(raw_bytes)
    suffix=Path(filename).suffix.lower()
    if kind in (".xls",".xlsx"):
        if suffix!=kind:
            raise ValueError("Excel file extension does not match its content")
        sheets=_sheets(raw_bytes,kind)
    else:
        if suffix in (".xls",".xlsx"):
            raise ValueError("Not a genuine Excel workbook")
        sheets=[]
    encodings = []
    if kind == ".csv":
        for encoding in _TEXT_ENCODINGS:
            try:
                if _decode_thermal_text(raw_bytes, encoding).strip():
                    encodings.append(encoding)
            except ValueError:
                continue
        if not encodings:
            raise ValueError("A nonempty valid UTF-8, Windows-1252 or BOM-marked UTF-16 text file is required")
    encoding_ambiguous = len(encodings) > 1 and any(b >= 128 for b in raw_bytes)
    file_id = attach_measurement_file(store, measurement_id, filename, raw_bytes,
                                      {"adapter": "thermal_workspace_csv" if kind==".csv" else "thermal_workspace_excel"})
    from .thermal_import_probe import suggest_thermal_import
    suggestions = (suggest_thermal_import(raw_bytes, kind=kind, sheet=sheets[0] if sheets else None)
                   if len(sheets) <= 1 else {"status": "manual_required", "reason": "Choose a workbook sheet before mapping.", "blocks": []})
    return {"file_id": file_id, "sha256": hashlib.sha256(raw_bytes).hexdigest(),
            "byte_count": len(raw_bytes), "filename": filename, "kind": kind, "sheets": sheets, "encodings": encodings, "encoding_ambiguous": encoding_ambiguous, "suggestions": suggestions}


def _file_for(store, measurement_id, file_id):
    with store._db() as db:
        rec = store._require(db, "v2_measurement_files", file_id)
    if rec["measurement_id"] != measurement_id:
        raise ValueError("File does not belong to this measurement")
    return rec, get_measurement_file(store, file_id)


def suggest_thermal_workspace_file(store, measurement_id, file_id, *, sheet=None):
    from .thermal_import_probe import suggest_thermal_import
    _thermal_measurement(store, measurement_id)
    _, raw = _file_for(store, measurement_id, file_id)
    return suggest_thermal_import(raw, kind=_layout_kind(raw), sheet=sheet)


def inspect_thermal_workspace_file(store, measurement_id, file_id, *, sheet, delimiter, from_row=1, encoding="utf-8-sig"):
    _thermal_measurement(store, measurement_id)
    rec,raw=_file_for(store,measurement_id,file_id)
    kind=_layout_kind(raw)
    if type(from_row) is not int or not 1<=from_row<=MAX_ROWS:
        raise ValueError("Invalid preview start row")
    table=_thermal_table(raw,kind,sheet,delimiter,encoding)
    if not table:
        raise ValueError("No source rows")
    def cell(v):
        if v is None: return ""
        return str(v)[:200]
    warnings = []
    if kind == ".csv" and encoding == "windows-1252" and any(b >= 128 for b in raw):
        try:
            _decode_thermal_text(raw, "utf-8-sig")
        except ValueError:
            pass
        else:
            warnings.append("This file also decodes as UTF-8; verify Windows-1252 selection against the original instrument export.")
    return {"kind":kind,"sheet":sheet,"source_sha256":rec["sha256"],"warnings":warnings,
            "last_row":table[-1][0],"column_count":max(len(r) for _,r in table),
            "preview":[{"row":n,"cells":[cell(v) for v in r]} for n,r in table if from_row<=n<from_row+12]}


def open_thermal_workspace_trace(store, measurement_id, file_id, *, columns,
                                 reversal_threshold_c, layout=None, compare_only_column=None):
    """Parse the stored bytes and propose segments; nothing is persisted."""
    _ensure_workspace_schema(store)
    method = _thermal_measurement(store, measurement_id)["method"]
    rec, raw = _file_for(store, measurement_id, file_id)
    data = _parse_trace(raw, columns, method, layout)
    segments = propose_segments(data["temperature_c"], reversal_threshold_c=reversal_threshold_c)
    comparison = None
    if compare_only_column is not None:
        if method != "temperature_ramp" or layout is None:
            raise ValueError("Compare-only tan delta requires a guided DMA table")
        try:
            reference = _mapped_table(raw, {"temperature_c": columns["temperature_c"],
                                           "heat_flow": compare_only_column}, "calorimetry", layout)["heat_flow"]
            differences = [abs(q - loss / storage) for q, loss, storage in
                           zip(reference, data["loss_modulus"], data["storage_modulus"])]
            if not all(math.isfinite(v) for v in differences):
                raise ValueError("Non-finite ratio difference")
            i = max(range(len(differences)), key=differences.__getitem__)
            comparison = {"max_absolute_difference": differences[i], "physical_row": data["csv_line"][i],
                          "column": compare_only_column, "n_points": len(differences)}
        except (ValueError, ZeroDivisionError, OverflowError) as exc:
            comparison = {"warning": "Cannot compare source tan delta: " + str(exc)}
    return {"measurement_id": measurement_id, "file_id": file_id, "method": method,
            "source_sha256": rec["sha256"], "n_rows": len(data["csv_line"]),
            "columns": columns, "row_index": list(range(len(data["csv_line"]))),
            **({"tan_delta_comparison": comparison} if comparison is not None else {}),
            "csv_line": data["csv_line"],
            "trace": {k: v for k, v in data.items() if k != "csv_line"},
            "segmenter": {"version": SEGMENTER_VERSION, "reversal_threshold_c": reversal_threshold_c,
                          "note": "Proposal from the temperature column only; confirm or change before analysis."},
            "segments": segments}


def _compute(raw, method, config):
    data = _parse_trace(raw, config["columns"], method, config.get("layout"))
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
                                      reversal_threshold_c, window, modulus_unit="",
                                      heat_flow_unit="", scan_rate_c_min=None,
                                      onset_windows=None, midpoint_windows=None, parent_id=None,
                                      label=None, layout=None):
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
    if parent_id is not None:
        with store._db() as db:
            parent = store._require(db, "v2_thermal_workspace_analyses", parent_id)
        if parent["measurement_id"] != measurement_id or parent["file_id"] != file_id:
            raise ValueError("Parent analysis must use the same measurement and raw file")
    config = {"columns": columns, "reversal_threshold_c": reversal_threshold_c,
              "window": {k: window[k] for k in ("row_start", "row_end", "direction")},
              "numpy_version": np.__version__, "segmenter_version": SEGMENTER_VERSION}
    if layout is not None:
        config["layout"]=layout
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
                          "AND algorithm_version=? ORDER BY created_at,id", (measurement_id, WORKSPACE_ALGORITHM)).fetchall()
    return [_record(store, r) for r in rows]


def verify_thermal_workspace_analysis(store, analysis_id):
    """Recompute from the original bytes and compare with the stored result."""
    record = get_thermal_workspace_analysis(store, analysis_id)
    if record["algorithm_version"] != WORKSPACE_ALGORITHM:
        raise ValueError("Use the workbook to open this thermal revision")
    _, raw = _file_for(store, record["measurement_id"], record["file_id"])
    again = json.loads(_json(_compute(raw, record["method"], record["config"])))
    return {"analysis_id": analysis_id, "reproduced": again == record["results"],
            "source_sha256": record["source_sha256"], "algorithm_version": record["algorithm_version"],
            "numpy_version_recorded": record["config"].get("numpy_version"),
            "numpy_version_now": np.__version__}
