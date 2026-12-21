"""Uniaxial tensile tests (stress–strain to break): engine.

Owner decisions (2026-12-20):
- Young's modulus: OLS slope over a strain window the user selects; no default window.
- Break point: the measured row the user clicks; no automatic break detection.
- Input: stress + strain columns, or force + displacement with specimen geometry (either pair
  can be mixed: stress is taken from a stress column if mapped, else F/(w·t); strain from a
  strain column if mapped, else Δl/L0).

All stresses are engineering stresses in Pa, strains are engineering strains in mm/mm.
Invalid results carry a reason and no number. Rows are never smoothed or dropped.
"""
from __future__ import annotations

import math

import numpy as np

from .engine import DMAError, _finite_list, _invalid, _positive, digest
from .vendor.kpa_ols import fit_xy

TENSILE_ENGINE_VERSION = "vitrifit-tensile-2"
STRESS_SCALES = {"Pa": 1.0, "kPa": 1e3, "MPa": 1e6, "GPa": 1e9}
STRAIN_SCALES = {"%": 0.01, "mm/mm": 1.0}
FORCE_SCALES = {"N": 1.0, "kN": 1e3, "mN": 1e-3}
DISPLACEMENT_SCALES = {"mm": 1.0, "µm": 1e-3, "m": 1e3}
TIME_SCALES = {"s": 1.0, "min": 60.0, "h": 3600.0}
LINEARITY_R2 = 0.995

DEFINITIONS = {
    "tensile_table_v1": "Stress in Pa from F/(w·t) with the measured width and thickness, or from the stress column; "
                        "strain in mm/mm from (L − L0)/L0 with the length column and the measured L0, from Δl/L0, "
                        "or from the strain column (read as engineering). The user chooses engineering or true "
                        "strain ln(1 + ε) and engineering or true stress σ(1 + ε) (constant volume) for the whole "
                        "project. Rows are kept in file order.",
    "tensile_representative_closest_mean_v1": "Representative specimen of a material: proposed as the specimen whose "
                                              "εb, σmax and E are closest to the material means (smallest sum of "
                                              "|x − mean| / |mean|); specimens missing one of them are skipped. The "
                                              "user can choose another specimen.",
    "tensile_modulus_ols_window_v1": "Young's modulus E: unweighted OLS slope (with intercept) of stress on strain over "
                                     "the measured rows, up to the break row, whose strain lies in the window the "
                                     "user chose. At least 3 rows; a slope ≤ 0 is not reported; R² below "
                                     f"{LINEARITY_R2} gives a warning.",
    "tensile_break_user_point_v1": "Break point: the measured row the user selected. εb and σb are that row's "
                                   "strain and stress. No automatic detection.",
    "tensile_strength_max_v1": "Tensile strength σmax: the largest measured stress from the first row up to the "
                               "break row (all rows when no break is selected, with a warning). ε at σmax is the "
                               "strain of the first row reaching it.",
    "tensile_engineering_toughness_trapezoid_v2": "Toughness: area under the engineering stress–engineering strain curve from the first row to the "
                                      "break row by the trapezoidal rule, in J/m³. Needs a selected break.",
    "dma_replicate_summary_v1": "Mean and sample standard deviation (n−1) of valid results of the samples the user "
                                "put in a group; invalid results are listed and skipped.",
}


# --------------------------------------------------------------------------- trace

def _geometry(geometry):
    g = dict(geometry or {})
    out = {}
    for k in ("width_mm", "thickness_mm", "gauge_length_mm"):
        v = g.get(k)
        out[k] = None if v in (None, "") else _positive(v, k.replace("_mm", " (mm)").replace("_", " "))
    return out


STRESS_SOURCES = ("force", "stress")
STRAIN_SOURCES = ("length", "displacement", "strain")
MEASURES = ("engineering", "true")


def build_trace(*, sample_id, label, row_ids, stress=None, strain=None, force=None, displacement=None, length=None,
                time=None, stress_unit="MPa", strain_unit="%", force_unit="N", displacement_unit="mm",
                length_unit="mm", time_unit="s", geometry=None, stress_source=None, strain_source=None,
                strain_measure="engineering", stress_measure="engineering", source=None):
    """Normalise one tensile test to Pa and mm/mm with the calculation the user chose.

    Sources (which column the curve is computed from):
      stress: 'force'  σ = F / (width · thickness)      | 'stress' the stress column (read as engineering)
      strain: 'length' ε = (L − L0) / L0, L0 typed      | 'displacement' ε = Δl / L0 | 'strain' the strain column
              (read as engineering strain)
    Measures: strain 'engineering' ε or 'true' ln(1 + ε); stress 'engineering' σ or 'true' σ (1 + ε), the true
    stress assuming constant volume. Refuses anything it cannot convert.
    """
    row_ids = [str(r) for r in row_ids]
    n = len(row_ids)
    if n < 3:
        raise DMAError("A tensile test needs at least 3 rows")
    if len(set(row_ids)) != n:
        raise DMAError("Row IDs must be unique")
    geo = _geometry(geometry)
    given = {"stress": stress, "strain": strain, "force": force, "displacement": displacement, "length": length}
    stress_source = stress_source or ("stress" if stress is not None else "force")
    strain_source = strain_source or ("strain" if strain is not None else "length" if length is not None
                                      else "displacement")
    if stress_source not in STRESS_SOURCES or strain_source not in STRAIN_SOURCES:
        raise DMAError("Unknown stress or strain source")
    if strain_measure not in MEASURES or stress_measure not in MEASURES:
        raise DMAError("Strain and stress must be 'engineering' or 'true'")
    for src in (stress_source, strain_source):
        if given[src] is None:
            raise DMAError(f"{src.capitalize()} column is not mapped, so it cannot be the source")
    if stress_source == "stress":
        if stress_unit not in STRESS_SCALES:
            raise DMAError("Stress unit must be Pa, kPa, MPa or GPa")
        eng_stress = _finite_list(stress, "Stress", row_ids) * STRESS_SCALES[stress_unit]
        stress_origin = f"stress column ({stress_unit})"
    else:
        if force_unit not in FORCE_SCALES:
            raise DMAError("Force unit must be N, kN or mN")
        if not (geo["width_mm"] and geo["thickness_mm"]):
            raise DMAError("Stress from force needs the specimen width and thickness (mm)")
        area_m2 = geo["width_mm"] * geo["thickness_mm"] * 1e-6
        eng_stress = _finite_list(force, "Force", row_ids) * FORCE_SCALES[force_unit] / area_m2
        stress_origin = f"force ({force_unit}) / (width × thickness)"
    if strain_source == "strain":
        if strain_unit not in STRAIN_SCALES:
            raise DMAError("Strain unit must be % or mm/mm")
        eng_strain = _finite_list(strain, "Strain", row_ids) * STRAIN_SCALES[strain_unit]
        strain_origin = f"strain column ({strain_unit}, read as engineering strain)"
    else:
        unit = length_unit if strain_source == "length" else displacement_unit
        if unit not in DISPLACEMENT_SCALES:
            raise DMAError(f"{strain_source.capitalize()} unit must be mm, µm or m")
        if not geo["gauge_length_mm"]:
            raise DMAError(f"Strain from {strain_source} needs the initial gauge length L0 (mm)")
        values = _finite_list(given[strain_source], strain_source.capitalize(), row_ids) * DISPLACEMENT_SCALES[unit]
        l0 = geo["gauge_length_mm"]
        if strain_source == "length":
            eng_strain = (values - l0) / l0
            strain_origin = f"length ({unit}): (L − L0) / L0"
        else:
            eng_strain = values / l0
            strain_origin = f"displacement ({unit}) / L0"
    if np.any(eng_strain <= -1):
        raise DMAError("True strain/stress needs 1 + ε > 0; engineering strain must be greater than -1")
    one_plus = 1.0 + eng_strain
    if (strain_measure == "true" or stress_measure == "true") and np.any(one_plus <= 0):
        bad = row_ids[int(np.flatnonzero(one_plus <= 0)[0])]
        raise DMAError(f"True strain/stress needs 1 + ε > 0; not at {bad}")
    strain_v = np.log(one_plus) if strain_measure == "true" else eng_strain
    stress_pa = eng_stress * one_plus if stress_measure == "true" else eng_stress
    time_s = None
    if time is not None:
        if time_unit not in TIME_SCALES:
            raise DMAError("Time unit must be s, min or h")
        time_s = (_finite_list(time, "Time", row_ids) * TIME_SCALES[time_unit]).tolist()
    calc = {"stress_source": stress_source, "strain_source": strain_source, "strain_measure": strain_measure,
            "stress_measure": stress_measure}
    trace = {"sample_id": sample_id, "label": label, "row_ids": row_ids, "stress_pa": stress_pa.tolist(),
             "strain": strain_v.tolist(), "engineering_strain": eng_strain.tolist(),
             "engineering_stress_pa": eng_stress.tolist(), "time_s": time_s, "geometry": geo, "calculation": calc,
             "stress_origin": ("true stress σ(1 + ε) from " if stress_measure == "true" else "") + stress_origin,
             "strain_origin": ("true strain ln(1 + ε) from " if strain_measure == "true" else "") + strain_origin,
             "declared_units": {"stress": stress_unit, "strain": strain_unit, "force": force_unit,
                                "displacement": displacement_unit, "length": length_unit, "time": time_unit},
             "source": source or {}, "definition_id": "tensile_table_v1"}
    trace["data_sha256"] = digest({k: trace[k] for k in ("row_ids", "stress_pa", "strain", "engineering_stress_pa", "engineering_strain", "time_s", "calculation")})
    return trace


# --------------------------------------------------------------------------- results

def _break_index(trace, break_row_id):
    if break_row_id in (None, ""):
        return None
    try:
        return trace["row_ids"].index(str(break_row_id))
    except ValueError as exc:
        raise DMAError(f"Break row {break_row_id} is not in this test") from exc


def break_point(trace, break_row_id):
    did = "tensile_break_user_point_v1"
    i = _break_index(trace, break_row_id)
    if i is None:
        return [_invalid(did, "No break point selected", quantity="strain_at_break", label="εb", unit="1"),
                _invalid(did, "No break point selected", quantity="stress_at_break", label="σb", unit="Pa")]
    base = {"definition_id": did, "valid": True, "reason": None, "row_id": trace["row_ids"][i], "row_index": i,
            "warnings": []}
    return [{**base, "quantity": "strain_at_break", "label": "εb", "value": trace["strain"][i], "unit": "1"},
            {**base, "quantity": "stress_at_break", "label": "σb", "value": trace["stress_pa"][i], "unit": "Pa"}]


def tensile_strength(trace, break_row_id):
    did = "tensile_strength_max_v1"
    i_b = _break_index(trace, break_row_id)
    end = len(trace["row_ids"]) if i_b is None else i_b + 1
    s = np.asarray(trace["stress_pa"][:end])
    e = np.asarray(trace["strain"][:end])
    k = int(np.argmax(s))
    warnings = [] if i_b is not None else ["No break point selected: maximum over all rows"]
    ties = np.flatnonzero(s == s[k])
    if len(ties) > 1:
        warnings.append(f"Maximum stress reached at {len(ties)} rows; ε at σmax is the first of them")
    base = {"definition_id": did, "valid": True, "reason": None, "row_id": trace["row_ids"][k], "row_index": k,
            "warnings": warnings}
    return [{**base, "quantity": "tensile_strength", "label": "σmax", "value": float(s[k]), "unit": "Pa"},
            {**base, "quantity": "strain_at_max_stress", "label": "ε at σmax", "value": float(e[k]), "unit": "1"}]


def young_modulus(trace, window, break_row_id):
    did = "tensile_modulus_ols_window_v1"
    if not window:
        return None
    lo, hi = float(window["strain_low"]), float(window["strain_high"])
    if not (math.isfinite(lo) and math.isfinite(hi)) or lo >= hi:
        return _invalid(did, "Strain window: lower limit must be below upper limit", quantity="young_modulus",
                        label="E", unit="Pa")
    i_b = _break_index(trace, break_row_id)
    end = len(trace["row_ids"]) if i_b is None else i_b + 1
    e = np.asarray(trace["strain"][:end])
    s = np.asarray(trace["stress_pa"][:end])
    idx = np.flatnonzero((e >= lo) & (e <= hi))
    info = {"quantity": "young_modulus", "label": "E", "unit": "Pa",
            "window": {"strain_low": lo, "strain_high": hi}}
    if len(idx) < 3:
        return _invalid(did, f"Only {len(idx)} measured row(s) in the strain window (need ≥ 3)", n=int(len(idx)),
                        **info)
    if np.ptp(e[idx]) <= 0:
        return _invalid(did, "Strain does not vary inside the window", n=int(len(idx)), **info)
    fit = fit_xy(e[idx].tolist(), s[idx].tolist())
    slope, intercept = fit["parameters"]["slope"], fit["parameters"]["intercept"]
    r2 = fit["statistics"]["r_squared"]
    rows = {"n": int(len(idx)), "row_id_first": trace["row_ids"][int(idx[0])],
            "row_id_last": trace["row_ids"][int(idx[-1])], "r_squared": r2, "intercept_pa": intercept,
            "slope_se_pa": fit["parameters"]["slope_se"],
            "fit_warnings": list(fit["warnings"])}
    if not slope > 0:
        return _invalid(did, "Slope is not positive in this window", **info, **rows)
    contiguous = bool(np.all(np.diff(idx) == 1))
    warnings = []
    if r2 < LINEARITY_R2:
        warnings.append(f"Stress–strain is not linear in this window (R² = {r2:.4f} < {LINEARITY_R2})")
    if not contiguous:
        warnings.append("Strain is not monotonic in this window: rows used are not contiguous")
    return {"definition_id": did, "valid": True, "reason": None, "value": float(slope), **info, **rows,
            "toe_strain": float(-intercept / slope), "warnings": warnings}


def toughness(trace, break_row_id):
    did = "tensile_engineering_toughness_trapezoid_v2"
    i_b = _break_index(trace, break_row_id)
    info = {"quantity": "toughness", "label": "Toughness", "unit": "J/m³",
            "basis": "engineering stress–engineering strain"}
    if i_b is None:
        return _invalid(did, "Select the break point to integrate up to it", **info)
    if i_b < 1:
        return _invalid(did, "Break point is the first row", **info)
    e = np.asarray(trace["engineering_strain"][:i_b + 1])
    s = np.asarray(trace["engineering_stress_pa"][:i_b + 1])
    value = float(np.sum((e[1:] - e[:-1]) * (s[1:] + s[:-1]) / 2.0))
    warnings = []
    if np.any(np.diff(e) < 0):
        warnings.append("Strain decreases at some rows; their (negative) area is included as recorded")
    if abs(e[0]) > 1e-12:
        warnings.append(f"Integration starts at the first row (strain {e[0] * 100:.4g} %), not at zero strain")
    return {"definition_id": did, "valid": True, "reason": None, "value": value, **info,
            "row_id_first": trace["row_ids"][0], "row_id_last": trace["row_ids"][i_b], "warnings": warnings}


# --------------------------------------------------------------------------- recipe

def default_recipe():
    return {"modulus": None, "break_row_id": None}


def analyze(trace, recipe):
    r = {**default_recipe(), **(recipe or {})}
    unknown = set(r) - set(default_recipe())
    if unknown:
        raise DMAError("Unknown tensile recipe keys: " + ", ".join(sorted(unknown)))
    if r["modulus"] is not None:
        m = r["modulus"]
        if not isinstance(m, dict) or set(m) != {"strain_low", "strain_high"}:
            raise DMAError("Modulus window needs strain_low and strain_high (mm/mm)")
        for k in ("strain_low", "strain_high"):
            if isinstance(m[k], bool) or not isinstance(m[k], (int, float)) or not math.isfinite(m[k]):
                raise DMAError(f"Modulus window {k} must be a finite number")
    _break_index(trace, r["break_row_id"])  # refuses unknown rows
    items, errors = [], []
    for fn in (lambda: [young_modulus(trace, r["modulus"], r["break_row_id"])],
               lambda: tensile_strength(trace, r["break_row_id"]),
               lambda: break_point(trace, r["break_row_id"]),
               lambda: [toughness(trace, r["break_row_id"])]):
        try:
            items.extend(x for x in fn() if x is not None)
        except DMAError as exc:
            errors.append(str(exc))
    warnings = []
    if trace["strain"] and max(trace["strain"]) <= 0:
        warnings.append("All strains are ≤ 0; check the strain column and its unit")
    return {"sample_id": trace["sample_id"], "label": trace["label"], "engine_version": TENSILE_ENGINE_VERSION,
            "recipe": r, "items": items, "errors": errors, "warnings": warnings,
            "data_sha256": trace["data_sha256"], "calculation": dict(trace["calculation"]),
            "declared_units": dict(trace["declared_units"])}


ORDER = ["young_modulus", "tensile_strength", "strain_at_max_stress", "stress_at_break", "strain_at_break",
         "toughness"]


def summary_rows(analysis):
    rows = []
    for it in sorted(analysis["items"], key=lambda x: ORDER.index(x["quantity"])):
        rows.append({"sample_id": analysis["sample_id"], "label": it["label"], "quantity": it["quantity"],
                     "value": it.get("value"), "unit": it["unit"], "valid": it["valid"], "reason": it.get("reason"),
                     "definition_id": it["definition_id"]})
    return rows


REPRESENTATIVE_QUANTITIES = ("strain_at_break", "tensile_strength", "young_modulus")


def representative_proposal(members):
    """members: [(sample_id, analysis)]. Propose the specimen closest to the means of εb, σmax and E."""
    did = "tensile_representative_closest_mean_v1"
    vals, skipped = {}, []
    for sid, an in members:
        items = {it["quantity"]: it for it in an["items"] if it["valid"]}
        if all(q in items for q in REPRESENTATIVE_QUANTITIES):
            vals[sid] = {q: items[q]["value"] for q in REPRESENTATIVE_QUANTITIES}
        else:
            skipped.append(sid)
    if not vals:
        return {"definition_id": did, "valid": False, "proposed": None, "scores": [], "skipped": skipped,
                "reason": "No specimen has εb, σmax and E (select E window and break point first)"}
    means = {q: float(np.mean([v[q] for v in vals.values()])) for q in REPRESENTATIVE_QUANTITIES}
    scores = []
    for sid, v in vals.items():
        dev = {q: abs(v[q] - means[q]) / abs(means[q]) if means[q] else 0.0 for q in REPRESENTATIVE_QUANTITIES}
        scores.append({"sample_id": sid, "score": float(sum(dev.values())), "deviations": dev})
    best = min(s["score"] for s in scores)
    tied = [s["sample_id"] for s in scores if s["score"] == best]
    return {"definition_id": did, "valid": True, "proposed": tied[0], "scores": scores, "skipped": skipped,
            "means": means, "reason": None,
            "warnings": [f"Tie between {', '.join(tied)}; the first is proposed"] if len(tied) > 1 else []}
