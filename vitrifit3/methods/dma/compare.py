"""Heating and cooling runs side by side, and the shift of a transition with frequency.

Both start from the current results of the ramps and are calculated again on every use, so they are never out of date. The
numbers come from `vitrifit_dma.protocols`, the protocol engine of 2.1.
"""
from __future__ import annotations

import math

from vitrifit_dma import engine
from vitrifit_dma import protocols as P


def trace_of(s, record) -> dict:
    """The curve of a result as a trace of the engine."""
    curve = record["curve"]
    return {**{k: v for k, v in curve.items() if k != "rows"}, "row_ids": [str(r) for r in curve["rows"]], "sample_id": s.id, "label": s.name,
            "data_sha256": record["data_sha256"], "source": {"original_sha256": s.pick.source}}


def cycles(a) -> dict:
    """The runs of every sample, and the comparison of the chosen ones or the choice that is still open."""
    c, traces = a.cycles, {s.id: trace_of(s, r) for s, r in a.included()}
    runs = {i: P.cycle_segments(t, c.reversal_threshold_c) for i, t in traces.items()}
    out = {"runs": {i: [{"segment": k, "name": g["cycle_label"], "direction": g["direction"], "low_c": g["temperature_min_c"], "high_c": g["temperature_max_c"],
                         "first_row": int(g["row_id_start"]), "last_row": int(g["row_id_end"])} for k, g in enumerate(found)] for i, found in runs.items()},
           "result": None, "table": [], "reason": None}
    if not c.runs:
        return out
    references = {}
    for k, r in enumerate(c.runs):
        if r.reference and r.segment < len(runs.get(r.sample, [])):
            references[runs[r.sample][r.segment]["direction"]] = k
    spec = {"reversal_threshold_c": c.reversal_threshold_c, "references": references, "common_temperatures_c": c.temperatures_c, "method": c.method or None,
            "max_step_c": c.max_step_c if c.method == "linear_consecutive" else None,
            "transitions": [{k: v for k, v in t.model_dump().items() if v is not None} for t in c.transitions],
            "entries": [{"sample_id": r.sample, "segment_index": r.segment, "row_id_start": str(r.first_row), "row_id_end": str(r.last_row)} for r in c.runs]}
    try:
        result = P.compare_cycles(traces, spec)
    except P.ProtocolError as exc:
        return {**out, "reason": str(exc)}
    names = {s.id: s.name for s in a.samples}
    table = [{**r, "sample": names.get(r["sample_id"], r["sample_id"])} for r in P.cycles_table(result)]
    return {**out, "result": result, "table": table}


def _windows(recipe):
    return ([{"label": p["label"], "window": {"t_low": p["t_low"], "t_high": p["t_high"]}} for k in ("peaks", "loss_peaks") for p in recipe[k]]
            + ([{"label": "E′ onset", "window": recipe["onset"]}] if recipe["onset"] else []))


def frequencies(a) -> dict:
    """One line ln f against 1/T per material, through the points that the researcher chose."""
    rows, current = [], a.current()
    for s in a.samples:
        r = current.get(s.id)
        if r is None or not s.pick.frequency or not s.pick.frequency_unit:
            continue
        f, windows = s.pick.frequency, _windows(r["request"]["recipe"])
        # A transition may be found by its label only, so a label that is used twice gives no point.
        labels = [w["label"] for w in windows]
        items = {i["label"]: i for i in r["items"] if labels.count(i["label"]) == 1}
        rows.append({"key": s.id, "label": f"{s.name} ({f:g} {s.pick.frequency_unit})", "material": s.material.strip(), "excluded": not s.included, "valid": True, "reason": None,
                     "conditions": {"frequency": f, "frequency_unit": s.pick.frequency_unit, "frequency_hz": f if s.pick.frequency_unit == "Hz" else f / (2 * math.pi)},
                     "direction": r["segment"]["direction"], "rate": r["heating_rate"], "windows": windows, "metrics": {w["label"]: items.get(w["label"], {}) for w in windows}})
    labels, fits = list(dict.fromkeys(w["label"] for r in rows for w in r["windows"])), []
    definition, chosen = a.frequency_fit.definition, a.frequency_fit.points
    for material in dict.fromkeys(r["material"] for r in rows):
        own = [r for r in rows if r["material"] == material]
        fit = P._arrhenius(own, {"model": "arrhenius_ln_f_inverse_t", "definition": definition, "points": [r["key"] for r in own if r["key"] in chosen]}, labels)
        used = [r for r in own if r["key"] in chosen]
        rates = [r["rate"]["value"] for r in used if r["rate"]]
        warnings = [*(fit.get("warnings") or []), "The oscillation amplitude is not compared between the frequencies. Check that it is the same."]
        if rates and max(rates) - min(rates) > .1 * max(abs(v) for v in rates):
            warnings.append("Temperature rates differ by more than 10 % between frequencies")
        fits.append({"material": material, "fit": fit, "warnings": warnings})
    points = [{"id": r["key"], "material": r["material"], "frequency_hz": r["conditions"]["frequency_hz"], "used": r["key"] in chosen,
               **{k: (r["metrics"].get(definition) or {}).get(k) for k in ("value", "valid", "reason")}} for r in rows]
    return {"labels": labels, "points": points, "fits": fits, "limits": P.MULTI_LIMITS, "engine_version": f"{engine.ENGINE_VERSION}, {P.PROTOCOL_VERSION}"}
