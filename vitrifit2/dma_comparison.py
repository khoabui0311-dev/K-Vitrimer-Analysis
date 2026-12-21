"""Read-only DMA comparison and CL-48 eligibility evaluation.

The pure evaluator implements the proposed statistical contract for acceptance
testing. The public workspace returns observations only: owner approval of the
aggregation policy is deliberately not a request-controlled option.
"""
from __future__ import annotations

import math
import statistics

from .material_publication import list_material_sources, load_material_source

REQUIRED = ("frequency_hz", "deformation_mode", "heating_rate_c_min")
MODES = {"tension", "single_cantilever", "dual_cantilever", "three_point_bending", "shear", "compression"}
ROLES = {"first_heating", "cooling", "second_heating", "other"}


def condition(conditions, key):
    if key not in conditions:
        aliases = sorted(k for k in conditions if k.split("_")[0] == key.split("_")[0])
        return "not_recorded" + (f" (unstructured key '{aliases[0]}' not interpreted)" if aliases else "")
    value = conditions[key]
    if key == "deformation_mode":
        return value if isinstance(value, str) and value in MODES else "invalid"
    return float(value) if type(value) in (float, int) and math.isfinite(value) and value > 0 else "invalid"


def observed_metric(source, metric, target_c, tolerance_c):
    result = source["results"]
    if metric == "tan_delta_peak_c":
        peak = result["tan_delta_peak"]
        value = peak.get("temperature_c")
        return dict(value=value, status="available" if value is not None else "not_captured",
                    physical_line=peak.get("csv_line"), actual_temperature_c=value,
                    offset_c=0 if value is not None else None, tan_delta=peak.get("value"))
    distances = [abs(t-target_c) for t in result["temperature_c"]]
    nearest = min(distances)
    indices = [i for i, d in enumerate(distances) if abs(d-nearest) <= 1e-12]
    if nearest > tolerance_c+1e-12 or len(indices) != 1:
        return dict(value=None, status="outside_tolerance" if nearest > tolerance_c+1e-12 else "ambiguous_nearest",
                    physical_line=None, actual_temperature_c=None, offset_c=None, tan_delta=None)
    i = indices[0]
    temperature = result["temperature_c"][i]
    return dict(value=result["storage_modulus_pa"][i]/1e6, status="available",
                physical_line=source["physical_rows"][i], actual_temperature_c=temperature,
                offset_c=temperature-target_c, tan_delta=result["tan_delta"][i])


def compare_dma_sources(sources, *, metric="tan_delta_peak_c", target_c=None,
                        tolerance_c=0.5, scan_roles=None, repeat_policy=None, calculate_summary=True):
    if not sources or len(sources) > 40:
        raise ValueError("Select 1–40 DMA analyses")
    if metric not in {"tan_delta_peak_c", "storage_modulus_mpa"}:
        raise ValueError("Unsupported DMA metric")
    if type(tolerance_c) not in (int, float) or not math.isfinite(tolerance_c) or not 0 <= tolerance_c <= 5:
        raise ValueError("Tolerance must be finite and between 0 and 5 °C")
    if metric == "storage_modulus_mpa" and (type(target_c) not in (float, int) or not math.isfinite(target_c)):
        raise ValueError("A finite target temperature is required")
    roles, policies = scan_roles or {}, repeat_policy or {}
    ids = [s["analysis_id"] for s in sources]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate analysis selected")
    if set(roles)-set(ids) or any(v not in ROLES for v in roles.values()):
        raise ValueError("Invalid scan role declaration")
    windows, file_roles = set(), set()
    rows = []
    for source in sources:
        if source["technique"] != "DMA" or source["method"] != "temperature_ramp":
            raise ValueError("DMA temperature-ramp analyses only")
        window = source["window"]
        # A re-upload of identical bytes is still the same acquisition for this specimen.
        acquisition = (source["specimen_id"], source["source_sha256"],
                       source.get("config", {}).get("layout", {}).get("sheet"))
        identity = (*acquisition, tuple(source["physical_rows"]))
        if identity in windows:
            raise ValueError("Same acquisition window selected twice; choose one revision")
        windows.add(identity)
        role = roles.get(source["analysis_id"], "not_recorded")
        if role != "not_recorded":
            file_role = (*acquisition, role)
            if file_role in file_roles:
                raise ValueError("Two windows of one file cannot share a scan role")
            file_roles.add(file_role)
        rows.append(dict(analysis_id=source["analysis_id"], specimen_id=source["specimen_id"],
                         batch_id=source["sample_id"], direction=window["direction"], scan_role=role,
                         conditions={k: condition(source["measurement_conditions"], k) for k in REQUIRED},
                         **observed_metric(source, metric, target_c, tolerance_c)))
    blocking = set()
    for row in rows:
        if ((row["scan_role"] == "cooling" and row["direction"] != "cooling") or
                (row["scan_role"] in {"first_heating", "second_heating"} and row["direction"] != "heating")):
            blocking.add("invalid:scan_role")
    for key in REQUIRED:
        values = [r["conditions"][key] for r in rows]
        valid = [v for v in values if v != "invalid" and not str(v).startswith("not_recorded")]
        if "invalid" in values:
            blocking.add(f"invalid:{key}")
        if any(str(v).startswith("not_recorded") for v in values):
            blocking.add(f"not_recorded:{key}")
        if len(valid) == len(values) and len(set(valid)) > 1:
            blocking.add(f"mismatch:{key}")
    for key in ("direction", "scan_role"):
        values = {r[key] for r in rows}
        if "not_recorded" in values:
            blocking.add(f"not_recorded:{key}")
        elif len(values) > 1:
            blocking.add(f"mismatch:{key}")
    if len({r["batch_id"] for r in rows}) > 1:
        blocking.add("cross_batch_requires_material")
    specimens = {r["specimen_id"] for r in rows}
    if set(policies)-specimens:
        raise ValueError("Repeat policy refers to an unselected specimen")
    values, excluded = [], []
    for specimen in sorted(specimens):
        group = [r for r in rows if r["specimen_id"] == specimen]
        policy = policies.get(specimen)
        if policy is not None:
            if policy == ("mean",) or policy == ["mean"]:
                pass
            elif len(policy) == 2 and policy[0] == "choose" and policy[1] in {r["analysis_id"] for r in group}:
                excluded.extend((r["analysis_id"], "repeat_not_selected") for r in group if r["analysis_id"] != policy[1])
                group = [r for r in group if r["analysis_id"] == policy[1]]
            else:
                raise ValueError("Invalid repeat policy")
        elif len(group) > 1:
            blocking.add(f"unresolved_repeats:{specimen}")
            continue
        available = [r["value"] for r in group if r["status"] == "available"]
        excluded.extend((r["analysis_id"], r["status"]) for r in group if r["status"] != "available")
        if available:
            values.append(statistics.fmean(available))
    if not blocking and len(values) < 2:
        blocking.add("fewer_than_two_specimens")
    summary = None if blocking or not calculate_summary else dict(level="within_batch", statistical_unit="specimen",
        n_specimens=len(values), n_batches=1, mean=statistics.fmean(values), sd=statistics.stdev(values),
        dispersion="sample SD across specimens (n-1)", n_selected_analyses=len(rows), excluded=excluded)
    return dict(rows=rows, blocking=sorted(blocking), eligible_for_mean=not blocking, summary=summary)


def dma_catalog(store):
    # Keep the existing legacy Material Matrix contract unchanged.
    return [s for s in list_material_sources(store, include_workspace=True)
            if s["technique"] == "DMA" and "window" in s]


def dma_workspace(store, analysis_ids, *, target_c, tolerance_c, scan_roles):
    sources = [load_material_source(store, aid) for aid in analysis_ids]
    if any("physical_rows" not in s for s in sources):
        raise ValueError("Use guided DMA records with verified physical source rows; legacy records remain in Material Matrix")
    peak = compare_dma_sources(sources, scan_roles=scan_roles, calculate_summary=False)
    modulus = compare_dma_sources(sources, metric="storage_modulus_mpa", target_c=target_c,
                                  tolerance_c=tolerance_c, scan_roles=scan_roles, calculate_summary=False)
    # No public route enables statistics until the owner approves the CL-48 policy.
    for report in (peak, modulus):
        report.update(summary=None, eligible_for_mean=False)
        report["blocking"].append("aggregation_policy_not_approved")
    notes = []
    for key in (*REQUIRED, "strain_amplitude_percent"):
        values = [condition(s["measurement_conditions"], key) for s in sources]
        known = [v for v in values if v != "invalid" and not str(v).startswith("not_recorded")]
        if len(known) < len(values):
            notes.append(f"Unknown or invalid {key}; compatibility is not established.")
        if len(set(known)) > 1:
            notes.append(f"Incompatible recorded {key} values.")
    return dict(sources=sources, peak=peak, modulus=modulus, target_c=target_c,
                tolerance_c=tolerance_c, scan_roles=scan_roles,
                condition_notes=notes,
                aggregation="disabled_pending_owner_criteria", contains_raw_bytes=False)
