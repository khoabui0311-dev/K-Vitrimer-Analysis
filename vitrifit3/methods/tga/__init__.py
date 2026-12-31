"""TGA: mass, residue and thresholds, mass-loss steps, DTG and onset. The calculation is the 2.1 Workbook engine."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from pydantic import Field, StrictBool, StrictInt, StrictStr

from vitrifit2 import numeric_dataset as nd
from vitrifit2 import numeric_thermal as nt
from vitrifit2.vendor import kpa_tga as core
from vitrifit3 import thermal
from vitrifit3.common import UNCONFIRMED, Source, Strict, sheet_cells
from vitrifit3.figures import Axes, Axis, Look, Style, axis_settings
from vitrifit3.methods import Method

ABSOLUTE = ("mg", "g", "µg")
QUANTITIES = {"t": ("Temperature", lambda unit: "Temperature"),
              "mass": ("Mass", lambda unit: "Mass" if unit in ABSOLUTE else "Mass percentage" if unit == "%" else "Relative mass"),
              "time": ("Time", lambda unit: "Time"), "dtg": ("DTG", lambda unit: "DTG")}
LABELS = {"mass": "Mass loss and residue", "steps": "Mass-loss steps", "dtg": "Calculated DTG", "supplied": "DTG of the instrument",
          "tangent": "Onset, two lines", "maxdtg": "Onset, tangent at the DTG peak"}
LEGACY = {"tangent": core.LEGACY_TWO_WINDOW_BOUNDS, "maxdtg": "baseline_start_before_peak"}


class Curve(thermal.CurveBase):
    gas: StrictStr = Field(default="", max_length=80)  # one atmosphere for the whole curve, or
    gas_column: StrictInt | None = Field(default=None, ge=0, le=16383)  # the column that names it row by row
    reference: Literal["", "first", "row", "mass", "unknown"] = ""  # what 100 % is; unknown: the file gives % only
    reference_row: StrictInt | None = Field(default=None, ge=1)
    reference_mass: float | None = None
    reference_unit: Literal["mg", "g", "µg"] = "mg"
    percent: StrictBool = True  # absolute mass shown as % of the reference


class Task(thermal.TaskBase):
    method: Literal["mass", "steps", "dtg", "supplied", "tangent", "maxdtg"]
    a: thermal.Span | None = None  # baseline
    b: thermal.Span | None = None  # loss line, or the interval of the DTG peak
    windows: list[thermal.Span] = Field(default_factory=list, max_length=50)  # steps
    thresholds: list[float] = Field(default_factory=lambda: [5., 10., 50.], max_length=20)
    residue_at_c: list[float] = Field(default_factory=list, max_length=20)
    picked_row: StrictInt | None = None
    excluded_rows: list[StrictInt] = Field(default_factory=list)
    derivative: Literal["temperature", "time"] = "temperature"
    smoothing_c: float | None = None
    sign: Literal["", "signed", "loss_positive"] = ""
    clock: StrictBool = False  # report the elapsed time at the peak
    tolerance: float = Field(default=1e-9, ge=0, lt=1)
    legacy_bounds: StrictBool = False


class Tga(thermal.AnalysisBase):
    curves: list[Curve] = Field(default_factory=list, max_length=thermal.MAX_CURVES)
    tasks: list[Task] = Field(default_factory=list, max_length=thermal.MAX_TASKS)


def data(source, curve):
    if not {"t", "mass"} <= set(curve.pick.columns):
        raise ValueError("Choose the temperature and the mass column")
    return thermal.dataset(source, curve.pick, QUANTITIES)


def gases(source: Source, curve: Curve, count: int) -> list[str]:
    """The atmosphere of every row as the file writes it. A row without one stays empty."""
    if curve.gas_column is None:
        return [curve.gas.strip()] * count
    if curve.gas_column in [c.at for c in curve.pick.columns.values()]:
        raise ValueError("Choose a different column for each quantity")
    first = curve.pick.first_row
    cells = sheet_cells(source.name, source.data(), curve.pick.sheet)["cells"][first - 1:first - 1 + count]
    if curve.gas_column >= len(cells[0]):
        raise ValueError("The atmosphere column is not in this file")
    return [r[curve.gas_column].strip() for r in cells]


def one_gas(names, first, last, first_row):
    """The atmosphere of an interval. A row without one, or a change inside it, is refused."""
    part = names[first - 1:last]
    at = next((i for i, g in enumerate(part) if not g or len(g) > 80), None)
    if at is not None:
        raise ValueError(f"No atmosphere is stated for file row {first_row + first - 1 + at}." if len(set(part)) > 1 else "Enter the atmosphere")
    at = next((i for i, g in enumerate(part) if g != part[0]), None)
    if at is not None:
        raise ValueError(f"The atmosphere changes from {part[0]} to {part[at]} at file row {first_row + first - 1 + at}. "
                         "Choose an interval under one atmosphere.")
    return part[0]


def reference(ds, curve: Curve, used=()) -> dict:
    """What 100 % is, as settings of the engine. A recorded mass outside the interval is passed on by its value."""
    absolute = curve.pick.columns["mass"].unit in ABSOLUTE
    if curve.reference == "unknown" and not absolute:
        return {"mass": {"value": 1, "unit": "mg"}}  # the engine needs a mass; `clean` removes everything that follows from it
    if curve.reference == "mass":
        if curve.reference_mass is None:
            raise ValueError("Enter the mass that is 100 %")
        return {"mass": {"value": curve.reference_mass, "unit": curve.reference_unit}}
    if not curve.reference or not absolute:
        raise ValueError("Say what 100 % is" if absolute else "Enter the initial mass that the instrument took as 100 %")
    first = curve.pick.first_row
    file_row = first if curve.reference == "first" else curve.reference_row
    if file_row is None or not first <= file_row < first + len(ds["rows"]):
        raise ValueError("Enter the file row whose mass is 100 %")
    row = file_row - first + 1
    if row in used:
        return {"reference_row": row}
    value = ds["rows"][row - 1][[c["id"] for c in ds["columns"]].index("mass")]
    if not isinstance(value, float) or value <= 0:
        raise ValueError(f"File row {file_row} holds no positive mass, so it cannot be 100 %")
    return {"mass": {"value": value, "unit": curve.pick.columns["mass"].unit}}


def clean(curve: Curve, report: dict) -> dict:
    """Without a known initial mass a result has no value in mg."""
    if curve.reference != "unknown":
        return report

    def drop(v):
        if isinstance(v, dict):
            return {k: drop(x) for k, x in v.items() if not k.endswith("_mg") and k not in ("reference_mass", "mass_basis")}
        return [drop(x) for x in v] if isinstance(v, list) else v
    out = drop(report)
    out["config"] = {k: v for k, v in out["config"].items() if k != "mass"}
    if "metrics" in out:
        out["metrics"] = [m for m in out["metrics"] if not m["unit"].startswith("mg")]
        out["warnings"].append("The initial mass is not known, so there is no result in mg.")
    return out


def _normalized(curve):
    return curve.percent and curve.pick.columns["mass"].unit in ABSOLUTE


def _referenced(curve):
    """Whether it was said what 100 % is. Until then the measured mass is shown in the unit of the file."""
    return bool(curve.reference) and (curve.reference, curve.reference_row) != ("row", None) and (curve.reference, curve.reference_mass) != ("mass", None)


def view(source: Source, curve: Curve) -> dict:
    """The measured curve in °C and mg or %, the instrument DTG if there is one, the scans, and where the atmosphere changes."""
    ds, first = data(source, curve), curve.pick.first_row
    supplied = "dtg" in curve.pick.columns
    seen = nt.trace(ds, "supplied" if supplied else "mass", {k: k for k in ("t", "mass", *(["dtg"] if supplied else []))})
    curves = seen["curves"]
    if _normalized(curve) and _referenced(curve):
        ref = nt._positive(reference(ds, curve)["mass"], "Sample mass")["converted"]
        curves[0] = {**curves[0], "unit": "%", "y": [None if v is None else v / ref * 100 for v in curves[0]["y"]]}
    runs = []
    for i, g in enumerate(gases(source, curve, len(ds["rows"])), first):
        if runs and runs[-1]["gas"] == g:
            runs[-1]["last"] = i
        else:
            runs.append({"gas": g, "first": i, "last": i})
    return {"request": thermal.conditions(curve), "first_row": first, "t": seen["t"], "curves": curves,
            "scans": thermal.spans(seen["scans"], first), "passes": [], "gases": runs}


def build(source: Source, curve: Curve, task: Task):
    ds, pick, method = data(source, curve), curve.pick, task.method
    kept = thermal.file_rows(pick, ds)
    first, last = thermal.inside(task.region, kept)
    masks = method in ("mass", "steps") or method == "dtg" and task.smoothing_c is not None
    skip = [r - pick.first_row + 1 for r in sorted(task.excluded_rows)] if masks else []
    columns = {"t": "t", "mass": "mass"}
    if method == "supplied":
        if "dtg" not in pick.columns:
            raise ValueError("This file has no DTG column")
        columns["dtg"] = "dtg"
    peak = method in ("dtg", "supplied", "maxdtg")
    if method == "dtg" and task.derivative == "time" or peak and task.clock:
        if "time" not in pick.columns:
            raise ValueError("Choose the time column on the Data page first")
        columns["time"] = "time"
    config = {"method": method, "columns": columns, "direction": "heating", "first": first, "last": last,
              "gas": one_gas(gases(source, curve, len(ds["rows"])), first, last, pick.first_row)}
    normalize = _normalized(curve) and method != "supplied"
    if normalize or pick.columns["mass"].unit not in ABSOLUTE or method in ("mass", "steps"):
        config.update(reference(ds, curve, set(range(first, last + 1)) - set(skip)))
    if normalize:
        config["normalize"] = True
    if skip:
        config["excluded_rows"] = skip
    if peak:
        config["tolerance"] = task.tolerance
    if method == "mass":
        if task.thresholds:
            config["thresholds"] = task.thresholds
        if task.residue_at_c:
            config["residue_at_c"] = task.residue_at_c
        if task.picked_row is not None:
            config["picked_row"] = task.picked_row - pick.first_row + 1
    elif method == "steps":
        config["windows"] = [thermal.inside(w, kept) for w in task.windows]
    elif method == "dtg":
        config["derivative"] = task.derivative
        if task.smoothing_c is not None:
            config["smoothing"] = {"method": "local_quadratic", "order": 2, "window_c": task.smoothing_c}
    elif method == "supplied":
        if not task.sign:
            raise ValueError("Say which sign the instrument uses for a mass loss")
        config["derivative"] = task.sign
    else:
        for key, name in (("a", "baseline interval"), ("b", "loss interval" if method == "tangent" else "DTG interval")):
            if getattr(task, key) is None:
                raise ValueError(f"Set the {name}")
            config[key] = thermal.inside(getattr(task, key), kept)
        if task.legacy_bounds:
            config["onset_bounds"] = LEGACY[method]
    return ds, config, kept


# ---------------------------------------------------------------- figure
class Figure(Style):
    plot: Literal["mass", "dtg", "both"] = "mass"
    marks: Literal["none", "mass", "steps", "dtg", "supplied", "tangent", "maxdtg"] = "mass"  # whose lines and points are drawn on the mass
    show_values: StrictBool = True
    axes: Axes
    dtg_axis: Axis
    curves: dict[StrictStr, Look]


VALUES = {"mass": ("T5%", "T5%"), "tangent": ("Extrapolated onset", "Tonset"), "maxdtg": ("Extrapolated onset", "Tonset"),
          "dtg": ("DTG peak", "Tmax"), "supplied": ("DTG peak", "Tmax")}


def rate_of(results):
    """The DTG curve of one measurement: a DTG analysis before the derivative behind an onset."""
    order = {"dtg": 0, "supplied": 1, "maxdtg": 2}
    return min(((t, r) for t, r in results if t.method in order), key=lambda p: order[p[0].method], default=None)


def panels(a: Tga, fig: Figure):
    traces, notes, mass_units, dtg_units, views, results = [], [], {}, {}, a.current_views(), a.current()
    for c in a.curves:
        look, shown = fig.curves.get(c.id), views.get(c.id)
        if not look or not look.visible or not shown:
            continue
        mine, first = [(t, r) for q, t, r in results if q.id == c.id], shown["first_row"]
        rate, mass = rate_of(mine), shown["curves"][0]
        values = [f"{VALUES[t.method][1]} = {m['value']:.1f} °C" for t, r in mine
                  if t.method in ((fig.marks,) if fig.plot != "dtg" else ("dtg", "supplied")) and t.method in VALUES and (m := thermal.metric(r, VALUES[t.method][0]))]
        label = ", ".join([look.label, *values[:1]] if fig.show_values else [look.label])[:400]
        if fig.plot != "dtg":
            mass_units.setdefault(mass["unit"], look.label)
            traces.append(thermal.line(fig, look, "Mass", *thermal.thinned(shown["t"], mass["y"], list(range(first, first + len(shown["t"])))), mass["unit"], label=label))
            empty = sum(u is None or v is None for u, v in zip(shown["t"], mass["y"]))
            if empty:
                notes.append(f"{look.label} · {empty} row(s) without a number are gaps.")
            for t, r in mine:
                if t.method == fig.marks:
                    traces += thermal.constructions(fig, look, r, first, mass["unit"], "y1")
            if len(shown["gases"]) > 1:
                notes.append(f"{look.label} · Atmosphere: " + ", ".join(f"{g['gas'] or 'not stated'} from file row {g['first']}" for g in shown["gases"]) + ".")
            else:
                notes.append(f"{look.label} · Atmosphere: {shown['gases'][0]['gas'] or 'not stated'}.")
            if not c.confirmed:
                notes.append(f"{look.label} · {UNCONFIRMED}")
        if fig.plot != "mass":
            if not rate:
                notes.append(f"{look.label} · No current DTG, not drawn.")
                continue
            series = [s for s in rate[1]["report"]["series"] if s["role"] == "signal" and s["name"] != "Mass remaining"]
            dtg_units.setdefault(series[0]["unit"], look.label)
            axis = "y1" if fig.plot == "dtg" else "y2"
            for i, s in enumerate(series):  # one piece per run of rows, so nothing is drawn across excluded rows
                traces.append(thermal.line(fig, look, "DTG", *thermal.thinned(s["x"], s["y"], [r + first - 1 for r in s["rows"]]), s["unit"], axis,
                                           label=label if fig.plot == "dtg" else f"{look.label}, DTG", inLegend=i == 0,
                                           dash="solid" if fig.plot == "dtg" else "dot"))
            notes.append(f"{look.label} · {series[0]['name']}.")
            if fig.marks != "none":
                traces += thermal.constructions(fig, look, rate[1], first, series[0]["unit"], axis, names=("DTG peak",))
    if not traces:
        raise ValueError("Show at least one curve" if fig.plot == "mass" else "There is no current DTG to draw. Calculate a DTG first.")
    for units in (mass_units, dtg_units):
        if len(units) > 1:
            raise ValueError("These curves have different units (" + ", ".join(f"{name}: {u}" for u, name in units.items()) + "). Hide one kind.")
    x, dtg = axis_settings(fig.axes.x, "°C", False), axis_settings(fig.dtg_axis, next(iter(dtg_units), ""), False)
    mass = axis_settings(fig.axes.y, next(iter(mass_units), ""), False)
    axes = {"x": x, "y1": dtg} if fig.plot == "dtg" else {"x": x, "y1": mass, **({"y2": dtg} if dtg_units else {})}
    return [{"kind": "TGA", "axes": axes, "traces": traces}], notes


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
    return thermal.run(build, req.source, req.curve, req.task, clean)


METHOD = Method(analysis=Tga, check=lambda a, sources: thermal.check(a, sources, build, view, clean), figure=Figure, panels=panels, router=router,
                tables={"results": lambda a, names: thermal.results_csv(a, names, LABELS), "curves": thermal.curves_csv},
                info={"curves": thermal.MAX_CURVES, "dtg_units": sorted(nd._DTG_UNITS)})
