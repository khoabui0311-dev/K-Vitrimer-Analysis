"""Offline DESIGN oracle, not an app dependency, API or scientific calculator.

Run with python (jsonschema already installed in the design environment).
This verifies example shapes and conservative aggregation eligibility only.
"""
import copy
import hashlib
import json
from itertools import combinations
import math
from pathlib import Path

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

HERE = Path(__file__).resolve().parent


def strict_json(name):
    def bad(value):
        raise ValueError("Non-finite JSON token: " + value)
    return json.loads((HERE / name).read_text(), parse_constant=bad)


SCHEMA = strict_json("read-model.schema.json")
Draft202012Validator.check_schema(SCHEMA)
VALIDATOR = Draft202012Validator(SCHEMA)
CATALOG = strict_json("definition-catalog.json")["definitions"]
UNIT_CONVERSIONS = {"C": "identity_C", "K": "K_to_C_subtract_273.15"}
# Actual persistence paths, not projection aliases. Unit fields are only
# present on temperature-unit proposal branches, not integrated #26.
CONFIG_PATHS = {
    "dsc": {"scan_direction": ("window", "direction"), "scan_rate": ("scan_rate_c_min",),
            "input_temperature_unit": ("temperature_unit",), "temperature_conversion": ("temperature_conversion",)},
    "dma": {"scan_direction": ("window", "direction"),
            "input_temperature_unit": ("temperature_unit",), "temperature_conversion": ("temperature_conversion",)},
}
CONFIG_KEYS = {technique: set(paths) for technique, paths in CONFIG_PATHS.items()}


def quantity_identity(record):
    """Proposed identity from immutable source pins, not a label or calculated value."""
    sources = [{k: s[k] for k in (
        "record_kind", "record_id", "revision_id", "snapshot_sha256",
        "parent_record_id", "config_sha256", "raw_sha256", "measurement_id",
        "file_id", "locator",
    )} for s in record["sources"]]
    payload = {
        "definition_id": record["definition_id"], "algorithm_version": record["algorithm_version"],
        "sample_id": record["sample_id"], "specimen_id": record["specimen_id"],
        "sources": sorted(sources, key=lambda x: json.dumps(x, sort_keys=True)),
        "condition_evidence": {
            k: v["evidence_ref"] for k, v in record["conditions"].items() if v["status"] == "recorded"
        },
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                                    allow_nan=False).encode()).hexdigest()


def validate(record):
    VALIDATOR.validate(record)
    d = CATALOG.get(record["definition_id"])
    if d is None:
        raise ValueError("Unknown quantity definition")
    if (record["technique_id"], record["method_id"]) != (d["technique_id"], d["method_id"]):
        raise ValueError("Definition/technique mismatch")
    measurements = {}
    if d["record_kind"] == "thermal_workspace_analysis" and len(record["sources"]) > 1:
        raise ValueError("M1 thermal scalar has at most one persisted analysis source")
    for source in record["sources"]:
        if source["record_kind"] != d["record_kind"]:
            raise ValueError("Definition/source kind mismatch")
        if source["sample_id"] != record["sample_id"]:
            raise ValueError("Sample source mismatch")
        if source["specimen_id"] != record["specimen_id"]:
            raise ValueError("Specimen source mismatch")
        if source["record_kind"] in ("measurement_analysis", "thermal_workspace_analysis", "actuation_report"):
            if not source["specimen_id"] or not source["measurement_id"] or not source["file_id"]:
                raise ValueError("Measurement source requires explicit specimen, measurement and file")
            previous = measurements.setdefault(source["measurement_id"], source["specimen_id"])
            if previous != source["specimen_id"]:
                raise ValueError("Measurement belongs to exactly one specimen")
        if source["record_kind"] == "relaxation_run":
            if not source["revision_id"] or source["specimen_id"] is not None or source["measurement_id"] is not None:
                raise ValueError("Legacy relaxation run must remain sample-unbound with a pinned revision")
        loc = source["locator"]
        if source["record_kind"] == "thermal_workspace_analysis":
            if loc["kind"] != "csv_data_rows" or not source["config_sha256"]:
                raise ValueError("Thermal source requires CSV locator and immutable config hash")
            if source["parent_record_id"] == source["record_id"]:
                raise ValueError("Analysis cannot be its own parent")
        for low, high in (("row_start", "row_end"), ("csv_line_first", "csv_line_last")):
            if loc[low] is not None and loc[low] > loc[high]:
                raise ValueError("Reversed source locator")
        if loc["kind"] == "csv_data_rows":
            lines = loc["csv_lines"]
            if (len(lines) != loc["row_end"] - loc["row_start"] + 1
                    or lines[0] != loc["csv_line_first"] or lines[-1] != loc["csv_line_last"]
                    or any(b <= a for a, b in zip(lines, lines[1:]))):
                raise ValueError("CSV row/physical-line map mismatch")
            mode, observed = loc["mode"], loc["observed_row"]
            start, end = loc["row_start"], loc["row_end"]
            if mode == "observed_row":
                if d["technique_id"] == "dsc" and source["record_kind"] == "thermal_workspace_analysis":
                    if end != start + 2 or observed != start + 1:
                        raise ValueError("Observed DSC midpoint needs its exact middle row and two neighbours")
                elif end != start or observed != start:
                    raise ValueError("Observed peak needs exactly its observed row")
            elif mode == "bracket_interpolated":
                if d["technique_id"] != "dsc" or end != start + 1 or observed is not None:
                    raise ValueError("Interpolated DSC midpoint needs adjacent bracket rows and no observed row")
            elif mode in ("analysis_window", "range"):
                if observed is not None:
                    raise ValueError("A range cannot claim an observed row")
            else:
                raise ValueError("Unknown CSV locator mode")
            if source["record_kind"] == "thermal_workspace_analysis" and record["availability"] == "available":
                if mode not in ("observed_row", "bracket_interpolated"):
                    raise ValueError("Available scalar needs its exact result selector")
        elif loc["observed_row"] is not None or loc["mode"] != (
                "unknown" if loc["kind"] == "legacy_unknown" else "range"):
            raise ValueError("Non-CSV locator cannot claim an observed CSV row")
    if record["value"] is not None and not math.isfinite(record["value"]):
        raise ValueError("Non-finite quantity")
    for key, entry in record["conditions"].items():
        value = entry["value"]
        if isinstance(value, (float, int)) and not math.isfinite(value):
            raise ValueError("Non-finite condition")
        if d["record_kind"] == "thermal_workspace_analysis" and entry["status"] == "recorded":
            if key in ("input_temperature_unit", "temperature_conversion") and entry["provenance"] != "pinned_analysis_config":
                raise ValueError("Raw input temperature and conversion must be explicitly pinned")
            if entry["provenance"] == "pinned_analysis_config":
                if key not in CONFIG_KEYS[d["technique_id"]]:
                    raise ValueError("Condition not stored in this thermal analysis config")
                if not record["sources"] or entry["evidence_ref"] != record["sources"][0]["config_sha256"]:
                    raise ValueError("Condition evidence must match the source config hash")


def eligibility(a, b, *, explicit_group):
    """Only a design oracle: never emits means, SDs or new scientific quantities."""
    for x in (a, b):
        validate(x)
    if a["integrity_status"] != "verified" or b["integrity_status"] != "verified":
        return "SOURCE_INTEGRITY_UNVERIFIED"
    if a["availability"] != "available" or b["availability"] != "available":
        return "UNAVAILABLE_RESULT"
    if a["definition_id"] != b["definition_id"]:
        return "DEFINITION_MISMATCH"
    d = CATALOG[a["definition_id"]]
    if any(x["algorithm_version"] != d["algorithm_version"] for x in (a, b)):
        return "ALGORITHM_VERSION_MISMATCH"
    if any(x["unit"] != d["canonical_unit"] for x in (a, b)):
        return "UNIT_MISMATCH"
    if d["aggregation_policy"] == "display_only":
        return "DISPLAY_ONLY_DEFINITION"
    if not explicit_group:
        return "GROUP_NOT_CONFIRMED"
    if any(x["review_state"] != "reviewed" for x in (a, b)):
        return "UNREVIEWED_RESULT"
    if any(x["scope"] != "specimen" for x in (a, b)):
        return "SPECIMEN_UNBOUND"
    if a["sample_id"] != b["sample_id"]:
        return "CROSS_SAMPLE_NOT_REPLICATES"
    a_measurements = {s["measurement_id"]: s["specimen_id"] for s in a["sources"] if s["measurement_id"]}
    b_measurements = {s["measurement_id"]: s["specimen_id"] for s in b["sources"] if s["measurement_id"]}
    if any(a_measurements[k] != b_measurements[k] for k in a_measurements.keys() & b_measurements.keys()):
        return "MEASUREMENT_SPECIMEN_CONFLICT"
    a_records = {(s["record_kind"], s["record_id"], s["revision_id"]) for s in a["sources"]}
    b_records = {(s["record_kind"], s["record_id"], s["revision_id"]) for s in b["sources"]}
    if a["quantity_id"] == b["quantity_id"] or a_records & b_records:
        return "DUPLICATE_SOURCE"
    if {s["raw_sha256"] for s in a["sources"]} & {s["raw_sha256"] for s in b["sources"]}:
        return "SHARED_RAW_NOT_INDEPENDENT"
    if a["specimen_id"] == b["specimen_id"]:
        return "SAME_SPECIMEN_NOT_INDEPENDENT"
    # Validate both declarations before equality: an explicit but inconsistent
    # K-to-C conversion must not masquerade as a definition-compatible Celsius value.
    if d["record_kind"] == "thermal_workspace_analysis":
        for record in (a, b):
            once = [record["conditions"].get(k) for k in ("input_temperature_unit", "temperature_conversion")]
            if any(not v or v["status"] != "recorded" for v in once):
                return "METADATA_UNKNOWN"
            declared, conversion = once
            if (declared["unit"], conversion["unit"]) != ("enum", "enum"):
                return "CONDITION_UNIT_MISMATCH"
            if UNIT_CONVERSIONS.get(declared["value"]) != conversion["value"]:
                return "CONDITION_INVALID"
    for key, unit in d["required_compare_conditions"].items():
        x, y = a["conditions"].get(key), b["conditions"].get(key)
        if not x or not y or x["status"] != "recorded" or y["status"] != "recorded":
            return "METADATA_UNKNOWN"
        if x["unit"] != unit or y["unit"] != unit:
            return "CONDITION_UNIT_MISMATCH"
        if type(x["value"]) not in (str, int, float) or type(y["value"]) not in (str, int, float):
            return "CONDITION_INVALID"
        if unit in ("degC/min", "Hz", "%") and (not isinstance(x["value"], (int,float)) or not isinstance(y["value"], (int,float)) or x["value"] <= 0 or y["value"] <= 0):
            return "CONDITION_INVALID"
        if unit == "index" and (type(x["value"]) is not int or type(y["value"]) is not int or x["value"] < 1 or y["value"] < 1):
            return "CONDITION_INVALID"
        if unit == "enum" and (not isinstance(x["value"],str) or not isinstance(y["value"],str) or not x["value"] or not y["value"]):
            return "CONDITION_INVALID"
        allowed_enums = {"scan_direction": {"heating", "cooling"},
                         "deformation_mode": {"tension", "compression", "shear", "bending"}}
        if key in allowed_enums and (x["value"] not in allowed_enums[key] or y["value"] not in allowed_enums[key]):
            return "CONDITION_INVALID"
        if x["value"] != y["value"]:
            return "CONDITION_MISMATCH:" + key
    return "ELIGIBLE_FOR_EXPLICIT_GROUP_REVIEW"


def group_eligibility(records, *, explicit_group):
    """All-pairs design check. Do not calculate or pool values."""
    for record in records:
        validate(record)
    if len(records) < 2:
        return "GROUP_REQUIRES_TWO_SPECIMENS"
    if not explicit_group:
        return "GROUP_NOT_CONFIRMED"
    # Stable refusal order for a given set, independent of UI selection order.
    ordered = sorted(records, key=lambda x: (quantity_identity(x), x["quantity_id"], json.dumps(x, sort_keys=True)))
    for a, b in combinations(ordered, 2):
        reason = eligibility(a, b, explicit_group=True)
        if reason != "ELIGIBLE_FOR_EXPLICIT_GROUP_REVIEW":
            return reason
    return "ELIGIBLE_FOR_EXPLICIT_GROUP_REVIEW"


def changed(base, updates):
    record = copy.deepcopy(base)
    for key, value in updates.items():
        target = record
        path = key.split(".")
        for part in path[:-1]:
            target = target[int(part)] if isinstance(target, list) else target[part]
        last = int(path[-1]) if isinstance(target, list) else path[-1]
        target[last] = value
    return record


def main():
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    fixtures = strict_json("fixtures.json")
    records = fixtures["records"]
    for record in records.values():
        validate(record)
    count = len(records)
    for case in fixtures["pairs"]:
        a = changed(records[case["a"]], case.get("a_updates", {}))
        b = changed(records[case["b"]], case.get("b_updates", {}))
        outcome = eligibility(a, b, explicit_group=case.get("explicit_group", True))
        assert outcome == case["expected"], (case["id"], outcome, case["expected"])
        count += 1
    for case in fixtures["invalid_records"]:
        try:
            validate(changed(records[case["record"]], case["updates"]))
        except (ValueError, ValidationError):
            pass
        else:
            raise AssertionError("Invalid record accepted: " + case["id"])
        count += 1
    for case in fixtures["groups"]:
        members = [changed(records[x["record"]], x.get("updates", {})) for x in case["members"]]
        expected = case["expected"]
        for ordering in (members, list(reversed(members))):
            actual = group_eligibility(ordering, explicit_group=case.get("explicit_group", True))
            assert actual == expected, (case["id"], actual, expected)
        count += 1
    for case in fixtures["identity_cases"]:
        base = records[case["record"]]
        other = changed(base, case["updates"])
        assert (quantity_identity(base) == quantity_identity(other)) == case["same"], case["id"]
        count += 1
    print(f"PASS: {count} design-contract examples ({len(records)} envelopes, "
          f"{len(fixtures['pairs'])} pair cases, {len(fixtures['invalid_records'])} invalid shapes, "
          f"{len(fixtures['groups'])} group cases, {len(fixtures['identity_cases'])} identity cases)")


if __name__ == "__main__":
    main()
