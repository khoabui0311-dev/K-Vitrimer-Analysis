"""Hand the plotted values of a studio figure to VitriFit's Figure Studio.

The coordinates are the stored trace values in their stored units (°C, Pa, strain as a fraction).
Nothing is fitted, averaged again, resampled or rounded here. Group statistics are the ones the
studio reports. Each curve carries its source identity and a digest of what was sent.
"""
from __future__ import annotations

import hashlib
import json
import re

from . import __version__, engine, tensile
from .figures import (FigureError, PALETTE, _color, _items, _measure_label, _segment_data, _t_item, _tensile_rows,
                      template_kind, validate_format)

MAX_POINTS = 100_000
MAX_TRACES = 80
DASH = {"-": "solid", "--": "dash", ":": "dot", "-.": "dashdot"}
STATISTIC = {  # quantity: (axis title, quantity name, stored unit)
    "young_modulus": ("<i>E</i>", "Young's modulus", "Pa"), "tensile_strength": ("<i>σ</i>_{max}", "Tensile strength", "Pa"),
    "stress_at_break": ("<i>σ</i>_{b}", "Stress at break", "Pa"), "strain_at_break": ("<i>ε</i>_{b}", "Strain at break", "fraction"),
    "toughness": ("Toughness", "Toughness", "J/m³"),
    "tan_delta_peak_temperature": ("<i>T</i>_{α}", "Tan δ peak temperature", "°C"),
    "crosslink_density": ("<i>ν</i>", "Crosslink density", "mol/m³")}


def _sha(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def coordinates_digest(trace):
    """Digest of the numbers, units, rows and statistics of a curve. Labels and styles are not part of it.

    Values are read as floats so that a pass through the browser (20.0 becomes 20) gives the same digest.
    """
    def numbers(values):
        return [None if v is None else float(v) + 0. for v in values]

    stats = trace.get("stats")
    return _sha({"x": numbers(trace["x"]), "y": numbers(trace["y"]), "rows": list(trace["rows"]),
                 **{k: trace[k] for k in ("xUnit", "yUnit", "xQuantity", "yQuantity", "role")},
                 "stats": None if not stats else [stats["n"], *numbers([stats["mean"], stats["sd"]])]})


def _rows(ids):
    return [int(re.search(r"(\d+)$", str(i)).group(1)) for i in ids]


def _axis(title, unit, *, scale="linear", limits=None, zero=False):
    lo, hi = limits or ("", "")
    return {"scale": scale, "rangeMode": "manual" if limits else "auto", "min": str(lo), "max": str(hi),
            "tickSpacing": "", "reverse": False, "title": title, "unit": unit, **({"fromZero": True} if zero else {})}


def _title(label):
    """Studio labels carry the unit in their text, for example "E′ ({unit})". The composer adds it itself."""
    return re.sub(r"\s*\((?:\{unit\}|°C|MPa|%)\)\s*$", "", label) or label


def _pin(sample, project, **more):
    trace, analysis = sample["trace"], sample.get("analysis") or {}
    source, calc = trace.get("source", {}), trace.get("calculation", {})
    pin = {"studio": "DMA & Tensile Studio", "app_version": __version__, "project": project,
           "title": sample["label"], "specimen": sample["sample_id"], "file": source.get("filename"),
           "source_sha256": source.get("original_sha256"), "dataset_sha256": trace.get("data_sha256"),
           "engine_version": analysis.get("engine_version"), "definition_id": trace.get("definition_id"),
           "stress_measure": calc.get("stress_measure"), "strain_measure": calc.get("strain_measure"),
           "analysis_revision_sha256": _sha(analysis["recipe"]) if analysis.get("recipe") else None, **more}
    return {k: v for k, v in pin.items() if v is not None}


def _curve(label, x, y, rows, units, quantities, pin, color, *, role="signal", axis="y1", dash="solid", marker="none",
           width=1., size=4., legend=True, stats=None):
    trace = {"x": [float(v) for v in x], "y": [float(v) for v in y], "rows": rows, "label": label, "axis": axis,
             "visible": True, "inLegend": legend, "role": role, "color": _hex(color), "dash": dash, "marker": marker,
             "width": width, "size": size, "xUnit": units[0], "yUnit": units[1],
             "xQuantity": quantities[0], "yQuantity": quantities[1], "pin": pin, **({"stats": stats} if stats else {})}
    pin["sent_sha256"] = coordinates_digest(trace)
    return trace


def _hex(color):
    return "#" + "".join(c * 2 for c in color[1:]) if len(color) == 4 else color


def _style(f):
    marked = f["marker_size_pt"] > 0
    return {"width": min(8., max(.1, f["line_width_pt"])), "size": min(20., max(1., f["marker_size_pt"] or 4.)),
            "marker": "circle" if marked else "none"}


def _plot(axes, traces, kind="Mechanical", **more):
    return {"kind": kind, "axes": axes, "traces": traces, **more}


def _dma(samples, f, project):
    t, style = f["template"], _style(f)
    log = f["y_scale"]
    temperature = _axis(_title(f["x_label"]), "°C", limits=f["x_limits"])
    tan = _axis(_title(f["y2_label"]), "1", limits=f["y2_limits"], zero=True)
    left, right = [], []
    if t in ("F1", "F3"):
        samples = samples[:1]
    for i, s in enumerate(samples):
        d = _segment_data(s)
        trace, seg = s["trace"], (s.get("analysis") or {}).get("segment")
        a, b = (seg["row_start"], seg["row_end"] + 1) if seg else (0, len(trace["row_ids"]))
        rows = _rows(trace["row_ids"][a:b])
        color = _color(f, s, i)
        direction = {"direction": seg["direction"]} if seg else {}
        one = t != "F2"
        tan_color = color if not one else PALETTE[2] if t == "F3" else PALETTE[1]
        lines = [("storage_pa", "E′", "Storage modulus", "Pa", left, color, "storage")]
        if t == "F3":
            lines.append(("loss_pa", "E″", "Loss modulus", "Pa", left,
                          PALETTE[1] if color == PALETTE[0] else PALETTE[0], "loss"))
        lines.append(("tan_delta", "tan δ", "Tan δ", "1", right, tan_color, "tan_delta"))
        for key, symbol, quantity, unit, target, c, ls in lines:
            target.append(_curve(symbol if one else s["label"], d["temperature_c"], d[key], rows, ("°C", unit),
                                 ("Temperature", quantity), _pin(s, project, column=key, **direction), c,
                                 axis="y2" if one and key == "tan_delta" else "y1",
                                 dash=DASH.get(f["line_styles"].get(ls, "-"), "solid") if one else "solid", **style))
        if f["annotate_t_alpha"]:
            for it in _items(s, "tan_delta_peak_temperature"):
                name = f"{it.get('label', 'Tα')} = {it['value']:.1f} °C"
                right.append(_curve(name if one else s["label"] + " · " + name, [it["value"]], [it["peak_value"]],
                                    _rows([it["row_id"]]), ("°C", "1"), ("Temperature", "Tan δ"),
                                    _pin(s, project, column="tan_delta", quantity=it["quantity"],
                                         result_definition=it["definition_id"], **direction), tan_color,
                                    role="marker", axis="y2" if one else "y1", dash="none", marker="diamond",
                                    size=max(4., style["size"]), legend=one))
    modulus = _axis(_title(f["y_loss_label"] if t == "F3" else f["y_label"]), f["modulus_unit"], scale=log,
                    limits=f["y_limits"])
    if t == "F2":
        return [_plot({"x": temperature, "y1": modulus}, left), _plot({"x": {**temperature}, "y1": tan}, right)]
    return [_plot({"x": temperature, "y1": modulus, "y2": tan}, left + right)]


def _tensile(samples, f, project):
    style, traces = _style(f), []
    measure = {q: _title(_measure_label(f, samples, k, q)) for k, q in (("x_label", "strain"), ("y_label", "stress"))}
    for i, s in enumerate(samples):
        trace = s["trace"]
        color = _color(f, {"sample_id": s.get("color_key", s["sample_id"])}, i)
        calc = trace.get("calculation") or {}
        names = tuple(f"{calc.get(q + '_measure', 'engineering').capitalize()} {q}" for q in ("strain", "stress"))
        a, b = _tensile_rows(s, f)
        units = ("fraction", "Pa")
        cut = {"rows_after_break_not_sent": len(trace["row_ids"]) - b} if b < len(trace["row_ids"]) else {}
        material = {"material": s["color_key"]} if "color_key" in s else {}
        traces.append(_curve(s["label"], trace["strain"][a:b], trace["stress_pa"][a:b], _rows(trace["row_ids"][a:b]),
                             units, names, _pin(s, project, **cut, **material), color, **style))
        broken, at = _t_item(s, "strain_at_break"), _t_item(s, "stress_at_break")
        if f["annotate_break"] and broken and at:
            traces.append(_curve(s["label"] + " · break", [broken["value"]], [at["value"]], _rows([broken["row_id"]]),
                                 units, names, _pin(s, project, quantity="break",
                                                    result_definition=broken["definition_id"], **material),
                                 color, role="marker", dash="none", marker="cross", width=style["width"],
                                 size=max(5., f["font_pt"] * .8), legend=False))
        fit = _t_item(s, "young_modulus")
        if f["show_modulus_fit"] and fit:
            ends = [fit["window"]["strain_low"], fit["window"]["strain_high"]]
            traces.append(_curve(s["label"] + " · E fit", ends, [fit["value"] * e + fit["intercept_pa"] for e in ends],
                                 [], units, names, _pin(s, project, quantity="young_modulus",
                                                        result_definition=fit["definition_id"], **material),
                                 "#333333", role="fit", dash="dash", width=max(.1, style["width"] * .8), legend=False))
    axes = {"x": _axis(measure["strain"], f["strain_unit"] if f["strain_unit"] == "%" else "fraction",
                       limits=f["x_limits"], zero=True),
            "y1": _axis(measure["stress"], f["modulus_unit"], limits=f["y_limits"], zero=True)}
    return [_plot(axes, traces)]


def _choose(sample, quantity, f):
    """The result the studio plots for a specimen in its summary figures."""
    if quantity == "tan_delta_peak_temperature":
        peaks = _items(sample, quantity)
        if f["summary_peak_label"]:
            peaks = [p for p in peaks if p.get("label") == f["summary_peak_label"]]
        return max(peaks, key=lambda p: p["peak_value"], default=None)
    if quantity == "crosslink_density":
        return next(iter(_items(sample, quantity)), None)
    return _t_item(sample, quantity)


def _statistics(samples, groups, quantity, f, project, bars):
    title, name, unit = STATISTIC[quantity]
    by_id = {s["sample_id"]: s for s in samples}
    found = {sid: _choose(s, quantity, f) for sid, s in by_id.items()}
    traces, position = [], 0
    members = {m for g in groups or [] for m in g["members"]}

    def reference(sid):
        s = by_id[sid]
        return {k: v for k, v in _pin(s, project).items()
                if k in ("title", "specimen", "file", "source_sha256", "dataset_sha256", "analysis_revision_sha256",
                         "engine_version", "stress_measure", "strain_measure")}

    for i, g in enumerate(groups or []):
        used = [m for m in g["members"] if m in by_id]
        result = engine.replicate_summary([(m, found[m]) for m in used])
        if not result["valid"]:
            continue
        position += 1
        ids = result["samples"]
        pin = {"studio": "DMA & Tensile Studio", "app_version": __version__, "project": project, "title": g["name"],
               "quantity": quantity, "statistics_definition": result["definition_id"],
               "result_definition": found[ids[0]]["definition_id"], "members": [reference(m) for m in ids],
               "skipped": [reference(m) for m in result["skipped"]]}
        pin["group_sha256"] = _sha([m.get("dataset_sha256") for m in pin["members"]])
        traces.append(_curve(g["name"], [position] * len(ids), [found[m]["value"] for m in ids], [], ("1", unit),
                             ("Category", name), pin,
                             _color(f, {"sample_id": g["name"]}, i) if bars else PALETTE[i % len(PALETTE)],
                             role="group", dash="none", marker="circle", width=max(.1, f["line_width_pt"]),
                             size=max(1., (f["font_pt"] * (1.6 if bars else 2)) ** .5),
                             stats={"n": result["n"], "mean": result["mean"], "sd": result["sd"]}))
    if not bars:
        for s in samples:
            it = found[s["sample_id"]]
            if s["sample_id"] in members or not it:
                continue
            position += 1
            traces.append(_curve(s["label"], [position], [it["value"]], _rows([it["row_id"]]) if it.get("row_id") else [],
                                 ("1", unit), ("Category", name),
                                 _pin(s, project, quantity=quantity, result_definition=it["definition_id"]),
                                 _color(f, {"sample_id": s["sample_id"]}, position - 1), role="specimen", dash="none",
                                 marker="circle", size=max(1., (f["font_pt"] * 3) ** .5)))
    if not traces:
        return None
    shown = {"Pa": f["modulus_unit"], "fraction": "%" if f["strain_unit"] == "%" else "fraction", "J/m³": "MJ/m³"}
    zero = quantity not in ("tan_delta_peak_temperature", "crosslink_density")
    return _plot({"x": _axis("", "1"), "y1": _axis(title, shown.get(unit, unit), zero=zero)}, traces, "Statistics",
                 statistics={"display": "bar" if bars else "points", "points": bool(f["bar_points"]) if bars else True})


def build(samples, fmt, groups, project):
    """Frozen panels of the figure as drawn: {name, panels, notes}."""
    f = validate_format(fmt)
    t = f["template"]
    if not samples:
        raise FigureError("Select at least one sample")
    notes = []
    if template_kind(t) == "dma" and t != "F4":
        panels = _dma(samples, f, project)
        if f["annotate_onset"]:
            notes.append("The E′ onset line was not sent. Add a vertical line in Figure Studio if you need it.")
    elif t in ("T1", "T3"):
        panels = _tensile(samples, f, project)
    else:
        shown = groups if t == "T4" or f["summary_show_groups"] else None
        quantities = {"T4": [f["bar_property"]], "F4": ["tan_delta_peak_temperature", "crosslink_density"],
                      "T2": ["young_modulus", "tensile_strength", "strain_at_break", "toughness"]}[t]
        plots = {q: _statistics(samples, shown, q, f, project, t == "T4") for q in quantities}
        panels = [p for p in plots.values() if p]
        notes += [f"No valid values for {STATISTIC[q][1].lower()}. That panel was not sent."
                  for q, p in plots.items() if not p]
        if not panels:
            raise FigureError("There are no valid values to send")
    for panel in panels:
        if len(panel["traces"]) > MAX_TRACES:
            raise FigureError(f"Figure Studio takes up to {MAX_TRACES} curves and markers in a panel. Select fewer samples")
    if sum(len(c["x"]) for p in panels for c in p["traces"]) > MAX_POINTS:
        raise FigureError(f"Figure Studio takes up to {MAX_POINTS:,} points. Select fewer samples")
    engine_version = tensile.TENSILE_ENGINE_VERSION if template_kind(t) == "tensile" else engine.ENGINE_VERSION
    name = {"F1": "DMA", "F2": "DMA comparison", "F3": "DMA", "F4": "DMA summary", "T1": "Stress–strain curves",
            "T2": "Tensile summary", "T3": "Tensile materials", "T4": "Tensile statistics"}[t]
    if t in ("F1", "F3"):
        name += " · " + samples[0]["label"]
    return {"name": name, "panels": panels, "notes": notes, "engine_version": engine_version}
