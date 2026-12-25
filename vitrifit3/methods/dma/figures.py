"""E′, E″ and tan δ against temperature, and one result per material as bars. Only current results are drawn."""
from __future__ import annotations

from typing import Literal

from pydantic import Field, StrictBool, StrictStr

from vitrifit3.figures import Axes, Axis, Look, Style, axis_settings, trace

from . import compare, holds
from .samples import Dma, groups, rows_of, summary

UNITS = {"°C": "°C", "Pa": "MPa", "mol/m³": "mol/m³", "g/mol": "g/mol"}
CURVES = {"storage": ("storage_pa", "Pa", "Storage modulus"), "loss": ("loss_pa", "Pa", "Loss modulus"), "tan_delta": ("tan_delta", "1", "Tan δ")}


def _no_axes():
    return Axes(x=Axis(title=""), y=Axis(title=""))


class Figure(Style):
    plot: Literal["panels", "combined", "storage", "tan", "bars", "runs", "frequencies", "holds"] = "panels"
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
    run_quantity: Literal["storage", "loss", "tan_delta"] = "storage"
    hold_value: Literal["value", "retention_percent"] = "retention_percent"
    hold_time_unit: Literal["s", "min", "h"] = "min"
    run_axes: Axes = Field(default_factory=_no_axes)
    frequency_axes: Axes = Field(default_factory=_no_axes)
    hold_axes: Axes = Field(default_factory=_no_axes)
    runs: dict[StrictStr, Look] = Field(default_factory=dict)  # by "sample:segment"
    materials: dict[StrictStr, Look] = Field(default_factory=dict)
    holds: dict[StrictStr, Look] = Field(default_factory=dict)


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
    unit, names, values, group = means[0]["unit"], [], [], groups(a)
    for m in means:
        for s, r in a.included():
            if group.get(s.id) == m["material"]:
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


def _runs(a: Dma, fig: Figure):
    found, records, traces = compare.cycles(a), dict((s.id, (s, r)) for s, r in a.included()), []
    if not found["result"]:
        raise ValueError(found["reason"] or "Choose the runs to compare first")
    key, unit, name = CURVES[fig.run_quantity]
    notes = [f"{records[r['sample_id']][0].name if r['sample_id'] in records else 'A sample'} · Not drawn. {r['reason']}" for r in found["result"]["rows"] if not r["valid"]]
    for row in found["result"]["rows"]:
        look = fig.runs.get(f"{row['sample_id']}:{row['segment_index']}")
        if not row["valid"] or not look or not look.visible:
            continue
        s, record = records[row["sample_id"]]
        c, a_, b = record["curve"], row["segment"]["row_start"], row["segment"]["row_end"] + 1
        t = trace(fig, look, x=c["temperature_c"][a_:b], y=c[key][a_:b], rows=c["rows"][a_:b], label=look.label, role="data", plot="curve", pin={"title": s.name},
                  xUnit="°C", yUnit=unit, xQuantity="Temperature", yQuantity=name) | {"dash": "solid" if row["direction"] == "heating" else "dash"}
        traces.append(t | ({"markEvery": max(1, (b - a_) // 25)} if fig.markers else {"marker": "none"}))
    if not traces:
        raise ValueError("Show at least one run")
    if len({t["dash"] for t in traces}) > 1:
        notes.append("Solid lines: heating. Dashed lines: cooling.")
    axes = {"x": axis_settings(fig.run_axes.x, "°C", False), "y1": axis_settings(fig.run_axes.y, fig.modulus_unit if unit == "Pa" else "1", fig.log_modulus and unit == "Pa")}
    return [{"kind": "plot", "x_mode": "number", "axes": axes, "traces": traces}], notes


def _frequencies(a: Dma, fig: Figure):
    found, traces, notes = compare.frequencies(a), [], []
    about = {"role": "data", "plot": "curve", "xUnit": "K⁻¹", "yUnit": "1", "xQuantity": "1000 / T", "yQuantity": "ln(f / Hz)"}
    for f in found["fits"]:
        look, fit = fig.materials.get(f["material"]), f["fit"]
        if not look or not look.visible:
            continue
        name = look.label or "Samples"
        if not fit["valid"]:
            notes.append(f"{name} · No fit, not drawn. {fit['reason']}")
            continue
        half = (fit["ea_ci95_j_mol"][1] - fit["ea_ci95_j_mol"][0]) / 2000
        x, rows = [1000 * v for v in fit["x_inverse_k"]], list(range(1, fit["n"] + 1))
        traces.append(trace(fig, look, x=x, y=fit["y_ln_hz"], rows=rows, label=f"{name}, Ea = {fit['ea_kj_mol']:.4g} ± {half:.3g} kJ/mol", pin={"title": name}, **about))
        order = sorted(range(len(x)), key=x.__getitem__)
        traces.append(trace(fig, look, x=[x[i] for i in order], y=[fit["fitted_ln_hz"][i] for i in order], rows=rows, label=name + " fit", pin={"title": name}, **about)
                      | {"marker": "none", "dash": "solid", "inLegend": False})
        notes += [f"{name} · {w}" for w in f["warnings"]]
    if not traces:
        raise ValueError(notes[0] if notes else "Enter the frequency of the samples first")
    notes = [f"Temperatures are those of {a.frequency_fit.definition}. ± is the half width of the 95 % confidence interval of the regression.", *notes]
    return [{"kind": "plot", "x_mode": "number", "traces": traces,
             "axes": {"x": axis_settings(fig.frequency_axes.x, "K⁻¹", False), "y1": axis_settings(fig.frequency_axes.y, "1", False)}}], notes


def _holds(a: Dma, fig: Figure):
    traces, notes, kept, signals = [], [], fig.hold_value == "retention_percent", set()
    for h, record in holds.included(a):
        look, res = fig.holds.get(h.id), record["result"]
        if not look or not look.visible:
            continue
        points = [(p["time_s"], p[fig.hold_value], int(p["row_id"])) for p in res["series"] if p["time_s"] is not None and p[fig.hold_value] is not None]
        if not points:
            notes.append(f"{look.label} · Not drawn. {res['reference'].get('reason') or 'There are no values.'}")
            continue
        signals.add((res["signal_symbol"], res["signal_unit"]))
        x, y, rows = map(list, zip(*points))
        t = trace(fig, look, x=x, y=y, rows=rows, label=look.label, role="data", plot="curve", pin={"title": h.name}, xUnit="s",
                  yUnit="%" if kept else res["signal_unit"], xQuantity="Time", yQuantity="Retention" if kept else res["signal_symbol"]) | {"dash": "solid"}
        traces.append(t | ({"markEvery": max(1, len(x) // 25)} if fig.markers else {"marker": "none"}))
        notes.append(f"{look.label} · Measured temperature: {res['measured_temperature']['text']}.")
        if len(points) < len(res["series"]):
            notes.append(f"{look.label} · {len(res['series']) - len(points)} row(s) without a value are not drawn.")
    if not traces:
        raise ValueError("No current hold to draw. Choose the settings of at least one hold.")
    if len({u for _, u in signals}) > 1 and not kept:
        raise ValueError("The holds show different quantities. Choose the same signal for all of them, or draw the retention.")
    if kept:
        notes.insert(0, "100 % is the value at the reference time of each hold.")
        if len(signals) > 1:
            notes.insert(1, "The curves show different quantities: " + ", ".join(sorted(n for n, _ in signals)) + ".")
    unit = "%" if kept else fig.modulus_unit if next(iter(signals))[1] == "Pa" else "1"
    return [{"kind": "plot", "x_mode": "number", "traces": traces,
             "axes": {"x": axis_settings(fig.hold_axes.x, fig.hold_time_unit, False), "y1": axis_settings(fig.hold_axes.y, unit, False)}}], notes


def panels(a: Dma, fig: Figure) -> tuple[list[dict], list[str]]:
    own = {"runs": _runs, "frequencies": _frequencies, "holds": _holds}.get(fig.plot)
    if own:
        return own(a, fig)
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
