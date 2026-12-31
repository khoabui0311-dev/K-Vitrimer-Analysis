"""DSC: glass transition, melting, crystallization and heating or cooling passes. The calculation is the 2.1 Workbook engine."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from pydantic import Field, StrictBool, StrictStr

from vitrifit2 import numeric_thermal as nt
from vitrifit2.vendor import kpa_dsc as core
from vitrifit3 import thermal
from vitrifit3.common import UNCONFIRMED, Source, Strict
from vitrifit3.figures import Axes, Look, Style, axis_settings
from vitrifit3.methods import Method

TOTAL = ("W", "mW")
QUANTITIES = {"t": ("Temperature", lambda unit: "Temperature"),
              "heat": ("Heat flow", lambda unit: "Heat flow" if unit in TOTAL else "Mass-normalized heat flow")}
LABELS = {"step": "Glass transition", "melting": "Melting", "crystallization": "Crystallization",
          "cold_crystallization": "Cold crystallization", "cycles": "Heating and cooling passes"}
SHORT = {"step": ("Tg midpoint", "Tg"), "melting": ("Melting peak", "Tm"), "crystallization": ("Crystallization peak", "Tc"),
         "cold_crystallization": ("Cold crystallization peak", "Tcc")}


class Curve(thermal.CurveBase):
    sign: Literal["", "endo-up", "endo-down"] = ""
    mass: float | None = None
    mass_unit: Literal["mg", "g", "µg"] = "mg"
    per_gram: StrictBool = False  # total heat flow divided once by the sample mass
    advancing_only: StrictBool = False  # leave out rows where the temperature repeats or turns back
    rate: float | None = None  # what the file states, offered to each analysis
    rate_unit: Literal["°C/min", "K/min", "°C/s", "K/s"] = "°C/min"
    min_span_c: float = 5.  # rule that proposes and names the passes
    reversal_c: float = 1.


class Task(thermal.TaskBase):
    method: Literal["step", "melting", "crystallization", "cold_crystallization", "cycles"]
    direction: Literal["heating", "cooling"] = "heating"
    a: thermal.Span | None = None  # baseline before the step
    b: thermal.Span | None = None  # baseline after the step
    c: thermal.Span | None = None  # manual tangent
    inflection_c: float | None = None  # smoothing window of the inflection tangent
    energy: StrictBool = False  # ΔCp or ΔH, which need a constant rate
    rate: float | None = None
    rate_unit: Literal["°C/min", "K/min", "°C/s", "K/s"] = "°C/min"
    baseline: StrictBool = False  # the straight line through both ends of the interval is accepted
    passes: list[thermal.Span] = Field(default_factory=list, max_length=6)
    passes_confirmed: StrictBool = False


class Dsc(thermal.AnalysisBase):
    curves: list[Curve] = Field(default_factory=list, max_length=thermal.MAX_CURVES)
    tasks: list[Task] = Field(default_factory=list, max_length=thermal.MAX_TASKS)


def _specific(curve):
    return curve.per_gram and curve.pick.columns["heat"].unit in TOTAL


def _mass(curve):
    if curve.mass is None:
        raise ValueError("Enter the sample mass")
    return {"value": curve.mass, "unit": curve.mass_unit}


def data(source, curve):
    if set(curve.pick.columns) != set(QUANTITIES):
        raise ValueError("Choose the temperature and the heat flow column")
    return thermal.dataset(source, curve.pick, QUANTITIES)


def view(source: Source, curve: Curve) -> dict:
    """The measured curve in °C and mW or W/g, with the scans and the named passes that the engine proposes."""
    ds, first = data(source, curve), curve.pick.first_row
    seen = nt.trace(ds, "cycles", {"t": "t", "heat": "heat"}, cycle_rule={"min_span_c": curve.min_span_c, "reversal_threshold_c": curve.reversal_c})
    heat = seen["curves"][0]
    if _specific(curve):
        mass = nt._positive(_mass(curve), "Sample mass")["converted"]
        known = [i for i, v in enumerate(heat["y"]) if v is not None]
        y = [None] * len(heat["y"])
        for i, v in zip(known, core.dsc_specific_heat_flow([heat["y"][i] for i in known], mass) if known else []):
            y[i] = float(v)
        heat = {**heat, "unit": "W/g", "y": y}
    return {"request": thermal.conditions(curve), "first_row": first, "t": seen["t"], "curves": [heat],
            "scans": thermal.spans(seen["scans"], first), "passes": thermal.spans(seen["cycles"], first)}


def advancing(ds, pick, task):
    """The rows of the interval where the temperature goes on in the direction of the scan, and all rows outside it.

    An export that rounds the temperature repeats it, and the engine needs it to advance at every row."""
    sign, best, kept = -1 if task.direction == "cooling" else 1, None, []
    for r, row in zip(thermal.file_rows(pick, ds), ds["rows"]):
        if task.region[0] <= r <= task.region[1] and isinstance(row[0], float):
            if best is not None and sign * row[0] <= best:
                continue
            best = sign * row[0]
        kept.append(r)
    return {**ds, "rows": [ds["rows"][r - pick.first_row] for r in kept]}, kept


def build(source: Source, curve: Curve, task: Task):
    ds, pick, total = data(source, curve), curve.pick, curve.pick.columns["heat"].unit in TOTAL
    rows = kept = thermal.file_rows(pick, ds)
    thermal.inside(task.region, rows)
    if curve.advancing_only and task.method != "cycles":
        ds, kept = advancing(ds, pick, task)
    first, last = thermal.inside(task.region, kept, rows)
    config = {"method": task.method, "columns": {"t": "t", "heat": "heat"}, "direction": task.direction, "first": first, "last": last}
    if curve.sign:
        config["sign"] = curve.sign
    if _specific(curve):
        config["specific"] = True
    if task.method == "cycles":
        windows = [thermal.inside(p, kept, rows) for p in task.passes]
        if not windows:
            raise ValueError("Choose two to six passes")
        config.update(direction="cycles", first=min(w[0] for w in windows), last=max(w[1] for w in windows), windows=windows,
                      passes_confirmed=task.passes_confirmed, cycle_rule={"min_span_c": curve.min_span_c, "reversal_threshold_c": curve.reversal_c})
    else:
        config["energy"] = task.energy
        if task.energy and task.rate is None:
            raise ValueError("Enter the constant scan rate")
        if task.energy:
            config["rate"] = {"value": task.rate, "unit": task.rate_unit}
        if task.method == "step":
            for key, name in (("a", "baseline before the step"), ("b", "baseline after the step")):
                if getattr(task, key) is None:
                    raise ValueError(f"Set the {name}")
                config[key] = thermal.inside(getattr(task, key), kept, rows)
            if task.c is not None:
                config["c"] = thermal.inside(task.c, kept, rows)
            if task.inflection_c is not None:
                config["inflection"] = {"order": 2, "window_c": task.inflection_c}
        elif task.baseline:
            config["baseline"] = "endpoint_chord"
    if total and (config.get("specific") or config.get("energy")):
        config["mass"] = _mass(curve)
    return ds, config, kept


# ---------------------------------------------------------------- figure
class Figure(Style):
    offset: float = Field(default=0, ge=-1e6, le=1e6)
    show_constructions: StrictBool = True
    show_values: StrictBool = True
    axes: Axes
    curves: dict[StrictStr, Look]  # "<curve>:<number of the pass>"


def passes(shown):
    """The named passes of a curve, or the whole curve when no pass was found."""
    return shown["passes"] or [{"first": shown["first_row"], "last": shown["first_row"] + len(shown["t"]) - 1, "label": ""}]


def panels(a: Dsc, fig: Figure):
    traces, notes, units, results, views, count = [], [], {}, a.current(), a.current_views(), 0
    for c in a.curves:
        shown = views.get(c.id)
        for i, p in enumerate(passes(shown)) if shown else []:
            look = fig.curves.get(f"{c.id}:{i}")
            if not look or not look.visible:
                continue
            heat, start = shown["curves"][0], shown["first_row"]
            part, shift = slice(p["first"] - start, p["last"] - start + 1), fig.offset * count
            t, y = shown["t"][part], heat["y"][part]
            count += 1
            units.setdefault(heat["unit"], look.label)
            mine = [(k, r) for q, k, r in results if q.id == c.id and k.method != "cycles" and p["first"] <= k.region[0] and k.region[1] <= p["last"]]
            values = [f"{SHORT[k.method][1]} = {m['value']:.1f} °C" for k, r in mine if (m := thermal.metric(r, SHORT[k.method][0]))]
            empty = sum(u is None or v is None for u, v in zip(t, y))
            traces.append(thermal.line(fig, look, "Heat flow", *thermal.thinned(t, [None if v is None else v + shift for v in y], list(range(p["first"], p["last"] + 1))),
                                       heat["unit"], label=", ".join([look.label, *values] if fig.show_values else [look.label])[:400]))
            if not c.sign:
                notes.append(f"{look.label} · The endothermic direction is not stated.")
            if not c.confirmed:
                notes.append(f"{look.label} · {UNCONFIRMED}")
            if empty:
                notes.append(f"{look.label} · {empty} row(s) without a number are gaps.")
            if fig.show_constructions:
                for _, r in mine:
                    traces += thermal.constructions(fig, look, r, start, heat["unit"], "y1", shift)
    if not traces:
        raise ValueError("Show at least one curve")
    if len(units) > 1:
        raise ValueError("These curves have different units (" + ", ".join(f"{name}: {u}" for u, name in units.items())
                         + "). Show them per gram, or hide one kind.")
    if len({c.sign for c in a.curves if any(k.startswith(c.id + ":") and v.visible for k, v in fig.curves.items())}) > 1:
        notes.append("The endothermic direction is not the same or not stated for every curve shown. Values keep the sign of their files.")
    if fig.offset and count > 1:
        notes.append(f"Curves are shifted by {fig.offset:g} {next(iter(units))} each for clarity.")
    axes = {"x": axis_settings(fig.axes.x, "°C", False), "y1": axis_settings(fig.axes.y, next(iter(units)), False)}
    return [{"kind": "DSC", "axes": axes, "traces": traces}], notes


# ---------------------------------------------------------------- requests
router = APIRouter()


class ViewRequest(Strict):
    source: Source
    curve: Curve


class RunRequest(ViewRequest):
    task: Task


@router.post("/view")
def show(req: ViewRequest):
    return view(req.source, req.curve)


@router.post("/run")
def analyse(req: RunRequest):
    return thermal.run(build, req.source, req.curve, req.task)


METHOD = Method(analysis=Dsc, check=lambda a, sources: thermal.check(a, sources, build, view), figure=Figure, panels=panels, router=router,
                tables={"results": lambda a, names: thermal.results_csv(a, names, LABELS), "curves": thermal.curves_csv},
                info={"curves": thermal.MAX_CURVES})
