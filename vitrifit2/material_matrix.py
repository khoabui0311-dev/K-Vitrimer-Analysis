"""Immutable, specimen-level property comparison from reviewed saved algorithms.

No interpolation, extrapolation, pooling, new fitting, or automatic transition
assignment. Rows describe recorded observations or explicitly unavailable values.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math

import numpy as np

from .sample_manifest import export_sample_analysis_manifest
from .persistence import _id, _json, _now
from .rheology_workflow import _ensure_analysis_schema
from .sample_profile import get_measurement_file
from .kinetic_rules import REPEATED_DATASET, findings, with_settings
from .material_relaxation import (load_relaxation_source, relaxation_rows,
                                  arrhenius_groups, verify_relaxation_source, RELAXATION_LIMITS)

FORMAT = "vitrifit2-material-matrix-v1"
MIXED_FORMAT = "vitrifit2-material-matrix-v2"
SUPPORTED = {
    "DMA": ("temperature_ramp", "thermal_csv_v1"),
    "DSC": ("calorimetry", "thermal_csv_v1"),
    "Tensile": ("tensile_test", "tensile_csv_v1"),
}
LIMITATIONS = [
    "Each column represents one saved analysis of one measurement. No replicate pooling or condition matching is implied.",
    "DMA values are nearest measured observations inside the requested tolerance, never interpolated or extrapolated.",
    "DMA tan-delta peak is an alpha-relaxation candidate, not a DSC Tg assignment.",
    "DSC maximum absolute heat-flow slope is descriptive, not validated Tg. Tg onset and enthalpy are unavailable in this legacy algorithm.",
    "Tensile engineering strain may be based on crosshead displacement. Last recorded strain is not fracture strain.",
    "Raw bytes are not embedded; retain original files or a workspace backup.",
]


def _finite(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def _validate_settings(analysis_ids, targets, tolerance, run_ids=()):
    if (not isinstance(analysis_ids, (list, tuple)) or not isinstance(run_ids, (list, tuple))
            or not 1 <= len(analysis_ids)+len(run_ids) <= 40
            or any(not isinstance(a, str) or not a.strip() for a in (*analysis_ids, *run_ids))
            or len(set((*analysis_ids, *run_ids))) != len(analysis_ids)+len(run_ids)):
        raise ValueError("Select 1–40 distinct saved analysis IDs")
    if (not isinstance(targets, (list, tuple)) or not 1 <= len(targets) <= 4
            or any(not _finite(t) or not -273.15 < t <= 2000 for t in targets)
            or len(set(targets)) != len(targets)):
        raise ValueError("Enter 1–4 distinct finite target temperatures above absolute zero and at most 2000 °C")
    if not _finite(tolerance) or not 0 <= tolerance <= 5:
        raise ValueError("DMA temperature tolerance must be between 0 and 5 °C")


def _arrays(result, *keys, increasing=False):
    try:
        arrays = [np.asarray(result[key], dtype=float) for key in keys]
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Saved analysis has invalid observations") from exc
    if (any(a.ndim != 1 or len(a) < 4 or a.shape != arrays[0].shape
            or not np.all(np.isfinite(a)) for a in arrays)
            or (increasing and np.any(np.diff(arrays[0]) <= 0))):
        raise ValueError("Saved analysis has invalid paired observations")
    return arrays


def _nearest(temperatures, target, tolerance):
    distances = np.abs(temperatures - target)
    index = int(np.argmin(distances))
    distance = float(distances[index])
    # Allow rounding at a decimal tolerance boundary, but tolerance=0 means exact.
    epsilon = 1e-12 if tolerance else 0
    if distance > tolerance + epsilon:
        return None, "outside_tolerance"
    if np.count_nonzero(np.abs(distances - distance) <= epsilon) != 1:
        return None, "ambiguous_nearest"
    return index, "available"


def _rows(source, targets, tolerance):
    r = source["results"]
    rows = []

    def add(metric, label, unit, value=None, *, status="available", target=None,
            actual=None, index=None, detail=""):
        if status == "available" and not _finite(value):
            raise ValueError(f"Saved {label} is nonfinite or missing")
        rows.append({"analysis_id": source["analysis_id"], "metric": metric, "label": label,
                     "unit": unit, "value": float(value) if status == "available" else None,
                     "status": status, "target_temperature_c": target,
                     "actual_temperature_c": actual,
                     "temperature_offset_c": None if actual is None or target is None else actual-target,
                     "observation_index": index, "detail": detail})

    technique = source["technique"]
    if technique == "DMA":
        t, ep, epp, tan = _arrays(r, "temperature_c", "storage_modulus_pa",
                                 "loss_modulus_pa", "tan_delta", increasing=True)
        if np.any(ep <= 0) or np.any(epp < 0) or np.any(tan < 0):
            raise ValueError("Invalid saved DMA modulus or tan delta")
        for target in targets:
            index, status = _nearest(t, target, tolerance)
            detail = {"available": "Nearest measured row; no interpolation.",
                      "outside_tolerance": "No measured row inside the requested tolerance.",
                      "ambiguous_nearest": "Two or more equally near measured rows; no arbitrary choice."}[status]
            for metric, label, unit, array, factor in (
                ("dma_storage", "Storage modulus E′", "MPa", ep, 1e-6),
                ("dma_loss", "Loss modulus E″", "MPa", epp, 1e-6),
                ("dma_tan_delta", "Tan δ", "1", tan, 1),
            ):
                add(metric, label, unit, None if index is None else float(array[index]*factor),
                    status=status, target=target, actual=None if index is None else float(t[index]),
                    index=index, detail=detail)
        peak = r.get("tan_delta_peak_temperature_c")
        if peak is None:
            add("dma_alpha_candidate", "Observed tan δ peak", "°C", status="not_captured",
                detail="No unique interior maximum in saved observations.")
        else:
            index = int(np.argmax(tan))
            if (not _finite(peak) or peak != t[index] or not 0 < index < len(t)-1
                    or np.count_nonzero(tan == tan[index]) != 1):
                raise ValueError("Saved DMA peak is inconsistent with observations")
            add("dma_alpha_candidate", "Observed tan δ peak", "°C", peak,
                actual=float(t[index]), index=index, detail="Observed alpha-relaxation candidate; not DSC Tg.")
    elif technique == "DSC":
        t, _ = _arrays(r, "temperature_c", "heat_flow", increasing=True)
        peak = r.get("max_abs_heat_flow_slope_temperature_c")
        matches = np.flatnonzero(t == peak)
        if not _finite(peak) or len(matches) != 1:
            raise ValueError("Saved DSC diagnostic does not locate a measured temperature")
        add("dsc_slope_temperature", "Max |heat-flow slope| temperature", "°C", peak,
            actual=float(peak), index=int(matches[0]),
            detail="Saved gradient diagnostic (may be an endpoint or tied maximum); not Tg.")
        add("dsc_tg_onset", "DSC Tg onset", "°C", status="not_determined",
            detail="Legacy analysis lacks validated baseline and transition window.")
        add("dsc_enthalpy", "DSC enthalpy", "J/g", status="not_determined",
            detail="Legacy analysis lacks validated baseline, mass normalization and integration window.")
    else:
        strain, stress = _arrays(r, "engineering_strain", "engineering_stress_mpa")
        modulus, r2 = r.get("youngs_modulus_mpa"), r.get("modulus_fit_r2")
        detail = (f"Saved linear fit; strain ratio window {r.get('modulus_fit_window')}; "
                  f"points: {r.get('modulus_fit_points')}; R²: {r2}. "
                  "Crosshead strain may differ from local gauge strain.")
        if not _finite(modulus) or modulus <= 0 or not _finite(r2):
            add("tensile_modulus", "Young modulus (saved fit)", "MPa",
                status="not_determined", detail="No valid positive fit with finite R². "+detail)
        else:
            add("tensile_modulus", "Young modulus (saved fit)", "MPa", modulus, detail=detail)
        index = int(np.argmax(stress))
        tied = np.count_nonzero(stress == stress[index]) != 1
        add("tensile_max_stress", "Maximum recorded engineering stress", "MPa",
            float(stress[index]), index=None if tied else index,
            detail="Maximum recorded stress; not necessarily strength at failure."
                   + (" Tied maximum; no unique observation." if tied else ""))
        add("tensile_strain_at_max", "Engineering strain at maximum stress", "%",
            float(strain[index]*100), status="ambiguous_peak" if tied else "available",
            index=None if tied else index,
            detail="Tied maximum; strain at peak is not unique." if tied else "Not inferred fracture strain.")
        add("tensile_last_strain", "Last recorded engineering strain", "%",
            float(strain[-1]*100), index=len(strain)-1,
            detail="Last acquired observation; not necessarily fracture.")
    return rows


def _ensure_schema(store):
    _ensure_analysis_schema(store)
    with store._db() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS v2_material_matrices (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL,
          snapshot_json TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS v2_material_matrix_sources (
          matrix_id TEXT NOT NULL REFERENCES v2_material_matrices(id),
          analysis_id TEXT NOT NULL REFERENCES v2_measurement_analyses(id),
          PRIMARY KEY(matrix_id, analysis_id)
        );
        CREATE TABLE IF NOT EXISTS v2_material_matrix_relaxation_sources (
          matrix_id TEXT NOT NULL REFERENCES v2_material_matrices(id),
          run_id TEXT NOT NULL REFERENCES analysis_runs(id),
          PRIMARY KEY(matrix_id, run_id)
        );
        CREATE TRIGGER IF NOT EXISTS v2_material_matrix_no_update
          BEFORE UPDATE ON v2_material_matrices
          BEGIN SELECT RAISE(ABORT, 'Material matrix snapshots are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS v2_material_matrix_no_delete
          BEFORE DELETE ON v2_material_matrices
          BEGIN SELECT RAISE(ABORT, 'Material matrix snapshots are immutable'); END;
        """)


def create_material_matrix(store, name, analysis_ids, target_temperatures_c, tolerance_c, *,
                           relaxation_run_ids=(), derive_arrhenius=False):
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 200:
        raise ValueError("A matrix name of 1–200 characters is required")
    _validate_settings(analysis_ids, target_temperatures_c, tolerance_c, relaxation_run_ids)
    if not isinstance(derive_arrhenius, bool) or (derive_arrhenius and not relaxation_run_ids):
        raise ValueError("Arrhenius requires an explicit relaxation selection and confirmation")
    targets = [float(t) for t in target_temperatures_c]
    tolerance = float(tolerance_c)
    sources, rows, measurements = [], [], set()
    for analysis_id in analysis_ids:
        source = json.loads(export_sample_analysis_manifest(store, [analysis_id]))["analyses"][0]
        if (SUPPORTED.get(source["technique"]) != (source["method"], source["algorithm_version"])
                and (source["technique"], source["method"], source["algorithm_version"])
                != ("Tensile", "tensile_test", "tensile_csv_studio_compat_v2")):
            raise ValueError("Unsupported saved material analysis version or technique")
        if source["measurement_id"] in measurements:
            raise ValueError("Select one saved analysis per measurement")
        measurements.add(source["measurement_id"])
        rows.extend(_rows(source, targets, tolerance))
        sources.append({k: v for k, v in source.items() if k != "results"})
    if derive_arrhenius:
        catalog = {r["id"]: r for r in store.list_analysis_runs()}
        selected = with_settings(store, [catalog[r] for r in relaxation_run_ids if r in catalog])
        # Groups already separate plateau settings. A sheet fitted twice is still one measurement.
        if any(REPEATED_DATASET in reasons for reasons in findings(selected)[0].values()):
            raise ValueError(REPEATED_DATASET)
    curves = set()
    for run_id in relaxation_run_ids:
        source, run, revision = load_relaxation_source(store, run_id)
        if source["curve_id"] in curves:
            raise ValueError("Select one saved fit per measured relaxation curve")
        curves.add(source["curve_id"])
        rows.extend(relaxation_rows(source, run, revision))
        sources.append(source)
    report = {"id": _id(), "name": name.strip(), "created_at": _now(), "format": FORMAT,
              "target_temperatures_c": targets, "tolerance_c": tolerance,
              "sources": sources, "rows": rows, "limitations": LIMITATIONS}
    if relaxation_run_ids:
        report.update(format=MIXED_FORMAT, limitations=[LIMITATIONS[0].replace("No replicate pooling", "No automatic property-row replicate pooling"), *LIMITATIONS[1:], *RELAXATION_LIMITS],
                      derive_arrhenius=derive_arrhenius,
                      kinetic_groups=arrhenius_groups(sources, rows) if derive_arrhenius else [])
    _ensure_schema(store)
    with store._db() as db:
        db.execute("BEGIN IMMEDIATE")
        for source in sources:
            if source.get("source_kind") == "relaxation":
                cur = store._require(db, "curves", source["curve_id"])
                if (cur["active_revision_id"] == source["revision_id"]) != source["is_current_at_save"]:
                    raise ValueError("A selected relaxation revision changed while saving; review and retry")
        db.execute("INSERT INTO v2_material_matrices VALUES (?,?,?,?)",
                   (report["id"], report["name"], report["created_at"], _json(report)))
        db.executemany("INSERT INTO v2_material_matrix_sources VALUES (?,?)",
                       [(report["id"], a) for a in analysis_ids])
        db.executemany("INSERT INTO v2_material_matrix_relaxation_sources VALUES (?,?)",
                       [(report["id"], r) for r in relaxation_run_ids])
    return report


def list_material_matrices(store):
    _ensure_schema(store)
    with store._db() as db:
        return [dict(row) for row in db.execute(
            "SELECT id,name,created_at FROM v2_material_matrices ORDER BY created_at DESC,id")]


def get_material_matrix(store, matrix_id):
    _ensure_schema(store)
    with store._db() as db:
        report = json.loads(store._require(db, "v2_material_matrices", matrix_id)["snapshot_json"])
    for source in report["sources"]:
        if source.get("source_kind") == "relaxation":
            verify_relaxation_source(store, source)
            continue
        content = get_measurement_file(store, source["source_file_id"])
        if hashlib.sha256(content).hexdigest() != source["source_sha256"]:
            raise IOError("Saved material matrix source integrity check failed")
    return report


def _spreadsheet_text(value):
    # Protect user-controlled text against spreadsheet formula interpretation.
    if isinstance(value, str) and value and (
            value.lstrip().startswith(("=", "+", "-", "@")) or value[0] in "\t\r\n"):
        return "'" + value
    return value


def material_matrix_csv(report):
    buffer = io.StringIO(newline="")
    metadata_keys = ("project_id", "project_name", "sample_id", "sample_name", "specimen_id",
                     "specimen_label", "measurement_id", "technique", "method", "algorithm_version",
                     "source_file_id", "source_filename", "source_sha256", "source_byte_count")
    row_keys = ("analysis_id", "metric", "label", "unit", "value", "status", "target_temperature_c",
                "actual_temperature_c", "temperature_offset_c", "observation_index", "detail")
    mixed = report["format"] == MIXED_FORMAT
    extended = ("source_kind", "revision_id", "run_sha256", "revision_sha256", "tau_definition", "model",
                "kinetic_eligibility_json", "fit_flags_json", "is_current_at_save", "fit_evidence_summary_json",
                "kinetic_group_id", "kinetic_group_json") if mixed else ()
    writer = csv.writer(buffer)
    writer.writerow(("matrix_id", "matrix_name", "matrix_created_at", "dma_tolerance_c",
                     *metadata_keys, "conditions_json", "config_json", "specimen_metadata_json", *row_keys, *extended))
    sources = {s["analysis_id"]: s for s in report["sources"]}
    for row in report["rows"]:
        source = sources[row["analysis_id"]]
        fields = [report["id"], report["name"], report["created_at"], report["tolerance_c"],
                  *(source[k] for k in metadata_keys), _json(source["measurement_conditions"]),
                  _json(source["config"]), _json(source["specimen_metadata"]),
                  *(row[k] for k in row_keys)]
        if mixed:
            fields.extend([source.get("source_kind", "specimen"), source.get("revision_id"), source.get("run_sha256"),
                           source.get("revision_sha256"), source.get("tau_definition"), source.get("model"),
                           _json(source.get("kinetic_eligibility")), _json(source.get("fit_flags")), source.get("is_current_at_save"),
                           _json(source.get("fit_reliability")), None, None])
        writer.writerow([_spreadsheet_text(v) for v in fields])
    if mixed:
        for group in report["kinetic_groups"]:
            for metric, label, unit, value in (
                ("arrhenius_ea", "Apparent Arrhenius Ea", "kJ/mol", group["ea_kj_mol"]),
                ("arrhenius_r2_means", "R² (temperature means)", "1", group["r2_regression"]),
                ("arrhenius_r2_observations", "R² (individual observations)", "1", group["r2_observations"]),
                ("arrhenius_ci95_lower", "Ea conditional CI95 lower", "kJ/mol", (group["ea_ci95_kj_mol"] or [None,None])[0]),
                ("arrhenius_ci95_upper", "Ea conditional CI95 upper", "kJ/mol", (group["ea_ci95_kj_mol"] or [None,None])[1]),
            ):
                metadata = {**group, "technique": "Stress relaxation", "method": "Arrhenius", "algorithm_version": group["policy"]}
                metric_row = {"metric": metric, "label": label, "unit": unit, "value": value,
                              "status": "available" if value is not None else group["status"] if group["status"] != "available" else "not_determined",
                              "detail": group["warning"]}
                fields = [report["id"], report["name"], report["created_at"], report["tolerance_c"],
                          *(metadata.get(k) for k in metadata_keys), _json(group["measurement_conditions"]),
                          _json(group["config"]), "{}", *(metric_row.get(k) for k in row_keys),
                          "kinetic_group", None, None, None, group["tau_definition"], group["model"],
                          None, None, None, None, group["group_id"], _json(group)]
                writer.writerow([_spreadsheet_text(v) for v in fields])
    return buffer.getvalue().encode("utf-8")

