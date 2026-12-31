"""Tensile Studio extension: comparisons, batch recipes and Figure Studio transfer.

- Monotonic comparison over a common strain window the user chose: per-specimen values (never averaged
  unless the user turns averaging on), coverage refusals, opt-in group mean ± SD (n−1) with the n used.
- A mean only joins values of the same basis and method parameters. Others are averaged apart and named.
- Cyclic comparison at matched conditions (same cycle number and peak strain within a declared tolerance);
  unmatched specimens are listed with the reason, never extrapolated.
- Batch recipe: preview first, apply only with the preview token (refused if data or recipes changed).
- Figure Studio transfer: frozen curve coordinates in the existing snapshot contract (kind "workbook",
  role "raw"); no second renderer. The source pin carries hashes, basis and corrections.
"""
from __future__ import annotations

import csv
import io
import math

from . import engine, tensile, tensile_mechanics as tm
from .engine import DMAError, digest
from .vendor import kpa_tensile_mech as mech

COMPARE_VERSION = "vitrifit-tensile-compare-4"     # 4: peak strains at the edge of the tolerance belong to it
MAX_TRANSFER_POINTS = 100_000
PALETTE = ["#176b73", "#c2571a", "#4b5fa8", "#8a3b7a", "#5c7f2a", "#a33b3b", "#6b5a2e", "#2f6f9f"]


class CompareError(ValueError):
    pass


def _break_end(trace, recipe):
    b = recipe.get("break_row_id")
    return (trace["row_ids"].index(str(b)) if b not in (None, "") else len(trace["row_ids"]) - 1), b not in (None, "")


def _window(window):
    if not isinstance(window, dict) or set(window) != {"strain_low", "strain_high"}:
        raise CompareError("Choose the common strain window (strain_low, strain_high in mm/mm)")
    lo, hi = (tm._num(window[k], k) for k in ("strain_low", "strain_high"))
    if not lo < hi:
        raise CompareError("strain_low must be below strain_high")
    return {"strain_low": lo, "strain_high": hi}


def _mpa(pa):
    return f"{pa / 1e6:.10g} MPa"


def _kinds(history):
    return "corrected: " + ", ".join(history) if history else "raw"


def _parameters(it, tr, recipe, m):
    """What a monotonic value was calculated with, as text. Values are averaged together only when this is equal."""
    q, out = it["quantity"], {}
    if tr.get("corrections"):
        out["basis"] = _kinds([h["kind"] for h in tr["corrections"]])
    if q in ("young_modulus", "offset_yield_stress") and recipe.get("modulus"):
        w = recipe["modulus"]
        out["E window"] = tm.percent(w["strain_low"], w["strain_high"]) + (" (before the toe is taken off)" if tr.get("toe_fit") else "")
    if q == "offset_yield_stress":
        out["offset"] = tm.percent(m["offset_yield"]["offset"])
        if it["valid"]:
            out["crossing"] = str(it["chosen"] + 1)
    elif q == "secant_modulus":
        s = m["secant"]
        out["strain range"] = tm.percent(s["strain_a"], s["strain_b"]) + (" from the origin" if s["reference"] == "origin" else " on the curve")
    elif q == "tangent_modulus":
        s = m["tangent"]
        out["strain"] = f"{s['strain_center'] * 100:.10g} ± {tm.percent(s['half_width'])}"
    elif q == "observed_yield_stress":
        s = m["observed_yield"]
        out["minimum drop"] = _mpa(s["min_drop"] * tm.STRESS_UNITS[s["unit"]])
    return out


def monotonic_inputs(ts, hashes=None):
    """Two hashes of everything a comparison depends on. The page uses them to say when a shown result is out of date."""
    hashes = hashes or {sid: tm.inputs_sha256(s["trace"], {**tensile.default_recipe(), **s["recipe"]}, tm.validate(s["mechanics"]))
                        for sid, s in ts.samples.items()}
    return {"specimens": digest([[sid, ts.samples[sid]["label"], ts.samples[sid]["included"], hashes[sid],
                                  ts.samples[sid]["trace"]["geometry"]] for sid in ts.order]),
            "groups": digest([[g["name"], g["members"]] for g in ts.groups])}


def cyclic_inputs(cs):
    return {"specimens": digest([[sid, s["label"], s["included"], s["analysis"]["inputs_sha256"], s["trace"]["geometry"]]
                                 for sid, s in ((sid, cs.samples[sid]) for sid in cs.order)]),
            "groups": digest([[sid, cs.samples[sid].get("material")] for sid in cs.order])}


def check_displayed(result, expected):
    """Refuse to export another result than the one the user is looking at."""
    if expected is not None and expected != result["result_sha256"]:
        raise CompareError("The result has changed since it was displayed. Nothing was exported: compare again first")


def _row(sid, label, quantity, symbol, unit, r, rows_used=None, warnings=(), parameters=None, strains=None):
    return {"specimen_id": sid, "label": label, "quantity": quantity, "symbol": symbol, "unit": unit,
            "valid": bool(r.get("valid", r.get("available"))), "value": r.get("value"), "reason": r.get("reason"),
            "definition_id": r.get("definition_id"), "rows_used": rows_used or "",
            "parameters": parameters or {}, "strains": strains or {},
            "warnings": list(r.get("warnings", [])) + list(warnings)}


def compare_monotonic(ts, *, sample_ids=None, window=None, basis="raw", averaging=False):
    ids = list(sample_ids or ts.order)
    for sid in ids:
        ts.get(sid)
    w = _window(window) if window is not None else None
    if basis not in ("raw", "corrected"):
        raise CompareError("Basis must be raw or corrected")
    specimens, rows, excluded = [], [], []
    for sid in ids:
        s = ts.samples[sid]
        info = {"specimen_id": sid, "label": s["label"], "source_sha256": s["trace"]["source"].get("original_sha256"),
                "geometry": s["trace"]["geometry"], "calculation": s["trace"]["calculation"], "basis": basis}
        if not s["included"]:
            excluded.append({**info, "reason": "Excluded by the user"})
            continue
        try:
            tr = tm.basis_trace(s["trace"], s["recipe"], s["mechanics"], basis)
        except DMAError as exc:
            excluded.append({**info, "reason": str(exc)})
            continue
        an = s["analysis"] if basis == "raw" else tm.corrected_analysis(tr, s["recipe"])
        mres = tm.analyze(s["trace"], s["recipe"], s["mechanics"], saved_with=s["mechanics_version"])
        meth = mres["raw"]["methods"] if basis == "raw" else mres["corrected"]["methods"]
        info.update(data_sha256=tr["data_sha256"], raw_data_sha256=s["trace"]["data_sha256"],
                    corrections=[h["kind"] for h in tr.get("corrections", [])], recipe=s["recipe"],
                    mechanics=s["mechanics"], inputs_sha256=mres["inputs_sha256"])
        specimens.append(info)
        for it in an["items"]:
            used = f"{it.get('row_id_first', '')}–{it.get('row_id_last', '')}" if it.get("row_id_first") else \
                it.get("row_id", "")
            rows.append(_row(sid, s["label"], it["quantity"], it["label"], it["unit"], it, used,
                             parameters=_parameters(it, tr, s["recipe"], mres["mechanics"])))
        for it in meth:
            rows.append(_row(sid, s["label"], it["quantity"], it["label"], it["unit"], it,
                             it.get("row_before_id") or it.get("row_id") or it.get("first_row_id") or "",
                             parameters=_parameters(it, tr, s["recipe"], mres["mechanics"])))
        if w:
            end, has_break = _break_end(tr, s["recipe"])
            r = mech.window_work(tr["strain"], tr["stress_pa"], end=end, **w)
            shared = {**_parameters({"quantity": "window_work"}, tr, s["recipe"], mres["mechanics"]),
                      "window": tm.percent(w["strain_low"], w["strain_high"])}
            extra = [] if has_break else ["No break selected: window checked against all rows"]
            used = ""
            if r["available"] and r["rows_inside"]:
                used = f"{tr['row_ids'][r['rows_inside'][0]]}–{tr['row_ids'][r['rows_inside'][-1]]}"
            rows.append(_row(sid, s["label"], "window_work", "W window", "J/m³", r, used, extra, shared))
            for q, sym, key in (("window_stress_low", "σ(ε low)", "stress_low"),
                                ("window_stress_high", "σ(ε high)", "stress_high"),
                                ("window_mean_stress", "mean σ window", "mean_stress")):
                rows.append(_row(sid, s["label"], q, sym, "Pa",
                                 {**r, "value": r.get(key) if r["available"] else None}, used, extra, shared))
    groups = _groups([(g["name"], g["members"]) for g in ts.groups], rows, specimens, excluded) if averaging else []
    out = {"version": COMPARE_VERSION, "kind": "monotonic", "basis": basis, "window": w, "averaging": bool(averaging),
           "specimens": specimens, "excluded": excluded, "rows": rows, "groups": groups,
           "definitions": {**tensile.DEFINITIONS, **tm.DEFINITIONS}}
    out["result_sha256"] = digest({k: out[k] for k in ("basis", "window", "averaging", "specimens", "excluded", "rows",
                                                        "groups")})
    out["inputs"] = monotonic_inputs(ts)
    return out


def _text(parameters):
    return "; ".join(f"{k}: {v}" for k, v in parameters.items())


def _within(a, b, tolerance):
    """|a − b| ≤ tolerance, with 30 % within 1 % of 29 % as it is on paper. Beyond the tolerance it allows only one unit
    in the last place of each number. That also holds at tolerance 0: a recorded 57 % is stored as 0.5700000000000001."""
    return abs(a - b) - tolerance <= math.ulp(a) + math.ulp(b) + math.ulp(tolerance)


def _unlike(vals, tolerance):
    """Why these values have no common strain target. None when each strain agrees within the tolerance."""
    for name in vals[0][1]["strains"] if vals else ():
        seen = [r["strains"][name] for _, r in vals]
        if not _within(max(seen), min(seen), tolerance):
            return (f"Not averaged: the {name} goes from {min(seen) * 100:.6g} to {tm.percent(float(f'{max(seen):.6g}'))}, more than the "
                    f"tolerance of {tm.percent(tolerance)}. Set the peak strain to compare")
    return None


def _groups(groups, rows, specimens, excluded, tolerance=0.0):
    """Mean ± SD per group and quantity, separately for each set of method parameters. Nothing unlike is pooled."""
    present = {s["specimen_id"] for s in specimens}
    out = []
    for name, members in groups:
        by_q = {}
        for r in rows:
            if r["specimen_id"] in members:
                by_q.setdefault((r["quantity"], r["symbol"], r["unit"]), []).append((r["specimen_id"], r))
        missing = [m for m in members if m not in present]
        sets = []
        for key, vals in by_q.items():
            valid = [v for v in vals if v[1]["valid"]]
            invalid = [v for v in vals if not v[1]["valid"]]
            alike = {}
            for v in valid:
                alike.setdefault(_text(v[1]["parameters"]), []).append(v)
            for text, same in alike.items() or [("", [])]:
                sets.append((key, text, same + invalid, [v for v in valid if v not in same]))
        for (q, sym, unit), text, vals, others in sets:
            unlike = _unlike([v for v in vals if v[1]["valid"]], tolerance)
            summ = engine.replicate_summary(vals)
            if unlike:
                summ = {"valid": False, "reason": unlike, "skipped": summ["skipped"], "definition_id": summ["definition_id"]}
            out.append({"group": name, "quantity": q, "symbol": sym, "unit": unit, "valid": summ["valid"],
                        "mean": summ.get("mean"), "sd": summ.get("sd"), "n": summ.get("n", 0),
                        "members": list(members), "used": summ.get("samples") or [],
                        "skipped_invalid": summ.get("skipped") or [], "not_compared": missing, "parameters": text,
                        "not_pooled": [{"specimen_id": sid, "reason": _text(r["parameters"])} for sid, r in others],
                        "reason": summ.get("reason"),
                        "warnings": list(summ.get("warnings", [])) + (["n < 3: interpret SD with care"]
                                                                       if summ.get("n", 0) == 2 else []),
                        "definition_id": summ["definition_id"]})
    return out


def compare_cyclic(cs, *, sample_ids=None, cycle=1, target_peak_strain=None, peak_tolerance=0.0, averaging=False):
    if isinstance(cycle, bool) or not isinstance(cycle, int) or cycle < 1:
        raise CompareError("Choose the cycle number to compare (1, 2, …)")
    tol = tm._num(peak_tolerance, "Peak strain tolerance", nonnegative=True)
    target = None if target_peak_strain is None else tm._num(target_peak_strain, "Target peak strain")
    ids = list(sample_ids or cs.order)
    specimens, rows, excluded = [], [], []
    for sid in ids:
        s = cs.get(sid)
        an, tr = s["analysis"], s["trace"]
        info = {"specimen_id": sid, "label": s["label"], "material": s.get("material"),
                "source_sha256": tr["source"].get("original_sha256"), "data_sha256": tr["data_sha256"],
                "geometry": tr["geometry"], "basis": an["basis"], "inputs_sha256": an["inputs_sha256"],
                "corrections": [h["kind"] for h in an["history"]]}
        if not s["included"]:
            excluded.append({**info, "reason": "Excluded by the user"})
            continue
        cyc = next((c for c in an.get("cycles") or [] if c["cycle"] == cycle), None)
        if cyc is None:
            excluded.append({**info, "reason": f"No confirmed cycle {cycle}"})
            continue
        if target is not None and not _within(cyc["peak_strain"], target, tol):
            excluded.append({**info, "reason": f"Cycle {cycle} peak strain {cyc['peak_strain']:.6g} is not within "
                                               f"{tol:g} of {target:g}: unmatched condition"})
            continue
        if cyc["status"] == "incomplete":
            excluded.append({**info, "reason": f"Cycle {cycle} is incomplete"})
            continue
        specimens.append({**info, "peak_strain": cyc["peak_strain"], "status": cyc["status"]})
        ser = next((c for c in (an["series"] or {}).get("cycles", []) if c["cycle"] == cycle), {})
        first = an["cycles"][0]
        basis = {"basis": _kinds(info["corrections"])}
        ref, em = cyc["residual_strain"].get("reference_stress"), an["recipe"]["matched_strain"]
        peak = {"peak strain": cyc["peak_strain"]}
        both = {**peak, "peak strain of cycle 1": first["peak_strain"]}
        residual = {**basis, "reference stress": "not chosen" if ref is None else _mpa(ref)}
        matched = {**basis, "matched strain": "not chosen" if em is None else tm.percent(em)}
        unequal = [] if ser.get("same_strain_range", True) else ["Cycle 1 has another peak strain: unequal strain ranges"]
        used = f"{cyc['start_row_id']}–{cyc['end_row_id']}"
        warn = list(cyc["warnings"]) + an["outdated"]
        for q, sym, unit, val, reason, params, strains, more in (
                ("net_cycle_work", "W net", "J/m³", cyc["net_work"], None, basis, peak, []),
                ("loading_work", "W load", "J/m³", cyc["loading_work"], None, basis, peak, []),
                ("loss_ratio", "W net / W load", "1", cyc["loss_ratio"], None if cyc["loss_ratio"] is not None
                 else "Loading work not positive", basis, peak, []),
                ("peak_stress", "σ peak", "Pa", cyc["peak_stress"], None, basis, peak, []),
                ("residual_strain", "ε res", "1", cyc["residual_strain"].get("value"),
                 cyc["residual_strain"].get("reason"), residual, peak, []),
                ("peak_stress_retention", "σ peak / σ peak,1", "1", ser.get("peak_stress_retention"), None, basis, both,
                 unequal),
                ("matched_stress", "σ(ε m)", "Pa", ser.get("matched_stress"), ser.get("matched_reason")
                 or (None if ser.get("matched_stress") is not None else "No matched strain chosen"), matched, peak, []),
                ("matched_softening", "1 − σk(εm)/σ1(εm)", "1", ser.get("matched_softening"),
                 None if ser.get("matched_softening") is not None else "Not available for this cycle", matched, both, [])):
            rows.append(_row(sid, s["label"], q, sym, unit,
                             {"valid": val is not None, "value": val, "reason": None if val is not None else reason,
                              "definition_id": cyc["definition_id"]}, used, warn + more, params, strains))
    groups = []
    if averaging:
        mats = {}
        for sid in ids:
            m = cs.samples[sid].get("material")
            if m:
                mats.setdefault(m, []).append(sid)
        # Around a target each peak may lie on either side, so two peaks can be twice the tolerance apart.
        groups = _groups(list(mats.items()), rows, specimens, excluded, tol if target is None else 2 * tol)
    out = {"version": COMPARE_VERSION, "kind": "cyclic", "cycle": cycle, "target_peak_strain": target,
           "peak_tolerance": tol, "averaging": bool(averaging), "specimens": specimens, "excluded": excluded,
           "rows": rows, "groups": groups}
    out["result_sha256"] = digest({k: out[k] for k in ("cycle", "target_peak_strain", "peak_tolerance", "averaging",
                                                        "specimens", "excluded", "rows", "groups")})
    out["inputs"] = cyclic_inputs(cs)
    return out


def comparison_csv(result):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["# comparison", result["kind"], "version", result["version"], "result_sha256", result["result_sha256"]])
    if result["kind"] == "monotonic":
        w.writerow(["# basis", result["basis"], "window", "" if not result["window"] else
                    f"{result['window']['strain_low']!r}–{result['window']['strain_high']!r} (mm/mm)"])
    else:
        w.writerow(["# cycle", result["cycle"], "target_peak_strain", result["target_peak_strain"],
                    "peak_tolerance", result["peak_tolerance"]])
    spec = {s["specimen_id"]: s for s in result["specimens"]}
    w.writerow(["specimen_id", "label", "quantity", "symbol", "value", "unit", "valid", "reason", "definition_id",
                "rows_used", "warnings", "basis", "corrections", "source_sha256", "data_sha256", "inputs_sha256",
                "width_mm", "thickness_mm", "gauge_length_mm", "parameters", "peak_strain"])
    for r in result["rows"]:
        s = spec[r["specimen_id"]]
        g = s.get("geometry") or {}
        w.writerow([r["specimen_id"], r["label"], r["quantity"], r["symbol"],
                    "" if r["value"] is None else repr(r["value"]), r["unit"], r["valid"], r["reason"] or "",
                    r["definition_id"] or "", r["rows_used"], " | ".join(r["warnings"]), s["basis"],
                    " | ".join(s.get("corrections") or []), s["source_sha256"], s.get("data_sha256"),
                    s.get("inputs_sha256"), g.get("width_mm"), g.get("thickness_mm"), g.get("gauge_length_mm"), _text(r["parameters"]),
                    "" if s.get("peak_strain") is None else repr(s["peak_strain"])])
    w.writerow([])
    w.writerow(["excluded_specimen_id", "label", "reason", "source_sha256"])
    for x in result["excluded"]:
        w.writerow([x["specimen_id"], x["label"], x["reason"], x.get("source_sha256")])
    if result["groups"]:
        w.writerow([])
        w.writerow(["group", "quantity", "symbol", "mean", "sd", "n", "unit", "used", "skipped_invalid",
                    "not_compared", "reason", "warnings", "definition_id", "parameters", "other_parameters"])
        for g in result["groups"]:
            w.writerow([g["group"], g["quantity"], g["symbol"], "" if g["mean"] is None else repr(g["mean"]),
                        "" if g["sd"] is None else repr(g["sd"]), g["n"], g["unit"], " | ".join(g["used"]),
                        " | ".join(g["skipped_invalid"]), " | ".join(g["not_compared"]), g["reason"] or "",
                        " | ".join(g["warnings"]), g["definition_id"], g["parameters"],
                        " | ".join(f"{x['specimen_id']} ({x['reason']})" for x in g["not_pooled"])])
    return buf.getvalue()


# --------------------------------------------------------------------------- batch recipes

def _batch_spec(recipe):
    if not isinstance(recipe, dict) or set(recipe) - {"modulus", "mechanics"} or not recipe:
        raise CompareError("A batch recipe sets the E window (modulus) and/or the methods and corrections (mechanics)")
    if "modulus" in recipe and recipe["modulus"] is not None:
        _window({"strain_low": recipe["modulus"].get("strain_low"), "strain_high": recipe["modulus"].get("strain_high")})
    if "mechanics" in recipe:
        tm.validate(recipe["mechanics"])
    return recipe


def _own_crossing(mechanics, own):
    """Batch mechanics for one specimen. A crossing number belongs to one curve and is never copied to another."""
    m = tm.validate(mechanics)
    p, mine = m["offset_yield"], own["offset_yield"] or {}
    if p:
        m["offset_yield"] = {"offset": p["offset"], **({k: mine[k] for k in ("choose", "selection") if k in mine}
                                                       if mine.get("choose") is not None else {})}
    return m


def _token(ts, ids, recipe):
    return digest({"recipe": recipe, "specimens": [(sid, ts.samples[sid]["trace"]["data_sha256"],
                                                     ts.samples[sid]["recipe"], ts.samples[sid]["mechanics"])
                                                    for sid in ids]})


def preview_batch(ts, sample_ids, recipe):
    ids = list(sample_ids or [])
    if not ids:
        raise CompareError("Select the specimens the recipe is for")
    for sid in ids:
        ts.get(sid)
    rec = _batch_spec(recipe)
    out = []
    for sid in ids:
        s = ts.samples[sid]
        new_recipe = {**s["recipe"], **({"modulus": rec["modulus"]} if "modulus" in rec else {})}
        new_mech = _own_crossing(rec["mechanics"], s["mechanics"]) if "mechanics" in rec else s["mechanics"]
        entry = {"specimen_id": sid, "label": s["label"], "break_row_id": new_recipe.get("break_row_id")}
        try:
            an = tensile.analyze(s["trace"], new_recipe)
            mr = tm.analyze(s["trace"], new_recipe, new_mech, strict="mechanics" in rec)
            entry.update(ok=True, items=[{k: it.get(k) for k in ("quantity", "label", "value", "unit", "valid",
                                                                  "reason")} for it in an["items"]],
                         methods=[{k: it.get(k) for k in ("quantity", "label", "value", "unit", "valid", "reason")}
                                  for it in mr["raw"]["methods"]], errors=an["errors"] + mr["errors"],
                         before=[{k: it.get(k) for k in ("quantity", "value", "valid")} for it in s["analysis"]["items"]])
        except DMAError as exc:
            entry.update(ok=False, errors=[str(exc)])
        out.append(entry)
    return {"specimens": out, "recipe": rec, "token": _token(ts, ids, rec), "applied": False,
            "note": "Preview only: nothing is changed until you apply it. Break points stay per specimen."}


def apply_batch(ts, sample_ids, recipe, token):
    ids = list(sample_ids or [])
    rec = _batch_spec(recipe)
    if token != _token(ts, ids, rec):
        raise CompareError("The specimens, their data or the recipe changed since the preview; preview again")
    prev = preview_batch(ts, ids, rec)
    bad = [p["specimen_id"] for p in prev["specimens"] if not p["ok"]]
    if bad:
        raise CompareError("The recipe cannot be applied to: " + ", ".join(bad))
    for sid in ids:
        s = ts.samples[sid]
        if "modulus" in rec:
            ts.set_recipe(sid, {**s["recipe"], "modulus": rec["modulus"]})
        if "mechanics" in rec:
            ts.set_mechanics(sid, _own_crossing(rec["mechanics"], s["mechanics"]))
    return {"applied": True, "specimens": ids, "recipe": rec}


# --------------------------------------------------------------------------- Figure Studio transfer

def _axis(title, unit):
    return {"scale": "linear", "rangeMode": "auto", "min": "", "max": "", "tickSpacing": "", "reverse": False,
            "title": title, "unit": unit}


def _trace(label, x, y, color, pin, x_quantity, y_quantity):
    return {"x": [float(v) for v in x], "y": [float(v) / 1e6 for v in y], "rows": list(range(1, len(x) + 1)),
            "label": label[:120], "axis": "y1", "visible": True, "xUnit": "1", "yUnit": "MPa",
            "xQuantity": x_quantity, "yQuantity": y_quantity, "inLegend": True, "role": "raw", "pin": pin,
            "color": color, "width": 1.2, "size": 3, "marker": "none", "dash": "solid"}


def figure_transfer(ws_tensile, *, kind, sample_ids, basis="raw", expected=None):
    """A Transfer {name, plot} for the existing Figure Studio contract. `expected`: {specimen_id: inputs_sha256}
    the user was looking at; a mismatch means the result is stale and the transfer is refused."""
    ids = list(sample_ids or [])
    if not ids:
        raise CompareError("Choose the curves to send")
    traces, total = [], 0
    for k, sid in enumerate(ids):
        color = PALETTE[k % len(PALETTE)]
        if kind == "monotonic":
            s = ws_tensile.get(sid)
            mres = tm.analyze(s["trace"], s["recipe"], s["mechanics"])
            current = mres["inputs_sha256"]
            try:
                tr = tm.basis_trace(s["trace"], s["recipe"], s["mechanics"], basis)
            except DMAError as exc:
                raise CompareError(f"{s['label']}: {exc}") from exc
            end, _ = _break_end(tr, s["recipe"])
            x, y = tr["strain"][:end + 1], tr["stress_pa"][:end + 1]
            calc = tr["calculation"]
            xq = f"{calc['strain_measure'].capitalize()} strain"
            yq = f"{calc['stress_measure'].capitalize()} stress"
        elif kind == "cyclic":
            s = ws_tensile.cyclic.get(sid)
            an = s["analysis"]
            current = an["inputs_sha256"]
            tr = s["trace"]
            if an["basis"] == "corrected":
                tr = tm.corrected_trace(tr, {"corrections": an["recipe"]["corrections"]})
            x, y = tr["engineering_strain"], tr["engineering_stress_pa"]
            xq, yq = "Engineering strain", "Engineering stress"
            basis = an["basis"]
        else:
            raise CompareError("Transfer kind must be monotonic or cyclic")
        if expected is not None and expected.get(sid) != current:
            raise CompareError(f"{s['label']}: the result changed since it was displayed; refresh before sending")
        total += len(x)
        if total > MAX_TRANSFER_POINTS:
            raise CompareError("More than 100,000 points; send fewer curves")
        pin = {"source": "tensile_studio", "kind": kind, "title": s["label"], "specimen_id": sid,
               "file": s["filename"], "source_sha256": s["trace"]["source"].get("original_sha256"),
               "data_sha256": tr["data_sha256"], "raw_data_sha256": s["trace"]["data_sha256"], "basis": basis,
               "corrections": [h["kind"] for h in tr.get("corrections", [])], "inputs_sha256": current,
               "row_id_first": tr["row_ids"][0], "row_id_last": tr["row_ids"][len(x) - 1],
               "engine": COMPARE_VERSION}
        traces.append(_trace(s["label"] + (" (corrected)" if basis == "corrected" else ""), x, y, color, pin, xq, yq))
    first = traces[0]
    plot = {"kind": "workbook", "axes": {"x": _axis(first["xQuantity"], "1"), "y1": _axis(first["yQuantity"], "MPa")},
            "traces": traces}
    if any(t["xQuantity"] != first["xQuantity"] or t["yQuantity"] != first["yQuantity"] for t in traces):
        raise CompareError("Curves use different strain/stress measures; send them separately")
    return {"name": ("Cyclic tensile" if kind == "cyclic" else "Tensile") + f" · {len(traces)} curve(s)", "plot": plot}
