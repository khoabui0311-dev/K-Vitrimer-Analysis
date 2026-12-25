"""Relaxation curves and the Arrhenius or VFT plot, from the current fits and the current regression.

The settings change the look only: unit of time, absolute or normalized modulus, axis scales and limits, colours and text.
"""
from __future__ import annotations

import math
from typing import Literal

from pydantic import StrictBool, StrictStr

from can_relax.core.qualification import SHORT_NOTE
from vitrifit2.qualification import unqualified_runs
from vitrifit3.figures import Axes, Look, Style, axis_settings, trace

from .kinetics import REASONS, Relaxation, kinetic_request


class Figure(Style):
    plot: Literal["curves", "kinetics", "both"] = "curves"
    modulus: Literal["absolute", "normalized"] = "normalized"
    time_unit: Literal["s", "min", "h"] = "s"
    log_time: StrictBool = True
    log_modulus: StrictBool = False
    show_fit: StrictBool = True
    show_ea: StrictBool = True
    curve_axes: Axes
    kinetic_axes: Axes
    curves: dict[StrictStr, Look]
    series: dict[StrictStr, Look]


def curve_panel(a: Relaxation, fig: Figure):
    fits, traces, notes = a.current(), [], []
    normalized = fig.modulus == "normalized"
    for c in a.curves:
        look, f = fig.curves.get(c.id), fits.get(c.id)
        if not look or not look.visible:
            continue
        if not f:
            notes.append(f"{look.label} · No current fit, not drawn.")
            continue
        r, m = f["results"], f["mapping"]
        # Normalized means divided by the first retained modulus, the reference of the fit itself.
        scale = (lambda v, ref=r["reference_modulus_mpa"]: [y / ref for y in v]) if normalized else list
        unit = {"xUnit": "s", "yUnit": "1" if normalized else "MPa", "xQuantity": "Time",
                "yQuantity": "Normalized modulus" if normalized else "Relaxation modulus"}
        pin = {"title": c.name, "workbook_id": f["workbook_id"], "source_sha256": c.pick.source, "fit_digest": f["fit_digest"],
               "definition": f["tau_definition"], "mapping": m, "reference_modulus_mpa": r["reference_modulus_mpa"]}
        first, reason = c.pick.first_row - 1, f["unqualified"]
        rows, by_row = m["source_rows"], dict(zip(m["source_rows"], f["time_s"]))
        traces.append(trace(fig, look, x=f["time_s"], y=scale(f["modulus_mpa"]), rows=[first + i for i in rows], label=look.label,
                             role="measured", pin=pin, **unit))
        if fig.show_fit and f["grid"]["status"] == "available":
            traces.append(trace(fig, look, x=[by_row[i] for i in f["grid"]["rows"]], y=scale(f["grid"]["absolute_mpa"]),
                                 rows=[first + i for i in f["grid"]["rows"]], label=look.label + " fit", role="fit", pin=pin,
                                 **unit) | {"marker": "none", "dash": "solid", "inLegend": False})
        if reason:
            notes.append(f"{look.label} · {REASONS.get(reason, reason)}")
    if not traces:
        raise ValueError("No current fit to draw. Fit the curves first.")
    if normalized:
        notes.append("Modulus divided by the first value of each fit window.")
    axes = {"x": axis_settings(fig.curve_axes.x, fig.time_unit, fig.log_time),
            "y1": axis_settings(fig.curve_axes.y, "1" if normalized else "MPa", fig.log_modulus)}
    return {"kind": "relaxation", "axes": axes, "traces": traces}, notes


def ea_text(sample):
    value, ci = sample.get("Ea_kj_mol"), sample.get("Ea_ci95_kj_mol")
    if value is None:
        return ""
    half = f" ± {(ci[1] - ci[0]) / 2:.3g}" if ci and None not in ci else ""
    return f"Ea = {value:.4g}{half} kJ/mol"


def kinetic_panel(a: Relaxation, fig: Figure):
    k = a.kinetics
    if not k or k["request"] != kinetic_request(a):
        raise ValueError("Calculate the kinetics first")
    report, loose, traces, notes = k["report"], unqualified_runs(k["report"]), [], []
    unit = {"xUnit": "K⁻¹", "yUnit": "1", "xQuantity": "1000 / T", "yQuantity": "ln(τ / s)", "role": "data", "plot": "curve"}
    intervals = False
    for s in report["samples"]:
        look = fig.series.get(s["sample_id"])
        if not look or not look.visible:
            continue
        exploratory = [o for o in s["observations"] if o["run_id"] in loose]
        label = look.label + (f" ({SHORT_NOTE})" if exploratory else "")
        line = s.get("fitted_curve")
        ea = ea_text(s) if fig.show_ea and report["kinetic_model"] == "Arrhenius" and line else ""
        intervals = intervals or "±" in ea
        pin = {"title": s["sample_id"], "workbook_id": s["sample_id"], "x_id": "x_1000_per_k", "y_id": "ln_tau"}
        x = [1000 / (o["temperature_c"] + 273.15) for o in s["observations"]]
        traces.append(trace(fig, look, x=x, y=[math.log(o["tau_s"]) for o in s["observations"]], rows=list(range(1, len(x) + 1)),
                             label=f"{label}, {ea}" if ea else label, pin=pin, **unit))
        if line:
            traces.append(trace(fig, look, x=line["x_1000_per_k"], y=line["ln_tau"], rows=list(range(1, len(line["ln_tau"]) + 1)),
                                 label=f"{look.label} {report['kinetic_model']}", pin=pin, **unit)
                          | {"marker": "none", "dash": "solid", "inLegend": False})
        else:
            notes.append(f"{look.label} · {s.get('warning') or 'No regression available.'}")
    if not traces:
        raise ValueError("Show at least one series")
    names = {c.id: f"{c.series}, {c.temperature:g} {c.temperature_unit}" for c in a.curves}
    notes += [f"{names[e['run_id']]} · Not in the regression and not drawn. {REASONS.get(e['reason'], e['reason'])}" for e in report["eligibility"]["excluded"]]
    if intervals:
        notes.append("± is the half width of the 95 % confidence interval of the regression.")
    axes = {"x": axis_settings(fig.kinetic_axes.x, "K⁻¹", False), "y1": axis_settings(fig.kinetic_axes.y, "1", False)}
    return {"kind": "plot", "x_mode": "number", "axes": axes, "traces": traces}, notes


def panels(a: Relaxation, fig: Figure) -> tuple[list[dict], list[str]]:
    """(plot snapshots, notes that the reader of the figure needs)."""
    built = ([curve_panel(a, fig)] if fig.plot != "kinetics" else []) + ([kinetic_panel(a, fig)] if fig.plot != "curves" else [])
    return [b[0] for b in built], [n for b in built for n in b[1]]
