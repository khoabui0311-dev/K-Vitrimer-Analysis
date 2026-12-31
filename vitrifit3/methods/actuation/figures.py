"""Contraction or length against temperature, one value per cycle, work density, and thermal stability.

The settings change the look and choose what is drawn. Contraction is calculated by the 2.1 function; nothing is smoothed.
"""
from __future__ import annotations

from typing import Literal

from pydantic import StrictBool, StrictStr

from vitrifit2.actuation_comparison import contraction_pct
from vitrifit3.common import UNCONFIRMED, source_of
from vitrifit3.figures import Axes, Axis, Look, Style, axis_settings, trace
from vitrifit3.thermal import thinned

from . import cycles
from .blocking import DEFINITION, measured
from .stability import Actuation, request as stability_request

HOURS = {"s": 1 / 3600, "min": 1 / 60, "h": 1}
CONTRACTION = "Contraction is 100 × (cold length − length) / cold length, with the cold length at the start of the same cycle."
CYCLE = {
    "cold_reference_contraction_pct": ("Contraction", CONTRACTION),
    "hot_reference_amplitude_pct": ("Actuation strain, hot length", "The length change is divided by the hot length."),
    "retention_pct": ("Contraction kept", "The contraction of each cycle is divided by that of the first cycle in use."),
    "cold_end_drift_pct": ("Length change after the cycle", "The change of the cold length from the start to the end of a cycle, divided by its start.")}
STABILITY = {
    "retention_pct": ("Contraction kept", "The contraction is divided by that of the reference cycle."),
    "cold_reference_contraction_pct": ("Contraction", CONTRACTION),
    "cold_start_length_change_pct": ("Change of the cold length", "The cold length is compared with that of the reference cycle.")}


class Figure(Style):
    plot: Literal["raw", "raw_force", "curves", "cycles", "both", "work", "blocking", "stability"] = "curves"
    curve_value: Literal["contraction", "length"] = "contraction"
    show_points: StrictBool = False
    cycle_value: Literal["cold_reference_contraction_pct", "hot_reference_amplitude_pct", "retention_pct", "cold_end_drift_pct"] = "cold_reference_contraction_pct"
    stability_value: Literal["retention_pct", "cold_reference_contraction_pct", "cold_start_length_change_pct"] = "retention_pct"
    blocking_value: Literal["stress", "force"] = "stress"
    time_unit: Literal["s", "min", "h"] = "h"
    raw_axes: Axes = Axes(x=Axis(title="Time"), y=Axis(title="Length"))
    raw_temperature_axis: Axis = Axis(title="Temperature")
    raw_force_axes: Axes = Axes(x=Axis(title="Temperature"), y=Axis(title="Force"))
    curve_axes: Axes
    cycle_axes: Axes
    work_axes: Axes
    blocking_axes: Axes
    stability_axes: Axes
    curves: dict[StrictStr, Look]  # "<measurement>:<cycle number>"
    series: dict[StrictStr, Look]  # measurement or blocking force run


def _shown(a, fig, notes):
    """(measurement, its look, its current result) of everything that is switched on."""
    results = a.current()
    for m in a.measurements:
        look = fig.series.get(m.id)
        if look and look.visible:
            if m.id in results:
                yield m, look, results[m.id]
            else:
                notes.append(f"{look.label} · No current result, not drawn.")


def _pin(m, result):
    return {"title": m.name, "workbook_id": m.id, "source_sha256": m.pick.source, "result_digest": result["digest"]}


def curve_panel(a: Actuation, fig: Figure):
    results, traces, notes = a.current(), [], []
    strain = fig.curve_value == "contraction"
    unit = {"xUnit": "°C", "yUnit": "%" if strain else "mm", "xQuantity": "Temperature", "yQuantity": "Contraction" if strain else "Length",
            "role": "data", "plot": "curve"}
    for m in a.measurements:
        r = results.get(m.id)
        for c in (r["cycles"] if r else []):
            look = fig.curves.get(f"{m.id}:{c['number']}")
            if not look or not look.visible or not c["included"]:
                continue
            p, cold = r["points"], c["cold_start"]["length_mm"]
            # The hot end belongs to both parts, as in the 2.1 comparison.
            for part, first, last in (("heating", c["start"], c["hot"]), ("cooling", c["hot"], c["end"])):
                length = p["length_mm"][first - 1:last]
                line = trace(fig, look, x=p["temperature_c"][first - 1:last], y=[contraction_pct(cold, v) for v in length] if strain else length,
                             # File rows repeat from sheet to sheet, so the place in the trace names the point there.
                             rows=list(range(first, last + 1)) if p["sheets"] else p["rows"][first - 1:last],
                             label=look.label if part == "heating" else f"{look.label} {part}", pin=_pin(m, r), **unit)
                traces.append(line | {"dash": "solid" if part == "heating" else "dash", "inLegend": part == "heating",
                                      "marker": line["marker"] if fig.show_points else "none"})
    if not traces:
        raise ValueError("Show at least one cycle that is in use")
    notes.append("Solid lines run from the cold start to the hot end of a cycle, dashed lines from there to the cold end.")
    if strain:
        notes.append(CONTRACTION)
    return {"kind": "plot", "x_mode": "number", "traces": traces,
            "axes": {"x": axis_settings(fig.curve_axes.x, "°C", False), "y1": axis_settings(fig.curve_axes.y, unit["yUnit"], False)}}, notes


def _series(fig, look, x, y, label=None, **more):
    return trace(fig, look, x=x, y=y, label=label or look.label, role="data", plot="curve", **more) | {"dash": "solid"}


def _panel(fig, axes, x_unit, y_unit, traces, notes):
    if not traces:
        raise ValueError("Show at least one measurement with a current result")
    return {"kind": "plot", "x_mode": "number", "traces": traces,
            "axes": {"x": axis_settings(axes.x, x_unit, False), "y1": axis_settings(axes.y, y_unit, False)}}, notes


def cycle_panel(a: Actuation, fig: Figure):
    traces, notes, (quantity, meaning) = [], [], CYCLE[fig.cycle_value]
    for m, look, r in _shown(a, fig, notes):
        used = [c for c in r["cycles"] if c["included"]]
        if any(c[fig.cycle_value] is None for c in used):
            notes.append(f"{look.label} · The first cycle in use does not contract, so there is nothing to compare with. Not drawn.")
            continue
        left = [str(c["number"]) for c in r["cycles"] if not c["included"]]
        if left:
            notes.append(f"{look.label} · Left out: cycle {', '.join(left)}.")
        traces.append(_series(fig, look, [c["number"] for c in used], [c[fig.cycle_value] for c in used], rows=[c["number"] for c in used],
                              pin=_pin(m, r), xUnit="1", yUnit="%", xQuantity="Cycle", yQuantity=quantity))
    return _panel(fig, fig.cycle_axes, "1", "%", traces, notes + [meaning])


def work_panel(a: Actuation, fig: Figure):
    traces, notes = [], []
    for m, look, r in _shown(a, fig, notes):
        used = [c for c in r["cycles"] if c["work"]["heating_density_kj_m3"] is not None]
        if not used:
            notes.append(f"{look.label} · No confirmed load, not drawn.")
            continue
        used.sort(key=lambda c: c["work"]["stress_mpa"])
        traces.append(_series(fig, look, [c["work"]["stress_mpa"] for c in used], [c["work"]["heating_density_kj_m3"] for c in used],
                              rows=[c["number"] for c in used], pin=_pin(m, r), xUnit="MPa", yUnit="kJ/m³", xQuantity="Nominal stress",
                              yQuantity="Work density"))
    if not traces:
        raise ValueError("Enter and confirm the load of the cycles first")
    return _panel(fig, fig.work_axes, "MPa", "kJ/m³", traces, notes + [
        "Work density on heating is the nominal stress × the contraction, for a constant load. Stress and volume refer to the cold start of each cycle."])


def blocking_panel(a: Actuation, fig: Figure):
    """The measured force above its first point, or that rise per initial cross-section, against temperature."""
    traces, notes, results = [], [], a.current_blocking()
    stress = fig.blocking_value == "stress"
    for b in a.blocking:
        look, r = fig.series.get(b.id), results.get(b.id)
        if not look or not look.visible:
            continue
        if not r:
            notes.append(f"{look.label} · No current result, not drawn.")
            continue
        p, start = r["points"], r["start"]["force_n"]
        line = trace(fig, look, x=p["temperature_c"], y=[(f - start) / (r["area_mm2"] if stress else 1) for f in p["force_n"]], rows=p["rows"],
                     label=look.label, role="data", plot="curve", xUnit="°C", yUnit="MPa" if stress else "N", xQuantity="Temperature",
                     yQuantity="Stress rise" if stress else "Force rise", pin=_pin(b, r))
        traces.append(line | {"dash": "solid", "marker": line["marker"] if fig.show_points else "none"})
    return _panel(fig, fig.blocking_axes, "°C", "MPa" if stress else "N", traces, notes + [DEFINITION])


def stability_panel(a: Actuation, fig: Figure):
    s = a.stability
    if not s or s["request"] != stability_request(a):
        raise ValueError("Calculate the thermal stability first")
    quantity, meaning = STABILITY[fig.stability_value]
    used = [e for e in s["entries"] if e["included"] and e[fig.stability_value] is not None]
    if not used:
        raise ValueError("The reference cycle does not contract, so there is nothing to compare with")
    first = next(m for m in a.measurements if m.id == s["entries"][0]["measurement"])
    look = fig.series[first.id]
    trace_ = _series(fig, look, [e["cumulative_hold_h"] / HOURS[fig.time_unit] for e in used], [e[fig.stability_value] for e in used],
                     label=s["specimen"], rows=[e["position"] for e in used], pin=_pin(first, a.results[first.id]),
                     xUnit=fig.time_unit, yUnit="%", xQuantity="Time", yQuantity=quantity)
    left = [f"cycle {e['source_cycle_number']}" for e in s["entries"] if not e["included"]]
    return _panel(fig, fig.stability_axes, fig.time_unit, "%", [trace_], [
        meaning, "The time is the total dwell at high temperature before each cycle, from the protocol.",
        *([f"Left out: {', '.join(left)}."] if left else [])])


def _measured(runs, fig, sources, read):
    """(run, its look, its measured points, notes) of every run that is switched on. A run that cannot be read is named."""
    found, notes = [], []
    for m in runs:
        look = fig.series.get(m.id)
        if not look or not look.visible:
            continue
        try:
            found.append((m, look, read(source_of(sources, m.pick.source, m.name), m.pick)))
        except ValueError as exc:
            notes.append(f"{look.label} · Not drawn. {exc}")
            continue
        if not m.confirmed:
            notes.append(f"{look.label} · {UNCONFIRMED}")
    if not found:
        raise ValueError(notes[0] if notes else "Show at least one run")
    return found, notes


def _drawn(fig, look, m, x, y, rows, label, **more):
    """A measured run as a line. Of a long one the lowest and highest values of each stretch are drawn."""
    x, y, rows = thinned(x, y, rows)
    line = trace(fig, look, x=x, y=y, rows=rows, label=label, role="data", plot="curve", pin={"title": m.name, "workbook_id": m.id, "source_sha256": m.pick.source})
    return line | {"dash": "solid", "marker": line["marker"] if fig.show_points else "none", **more}


def raw_panel(a: Actuation, fig: Figure, sources: dict):
    """Length and temperature against time as measured. No cycle is needed."""
    found, notes = _measured(a.measurements, fig, sources, cycles.points)
    traces = []
    for m, look, p in found:
        places = list(range(1, len(p["rows"]) + 1)) if p["sheets"] else p["rows"]  # file rows repeat from sheet to sheet
        traces.append(_drawn(fig, look, m, p["time_s"], p["length_mm"], places, look.label, xUnit="s", yUnit="mm", xQuantity="Time", yQuantity="Length"))
        traces.append(_drawn(fig, look, m, p["time_s"], p["temperature_c"], places, f"{look.label}, temperature", axis="y2", dash="dot", marker="none", inLegend=False,
                             xUnit="s", yUnit="°C", xQuantity="Time", yQuantity="Temperature"))
    axes = {"x": axis_settings(fig.raw_axes.x, "min", False), "y1": axis_settings(fig.raw_axes.y, "mm", False), "y2": axis_settings(fig.raw_temperature_axis, "°C", False)}
    return [{"kind": "plot", "x_mode": "number", "traces": traces, "axes": axes}], [*notes, "Solid lines are the measured length, dotted lines the measured temperature."]


def raw_force_panel(a: Actuation, fig: Figure, sources: dict):
    """Force against temperature as measured, with nothing subtracted."""
    found, notes = _measured(a.blocking, fig, sources, measured)
    traces = [_drawn(fig, look, b, p["temperature_c"], p["force_n"], p["rows"], look.label, xUnit="°C", yUnit="N", xQuantity="Temperature", yQuantity="Force") for b, look, p in found]
    return [{"kind": "plot", "x_mode": "number", "traces": traces, "axes": {"x": axis_settings(fig.raw_force_axes.x, "°C", False),
             "y1": axis_settings(fig.raw_force_axes.y, "N", False)}}], [*notes, "The force is shown as measured. Nothing is subtracted."]


PANELS = {"curves": [curve_panel], "cycles": [cycle_panel], "both": [curve_panel, cycle_panel], "work": [work_panel], "blocking": [blocking_panel],
          "stability": [stability_panel]}


def panels(a: Actuation, fig: Figure) -> tuple[list[dict], list[str]]:
    """(plot snapshots, notes that the reader of the figure needs)."""
    built = [make(a, fig) for make in PANELS[fig.plot]]
    return [b[0] for b in built], list(dict.fromkeys(n for b in built for n in b[1]))
