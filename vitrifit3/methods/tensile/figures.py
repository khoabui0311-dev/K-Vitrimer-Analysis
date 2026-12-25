"""Stress against strain up to the break, and one result per material as bars. Only current results are drawn."""
from __future__ import annotations

from typing import Literal

from pydantic import Field, StrictBool, StrictStr

from vitrifit3.figures import Axes, Look, Style, axis_settings, trace

from . import cyclic
from .specimens import Tensile, basis_of, representatives, rows_of, summary

BAR_UNITS = {"1": "%", "J/m³": "MJ/m³"}


class Figure(Style):
    plot: Literal["curves", "representative", "bars", "cyclic"] = "curves"
    stress_unit: Literal["Pa", "kPa", "MPa", "GPa"] = "MPa"
    show_break: StrictBool = True
    markers: StrictBool = False
    bar: StrictStr = ""  # label of the result
    bar_color: StrictStr = "#0f5c63"
    bar_points: StrictBool = True
    curve_axes: Axes
    bar_axes: Axes
    specimens: dict[StrictStr, Look]
    cyclic: dict[StrictStr, Look] = Field(default_factory=dict)
    only_cycle: int | None = Field(default=None, ge=1)  # one cycle of every specimen, or the whole curves


def _curves(a: Tensile, fig: Figure):
    found, notes, done = [], [], dict((s.id, r) for s, r in a.included())
    for s in a.specimens:
        look = fig.specimens.get(s.id)
        if not look or not look.visible or not s.included:
            continue
        part = basis_of(a, done[s.id]) if s.id in done else None
        if part:
            found.append((s, look, part))
        else:
            notes.append(f"{look.label} · No {'corrected' if s.id in done else 'current'} result, not drawn.")
    if fig.plot == "representative":
        drawn, chosen = [], {r["used"]: r for r in representatives(a) if r["used"]}
        for s, look, part in found:
            if s.id in chosen:
                r = chosen[s.id]
                drawn.append((s, look.model_copy(update={"label": r["material"]}), part))
                notes.append(f"{r['material']} · Representative specimen: {s.name}, "
                             + ("chosen by the researcher." if r["chosen"] else "the nearest to the means of εb, σmax and E."))
        found = drawn
        if not found:
            raise ValueError("No material has a representative specimen. Name the materials, then set the E window and the break of their specimens, "
                             "or choose a specimen yourself.")
    if not found:
        raise ValueError("No current result to draw. Show at least one analysed specimen.")
    traces = []
    for s, look, part in found:
        c, last = part["curve"], next((i["row_index"] for i in part["items"] if i["quantity"] == "strain_at_break" and i["valid"]), None)
        end = len(c["rows"]) if last is None else last + 1
        if last is None:
            notes.append(f"{look.label} · No break point is marked, so all rows are drawn.")
        about = {"role": "data", "plot": "curve", "pin": {"title": s.name}, "xUnit": "1", "yUnit": "Pa", "xQuantity": "Strain", "yQuantity": "Stress"}
        t = trace(fig, look, x=c["strain"][:end], y=c["stress_pa"][:end], rows=c["rows"][:end], label=look.label, **about) | {"dash": "solid"}
        traces.append(t | ({"markEvery": max(1, end // 25)} if fig.markers else {"marker": "none"}))
        if fig.show_break and last is not None:
            traces.append(trace(fig, look, x=[c["strain"][last]], y=[c["stress_pa"][last]], rows=[c["rows"][last]], label=f"{look.label}, break", **about)
                          | {"marker": "cross", "fill": "filled", "inLegend": False})
    if fig.show_break and any(t["marker"] == "cross" and len(t["x"]) == 1 for t in traces):
        notes.append("Crosses mark the break point.")
    for kind, name, true, plain in (("stress", "Stress", "true stress σ(1 + ε) at constant volume", "engineering stress, force / initial cross-section"),
                                    ("strain", "Strain", "true strain ln(1 + ε)", "engineering strain, change of length / initial length")):
        notes.append(f"{name} is the {true}." if getattr(a.measures, kind) == "true" else f"{name} is {plain}.")
    if a.basis == "corrected":
        notes.append("Corrected curves are drawn.")
    axes = {"x": axis_settings(fig.curve_axes.x, "%", False), "y1": axis_settings(fig.curve_axes.y, fig.stress_unit, False)}
    return [{"kind": "plot", "x_mode": "number", "axes": axes, "traces": traces}], notes


def _bars(a: Tensile, fig: Figure):
    means = [m for m in summary(a) if m["label"] == fig.bar and m["valid"]]
    if not means:
        raise ValueError("Choose a result that is measured on specimens with a named material")
    twice = next((m["material"] for m in means if sum(x["material"] == m["material"] for x in means) > 1), None)
    if twice:
        raise ValueError(f"{fig.bar} of {twice} was measured with different settings, so there is no one mean. Use the same settings for its specimens.")
    names, values = [], []
    for m in means:
        used = set(m["samples"])
        for s, r in a.included():
            if s.material.strip() == m["material"] and s.name in used:
                names += [m["material"] for q in rows_of(a, s, r) if q["label"] == fig.bar and q["valid"]]
                values += [q["value"] for q in rows_of(a, s, r) if q["label"] == fig.bar and q["valid"]]
    unit = means[0]["unit"]
    base = {"x": [], "y": values, "categories": names, "rows": list(range(1, len(values) + 1)), "role": "data", "pin": {"title": fig.bar},
            "xUnit": "1", "yUnit": unit, "xQuantity": "Material", "yQuantity": fig.bar}
    traces = [trace(fig, Look(color=fig.bar_color, label=fig.bar), **base, label=fig.bar, plot="bar", inLegend=False) | {"fill": "filled"}]
    if fig.bar_points:
        traces.append(trace(fig, Look(color="#16211f", label="Specimens"), **base, label="Single specimens", plot="curve", inLegend=False))
    notes = ["Bars show the mean of the valid specimens of each material." + (" Points show single specimens." if fig.bar_points else "")
             + (" Error bars are ± 1 sample standard deviation (n − 1)." if any(m["n"] > 1 for m in means) else ""),
             "; ".join(f"{m['material']}: n = {m['n']}" + (f" ({len(m['skipped'])} without a valid value)" if m["skipped"] else "") for m in means) + "."]
    if len({m["parameters"] for m in means}) > 1:
        notes.append("The materials were measured with different settings: " + "; ".join(f"{m['material']}: {m['parameters'] or 'none'}" for m in means) + ".")
    axes = {"x": {**axis_settings(fig.bar_axes.x, "1", False), "rangeMode": "auto", "min": "", "max": ""},
            "y1": axis_settings(fig.bar_axes.y, fig.stress_unit if unit == "Pa" else BAR_UNITS.get(unit, unit), False)}
    return [{"kind": "plot", "x_mode": "category", "axes": axes, "traces": traces,
             "bars": {"arrangement": "grouped", "basis": "mean", "error": "sd", "width": .6, "gap": .2}}], notes


def _cyclic(a: Tensile, fig: Figure):
    traces, notes = [], []
    for s, r in cyclic.included(a):
        look, an = fig.cyclic.get(s.id), r["analysis"]
        if not look or not look.visible:
            continue
        curve, first, end = r["curve"][an["basis"]], 0, len(r["curve"]["rows"])
        if fig.only_cycle:
            c = next((c for c in an["cycles"] or [] if c["cycle"] == fig.only_cycle), None)
            if c is None:
                notes.append(f"{look.label} · No confirmed cycle {fig.only_cycle}, not drawn.")
                continue
            first, end = c["start_row"], (c["peak_row"] if c["end_row"] is None else c["end_row"]) + 1
        t = trace(fig, look, x=curve["strain"][first:end], y=curve["stress_pa"][first:end], rows=r["curve"]["rows"][first:end], label=look.label, role="data", plot="curve",
                  pin={"title": s.name}, xUnit="1", yUnit="Pa", xQuantity="Strain", yQuantity="Stress") | {"dash": "solid"}
        traces.append(t | ({"markEvery": max(1, (end - first) // 25)} if fig.markers else {"marker": "none"}))
        if an["basis"] == "corrected":
            notes.append(f"{look.label} · The corrected curve is drawn.")
    if not traces:
        raise ValueError(notes[0] if notes else "No current cyclic test to draw. Show at least one.")
    if fig.only_cycle:
        notes.insert(0, f"Cycle {fig.only_cycle} is drawn.")
    notes.append("Stress is engineering stress, force / initial cross-section. Strain is engineering strain, change of length / initial length.")
    axes = {"x": axis_settings(fig.curve_axes.x, "%", False), "y1": axis_settings(fig.curve_axes.y, fig.stress_unit, False)}
    return [{"kind": "plot", "x_mode": "number", "axes": axes, "traces": traces}], notes


def panels(a: Tensile, fig: Figure) -> tuple[list[dict], list[str]]:
    if fig.plot == "cyclic":
        return _cyclic(a, fig)
    return _bars(a, fig) if fig.plot == "bars" else _curves(a, fig)
