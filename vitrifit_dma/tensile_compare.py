"""Tensile Studio extension: comparisons, batch recipes and Figure Studio transfer.

- Monotonic comparison over a common strain window the user chose: per-specimen values (never averaged
  unless the user turns averaging on), coverage refusals, opt-in group mean ± SD (n−1) with the n used.
- Cyclic comparison at matched conditions (same cycle number and peak strain within a declared tolerance);
  unmatched specimens are listed with the reason, never extrapolated.
- Batch recipe: preview first, apply only with the preview token (refused if data or recipes changed).
- Figure Studio transfer: frozen curve coordinates in the existing snapshot contract (kind "workbook",
  role "raw"); no second renderer. The source pin carries hashes, basis and corrections.
"""
from __future__ import annotations

import csv
import io

from . import engine, tensile, tensile_mechanics as tm
from .engine import DMAError, digest
from .vendor import kpa_tensile_mech as mech

COMPARE_VERSION = "vitrifit-tensile-compare-1"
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


def _row(sid, label, quantity, symbol, unit, r, rows_used=None, warnings=()):
    return {"specimen_id": sid, "label": label, "quantity": quantity, "symbol": symbol, "unit": unit,
            "valid": bool(r.get("valid", r.get("available"))), "value": r.get("value"), "reason": r.get("reason"),
            "definition_id": r.get("definition_id"), "rows_used": rows_used or "",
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
        an = s["analysis"] if basis == "raw" else tensile.analyze(tr, s["recipe"])
        mres = tm.analyze(s["trace"], s["recipe"], s["mechanics"])
        meth = mres["raw"]["methods"] if basis == "raw" else mres["corrected"]["methods"]
        info.update(data_sha256=tr["data_sha256"], raw_data_sha256=s["trace"]["data_sha256"],
                    corrections=[h["kind"] for h in tr.get("corrections", [])], recipe=s["recipe"],
                    mechanics=s["mechanics"], inputs_sha256=mres["inputs_sha256"])
        specimens.append(info)
        for it in an["items"]:
            used = f"{it.get('row_id_first', '')}–{it.get('row_id_last', '')}" if it.get("row_id_first") else \
                it.get("row_id", "")
            rows.append(_row(sid, s["label"], it["quantity"], it["label"], it["unit"], it, used))
        for it in meth:
            rows.append(_row(sid, s["label"], it["quantity"], it["label"], it["unit"], it,
                             it.get("row_before_id") or it.get("row_id") or it.get("first_row_id") or ""))
        if w:
            end, has_break = _break_end(tr, s["recipe"])
            r = mech.window_work(tr["strain"], tr["stress_pa"], end=end, **w)
            extra = [] if has_break else ["No break selected: window checked against all rows"]
            used = ""
            if r["available"] and r["rows_inside"]:
                used = f"{tr['row_ids'][r['rows_inside'][0]]}–{tr['row_ids'][r['rows_inside'][-1]]}"
            rows.append(_row(sid, s["label"], "window_work", "W window", "J/m³", r, used, extra))
            for q, sym, key in (("window_stress_low", "σ(ε low)", "stress_low"),
                                ("window_stress_high", "σ(ε high)", "stress_high"),
                                ("window_mean_stress", "mean σ window", "mean_stress")):
                rows.append(_row(sid, s["label"], q, sym, "Pa",
                                 {**r, "value": r.get(key) if r["available"] else None}, used, extra))
    groups = _groups([(g["name"], g["members"]) for g in ts.groups], rows, specimens, excluded) if averaging else []
    out = {"version": COMPARE_VERSION, "kind": "monotonic", "basis": basis, "window": w, "averaging": bool(averaging),
           "specimens": specimens, "excluded": excluded, "rows": rows, "groups": groups,
           "definitions": {**tensile.DEFINITIONS, **tm.DEFINITIONS}}
    out["result_sha256"] = digest({k: out[k] for k in ("basis", "window", "specimens", "rows", "groups")})
    return out


def _groups(groups, rows, specimens, excluded):
    present = {s["specimen_id"] for s in specimens}
    out = []
    for name, members in groups:
        by_q = {}
        for r in rows:
            if r["specimen_id"] in members:
                by_q.setdefault((r["quantity"], r["symbol"], r["unit"]), []).append((r["specimen_id"], r))
        missing = [m for m in members if m not in present]
        for (q, sym, unit), vals in by_q.items():
            summ = engine.replicate_summary(vals)
            out.append({"group": name, "quantity": q, "symbol": sym, "unit": unit, "valid": summ["valid"],
                        "mean": summ.get("mean"), "sd": summ.get("sd"), "n": summ.get("n", 0),
                        "members": list(members), "used": summ.get("samples") or [],
                        "skipped_invalid": summ.get("skipped") or [], "not_compared": missing,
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
        if target is not None and abs(cyc["peak_strain"] - target) > tol:
            excluded.append({**info, "reason": f"Cycle {cycle} peak strain {cyc['peak_strain']:.6g} is not within "
                                               f"{tol:g} of {target:g}: unmatched condition"})
            continue
        if cyc["status"] == "incomplete":
            excluded.append({**info, "reason": f"Cycle {cycle} is incomplete"})
            continue
        specimens.append({**info, "peak_strain": cyc["peak_strain"], "status": cyc["status"]})
        ser = next((c for c in (an["series"] or {}).get("cycles", []) if c["cycle"] == cycle), {})
        used = f"{cyc['start_row_id']}–{cyc['end_row_id']}"
        warn = list(cyc["warnings"])
        for q, sym, unit, val, reason in (
                ("net_cycle_work", "W net", "J/m³", cyc["net_work"], None),
                ("loading_work", "W load", "J/m³", cyc["loading_work"], None),
                ("loss_ratio", "W net / W load", "1", cyc["loss_ratio"], None if cyc["loss_ratio"] is not None
                 else "Loading work not positive"),
                ("peak_stress", "σ peak", "Pa", cyc["peak_stress"], None),
                ("residual_strain", "ε res", "1", cyc["residual_strain"].get("value"),
                 cyc["residual_strain"].get("reason")),
                ("peak_stress_retention", "σ peak / σ peak,1", "1", ser.get("peak_stress_retention"), None),
                ("matched_stress", "σ(ε m)", "Pa", ser.get("matched_stress"), ser.get("matched_reason")
                 or (None if ser.get("matched_stress") is not None else "No matched strain chosen")),
                ("matched_softening", "1 − σk(εm)/σ1(εm)", "1", ser.get("matched_softening"),
                 None if ser.get("matched_softening") is not None else "Not available for this cycle")):
            rows.append(_row(sid, s["label"], q, sym, unit,
                             {"valid": val is not None, "value": val, "reason": None if val is not None else reason,
                              "definition_id": cyc["definition_id"]}, used, warn))
    groups = []
    if averaging:
        mats = {}
        for sid in ids:
            m = cs.samples[sid].get("material")
            if m:
                mats.setdefault(m, []).append(sid)
        groups = _groups(list(mats.items()), rows, specimens, excluded)
    out = {"version": COMPARE_VERSION, "kind": "cyclic", "cycle": cycle, "target_peak_strain": target,
           "peak_tolerance": tol, "averaging": bool(averaging), "specimens": specimens, "excluded": excluded,
           "rows": rows, "groups": groups}
    out["result_sha256"] = digest({k: out[k] for k in ("cycle", "target_peak_strain", "peak_tolerance", "specimens",
                                                        "rows", "groups")})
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
                "width_mm", "thickness_mm", "gauge_length_mm"])
    for r in result["rows"]:
        s = spec[r["specimen_id"]]
        g = s.get("geometry") or {}
        w.writerow([r["specimen_id"], r["label"], r["quantity"], r["symbol"],
                    "" if r["value"] is None else repr(r["value"]), r["unit"], r["valid"], r["reason"] or "",
                    r["definition_id"] or "", r["rows_used"], " | ".join(r["warnings"]), s["basis"],
                    " | ".join(s.get("corrections") or []), s["source_sha256"], s.get("data_sha256"),
                    s.get("inputs_sha256"), g.get("width_mm"), g.get("thickness_mm"), g.get("gauge_length_mm")])
    w.writerow([])
    w.writerow(["excluded_specimen_id", "label", "reason", "source_sha256"])
    for x in result["excluded"]:
        w.writerow([x["specimen_id"], x["label"], x["reason"], x.get("source_sha256")])
    if result["groups"]:
        w.writerow([])
        w.writerow(["group", "quantity", "symbol", "mean", "sd", "n", "unit", "used", "skipped_invalid",
                    "not_compared", "reason", "warnings", "definition_id"])
        for g in result["groups"]:
            w.writerow([g["group"], g["quantity"], g["symbol"], "" if g["mean"] is None else repr(g["mean"]),
                        "" if g["sd"] is None else repr(g["sd"]), g["n"], g["unit"], " | ".join(g["used"]),
                        " | ".join(g["skipped_invalid"]), " | ".join(g["not_compared"]), g["reason"] or "",
                        " | ".join(g["warnings"]), g["definition_id"]])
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
        new_mech = rec.get("mechanics", s["mechanics"])
        entry = {"specimen_id": sid, "label": s["label"], "break_row_id": new_recipe.get("break_row_id")}
        try:
            an = tensile.analyze(s["trace"], new_recipe)
            mr = tm.analyze(s["trace"], new_recipe, new_mech)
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
            ts.set_mechanics(sid, rec["mechanics"])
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
