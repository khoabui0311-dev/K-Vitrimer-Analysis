"""E′, E″ and tan δ against temperature, and one result per material as bars. Only current results are drawn."""
from __future__ import annotations

from typing import Literal

from pydantic import StrictBool, StrictStr

from vitrifit3.figures import Axes, Look, Style, axis_settings, trace

from .samples import Dma, rows_of, summary

UNITS = {"°C": "°C", "Pa": "MPa", "mol/m³": "mol/m³", "g/mol": "g/mol"}


class Figure(Style):
    plot: Literal["panels", "combined", "storage", "tan", "bars"] = "panels"
    show_loss: StrictBool = False
    log_modulus: StrictBool = True
    modulus_unit: Literal["Pa", "kPa", "MPa", "GPa"] = "MPa"
    show_peaks: StrictBool = True  # marks each Tα and writes it in the legend
    markers: StrictBool = False
    bar: StrictStr = ""  # label of the result
    bar_color: StrictStr = "#0f5c63"
    bar_points: StrictBool = True
    modulus_axes: Axes
    tan_axes: Axes
    bar_axes: Axes
    samples: dict[StrictStr, Look]


def _shown(a: Dma, fig: Figure):
    found, notes = [], []
    done = dict((s.id, r) for s, r in a.included())
    for s in a.samples:
        look = fig.samples.get(s.id)
        if not look or not look.visible or not s.included:
            continue
        if s.id in done:
            found.append((s, look, done[s.id]))
        else:
            notes.append(f"{look.label} · No current result, not drawn.")
    if not found:
        raise ValueError("No current result to draw. Show at least one analysed sample.")
    for s, look, r in found:
        if len(r["segments"]) > 1:
            notes.append(f"{look.label} · {r['segment']['direction'].capitalize()} between {r['segment']['temperature_min_c']:g} and {r['segment']['temperature_max_c']:g} °C is shown.")
    return found, notes


def _lines(fig, found, key, name, dash="solid", axis="y1", legend=True, only=None):
    out = []
    for s, look, r in found:
        c, a, b = r["curve"], r["segment"]["row_start"], r["segment"]["row_end"] + 1
        t = trace(fig, look, x=c["temperature_c"][a:b], y=c[key][a:b], rows=c["rows"][a:b], label=only or look.label, role="data", plot="curve", pin={"title": s.name},
                  xUnit="°C", yUnit="1" if key == "tan_delta" else "Pa", xQuantity="Temperature", yQuantity=name) | {"dash": dash, "axis": axis, "inLegend": legend}
        out.append(t | ({"markEvery": max(1, (b - a) // 25)} if fig.markers else {"marker": "none"}))
    return out


def _peaks(fig, found, axis, alone):
    out = []
    for s, look, r in found if fig.show_peaks else ():
        for p in r["items"]:
            if p["quantity"] == "tan_delta_peak_temperature" and p["valid"]:
                text = f"{p['label']} = {p['value']:.1f} °C"
                out.append(trace(fig, look, x=[p["value"]], y=[p["peak_value"]], rows=[int(p["row_id"])], label=text if alone else f"{look.label}, {text}",
                                 role="data", plot="curve", pin={"title": s.name}, xUnit="°C", yUnit="1", xQuantity="Temperature", yQuantity="Tan δ")
                           | {"axis": axis, "marker": "diamond", "size": min(20, max(4, fig.marker_size * 1.4))})
    return out


def _bars(a: Dma, fig: Figure):
    means = [m for m in summary(a) if m["label"] == fig.bar and m["valid"]]
    if not means:
        raise ValueError("Choose a result that is measured on samples with a named material")
    unit, names, values = means[0]["unit"], [], []
    for m in means:
        for s, r in a.included():
            if s.material.strip() == m["material"]:
                for q in rows_of(s, r):
                    if q["label"] == fig.bar and q["valid"]:
                        names.append(m["material"])
                        values.append(q["value"])
    base = {"x": [], "y": values, "categories": names, "rows": list(range(1, len(values) + 1)), "role": "data", "pin": {"title": fig.bar},
            "xUnit": "1", "yUnit": unit, "xQuantity": "Material", "yQuantity": fig.bar}
    look = Look(color=fig.bar_color, label=fig.bar)
    traces = [trace(fig, look, **base, label=fig.bar, plot="bar", inLegend=False) | {"fill": "filled"}]
    if fig.bar_points:
        traces.append(trace(fig, Look(color="#16211f", label="Samples"), **base, label="Single samples", plot="curve", inLegend=False))
    notes = ["Bars show the mean of the valid samples of each material." + (" Points show single samples." if fig.bar_points else "")
             + (" Error bars are ± 1 sample standard deviation (n − 1)." if any(m["n"] > 1 for m in means) else ""),
             "; ".join(f"{m['material']}: n = {m['n']}" + (f" ({len(m['skipped'])} without a valid value)" if m["skipped"] else "") for m in means) + "."]
    axes = {"x": {**axis_settings(fig.bar_axes.x, "1", False), "rangeMode": "auto", "min": "", "max": ""},
            "y1": axis_settings(fig.bar_axes.y, UNITS.get(unit, unit), False)}
    return [{"kind": "plot", "x_mode": "category", "axes": axes, "traces": traces,
             "bars": {"arrangement": "grouped", "basis": "mean", "error": "sd", "width": .6, "gap": .2}}], notes


def panels(a: Dma, fig: Figure) -> tuple[list[dict], list[str]]:
    if fig.plot == "bars":
        return _bars(a, fig)
    found, notes = _shown(a, fig)
    alone = len(found) == 1
    x, modulus = axis_settings(fig.modulus_axes.x, "°C", False), axis_settings(fig.modulus_axes.y, fig.modulus_unit, fig.log_modulus)
    tan = axis_settings(fig.tan_axes.y, "1", False)
    combined = fig.plot == "combined"
    left = _lines(fig, found, "storage_pa", "Storage modulus", only="E′" if alone and (combined or fig.show_loss) else None)
    if fig.show_loss:
        left += _lines(fig, found, "loss_pa", "Loss modulus", "dot", legend=alone, only="E″" if alone else None)
    if any(r["loss_origin"] != "measured" for *_, r in found) and fig.show_loss and fig.plot != "tan":
        notes.append("E″ is calculated from tan δ × E′ where the file has no E″ column.")
    if combined:
        traces = left + _lines(fig, found, "tan_delta", "Tan δ", "dash", "y2", alone, "tan δ" if alone else None) + _peaks(fig, found, "y2", alone)
        if not alone:
            notes.append("Solid lines: E′. " + ("Dotted lines: E″. " if fig.show_loss else "") + "Dashed lines: tan δ.")
        return [{"kind": "plot", "x_mode": "number", "axes": {"x": x, "y1": modulus, "y2": tan}, "traces": traces}], notes
    if fig.show_loss and not alone and fig.plot != "tan":
        notes.append("Solid lines: E′. Dotted lines: E″.")
    out = []
    if fig.plot in ("panels", "storage"):
        out.append({"kind": "plot", "x_mode": "number", "axes": {"x": x, "y1": modulus}, "traces": left})
    if fig.plot in ("panels", "tan"):
        out.append({"kind": "plot", "x_mode": "number", "axes": {"x": axis_settings(fig.tan_axes.x, "°C", False), "y1": tan},
                    "traces": _lines(fig, found, "tan_delta", "Tan δ") + _peaks(fig, found, "y1", False)})
    return out, notes
