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

MECHANICS_VERSION = "vitrifit-tensile-mechanics-3"     # 3: window ends and declared limits read as decimals (Library #69)
EARLIER_VERSION = "vitrifit-tensile-mechanics-2 or earlier"   # projects did not name it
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
               "tensile_toe_fit_rows_v1":
                   "With toe compensation, E and the offset line of the corrected curve use exactly the rows of the "
                   "toe step: the E window is read on the strain before the toe is taken off. The toe then only "
                   "shifts the strain axis, so E stays the same and the offset yield strain moves by ε_toe.",
               "tensile_crossing_choice_v1":
                   "When the offset line crosses the curve several times, the crossing the user chose is kept "
                   "together with the crossings (measured rows) it was chosen from. If these change, the offset yield "
                   "is withheld until the user chooses again. No other crossing is taken instead.",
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
        if not isinstance(s, dict) or set(s) - {"offset", "choose", "selection"} or "offset" not in s:
            raise DMAError("Offset yield needs the strain offset (mm/mm) and optionally the crossing chosen")
        _num(s["offset"], "Offset", nonnegative=True)
        if s.get("choose") is not None and (isinstance(s["choose"], bool) or not isinstance(s["choose"], int)):
            raise DMAError("Chosen crossing must be a whole number")
        if s.get("selection") is not None:
            _check_selection(s["selection"])
    if m["observed_yield"] is not None:
        s = m["observed_yield"]
        if not isinstance(s, dict) or set(s) != {"min_drop", "unit"}:
            raise DMAError("Observed yield needs the minimum stress drop and its unit")
        _scaled({"value": s["min_drop"], "unit": s["unit"]}, "Minimum drop", STRESS_UNITS)
        if not s["min_drop"] > 0:
            raise DMAError("Minimum drop must be greater than 0")
    return m


def _check_selection(sel):
    def record(made_for):
        return isinstance(made_for, dict) and set(made_for) <= {"raw", "corrected"} and all(
            isinstance(v, dict) and isinstance(v.get("rows"), list) for v in made_for.values())
    if not isinstance(sel, dict) or set(sel) - {"made_for", "earlier"} or not record(sel.get("made_for")) \
            or not isinstance(sel.get("earlier", []), list) \
            or not all(isinstance(x, dict) and record(x.get("made_for")) for x in sel.get("earlier", [])):
        raise DMAError("The record of the chosen crossing is not readable")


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
        out = _rebuild(trace, e, s, history, "corrected")
        # Not part of any hash: the fit of the toe step and the strain its window was read on.
        out["toe_fit"], out["toe_strain"], out["strain_before_toe"] = fit, r["toe_strain"], inter["strain"]
        return out
    return _rebuild(trace, e, s, history, "corrected")


def elastic_fit(trace, recipe):
    """E of the user's window on this curve. After a toe compensation it is the fit of the toe step on the shifted axis."""
    fit = trace.get("toe_fit")
    if fit is None:
        return tensile.young_modulus(trace, recipe.get("modulus"), recipe.get("break_row_id"))
    toe, w = trace["toe_strain"], fit["window"]
    b = fit["intercept_pa"] + fit["value"] * toe
    return {**fit, "intercept_pa": b, "toe_strain": -b / fit["value"],
            "window": {k: v - toe for k, v in w.items()}, "window_before_toe": dict(w),
            "rows_note": f"rows of the toe step: E window {percent(w['strain_low'], w['strain_high'])} before the toe "
                         f"of {percent(toe)} is taken off"}


def percent(*strains):
    return "–".join(f"{v * 100:.10g}" for v in strains) + " %"


def corrected_analysis(ct, recipe):
    """The unchanged monotonic analysis on the corrected curve, with E from the rows of the toe step if there is one."""
    if ct.get("toe_fit") is None:
        return tensile.analyze(ct, recipe)
    full = {**tensile.default_recipe(), **(recipe or {})}
    an = tensile.analyze(ct, {**full, "modulus": None})
    return {**an, "recipe": full, "items": [elastic_fit(ct, full), *an["items"]]}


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


def _offset_yield(trace, p, recipe, end, choose=None):
    """Offset yield of one curve. Several crossings and no choice: unavailable, with the candidates."""
    did = "mech_offset_yield_v1"
    fit = elastic_fit(trace, recipe)
    if fit is None:
        return mech._unavailable(did, "Choose the E strain window (the elastic fit) first")
    if not fit["valid"]:
        return mech._unavailable(did, f"Elastic fit not valid: {fit['reason']}")
    read_on = trace.get("strain_before_toe") or trace["strain"]  # the strain the window was read on
    hi = (fit.get("window_before_toe") or fit["window"])["strain_high"]
    after = [i for i, x in enumerate(read_on[:end + 1]) if x > hi]
    if not after:
        return mech._unavailable(did, "No measured rows after the E window")
    r = mech.offset_yield(trace["strain"], trace["stress_pa"], modulus=fit["value"], intercept=fit["intercept_pa"],
                          offset=p["offset"], search_from=after[0], end=end, choose=choose)
    if fit["warnings"]:
        r = {**r, "warnings": list(r.get("warnings", [])) + ["Elastic fit: " + w for w in fit["warnings"]]}
    return r


def _crossings(trace, r):
    return [[trace["row_ids"][c["row_before"]], trace["row_ids"][c["row_after"]]] for c in r.get("candidates") or []]


def _outdated(rows, k, selection, basis):
    """Why the crossing the user chose cannot be used on this curve, and whether choosing again helps.

    (None, False) when it is still the same crossing."""
    made_for = (selection or {}).get("made_for") or {}
    seen = made_for.get(basis) or made_for.get("raw")  # corrections declared later: the same rows are the same crossing
    times = f"{len(rows)} time{'' if len(rows) == 1 else 's'}"
    now = f"The offset line now crosses the curve {times}: choose again"
    if not seen:
        return f"It is not recorded which crossings number {k + 1} was chosen from. {now}", True
    if seen["rows"] != rows:
        at = "" if seen.get("strain") is None else f" at ε = {seen['strain'] * 100:.4g} %"
        return f"Crossing {k + 1}{at} was chosen from {len(seen['rows'])}, and these have changed. {now}", True
    if not 0 <= k < len(rows):
        return f"Crossing {k + 1} does not exist on this basis: the offset line crosses the curve {times}", False
    return None, False


def _end(trace, recipe):
    b = recipe.get("break_row_id")
    return len(trace["row_ids"]) - 1 if b in (None, "") else trace["row_ids"].index(str(b))


def with_selection(trace, recipe, mechanics, stored=None):
    """Mechanics as entered by the user, with a record of the crossings a chosen number belongs to.

    A choice that comes with its record is an unchanged earlier choice and keeps it, also when it is out of date.
    A number without a record is a new choice among the present crossings. The earlier one is kept as history.
    """
    m = validate(mechanics)
    p = m["offset_yield"]
    if p is None or p.get("selection") is not None and p.get("choose") is not None:
        return m
    p.pop("selection", None)
    k, before = p.get("choose"), (stored or {}).get("offset_yield") or {}
    past = before.get("selection") or {}
    earlier, made_for = list(past.get("earlier", [])), {}
    if k is not None:
        recipe = {**tensile.default_recipe(), **(recipe or {})}
        curves = {"raw": trace}
        try:
            curves["corrected"] = corrected_trace(trace, m, recipe["modulus"], recipe["break_row_id"])
        except (DMAError, mech.MechError):
            pass  # reported with the results
        for basis, curve in curves.items():
            if curve is None:
                continue
            try:
                found = _offset_yield(curve, p, recipe, _end(curve, recipe)).get("candidates") or []
            except mech.MechError:
                continue
            if found:
                made_for[basis] = {"rows": _crossings(curve, {"candidates": found}),
                                   "strain": found[k]["strain"] if 0 <= k < len(found) else None}
        most = max((len(v["rows"]) for v in made_for.values()), default=None)
        if k < 0 or most is not None and k >= most:
            raise DMAError(f"Offset yield: the crossing number must be 1–{most or 1}")
    if before.get("choose") is not None and (before["choose"], past.get("made_for")) != (k, made_for):
        earlier.append({"choose": before["choose"], "offset": before["offset"], "made_for": past.get("made_for") or {}})
    if k is not None or earlier:
        p["selection"] = {"made_for": made_for, "earlier": earlier}
    return m


def opened(mechanics):
    """Mechanics of a stored project. A chosen crossing without a record is never matched to the present crossings."""
    m = validate(mechanics)
    p = m["offset_yield"]
    if p and p.get("choose") is not None and p.get("selection") is None:
        p["selection"] = {"made_for": {}, "earlier": []}
    return m


def methods(trace, m, recipe, basis="raw", strict=False):
    """Secant, tangent, offset and observed yield on one basis (trace).

    strict: refuse impossible parameters (while the user enters them). Otherwise that one result is unavailable with
    the reason, so that stored settings never keep a project or the rest of the state from being read.
    """
    def run(name, did, f):
        try:
            return f()
        except mech.MechError as exc:
            if strict:
                raise DMAError(f"{name}: {exc}") from exc
            return mech._unavailable(did, str(exc))

    rows = trace["row_ids"]
    e, s = trace["strain"], trace["stress_pa"]
    i_b = None if recipe.get("break_row_id") in (None, "") else rows.index(str(recipe["break_row_id"]))
    end = i_b if i_b is not None else len(rows) - 1
    out = []
    if m["secant"]:
        p = m["secant"]
        r = run("Secant modulus", "mech_secant_modulus_v1", lambda: mech.secant_modulus(
            e, s, strain_a=p["strain_a"], strain_b=p["strain_b"], reference=p["reference"], end=end))
        out.append(_item(r, "secant_modulus", "E sec", "Pa", rows))
    if m["tangent"]:
        p = m["tangent"]
        r = run("Tangent modulus", "mech_tangent_modulus_ols_v1", lambda: mech.tangent_modulus(
            e, s, strain_center=p["strain_center"], half_width=p["half_width"], end=end))
        out.append(_item(r, "tangent_modulus", "E tan", "Pa", rows))
    if m["offset_yield"]:
        p = m["offset_yield"]
        k, again = p.get("choose"), False
        r = run("Offset yield", "mech_offset_yield_v1", lambda: _offset_yield(trace, p, recipe, end))
        if k is not None and r.get("candidates"):
            old, again = _outdated(_crossings(trace, r), k, p.get("selection"), basis)
            if old:
                r = {**r, "available": False, "value": None, "reason": old}
            else:
                r = _offset_yield(trace, p, recipe, end, choose=k)
        fit = elastic_fit(trace, recipe)
        out.append(_item(r, "offset_yield_stress", "σy (offset)", "Pa", rows,
                         {"strain_at_yield": r.get("strain") if r.get("available") else None,
                          "choose_again": again,
                          **({"rows_note": fit["rows_note"]} if fit and fit.get("rows_note") else {})}))
    if m["observed_yield"]:
        p = m["observed_yield"]
        drop = p["min_drop"] * STRESS_UNITS[p["unit"]]
        r = run("Observed yield", "mech_observed_yield_v1", lambda: mech.observed_yield(
            e, s, min_drop=drop, end=end if i_b is not None else None))
        out.append(_item(r, "observed_yield_stress", "σy (observed)", "Pa", rows,
                         {"strain_at_yield": r.get("strain") if r.get("available") else None,
                          "declared_drop": {"value": p["min_drop"], "unit": p["unit"]}}))
    return out


def inputs_sha256(trace, recipe, m):
    """Everything the numbers depend on. The history of earlier crossing choices does not count."""
    p = m["offset_yield"]
    if p and p.get("selection"):
        m = {**m, "offset_yield": {**p, "selection": p["selection"]["made_for"]}}
        if p.get("choose") is None:
            m["offset_yield"].pop("selection")
    return digest(canonical({"data": trace["data_sha256"], "recipe": recipe, "mechanics": m}))


def analyze(trace, recipe, mechanics, strict=False, saved_with=None):
    """Raw-basis and (if declared) corrected-basis results. The raw monotonic analysis is the accepted one.

    saved_with: version these settings were last applied with, when it is not this one."""
    m = validate(mechanics)
    recipe = {**tensile.default_recipe(), **(recipe or {})}
    raw = {"basis": "raw", "data_sha256": trace["data_sha256"], "methods": methods(trace, m, recipe, "raw", strict)}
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
        an = corrected_analysis(ct, recipe)
        out["corrected"] = {"basis": "corrected", "data_sha256": ct["data_sha256"],
                            "raw_data_sha256": trace["data_sha256"], "history": ct["corrections"],
                            "analysis": an, "methods": methods(ct, m, recipe, "corrected", strict)}
        _tell_other_crossing(raw["methods"], out["corrected"]["methods"])
    out["outdated"] = []
    if saved_with not in (None, MECHANICS_VERSION):
        out["outdated"] = _tell_outdated(raw["methods"], saved_with)
        if out["corrected"]:
            _tell_outdated(out["corrected"]["methods"], saved_with)
    out["inputs_sha256"] = inputs_sha256(trace, recipe, m)
    return out


DECIMAL_LIMITS = {"tangent_modulus": "rows at the ends of its window", "observed_yield_stress": "a drop of exactly the declared size"}


def _tell_outdated(items, saved_with):
    """Mark the values that a corrected rule can change, until the user applies the settings again."""
    told = []
    for i in items:
        if i["quantity"] in DECIMAL_LIMITS:
            i["warnings"] = [*(i.get("warnings") or []), f"Outdated setting: saved with {saved_with}. {i['label']} is recalculated with "
                             f"{MECHANICS_VERSION}, which reads {DECIMAL_LIMITS[i['quantity']]} exactly, so it can differ from a value "
                             "you noted before. Check it, then apply the methods again"]
            told.append(i["label"])
    return told


def _tell_other_crossing(raw, corrected):
    """One crossing number serves both bases. Say so when it falls on other rows of the corrected curve."""
    a, b = (next((i for i in x if i["quantity"] == "offset_yield_stress"), None) for x in (raw, corrected))
    if not (a and b and a["valid"] and b["valid"]) or b.get("chosen") is None \
            or max(len(i.get("candidates") or []) for i in (a, b)) < 2:
        return
    rows = [(i.get("row_before_id"), i.get("row_after_id")) for i in (a, b)]
    if rows[0] != rows[1]:
        b["warnings"] = [*(b.get("warnings") or []), f"Crossing {b['chosen'] + 1} is on other rows than on the raw "
                         f"curve ({rows[0][0]}–{rows[0][1]}). Check that both mean the same point"]


def basis_trace(trace, recipe, mechanics, basis):
    if basis == "raw":
        return trace
    if basis != "corrected":
        raise DMAError("Basis must be raw or corrected")
    ct = corrected_trace(trace, mechanics, (recipe or {}).get("modulus"), (recipe or {}).get("break_row_id"))
    if ct is None:
        raise DMAError("No corrections are declared for this specimen")
    return ct
