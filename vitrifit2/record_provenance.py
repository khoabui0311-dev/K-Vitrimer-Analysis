"""CL-62B (owner decision D-5): non-blocking provenance notices for saved results.

Rules:
* A notice is produced **only** from fields the saved record itself contains. Nothing is
  guessed: a record that does not record how its units were obtained gets
  ``units_status="not_recorded"`` and no notice text, rather than a claim about its origin.
* Saved records are never recalculated, rewritten or invalidated. The notice is attached to
  API responses only and is never stored.
* ``units_verified`` is True only when the record shows the units were declared or explicitly
  confirmed. Anything else (False or None) is excluded from future automatic aggregation (D-5).
  Aggregation itself stays disabled (D-3).

Recorded markers used (each is always written by the current importer or analysis):
* stress relaxation import: ``unit_assumptions`` (CL-62B) or ``curve_quality[*].assumed_units`` (CL-52);
* rheology analyses: ``declared_header_units`` (CX-69 explicit unit selection), unless the recorded
  frequency column name contradicts the recorded unit;
* tensile analyses: ``unit_sources`` (CX-69 explicit force/displacement units);
* DMA analyses: ``modulus_unit`` (empty means no modulus unit is recorded).
"""
from __future__ import annotations

NOT_RECORDED = {"units_status": "not_recorded", "units_verified": None, "notices": []}


def _result(status: str, verified: bool | None, *notices: str, basis: str | None = None) -> dict:
    return {"units_status": status, "units_verified": verified, "notices": list(notices),
            **({"basis": basis} if basis else {})}


def _listed(assumed: dict) -> str:
    return "; ".join(f"{curve}: " + ", ".join(f"{k} as {v}" for k, v in units.items())
                     for curve, units in assumed.items())


def relaxation_import_provenance(metadata: dict | None) -> dict:
    meta = metadata if isinstance(metadata, dict) else {}
    record = meta.get("unit_assumptions")
    if isinstance(record, dict) and isinstance(record.get("assumed_units"), dict):
        assumed = record["assumed_units"]
        if not assumed:
            return _result("declared", True, basis="unit_assumptions")
        if record.get("acknowledged") is True:
            return _result("assumed_acknowledged", True, basis="unit_assumptions")
        return _result("assumed_unacknowledged", False,
                       f"Units were assumed and not acknowledged at import ({_listed(assumed)}).",
                       basis="unit_assumptions")
    quality = meta.get("curve_quality")
    if not isinstance(quality, list) or not quality or not all(isinstance(q, dict) for q in quality):
        return dict(NOT_RECORDED)
    if all("assumed_units" in q for q in quality):
        assumed = {str(q.get("source_curve_id")): q["assumed_units"] for q in quality if q["assumed_units"]}
        if not assumed:
            return _result("declared", True, basis="curve_quality.assumed_units")
        if meta.get("review_warnings_acknowledged") is True:
            return _result(
                "assumed_acknowledged", True,
                "Saved by an earlier version: the assumed units were acknowledged together with the "
                f"other import warnings, not separately ({_listed(assumed)}).",
                basis="curve_quality.assumed_units")
        return _result(
            "assumed_unacknowledged", False,
            f"Saved by an earlier version: units were assumed without acknowledgement ({_listed(assumed)}).",
            basis="curve_quality.assumed_units")
    if not any("assumed_units" in q for q in quality):
        return _result(
            "not_checked", False,
            "Saved by an earlier version that did not check whether the file declared its units. "
            "Values are shown as saved (s, MPa); the result is not recalculated.",
            basis="curve_quality")
    return dict(NOT_RECORDED)


def measurement_analysis_provenance(method: str, config: dict | None) -> dict:
    cfg = config if isinstance(config, dict) else {}
    if method in ("amplitude_sweep", "frequency_sweep"):
        columns = cfg.get("columns")
        if method == "frequency_sweep" and isinstance(columns, dict) and columns.get("frequency") and cfg.get("frequency_unit"):
            from .unit_evidence import header_evidence
            found = header_evidence(columns["frequency"], cfg["frequency_unit"], "axis")
            if found["status"] == "contradictory":
                return _result("contradictory", False, f"{found['message']} The result is shown as saved and is not "
                               "recalculated. It cannot support a new verification or estimate.", basis="columns")
        if "declared_header_units" in cfg:
            return _result("selected", True, basis="declared_header_units")
        recorded = ", ".join(f"{k.removesuffix('_unit')}: {cfg[k]}" for k in
                             ("modulus_unit", "frequency_unit", "strain_unit") if cfg.get(k))
        return _result(
            "not_checked", False,
            "Saved by an earlier version that did not require an explicit unit choice. "
            f"Units are shown as recorded ({recorded or 'none recorded'}); the result is not recalculated.",
            basis="config")
    if method == "tensile_test":
        if isinstance(cfg.get("unit_sources"), dict):
            return _result("selected", True, basis="unit_sources")
        return _result(
            "not_checked", False,
            "Saved by an earlier version that read force as N and displacement as mm without an "
            "explicit unit choice. The result is shown as saved and is not recalculated.",
            basis="config")
    if method == "temperature_ramp" and "modulus_unit" in cfg:
        if cfg["modulus_unit"]:
            return _result("recorded", True, basis="modulus_unit")
        return _result("missing", False, "No modulus unit is recorded for this saved result.",
                       basis="modulus_unit")
    return dict(NOT_RECORDED)


def with_provenance(record: dict) -> dict:
    """Return a copy of a saved measurement analysis with a ``provenance`` notice added."""
    return {**record, "provenance": measurement_analysis_provenance(record.get("method"), record.get("config"))}


def experiment_with_provenance(experiment: dict) -> dict:
    return {**experiment, "provenance": relaxation_import_provenance(experiment.get("metadata"))}
