"""Persisted rheology analysis history, reprocessing and sample comparisons.

All records refer to immutable source files. No old analysis is overwritten.
Comparison requires explicitly compatible measurement conditions and units.
"""
from __future__ import annotations

import json
import math
from uuid import uuid4

from .persistence import _json, _now
from .rheology_workflow import (
    MODULUS_UNITS, STRAIN_UNITS, _amplitude_result, _ensure_analysis_schema, _parse_columns,
    get_rheology_analysis, resolve_units,
)
from .sample_profile import get_measurement_file
from .rheology_vendor import ENGINE
from .lvr_compatibility import assess_lvr_compatibility
from .unit_evidence import BLOCKING, header_evidence, result as unit_result


def list_rheology_analyses(store, measurement_id):
    """Return ordered history without replacing any prior result."""
    _ensure_analysis_schema(store)
    with store._db() as db:
        row = store._require(db, "v2_measurements", measurement_id)
        if row["technique"] != "Rheology" or row["method"] not in ("amplitude_sweep", "frequency_sweep"):
            raise ValueError("Measurement is not rheology")
        analyses = db.execute(
            "SELECT id FROM v2_measurement_analyses WHERE measurement_id=? "
            "ORDER BY created_at,id", (measurement_id,)).fetchall()
    return [get_rheology_analysis(store, a["id"]) for a in analyses]


def reanalyze_rheology_file(store, analysis_id, *, plateau_points=None,
                            departure_fraction=None, max_plateau_cv=None):
    """Create a new LVR analysis from the same immutable raw file.

    Frequency sweep is intentionally excluded: its algorithm has no
    configurable fit parameters here. No source file is reattached.
    """
    previous = get_rheology_analysis(store, analysis_id)
    if previous["method"] != "amplitude_sweep":
        raise ValueError("Reanalysis settings are supported for amplitude sweeps only")
    config = dict(previous["config"])
    for key, value in (
        ("plateau_points", plateau_points),
        ("departure_fraction", departure_fraction),
        ("max_plateau_cv", max_plateau_cv),
    ):
        if value is not None:
            config[key] = value
    raw = get_measurement_file(store, previous["file_id"])
    data, lines = _parse_columns(raw, config["columns"], with_lines=True)
    # The stored unit is reused verbatim; a record without one is refused, never defaulted (P3-3).
    if config.get("modulus_unit") is None:
        raise ValueError("This saved analysis records no modulus unit; it cannot be reanalysed "
                         "without one. Import the original file again and choose the unit.")
    if config["modulus_unit"] not in MODULUS_UNITS:
        raise ValueError("Unsupported modulus unit")
    # Records made before CX-69 had no strain-unit choice: their strain was imported as percent.
    if "strain_unit" not in config:
        config.update(strain_unit="%", strain_unit_source="legacy_percent_contract")
    if config["strain_unit"] not in STRAIN_UNITS:
        raise ValueError("Unsupported strain unit")
    # A new result needs headers that pass today's rules. The previous record is unchanged.
    resolve_units("amplitude_sweep", config["columns"], frequency_unit=None,
                  modulus_unit=config["modulus_unit"], strain_unit=config["strain_unit"])
    config.update(engine=ENGINE, parent_analysis_id=analysis_id)
    results = _amplitude_result(data, lines, config)
    key = uuid4().hex
    with store._db() as db:
        db.execute(
            "INSERT INTO v2_measurement_analyses VALUES (?,?,?,?,?,?,?,?)",
            (key, previous["measurement_id"], previous["file_id"],
             previous["method"], "rheology_csv_v2", _json(config),
             _json(results), _now()))
    return key


def _analysis_context(store, analysis_id):
    analysis = get_rheology_analysis(store, analysis_id)
    with store._db() as db:
        measurement = store._require(db, "v2_measurements",
                                     analysis["measurement_id"])
        specimen = store._require(db, "v2_specimens", measurement["specimen_id"])
        sample = store._require(db, "samples", specimen["sample_id"])
    return {"analysis": analysis, "measurement_id": measurement["id"],
            "specimen_id": specimen["id"], "sample_id": sample["id"],
            "sample_name": sample["name"], "method": measurement["method"],
            "conditions": json.loads(measurement["conditions_json"])}


METHOD_KEYS = {"amplitude_sweep": ("frequency_hz",), "frequency_sweep": ("strain_percent",)}


def same_condition(a, b):
    """Type-strict metadata equality: a boolean never equals a number (P3-1)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    return type(a) is type(b) and a == b


def compare_rheology_analyses(store, analysis_ids, *, required_condition_keys):
    """Return auditable comparison, not a fitted master curve.

    The caller explicitly chooses condition keys (e.g. temperature_c,
    frequency_hz, strain_percent, geometry_id, material_state_id).
    Missing values are *never* considered equal. Every source is retained.
    """
    if not isinstance(analysis_ids, (list, tuple)) or len(analysis_ids) < 2:
        raise ValueError("Select at least two analyses")
    if len(set(analysis_ids)) != len(analysis_ids):
        raise ValueError("Duplicate analysis IDs are not allowed")
    if not isinstance(required_condition_keys, (list, tuple)) or not required_condition_keys:
        raise ValueError("Explicit comparison condition keys required")
    if any(not isinstance(k, str) or not k.strip() for k in required_condition_keys):
        raise ValueError("Invalid comparison condition key")
    if len(set(required_condition_keys)) != len(required_condition_keys):
        raise ValueError("Duplicate comparison keys")
    contexts = [_analysis_context(store, aid) for aid in analysis_ids]
    methods = {c["method"] for c in contexts}
    if len(methods) != 1:
        raise ValueError("Cannot compare different rheology methods directly")
    method = contexts[0]["method"]
    # The method-defining condition is always compared; caller keys extend it (P2-1).
    keys = list(required_condition_keys) + [k for k in METHOD_KEYS[method] if k not in required_condition_keys]
    reference = contexts[0]["conditions"]
    mismatch = []
    for key in keys:
        if key not in reference or any(
                key not in c["conditions"] or not same_condition(c["conditions"][key], reference[key])
                for c in contexts[1:]):
            mismatch.append(key)
    # Equal metadata cannot make up for a unit that the original column header contradicts.
    evidence = {c["analysis"]["analysis_id"]: analysis_unit_evidence(store, c["analysis"]) for c in contexts}
    problems = [{"analysis_id": key, "reason": e["message"]} for key, e in evidence.items() if e["status"] in BLOCKING]
    return {"status": "incompatible_conditions" if mismatch else "units_not_established" if problems else "conditions_matched",
            "unit_problems": problems,
            "unit_evidence": evidence,
            "mismatched_or_missing_keys": mismatch,
            "required_condition_keys": keys,
            "method_minimum_condition_keys": list(METHOD_KEYS[method]),
            "method": contexts[0]["method"],
            "analyses": contexts,
            "warning": "Condition equality is exact metadata equality, not evidence of equivalent specimen history, LVR or uncertainty."}


def _unverified(reason):
    return {"status": "not_directly_verified", "reason": reason,
            "step_strain_verified": False, "supporting_oscillatory_evidence": False,
            "scope": "single_frequency_point_only", "whole_frequency_sweep_verified": False}


def analysis_unit_evidence(store, analysis):
    """Recheck the original file and the recorded units with today's header rules. Nothing is rewritten.

    A record saved under older rules stays readable, but cannot support a new verification, estimate or
    comparison on contradictory or missing evidence. A CSV mapping names the original columns themselves.
    """
    config, method = analysis["config"], analysis["method"]
    columns = config.get("columns")
    axis, key = ("frequency", "frequency_unit") if method == "frequency_sweep" else ("strain_percent", "strain_unit")
    unit = config.get(key)
    if not isinstance(columns, dict) or not {"storage_modulus", axis} <= set(columns):
        return unit_result("unmatched", unit, "", "The original column names are not recorded.")
    # Percent was assumed, not chosen, in records from before the strain-unit choice.
    assumed = config.get("strain_unit_source") == "legacy_percent_contract"
    try:
        _parse_columns(get_measurement_file(store, analysis["file_id"]), columns)
        resolve_units(method, columns, frequency_unit=config.get("frequency_unit"),
                      modulus_unit=config.get("modulus_unit"),
                      strain_unit=None if assumed else config.get("strain_unit"))
    except ValueError as exc:
        missing = config.get("modulus_unit") is None or unit is None or assumed
        return unit_result("unmatched" if missing else "contradictory", unit, columns[axis], str(exc))
    return header_evidence(columns[axis], unit or "%", "axis")


def check_frequency_sweep_lvr(store, frequency_analysis_id, lvr_analysis_id,
                              *, temperature_tolerance_c=0,
                              frequency_relative_tolerance=1e-12):
    """Evaluate LVR evidence for a *single-frequency* oscillatory measurement.

    A frequency sweep spans frequencies. An LVR sweep at one frequency cannot
    validate the entire sweep; caller must provide frequency_hz for a specific
    frequency point in the measurement conditions. Tolerances cannot extend
    coverage to untested conditions, even when supplied by a legacy caller.
    """
    frequency = _analysis_context(store, frequency_analysis_id)
    lvr = _analysis_context(store, lvr_analysis_id)
    if frequency["method"] != "frequency_sweep" or lvr["method"] != "amplitude_sweep":
        raise ValueError("Require frequency-sweep and amplitude-sweep analyses")
    units = {"frequency": analysis_unit_evidence(store, frequency["analysis"]),
             "amplitude": analysis_unit_evidence(store, lvr["analysis"])}
    for label, found in units.items():
        if found["status"] in BLOCKING:
            return {**_unverified(f"The saved {label} sweep cannot support verification: {found['message']}"),
                    "unit_evidence": units}
    fcond, lcond = frequency["conditions"], lvr["conditions"]
    required_f = ("temperature_c", "frequency_hz", "strain_percent",
                  "geometry_id", "material_state_id")
    required_l = ("temperature_c", "frequency_hz", "geometry_id",
                  "material_state_id")
    if any(fcond.get(k) is None for k in required_f) or any(lcond.get(k) is None for k in required_l):
        return _unverified("Missing required measurement metadata")
    for context in (frequency, lvr):
        conditions = context["conditions"]
        # Older records identified oscillatory sweeps by method alone. An
        # explicit, conflicting mode or specimen must never be overridden.
        if (any(conditions[k] != "oscillatory_shear" for k in
                ("mode", "experiment_mode", "lvr_mode") if k in conditions)
                or conditions.get("deformation_mode", "shear") not in ("shear", "oscillatory_shear")):
            return _unverified("Both measurements must be oscillatory shear")
        if conditions.get("specimen_id", context["specimen_id"]) != context["specimen_id"]:
            return _unverified("Recorded specimen differs from the linked specimen")
    if not same_condition(fcond["temperature_c"], lcond["temperature_c"]):
        return _unverified("Temperature not directly matched; no interpolation allowed")

    # A declared target may be a crossover or fall between measured points.
    # Check the measured array, including older records stored only in rad/s.
    sweep = frequency["analysis"]["results"]
    measured = sweep.get("frequency_hz")
    if measured is None:
        measured = [w / math.tau for w in sweep["angular_frequency_rad_s"]]
    target = fcond["frequency_hz"]
    if type(target) not in (int, float) or not math.isfinite(target) or target <= 0:
        return _unverified("Invalid frequency in measurement conditions")
    matches = [i for i, hz in enumerate(measured) if math.isclose(target, hz, rel_tol=1e-12)]
    if len(matches) != 1:
        return _unverified("The specified frequency must match a single measured point")
    index = matches[0]
    if (type(lcond["frequency_hz"]) not in (int, float) or
            not math.isclose(lcond["frequency_hz"], measured[index], rel_tol=1e-12)):
        return _unverified("Oscillatory frequency not directly matched")
    evidence = assess_lvr_compatibility(
        lvr["analysis"]["results"],
        applied_strain_percent=fcond["strain_percent"],
        experiment_mode="oscillatory_shear",
        temperature_c=fcond["temperature_c"],
        frequency_hz=fcond["frequency_hz"],
        specimen_id=frequency["specimen_id"],
        geometry_id=fcond["geometry_id"],
        material_state_id=fcond["material_state_id"],
        lvr_temperature_c=lcond["temperature_c"],
        lvr_frequency_hz=lcond["frequency_hz"],
        lvr_specimen_id=lvr["specimen_id"],
        lvr_geometry_id=lcond["geometry_id"],
        lvr_material_state_id=lcond["material_state_id"],
        temperature_tolerance_c=temperature_tolerance_c,
        frequency_relative_tolerance=frequency_relative_tolerance)
    evidence["scope"] = "single_frequency_point_only"
    evidence["frequency_hz"] = measured[index]
    if "source_rows" in sweep:
        evidence["source_row"] = sweep["source_rows"][index]
    evidence["whole_frequency_sweep_verified"] = False
    evidence["warning"] = (
        "Only the explicitly specified frequency_hz is screened; an LVR "
        "amplitude sweep at one frequency cannot certify the full sweep.")
    evidence["warning"] += "".join(f" {label.capitalize()} sweep: {e['message']}" for label, e in units.items()
                                   if e["status"] != "stated")
    evidence["unit_evidence"] = units
    return evidence
