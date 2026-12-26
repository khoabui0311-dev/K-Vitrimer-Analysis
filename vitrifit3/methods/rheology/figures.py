"""Sweep curves from the current results. The settings change the look, the units shown and the scales, never a result."""
from __future__ import annotations

from typing import Literal

from pydantic import StrictBool, StrictStr

from vitrifit2.rheology_snapshot import _SIGNALS, _X, _coordinates
from vitrifit3.figures import Axes, Axis, Look, Style, axis_settings, trace

from .sweeps import Rheology

STORAGE, LOSS, TAN = "storage_modulus_pa", "loss_modulus_pa", "tan_delta"
PLOTS = {"moduli": (STORAGE, LOSS), "moduli_tan": (STORAGE, LOSS, TAN), "complex": ("complex_modulus_pa",), "tan": (TAN,),
         "viscosity": ("complex_viscosity_pa_s",)}
SYMBOLS = {STORAGE: "G′", LOSS: "G″", TAN: "tan δ", "complex_modulus_pa": "|G*|", "complex_viscosity_pa_s": "|η*|"}
DASH = {LOSS: "dash", TAN: "dot"}


class Figure(Style):
    plot: Literal["moduli", "moduli_tan", "complex", "tan", "viscosity"] = "moduli"
    sweep: Literal["frequency", "strain", "stress"] = "frequency"
    x_unit: Literal["rad/s", "Hz", "%", "fraction", "Pa", "kPa", "MPa"] = "rad/s"
    modulus_unit: Literal["Pa", "kPa", "MPa"] = "Pa"
    viscosity_unit: Literal["mPa·s", "Pa·s", "kPa·s"] = "Pa·s"
    log_x: StrictBool = True
    log_y: StrictBool = True
    log_tan: StrictBool = False
    lines: StrictBool = True
    axes: Axes
    tan_axis: Axis
    sweeps: dict[StrictStr, Look]


def _crossover_note(label, result):
    found = result["crossovers"]
    if not found:
        return f"{label} · No crossover of G′ and G″ in the measured range."
    return f"{label} · G′ = G″ at " + ", ".join(f"{c['angular_frequency_rad_s']:.4g} rad/s ({'measured' if c['kind'] == 'observed' else c['kind']})" for c in found) + "."


def panels(a: Rheology, fig: Figure) -> tuple[list[dict], list[str]]:
    """(plot snapshots, notes that the reader of the figure needs)."""
    if fig.plot == "viscosity" and fig.sweep != "frequency":
        raise ValueError("The complex viscosity needs a frequency sweep")
    now, signals, traces, notes = a.current(), PLOTS[fig.plot], [], []
    for s in a.sweeps:
        look = fig.sweeps.get(s.id)
        if s.kind != fig.sweep or not look or not look.visible:
            continue
        if s.id not in now:
            notes.append(f"{look.label} · No current result, not drawn.")
            continue
        record, first = now[s.id], s.pick.first_row - 1
        r = record["results"]
        for signal in signals:
            rows, x, y = _coordinates(r, signal)
            quantity, unit = _SIGNALS[signal]
            right = fig.plot == "moduli_tan" and signal == TAN
            hidden = sum(v is not None and v <= 0 for v in y) if (fig.log_tan if signal == TAN else fig.log_y) else 0
            if hidden:
                notes.append(f"{look.label} · {hidden} point(s) with {SYMBOLS[signal]} = 0 cannot be shown on the log axis. They stay in the analysis.")
            pin = {"title": s.name, "workbook_id": record["workbook_id"], "source_sha256": s.pick.source, "result_digest": record["digest"],
                   "signal": signal, "config": record["config"]}
            t = trace(fig, look, x=x, y=y, rows=[first + i for i in rows], label=f"{look.label}, {SYMBOLS[signal]}", role="raw", pin=pin,
                      xUnit=r["x_unit"], xQuantity=_X[r["x_unit"]], yUnit=unit, yQuantity=quantity)
            if signal == STORAGE:  # G′ filled and G″ open tells the two apart in one colour
                t["fill"] = "filled"
            traces.append(t | {"axis": "y2" if right else "y1", "dash": DASH.get(signal, "solid") if fig.lines and len(signals) > 1 else "solid" if fig.lines else "none"})
        if fig.sweep == "frequency" and LOSS in signals:
            notes.append(_crossover_note(look.label, r))
        elif r.get("status") == "indeterminate":
            notes.append(f"{look.label} · The end of the linear range could not be determined.")
        if r["masked_brackets"] and fig.lines:
            notes.append(f"{look.label} · The line is broken where rows were left out.")
    if not traces:
        raise ValueError("No current result to draw. Show at least one sweep.")
    if len(traces) > 80:
        raise ValueError("A figure holds up to 80 curves. Hide some sweeps.")
    unit = {"tan": "1", "viscosity": fig.viscosity_unit}.get(fig.plot, fig.modulus_unit)
    axes = {"x": axis_settings(fig.axes.x, fig.x_unit, fig.log_x),
            "y1": axis_settings(fig.axes.y, unit, fig.log_tan if fig.plot == "tan" else fig.log_y)}
    if fig.plot == "moduli_tan":
        axes["y2"] = axis_settings(fig.tan_axis, "1", fig.log_tan)
    return [{"kind": "workbook", "axes": axes, "traces": traces}], notes
