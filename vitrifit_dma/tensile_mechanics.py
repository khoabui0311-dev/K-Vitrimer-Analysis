"""Tensile Studio extension: explicit corrections and additional modulus/yield methods on one specimen.

The monotonic engine (tensile.py, accepted 2.0 numbers) is not changed. This module
- builds an optional *corrected* trace from the immutable raw trace with corrections the user declared
  (compliance on crosshead displacement, zero strain/stress reference, toe compensation), each with its
  formula, parameters, units and before/after values in a history;
- runs the unchanged monotonic analysis on the corrected trace (E window, strength, break, toughness);
- adds secant/tangent modulus, offset yield and observed yield on the raw and, when corrected, the corrected basis.
All numerics come from the pinned Library tool MECH-TENSILE-01 (vendor/kpa_tensile_mech.py) and ANA-OLS-01.
Nothing is applied by default; every method needs the user's parameters.
"""
from __future__ import annotations

import copy
import math

import numpy as np

from . import tensile
from .engine import DMAError, digest
from .vendor import kpa_tensile_mech as mech

MECHANICS_VERSION = "vitrifit-tensile-mechanics-1"
STRESS_UNITS = {"Pa": 1.0, "kPa": 1e3, "MPa": 1e6}
STRAIN_UNITS = {"mm/mm": 1.0, "%": 0.01}
COMPLIANCE_UNITS = {"mm/N": 1.0, "µm/N": 1e-3, "mm/kN": 1e-3}
SIGNALS = ("crosshead", "extensometer")

DEFINITIONS = {**mech.DEFINITIONS,
               "tensile_corrections_order_v1":
                   "Corrections run on the engineering curve in this fixed order, each at most once: (1) machine "
                   "compliance on crosshead displacement δ = ε·L0, F = σ·w·t: ε′ = (δ − C·F)/L0; (2) zero strain "
                   "ε′ = ε − ε0; (3) zero stress σ′ = σ − σ0; (4) toe compensation ε′ = ε − ε_toe with E and b fitted "
                   "by the user's E window on the curve after steps 1–3. True measures are recomputed from the "
                   "corrected engineering values (ln(1 + ε), σ(1 + ε), constant volume). Raw rows are never edited "
                   "or removed.",
               "tensile_true_stress_note_v1":
                   "True stress σ(1 + ε) assumes constant volume and uniform deformation. It is an estimate unless "
                   "the actual cross-section is measured; it does not correct for necking."}


def canonical(obj):
    """Numbers as floats, so a value typed 0 and stored 0.0 (JSON in the browser) gives the same inputs hash."""
    if isinstance(obj, dict):
        return {k: canonical(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [canonical(v) for v in obj]
    if isinstance(obj, int) and not isinstance(obj, bool):
        return float(obj)
    return obj


def default_mechanics():
    return {"corrections": {"compliance": None, "strain_zero": None, "stress_zero": None, "toe": False},
            "secant": None, "tangent": None, "offset_yield": None, "observed_yield": None}


def _num(v, name, *, positive=False, nonnegative=False):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise DMAError(f"{name} must be a finite number")
    if positive and not v > 0:
        raise DMAError(f"{name} must be greater than 0")
    if nonnegative and v < 0:
        raise DMAError(f"{name} must not be negative")
    return float(v)


def _scaled(spec, name, units):
    """{'value', 'unit'} with a declared unit from `units`; no unit means refused, not assumed."""
    if not isinstance(spec, dict) or set(spec) - {"value", "unit", "row_id"}:
        raise DMAError(f"{name}: give a value and its unit, or a row")
    if spec.get("row_id") is not None:
        return None
    if spec.get("unit") not in units:
        raise DMAError(f"{name}: unit must be one of {', '.join(units)}")
    return _num(spec.get("value"), name) * units[spec["unit"]]


def validate(mechanics):
    m = default_mechanics()
    given = copy.deepcopy(mechanics or {})
    if set(given) - set(m):
        raise DMAError("Unknown mechanics keys: " + ", ".join(sorted(set(given) - set(m))))
    corr = {**m["corrections"], **(given.pop("corrections", None) or {})}
    if set(corr) - set(m["corrections"]):
        raise DMAError("Unknown correction: " + ", ".join(sorted(set(corr) - set(m["corrections"]))))
    m.update(given)
    m["corrections"] = corr
    c = corr["compliance"]
    if c is not None:
        if not isinstance(c, dict) or set(c) != {"value", "unit", "signal", "already_applied"}:
            raise DMAError("Compliance needs value, unit, signal (crosshead/extensometer) and already_applied")
        if c["unit"] not in COMPLIANCE_UNITS:
            raise DMAError("Compliance unit must be mm/N, µm/N or mm/kN")
        _num(c["value"], "Compliance", nonnegative=True)
        if c["signal"] not in SIGNALS:
            raise DMAError("Declare the displacement signal: crosshead or extensometer")
    for key, units in (("strain_zero", STRAIN_UNITS), ("stress_zero", STRESS_UNITS)):
        if corr[key] is not None:
            _scaled(corr[key], key.replace("_", " "), units)
    if not isinstance(corr["toe"], bool):
        raise DMAError("Toe correction is on or off")
    if m["secant"] is not None:
        s = m["secant"]
        if not isinstance(s, dict) or set(s) != {"strain_a", "strain_b", "reference"}:
            raise DMAError("Secant needs strain_a, strain_b (mm/mm) and reference (origin/curve)")
        _num(s["strain_a"], "Secant strain_a"), _num(s["strain_b"], "Secant strain_b")
    if m["tangent"] is not None:
        s = m["tangent"]
        if not isinstance(s, dict) or set(s) != {"strain_center", "half_width"}:
            raise DMAError("Tangent needs strain_center and half_width (mm/mm)")
        _num(s["strain_center"], "Tangent centre"), _num(s["half_width"], "Tangent half width", positive=True)
    if m["offset_yield"] is not None:
        s = m["offset_yield"]
        if not isinstance(s, dict) or set(s) - {"offset", "choose"} or "offset" not in s:
            raise DMAError("Offset yield needs the strain offset (mm/mm) and optionally the crossing chosen")
        _num(s["offset"], "Offset", nonnegative=True)
        if s.get("choose") is not None and (isinstance(s["choose"], bool) or not isinstance(s["choose"], int)):
            raise DMAError("Chosen crossing must be a whole number")
    if m["observed_yield"] is not None:
        s = m["observed_yield"]
        if not isinstance(s, dict) or set(s) != {"min_drop", "unit"}:
            raise DMAError("Observed yield needs the minimum stress drop and its unit")
        _scaled({"value": s["min_drop"], "unit": s["unit"]}, "Minimum drop", STRESS_UNITS)
        if not s["min_drop"] > 0:
            raise DMAError("Minimum drop must be greater than 0")
    return m


def has_corrections(m):
    c = m["corrections"]
    return bool(c["compliance"] or c["strain_zero"] or c["stress_zero"] or c["toe"])


def _row_value(trace, spec, key):
    rid = str(spec["row_id"])
    if rid not in trace["row_ids"]:
        raise DMAError(f"Reference row {rid} is not in this test")
    return trace[key][trace["row_ids"].index(rid)]


def _rebuild(trace, eng_e, eng_s, history, label):
    calc = trace["calculation"]
    one = 1.0 + eng_e
    if np.any(one <= 0):
        raise DMAError("Corrected engineering strain must stay greater than −1")
    out = {**trace, "engineering_strain": eng_e.tolist(), "engineering_stress_pa": eng_s.tolist(),
           "strain": (np.log(one) if calc["strain_measure"] == "true" else eng_e).tolist(),
           "stress_pa": (eng_s * one if calc["stress_measure"] == "true" else eng_s).tolist(),
           "corrections": history, "basis": label, "raw_data_sha256": trace["data_sha256"]}
    out["data_sha256"] = digest({k: out[k] for k in ("row_ids", "stress_pa", "strain", "engineering_stress_pa",
                                                     "engineering_strain", "time_s", "calculation")}
                                | {"corrections": history})
    return out


def corrected_trace(trace, mechanics, modulus_window=None, break_row_id=None):
    """A new trace with the declared corrections. The raw trace is not modified. None when nothing is declared."""
    m = validate(mechanics)
    if not has_corrections(m):
        return None
    c = m["corrections"]
    e = np.asarray(trace["engineering_strain"], dtype=float).copy()
    s = np.asarray(trace["engineering_stress_pa"], dtype=float).copy()
    history = []
    geo, calc = trace["geometry"], trace["calculation"]

    def step(kind, did, formula, params, before, after, warnings):
        history.append({"step": len(history) + 1, "kind": kind, "definition_id": did, "formula": formula,
                        "parameters": params, "warnings": list(warnings),
                        "before": {"first": float(before[0]), "last": float(before[-1]), "max": float(np.max(before))},
                        "after": {"first": float(after[0]), "last": float(after[-1]), "max": float(np.max(after))}})

    if c["compliance"]:
        cc = c["compliance"]
        if cc["already_applied"]:
            raise DMAError("The instrument data are declared as already compliance-corrected; applying it again is "
                           "refused")
        if cc["signal"] != "crosshead" or calc["strain_source"] == "strain":
            raise DMAError("Compliance correction applies to crosshead displacement only; strain from an "
                           "extensometer or a strain column does not include the machine compliance")
        if not (geo.get("width_mm") and geo.get("thickness_mm") and geo.get("gauge_length_mm")):
            raise DMAError("Compliance correction needs width, thickness and gauge length L0 to recover force and "
                           "displacement")
        area_m2 = geo["width_mm"] * geo["thickness_mm"] * 1e-6
        l0 = geo["gauge_length_mm"]
        disp_mm, force_n = e * l0, s * area_m2
        cmm = cc["value"] * COMPLIANCE_UNITS[cc["unit"]]
        r = mech.correct_compliance(disp_mm.tolist(), force_n.tolist(), cmm, signal="crosshead")
        new = np.asarray(r["values"]) / l0
        step("compliance", r["definition_id"], "ε′ = (ε·L0 − C·σ·w·t) / L0",
             {"compliance": cc["value"], "unit": cc["unit"], "compliance_mm_per_n": cmm, "gauge_length_mm": l0,
              "area_m2": area_m2, "signal": "crosshead"}, e, new, r["warnings"])
        e = new
    if c["strain_zero"]:
        spec = c["strain_zero"]
        ref = _row_value({**trace, "x": e.tolist()}, spec, "x") if spec.get("row_id") is not None else \
            _scaled(spec, "strain zero", STRAIN_UNITS)
        r = mech.correct_zero(e.tolist(), ref)
        new = np.asarray(r["values"])
        step("strain_zero", r["definition_id"], "ε′ = ε − ε0", {**spec, "reference_mm_per_mm": ref}, e, new, [])
        e = new
    if c["stress_zero"]:
        spec = c["stress_zero"]
        ref = _row_value({**trace, "y": s.tolist()}, spec, "y") if spec.get("row_id") is not None else \
            _scaled(spec, "stress zero", STRESS_UNITS)
        r = mech.correct_zero(s.tolist(), ref)
        new = np.asarray(r["values"])
        step("stress_zero", r["definition_id"], "σ′ = σ − σ0", {**spec, "reference_pa": ref}, s, new, [])
        s = new
    if c["toe"]:
        if calc["strain_measure"] != "engineering" or calc["stress_measure"] != "engineering":
            raise DMAError("Toe compensation is defined on the engineering curve; set strain and stress to "
                           "engineering first")
        if not modulus_window:
            raise DMAError("Toe compensation needs the E strain window (the elastic fit it uses)")
        inter = _rebuild(trace, e, s, list(history), "corrected")
        fit = tensile.young_modulus(inter, modulus_window, break_row_id)
        if not fit["valid"]:
            raise DMAError(f"Toe compensation needs a valid elastic fit: {fit['reason']}")
        r = mech.correct_toe(e.tolist(), modulus=fit["value"], intercept=fit["intercept_pa"])
        new = np.asarray(r["values"])
        toe_rows = [trace["row_ids"][i] for i in r["toe_rows"]]
        step("toe", r["definition_id"], r["formula"],
             {"modulus_pa": fit["value"], "intercept_pa": fit["intercept_pa"], "toe_strain": r["toe_strain"],
              "window": dict(modulus_window), "toe_row_ids": toe_rows[:50], "n_toe_rows": len(toe_rows)},
             e, new, r["warnings"])
        e = new
    return _rebuild(trace, e, s, history, "corrected")


def _item(r, quantity, label, unit, rows, extra=None):
    out = {"quantity": quantity, "label": label, "unit": unit, "definition_id": r["definition_id"],
           "valid": bool(r["available"]), "value": r.get("value"), "reason": r.get("reason"),
           "warnings": list(r.get("warnings", []))}
    for k in ("strain", "stress_a", "stress_b", "strain_a", "strain_b", "reference", "strain_center", "half_width",
              "n", "r_squared", "intercept", "offset", "min_drop", "chosen", "modulus"):
        if k in r:
            out[k] = r[k]
    for k in ("row_before", "row_after", "row", "drop_row", "first_row", "last_row"):
        if r.get(k) is not None:
            out[k + "_id"] = rows[r[k]]
    if "candidates" in r:
        out["candidates"] = [{"strain": c["strain"], "stress": c["stress"], "row_before_id": rows[c["row_before"]],
                              "row_after_id": rows[c["row_after"]]} for c in r["candidates"]]
    if extra:
        out.update(extra)
    return out


def methods(trace, m, recipe):
    """Secant, tangent, offset and observed yield on one basis (trace)."""
    rows = trace["row_ids"]
    e, s = trace["strain"], trace["stress_pa"]
    i_b = None if recipe.get("break_row_id") in (None, "") else rows.index(str(recipe["break_row_id"]))
    end = i_b if i_b is not None else len(rows) - 1
    out = []
    if m["secant"]:
        p = m["secant"]
        try:
            r = mech.secant_modulus(e, s, strain_a=p["strain_a"], strain_b=p["strain_b"], reference=p["reference"],
                                    end=end)
        except mech.MechError as exc:
            raise DMAError(f"Secant modulus: {exc}") from exc
        out.append(_item(r, "secant_modulus", "E sec", "Pa", rows))
    if m["tangent"]:
        p = m["tangent"]
        r = mech.tangent_modulus(e, s, strain_center=p["strain_center"], half_width=p["half_width"], end=end)
        out.append(_item(r, "tangent_modulus", "E tan", "Pa", rows))
    if m["offset_yield"]:
        p = m["offset_yield"]
        fit = tensile.young_modulus(trace, recipe.get("modulus"), recipe.get("break_row_id"))
        if fit is None:
            r = mech._unavailable("mech_offset_yield_v1", "Choose the E strain window (the elastic fit) first")
        elif not fit["valid"]:
            r = mech._unavailable("mech_offset_yield_v1", f"Elastic fit not valid: {fit['reason']}")
        else:
            hi = fit["window"]["strain_high"]
            after = [i for i, x in enumerate(e[:end + 1]) if x > hi]
            if not after:
                r = mech._unavailable("mech_offset_yield_v1", "No measured rows after the E window")
            else:
                try:
                    r = mech.offset_yield(e, s, modulus=fit["value"], intercept=fit["intercept_pa"],
                                          offset=p["offset"], search_from=after[0], end=end, choose=p.get("choose"))
                except mech.MechError as exc:
                    raise DMAError(f"Offset yield: {exc}") from exc
                if fit["warnings"]:
                    r = {**r, "warnings": list(r.get("warnings", [])) + ["Elastic fit: " + w for w in fit["warnings"]]}
        out.append(_item(r, "offset_yield_stress", "σy (offset)", "Pa", rows,
                         {"strain_at_yield": r.get("strain") if r.get("available") else None}))
    if m["observed_yield"]:
        p = m["observed_yield"]
        drop = p["min_drop"] * STRESS_UNITS[p["unit"]]
        r = mech.observed_yield(e, s, min_drop=drop, end=end if i_b is not None else None)
        out.append(_item(r, "observed_yield_stress", "σy (observed)", "Pa", rows,
                         {"strain_at_yield": r.get("strain") if r.get("available") else None,
                          "declared_drop": {"value": p["min_drop"], "unit": p["unit"]}}))
    return out


def analyze(trace, recipe, mechanics):
    """Raw-basis and (if declared) corrected-basis results. The raw monotonic analysis is the accepted one."""
    m = validate(mechanics)
    recipe = {**tensile.default_recipe(), **(recipe or {})}
    raw = {"basis": "raw", "data_sha256": trace["data_sha256"], "methods": methods(trace, m, recipe)}
    out = {"version": MECHANICS_VERSION, "mechanics": m, "raw": raw, "corrected": None, "errors": [],
           "notes": []}
    if trace["calculation"]["stress_measure"] == "true":
        out["notes"].append(DEFINITIONS["tensile_true_stress_note_v1"])
    try:
        ct = corrected_trace(trace, m, recipe.get("modulus"), recipe.get("break_row_id"))
    except (DMAError, mech.MechError) as exc:
        out["errors"].append(f"Corrections not applied: {exc}")
        ct = None
    if ct is not None:
        an = tensile.analyze(ct, recipe)
        out["corrected"] = {"basis": "corrected", "data_sha256": ct["data_sha256"],
                            "raw_data_sha256": trace["data_sha256"], "history": ct["corrections"],
                            "analysis": an, "methods": methods(ct, m, recipe)}
    out["inputs_sha256"] = digest(canonical({"data": trace["data_sha256"], "recipe": recipe, "mechanics": m}))
    return out


def basis_trace(trace, recipe, mechanics, basis):
    if basis == "raw":
        return trace
    if basis != "corrected":
        raise DMAError("Basis must be raw or corrected")
    ct = corrected_trace(trace, mechanics, (recipe or {}).get("modulus"), (recipe or {}).get("break_row_id"))
    if ct is None:
        raise DMAError("No corrections are declared for this specimen")
    return ct
