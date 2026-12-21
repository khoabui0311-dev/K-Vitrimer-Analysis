"""Persistent explicit CSV tensile workflow, sharing immutable measurement storage."""
from __future__ import annotations

import json
from uuid import uuid4

from .persistence import _json, _now
from .rheology_workflow import _ensure_analysis_schema, _parse_columns
from .sample_profile import attach_measurement_file, get_measurement_file
from .tensile_analysis import analyze_tensile
from .header_units import check_declared

FORCE_UNITS = {"N": 1.0, "kN": 1e3}            # converted to N
DISPLACEMENT_UNITS = {"mm": 1.0, "m": 1e3}     # converted to mm


def resolve_tensile_unit(header, chosen, allowed, quantity, *, require_choice):
    """Return (unit, source). A declared header unit must agree with the choice (CL-50 P1-3/P2-4).

    Without a choice, only a header that declares the unit can supply it; at the API this
    is the sole alternative to an explicit choice, so an undeclared header is refused.
    """
    if chosen in (None, ""):
        found = check_declared(header, allowed[0], quantity)   # refuses e.g. load_kN against the N default
        if found is not None:
            return found, "declared_header"
        if require_choice:
            raise ValueError(f"Choose the {quantity} unit ({' or '.join(allowed)}) for column '{header}'; "
                             "it is never assumed.")
        return allowed[0], "legacy_default"
    if chosen not in allowed:
        raise ValueError(f"{quantity} unit must be {' or '.join(allowed)}")
    check_declared(header, chosen, quantity)
    return chosen, "chosen"


def import_tensile_csv(store, measurement_id, filename, raw_bytes, *,
                       columns, gauge_length_mm, width_mm, thickness_mm,
                       modulus_fit_strain_min=.0005,
                       modulus_fit_strain_max=.005, calculate_true=True,
                       force_unit=None, displacement_unit=None, require_unit_choice=False):
    if not isinstance(columns, dict) or set(columns) != {"displacement_mm", "force_n"}:
        raise ValueError("Explicit displacement_mm and force_n mappings required")
    _ensure_analysis_schema(store)
    with store._db() as db:
        row = store._require(db, "v2_measurements", measurement_id)
        if row["technique"] != "Tensile" or row["method"] != "tensile_test":
            raise ValueError("Measurement must be a tensile test")
    force_unit, force_source = resolve_tensile_unit(
        columns["force_n"], force_unit, tuple(FORCE_UNITS), "force", require_choice=require_unit_choice)
    displacement_unit, displacement_source = resolve_tensile_unit(
        columns["displacement_mm"], displacement_unit, tuple(DISPLACEMENT_UNITS), "displacement",
        require_choice=require_unit_choice)
    data = _parse_columns(raw_bytes, columns)
    force = [v * FORCE_UNITS[force_unit] for v in data["force_n"]]
    displacement = [v * DISPLACEMENT_UNITS[displacement_unit] for v in data["displacement_mm"]]
    if max(force) <= 0:
        raise ValueError("No positive (tensile) force in the mapped column; compression data are not "
                         "a tensile test. Check the force column and its sign convention.")
    results = analyze_tensile(
        displacement, force,
        gauge_length_mm=gauge_length_mm, width_mm=width_mm,
        thickness_mm=thickness_mm,
        modulus_fit_strain_min=modulus_fit_strain_min,
        modulus_fit_strain_max=modulus_fit_strain_max,
        calculate_true=calculate_true)
    config = {"columns": columns, "gauge_length_mm": gauge_length_mm,
              "width_mm": width_mm, "thickness_mm": thickness_mm,
              "modulus_fit_strain_min": modulus_fit_strain_min,
              "modulus_fit_strain_max": modulus_fit_strain_max,
              "calculate_true": calculate_true,
              "displacement_unit": displacement_unit, "force_unit": force_unit,
              "unit_sources": {"force": force_source, "displacement": displacement_source},
              "converted_to": {"force": "N", "displacement": "mm"}}
    file_id = attach_measurement_file(
        store, measurement_id, filename, raw_bytes,
        {"adapter": "explicit_tensile_csv", "method": "tensile_test"})
    aid = uuid4().hex
    with store._db() as db:
        db.execute(
            "INSERT INTO v2_measurement_analyses VALUES (?,?,?,?,?,?,?,?)",
            (aid, measurement_id, file_id, "tensile_test", "tensile_csv_studio_compat_v2",
             _json(config), _json(results), _now()))
    return aid


def get_tensile_analysis(store, analysis_id):
    _ensure_analysis_schema(store)
    with store._db() as db:
        row = store._require(db, "v2_measurement_analyses", analysis_id)
        if row["method"] != "tensile_test":
            raise ValueError("Not a tensile analysis")
        source = store._require(db, "v2_measurement_files", row["file_id"])
    get_measurement_file(store, row["file_id"])
    return {"analysis_id": row["id"], "measurement_id": row["measurement_id"],
            "file_id": row["file_id"], "source_sha256": source["sha256"],
            "method": row["method"], "algorithm_version": row["algorithm_version"],
            "config": json.loads(row["config_json"]),
            "results": json.loads(row["results_json"])}


def list_tensile_analyses(store, measurement_id):
    _ensure_analysis_schema(store)
    with store._db() as db:
        measurement = store._require(db, "v2_measurements", measurement_id)
        if measurement["technique"] != "Tensile":
            raise ValueError("Not a tensile measurement")
        rows = db.execute(
            "SELECT id FROM v2_measurement_analyses "
            "WHERE measurement_id=? AND method='tensile_test' ORDER BY created_at,id",
            (measurement_id,)).fetchall()
    return [get_tensile_analysis(store, row["id"]) for row in rows]

