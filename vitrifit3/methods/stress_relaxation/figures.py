"""Relaxation curves and the Arrhenius or VFT plot, from the current fits and the current regression.

The settings change the look only: unit of time, absolute or normalized modulus, axis scales and limits, colours and text.
"""
from __future__ import annotations

import math
from typing import Literal

from pydantic import StrictBool, StrictStr

from can_relax.core.qualification import SHORT_NOTE
from vitrifit2.advanced_relaxation import tts_unqualified
from vitrifit2.qualification import unqualified_runs
from vitrifit3.common import UNCONFIRMED
from vitrifit3.figures import Axes, Axis, Look, Style, axis_settings, trace

from .advanced import current_spectra, master_request
from .curves import measured
from .kinetics import REASONS, Relaxation, kinetic_request


class Figure(Style):
    plot: Literal["raw", "curves", "kinetics", "both", "master", "shifts", "spectrum", "rebuilt"] = "curves"
    modulus: Literal["absolute", "normalized"] = "normalized"
    time_unit: Literal["s", "min", "h"] = "s"
    log_time: StrictBool = True
    log_modulus: StrictBool = False
    show_fit: StrictBool = True
    show_ea: StrictBool = True
    raw_axes: Axes = Axes(x=Axis(title="Time"), y=Axis(title="Relaxation modulus"))
    curve_axes: Axes
    kinetic_axes: Axes
    master_axes: Axes
    shift_axes: Axes
    spectrum_axes: Axes
    rebuilt_axes: Axes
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


def raw_panel(a: Relaxation, fig: Figure, sources: dict):
    """What was measured, without a fit: every point of the chosen rows, also those that a fit leaves out."""
    traces, notes = [], []
    for c in a.curves:
        look = fig.curves.get(c.id)
        if not look or not look.visible:
            continue
        try:
            p = measured(c, sources)
        except ValueError as exc:
            notes.append(f"{look.label} · Not drawn. {exc}")
            continue
        traces.append(trace(fig, look, x=p["time_s"], y=p["modulus_mpa"], rows=p["rows"], label=look.label, role="measured",
                            pin={"title": c.name, "workbook_id": p["dataset_id"], "source_sha256": c.pick.source},
                            xUnit="s", yUnit="MPa", xQuantity="Time", yQuantity="Relaxation modulus"))
        if not c.confirmed:
            notes.append(f"{look.label} · {UNCONFIRMED}")
        if c.pick.time_zero is not None:
            notes.append(f"{look.label} · Time counts from {c.pick.time_zero:g} {c.pick.time_unit} of the file.")
    if not traces:
        raise ValueError(notes[0] if notes else "Show at least one curve")
    notes.append("Measured points without a fit. Points that are left out of the fits are shown too.")
    return [{"kind": "relaxation", "axes": {"x": axis_settings(fig.raw_axes.x, fig.time_unit, fig.log_time),
                                            "y1": axis_settings(fig.raw_axes.y, "MPa", fig.log_modulus)}, "traces": traces}], notes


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
    notes += [f"{names[c.id]} · Left out of the kinetics by the researcher and not drawn." for c in a.curves if not c.in_kinetics]
    if intervals:
        notes.append("± is the half width of the 95 % confidence interval of the regression.")
    axes = {"x": axis_settings(fig.kinetic_axes.x, "K⁻¹", False), "y1": axis_settings(fig.kinetic_axes.y, "1", False)}
    return {"kind": "plot", "x_mode": "number", "axes": axes, "traces": traces}, notes


def _master(a):
    if not a.master or a.master["request"] != master_request(a):
        raise ValueError("Calculate the master curve first")
    report = a.master["report"]
    return report, tts_unqualified(report)


def _pin(record, key):
    source = next(s for s in record["report"]["sources"] if s["run_id"] == key)
    return {"title": source["source_curve_id"], "workbook_id": source["curve_id"], "fit_digest": source["revision_id"]}


def master_panel(a: Relaxation, fig: Figure):
    """Every curve against t / a_T, with its own colour. The shifts are τ(T) / τ(reference) from the fits."""
    report, loose = _master(a)
    absolute, traces = report["settings"]["normalization"] == "absolute", []
    for c in report["curves"]:
        look = fig.curves.get(c["run_id"])
        if look and look.visible:
            traces.append(trace(fig, look, x=c["shifted_time_s"], y=c["modulus"], rows=c["retained_row_indices"], role="measured", pin=_pin(a.master, c["run_id"]),
                                label=look.label + (f" ({SHORT_NOTE})" if c["run_id"] in loose else ""), xUnit="s", yUnit="MPa" if absolute else "1",
                                xQuantity="Time", yQuantity="Relaxation modulus" if absolute else "Normalized modulus"))
    if not traces:
        raise ValueError("Show at least one curve")
    notes = [f"Candidate master curve at {report['settings']['reference_temperature_c']:g} °C. Times are divided by a_T = τ(T) / τ(reference) from the fits, "
             "without further alignment."] + ([] if absolute else ["Modulus divided by the first value of each fit window."])
    return {"kind": "relaxation", "axes": {"x": axis_settings(fig.master_axes.x, fig.time_unit, fig.log_time),
                                           "y1": axis_settings(fig.master_axes.y, "MPa" if absolute else "1", fig.log_modulus)}, "traces": traces}, notes


def shift_panel(a: Relaxation, fig: Figure):
    report, loose = _master(a)
    name = a.master["request"]["series"]
    curves, look = report["curves"], fig.series.get(name)
    if not look or not look.visible:
        raise ValueError("Show at least one series")
    snap = trace(fig, look, x=[c["temperature_c"] for c in curves], y=[c["log10_shift_factor"] for c in curves], rows=list(range(1, len(curves) + 1)),
                 label=look.label + (f" ({SHORT_NOTE})" if loose else ""), pin={"title": name, "workbook_id": name, "x_id": "temperature", "y_id": "log10_a_t"},
                 xUnit="°C", yUnit="1", xQuantity="Temperature", yQuantity="log₁₀ a_T", role="data", plot="curve")
    return ({"kind": "plot", "x_mode": "number", "axes": {"x": axis_settings(fig.shift_axes.x, "°C", False), "y1": axis_settings(fig.shift_axes.y, "1", False)},
             "traces": [snap]}, [f"a_T = τ(T) / τ(reference) from the fits, reference {report['settings']['reference_temperature_c']:g} °C."])


def spectrum_panel(a: Relaxation, fig: Figure):
    """The discrete weights, or with plot = "rebuilt" the measured curves and the curves that the weights give."""
    rebuilt, traces, notes, outside = fig.plot == "rebuilt", [], [], False
    found = current_spectra(a)
    if not found:
        raise ValueError("Calculate a spectrum first")
    for c in a.curves:
        look = fig.curves.get(c.id)
        if c.id not in found or not look or not look.visible:
            continue
        r, more = found[c.id]["report"], {"pin": _pin(found[c.id], c.id), "xUnit": "s", "yUnit": "MPa", "xQuantity": "Time", "yQuantity": "Relaxation modulus"}
        if rebuilt:
            traces.append(trace(fig, look, x=r["time_s"], y=r["observed_mpa"], rows=r["retained_row_indices"], label=look.label, role="measured", **more))
            traces.append(trace(fig, look, x=r["time_s"], y=r["reconstructed_mpa"], rows=r["retained_row_indices"], label=look.label + " from the spectrum", role="fit",
                                **more) | {"marker": "none", "dash": "solid", "inLegend": False})
            continue
        for inside in (True, False):
            at = [i for i, w in enumerate(r["within_observed_time_window"]) if w is inside]
            if at:
                outside = outside or not inside
                traces.append(trace(fig, look, x=[r["tau_s"][i] for i in at], y=[r["modal_weights_mpa"][i] for i in at], rows=[i + 1 for i in at],
                                    label=look.label, role="measured", **more) | ({} if inside else {"marker": "cross", "fill": "filled", "inLegend": False}))
    if not traces:
        raise ValueError("Show at least one curve with a spectrum")
    s = a.spectrum_settings
    notes.append(f"Nonnegative discrete weights at {s.modes} relaxation times, regularization α = {s.alpha:g}"
                 + (", with the mean of the last points subtracted as a plateau." if s.subtract_tail else "."))
    if outside:
        notes.append("Crosses lie outside the measured times.")
    axes = fig.rebuilt_axes if rebuilt else fig.spectrum_axes
    return {"kind": "relaxation", "axes": {"x": axis_settings(axes.x, fig.time_unit, fig.log_time or not rebuilt), "y1": axis_settings(axes.y, "MPa", False)},
            "traces": traces}, notes


def panels(a: Relaxation, fig: Figure) -> tuple[list[dict], list[str]]:
    """(plot snapshots, notes that the reader of the figure needs)."""
    more = {"master": master_panel, "shifts": shift_panel, "spectrum": spectrum_panel, "rebuilt": spectrum_panel}.get(fig.plot)
    if more:
        snap, notes = more(a, fig)
        return [snap], notes
    built = ([curve_panel(a, fig)] if fig.plot != "kinetics" else []) + ([kinetic_panel(a, fig)] if fig.plot != "curves" else [])
    return [b[0] for b in built], [n for b in built for n in b[1]]
