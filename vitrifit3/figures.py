"""Figures of an analysis, drawn by the 2.1 renderer from the current fits and the current regression.

Nothing is calculated here. The settings change the look only: unit of time, absolute or normalized modulus, axis scales
and limits, colours, text and size.
"""
from __future__ import annotations

import math
import re
from typing import Literal

from pydantic import Field, StrictBool, StrictStr

from can_relax.core.qualification import SHORT_NOTE
from vitrifit2 import figure_text
from vitrifit2.figure_composer import render_composition
from vitrifit2.qualification import unqualified_runs

from .curves import Strict
from .document import REASONS, Relaxation, kinetic_request

COLOR = r"^#[0-9a-fA-F]{6}$"
NO_LIBRARY = "Source not saved in the Research Library"  # there is no library in version 3
GAP = re.compile(r"(.+) · (\d+) gap\(s\) on the displayed axes\. Source data retained\.")
MARKERS = Literal["circle", "square", "diamond", "triangle", "cross"]


class Axis(Strict):
    title: StrictStr = Field(max_length=200)
    min: float | None = None
    max: float | None = None


class Axes(Strict):
    x: Axis
    y: Axis


class Look(Strict):
    color: StrictStr = Field(pattern=COLOR)
    marker: MARKERS = "circle"
    label: StrictStr = Field(max_length=200)
    visible: StrictBool = True


class Figure(Strict):
    plot: Literal["curves", "kinetics", "both"] = "curves"
    modulus: Literal["absolute", "normalized"] = "normalized"
    time_unit: Literal["s", "min", "h"] = "s"
    log_time: StrictBool = True
    log_modulus: StrictBool = False
    show_fit: StrictBool = True
    show_ea: StrictBool = True
    width_mm: float = Field(ge=50, le=400)
    height_mm: float = Field(ge=45, le=400)
    font: StrictStr
    label_size: float = Field(ge=4, le=30)
    tick_size: float = Field(ge=4, le=30)
    legend_size: float = Field(ge=4, le=16)
    line_width: float = Field(ge=.1, le=8)
    marker_size: float = Field(ge=1, le=20)
    open_markers: StrictBool = True
    legend: Literal["none", "best", "upper left", "upper right", "lower left", "lower right", "below"] = "best"
    letters: StrictBool = True
    transparent: StrictBool = False
    curve_axes: Axes
    kinetic_axes: Axes
    curves: dict[StrictStr, Look]
    series: dict[StrictStr, Look]


def _axis(axis, unit, log):
    manual = axis.min is not None or axis.max is not None
    if manual and (axis.min is None or axis.max is None):
        raise ValueError(f"Enter both limits of “{axis.title}”, or none")
    return {"title": axis.title, "unit": unit, "scale": "log" if log else "linear", "rangeMode": "manual" if manual else "auto",
            "min": str(axis.min) if manual else "", "max": str(axis.max) if manual else "", "tickSpacing": "", "reverse": False}


def _trace(fig, look, **more):
    return {"axis": "y1", "visible": True, "inLegend": True, "color": look.color, "width": fig.line_width, "size": fig.marker_size,
            "marker": look.marker, "dash": "none", "fill": "open" if fig.open_markers and look.marker != "cross" else "filled", **more}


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
        traces.append(_trace(fig, look, x=f["time_s"], y=scale(f["modulus_mpa"]), rows=[first + i for i in rows], label=look.label,
                             role="measured", pin=pin, **unit))
        if fig.show_fit and f["grid"]["status"] == "available":
            traces.append(_trace(fig, look, x=[by_row[i] for i in f["grid"]["rows"]], y=scale(f["grid"]["absolute_mpa"]),
                                 rows=[first + i for i in f["grid"]["rows"]], label=look.label + " fit", role="fit", pin=pin,
                                 **unit) | {"marker": "none", "dash": "solid", "inLegend": False})
        if reason:
            notes.append(f"{look.label} · {REASONS.get(reason, reason)}")
    if not traces:
        raise ValueError("No current fit to draw. Fit the curves first.")
    if normalized:
        notes.append("Modulus divided by the first value of each fit window.")
    axes = {"x": _axis(fig.curve_axes.x, fig.time_unit, fig.log_time),
            "y1": _axis(fig.curve_axes.y, "1" if normalized else "MPa", fig.log_modulus)}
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
        traces.append(_trace(fig, look, x=x, y=[math.log(o["tau_s"]) for o in s["observations"]], rows=list(range(1, len(x) + 1)),
                             label=f"{label}, {ea}" if ea else label, pin=pin, **unit))
        if line:
            traces.append(_trace(fig, look, x=line["x_1000_per_k"], y=line["ln_tau"], rows=list(range(1, len(line["ln_tau"]) + 1)),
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
    axes = {"x": _axis(fig.kinetic_axes.x, "K⁻¹", False), "y1": _axis(fig.kinetic_axes.y, "1", False)}
    return {"kind": "plot", "x_mode": "number", "axes": axes, "traces": traces}, notes


def design(a: Relaxation, fig: Figure, dpi=300):
    built = ([curve_panel(a, fig)] if fig.plot != "kinetics" else []) + ([kinetic_panel(a, fig)] if fig.plot != "curves" else [])
    snaps = [b[0] for b in built]
    columns = 2 if len(snaps) == 2 and fig.width_mm >= 100 else 1
    return {"columns": columns,
            "panels": [{"kind": "snapshot", "snapshot": s, "legend": fig.legend != "none",
                        "legend_position": fig.legend if fig.legend != "none" else "best"} for s in snaps],
            "style": {"pub_preset": "Custom", "pub_w": fig.width_mm / 10, "pub_h": fig.height_mm / 10, "pub_dpi": dpi,
                      "pub_transparent": fig.transparent, "pub_relfont_family": fig.font, "pub_rel_lbl_sz": fig.label_size,
                      "pub_rel_num_sz": fig.tick_size, "pub_rellegfont": fig.legend_size, "pub_text_mode": "scientific",
                      "pub_panel_label": "a" if fig.letters and len(snaps) > 1 else "none"}}, [n for b in built for n in b[1]]


def render(a: Relaxation, fig: Figure, fmt: str, dpi: int = 300, *, preview=False):
    """(file, content type, notes the reader of the figure needs)."""
    plan, notes = design(a, fig, dpi)
    content, mime, _, manifest = render_composition(None, plan, "png" if preview else fmt, dpi, preview=preview,
                                                    studio={} if preview else None)
    found, hidden = [], 0
    for panel in manifest["panels"]:
        measured = {s["label"] for s in panel["sources"] if s["role"] == "measured"}
        for note in panel.get("limitations", []) + panel.get("disclosures", []):
            gap = GAP.fullmatch(note)
            if gap:  # one line instead of one per curve and per fit
                hidden += int(gap[2]) if gap[1] in measured else 0
            elif not note.startswith(NO_LIBRARY) and note not in found:
                found.append(note)
    if hidden:
        notes.append(f"{hidden} measured point(s) at or below zero are not shown on the log axis. They are part of the fits.")
    notes += found
    return content, mime, notes


def options():
    return {"fonts": [f["family"] for f in figure_text.fonts()]}
