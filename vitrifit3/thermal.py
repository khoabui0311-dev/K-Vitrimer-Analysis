"""What DSC and TGA share: curves over temperature, analyses on them, and results of the 2.1 Workbook engine.

A curve is a set of columns of one source file. An analysis is one method on one curve with the intervals that the researcher chose.
Rows are file rows everywhere in version 3. The engine counts from the first data row, and this file is the only place that converts.
"""
from __future__ import annotations

import json
import math
import re
from bisect import bisect_left, bisect_right
from typing import Any

from pydantic import Field, StrictBool, StrictInt, StrictStr

from vitrifit2 import numeric_thermal as nt

from .common import Source, Strict, canonical, digest, table
from .figures import trace
from .tables import csv_text

MAX_CURVES, MAX_TASKS = 40, 200
Span = tuple[StrictInt, StrictInt]
ENGINE = {"algorithm": nt.VERSION, "numpy_version": nt.np.__version__}


class Column(Strict):
    at: StrictInt = Field(ge=0, le=16383)
    unit: StrictStr


class Pick(Strict):
    source: StrictStr = Field(pattern="^[0-9a-f]{64}$")
    sheet: StrictStr | None = None
    first_row: StrictInt = Field(ge=1)
    last_row: StrictInt = Field(ge=1)
    decimal_comma: StrictBool = False
    columns: dict[StrictStr, Column]


class CurveBase(Strict):
    id: StrictStr = Field(pattern="^[A-Za-z0-9_-]{1,64}$")
    name: StrictStr = Field(max_length=200)
    pick: Pick
    evidence: list[StrictStr] = Field(default_factory=list, max_length=20)  # what the file states, for display
    doubts: list[StrictStr] = Field(default_factory=list, max_length=20)  # what was read but needs the researcher's look
    confirmed: StrictBool = False


class TaskBase(Strict):
    id: StrictStr = Field(pattern="^[A-Za-z0-9_-]{1,64}$")
    curve: StrictStr
    region: Span


class AnalysisBase(Strict):
    """`views` are the measured curves in the units of the engine, `results` belong to `tasks` by id."""
    results: dict[StrictStr, dict[str, Any]] = Field(default_factory=dict)
    views: dict[StrictStr, dict[str, Any]] = Field(default_factory=dict)

    def curve(self, key):
        return next(c for c in self.curves if c.id == key)

    def current(self) -> list[tuple]:
        """(curve, task, result) of every result that still answers the settings on screen."""
        out = []
        for t in self.tasks:
            r, c = self.results.get(t.id), next((c for c in self.curves if c.id == t.curve), None)
            if r and c and canonical(r.get("request")) == canonical(request(c, t)):
                out.append((c, t, r))
        return out

    def current_views(self) -> dict:
        return {c.id: self.views[c.id] for c in self.curves
                if c.id in self.views and canonical(self.views[c.id].get("request")) == canonical(conditions(c))}


# ---------------------------------------------------------------- requests, mirrored in web/v3/thermal/model.ts
NOT_CONDITIONS = {"id", "name", "evidence", "doubts", "confirmed", "rate", "rate_unit"}


def conditions(curve) -> dict:
    return curve.model_dump(mode="json", exclude=NOT_CONDITIONS)


def request(curve, task) -> dict:
    """Everything a result depends on. A result is current while this is equal to the request it was made from."""
    return {"curve": conditions(curve), "task": task.model_dump(mode="json", exclude={"id", "curve"})}


# ---------------------------------------------------------------- data
def dataset(source: Source, pick: Pick, quantities: dict) -> dict:
    """`quantities` gives (name, quantity of a unit) for each role. Row 1 of the dataset is `pick.first_row` of the file."""
    if set(pick.columns) - set(quantities):
        raise ValueError("The analysis names a column that this method does not use")
    if len({c.at for c in pick.columns.values()}) != len(pick.columns):
        raise ValueError("Choose a different column for each quantity")
    return table(source, pick.source, pick.sheet, pick.first_row, pick.last_row, pick.decimal_comma, [
        {"id": k, "at": pick.columns[k].at, "name": quantities[k][0], "unit": pick.columns[k].unit,
         "quantity": quantities[k][1](pick.columns[k].unit)} for k in quantities if k in pick.columns])


def inside(span, kept, rows=None):
    """An interval of file rows as rows of the engine, which counts the rows it gets from 1. `kept` are their file rows, `rows` those of the curve."""
    rows = rows or kept
    a, b = bisect_left(kept, span[0]) + 1, bisect_right(kept, span[1])
    if not rows[0] <= span[0] <= span[1] <= rows[-1] or a > b:
        raise ValueError("An interval lies outside the rows of this curve")
    return [a, b]


def file_rows(pick, ds):
    return range(pick.first_row, pick.first_row + len(ds["rows"]))


_ROWS = re.compile(r"\b(?:workbook )?(rows?) (\d+)((?:(?:–|-| to | and |, )\d+)*)", re.I)
# Refusals of the engine that hold positions or exact fractions, in words.
_PLAIN = [
    (r"\d+ tied minima at rows.*", "Several rows share the fastest mass loss, so there is no single peak. Narrow the interval to one step."),
    (r"minimum \(.*\) at the first/last interior row.*", "The fastest mass loss lies at the edge of the interval. Widen the interval around the step."),
    (r"minimum derivative .* is not negative", "The mass does not fall in this interval."),
    (r"loss tangent slope .* is not negative", "The mass does not fall in the loss interval."),
    (r"loss tangent not steeper than baseline.*", "The loss line is not steeper than the baseline. Move the intervals."),
    (r"tangent slope .* is not steeper than the baseline.*", "The mass falls no faster in the DTG interval than along the baseline. Move the intervals."),
    (r"(?:loss|DTG) window must start after the baseline window ends", "The second interval must start after the baseline interval ends."),
    (r"window \d+ starts at row \d+, before window \d+ ends.*", "The steps overlap or are not in the order of the scan."),
    (r"(.*?)(?: window)?: needs at least (\d+) points, got (\d+)", r"The \1 interval holds \3 points and needs at least \2."),
    (r"Repeated temperature, reversal or wrong direction\. .*?at workbook row (\d+), .*?\((\d+) in the selection\)\.",
     r"The temperature repeats or turns back in \2 row(s) of this range, first at workbook row \1. Leave these rows out, or narrow the range."),
    (r"Select at least four contiguous workbook observations", "The range holds fewer than four rows."),
    (r"Select a (.+) window on the graph", r"Set the \1 interval."),
]
_FRACTION = re.compile(r"\b(\d+)/(\d{3,})\b")  # exact numbers of the TGA engine
_MEET = re.compile(r"(?:tangents intersect|tangent meets baseline) at (-?\d+)(?:/(\d+))? C, outside.*")


def in_file_rows(text: str, kept) -> str:
    """Engine text with the row numbers of the file."""
    def shift(m):
        numbers = re.sub(r"\d+", lambda n: str(kept[int(n[0]) - 1]) if 1 <= int(n[0]) <= len(kept) else n[0], m[2] + m[3])
        return f"{'File' if m[0][0].isupper() else 'file'} {m[1].lower()} {numbers}"
    return _FRACTION.sub(lambda m: f"{int(m[1]) / int(m[2]):.3g}", _ROWS.sub(shift, text))


def plain(text: str, kept) -> str:
    meet = _MEET.fullmatch(text)
    if meet:
        return (f"The two lines meet at {int(meet[1]) / int(meet[2] or 1):.1f} °C, outside the range where an onset is accepted. "
                "Check both intervals.")
    for pattern, words in _PLAIN:
        if re.fullmatch(pattern, text):
            return in_file_rows(re.sub(pattern, words, text), kept)
    return in_file_rows(text, kept)


def run(build, source: Source, curve, task, clean=lambda curve, report: report) -> dict:
    """The 2.1 result with the request it answers. `build` gives (dataset, settings of the engine, file row of each dataset row).
    `omitted` are the file rows that the researcher left out before the calculation."""
    if not curve.confirmed:
        raise ValueError("Confirm the columns and units of this curve first")
    ds, config, kept = build(source, curve, task)
    try:
        report = clean(curve, json.loads(canonical(nt.analyze(ds, config))))
    except ValueError as exc:
        raise ValueError(plain(str(exc), kept)) from None
    omitted = sorted(set(range(task.region[0], task.region[1] + 1)) - set(kept))
    return {"request": request(curve, task), "report": report, "omitted": omitted,
            "warnings": [in_file_rows(w, kept) for w in report["warnings"]] + left_out(omitted), "engine": ENGINE, "digest": digest(report)}


def left_out(omitted):
    return [f"{len(omitted):,} row(s) where the temperature repeats or turns back were left out, as you chose. The file keeps them."] if omitted else []


def kept_rows(first_row, record):
    """File row of each row that the engine got."""
    omitted, count = set(record["omitted"]), len(record["omitted"]) + max((max(s["rows"], default=0) for s in record["report"]["series"]), default=0)
    return [r for r in range(first_row, first_row + count) if r not in omitted] if omitted else range(first_row, first_row + count)


def spans(items, first_row):
    """Scans and passes of the engine in file rows."""
    move = first_row - 1
    return [{**s, "first": s["first"] + move, "last": s["last"] + move, **({"start": s["start"] + move} if "start" in s else {}),
             **({"repeats": [r + move for r in s["repeats"]]} if "repeats" in s else {})} for s in items]


# ---------------------------------------------------------------- saved results
def _close(a, b):
    return a is not None and b is not None and math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)


def _check_result(build, view, source, record, Curve, Task, clean):
    problem = ValueError(f"A saved result does not match its data in {source.name}. The analysis file is damaged or was edited.")
    try:
        curve = Curve(id="check", name="", confirmed=True, **record["request"]["curve"])
        task = Task(id="check", curve="check", **record["request"]["task"])
        report, first = record["report"], curve.pick.first_row
        ds, config, kept = build(source, curve, task)
        omitted = sorted(set(range(task.region[0], task.region[1] + 1)) - set(kept))
        same = (record["digest"] == digest(report) and report["dataset_sha256"] == nt.digest(ds)
                and canonical(clean(curve, {"config": config})["config"]) == canonical(report["config"]) and canonical(request(curve, task)) == canonical(record["request"])
                and record["omitted"] == omitted
                and record["warnings"] == [in_file_rows(w, kept) for w in report["warnings"]] + left_out(omitted))
        shown = view(source, curve)
        for s in report["series"]:
            if s["role"] == "signal":
                measured = shown["curves"][0]
                y = measured["y"] if (measured["name"], measured["unit"]) == (s["name"], s["unit"]) else None
                same = same and len(s["rows"]) == len(s["x"]) == len(s["y"]) and all(
                    _close(shown["t"][kept[r - 1] - first], x) and (y is None or _close(y[kept[r - 1] - first], v)) for r, x, v in zip(s["rows"], s["x"], s["y"]))
    except (KeyError, TypeError, AttributeError, IndexError, ValueError):
        raise problem from None
    if not same:
        raise problem


def check(a, sources: dict, build, view, clean=lambda curve, report: report) -> bool:
    """Refuses results and curves that do not belong to their data. True if another version of the engine made them."""
    curves, tasks = {c.id: c for c in a.curves}, {t.id: t for t in a.tasks}
    if len(curves) != len(a.curves) or len(tasks) != len(a.tasks) or set(a.results) - set(tasks) or set(a.views) - set(curves) \
            or any(t.curve not in curves for t in a.tasks):
        raise ValueError("The analysis file names a curve twice or keeps a result without its curve")

    def source(key, name):
        if key not in sources:
            raise ValueError(f"The source file of {name} is missing")
        return sources[key]

    for c in a.curves:
        source(c.pick.source, c.name)
        if c.id in a.views:
            stored = a.views[c.id]
            try:
                made = type(c)(id="check", name="", **stored["request"])
                same = canonical(view(source(made.pick.source, c.name), made)) == canonical(stored)
            except (KeyError, TypeError, ValueError):
                same = False
            if not same:
                raise ValueError(f"The saved curve {c.name} does not match its file. The analysis file is damaged or was edited.")
    for key, record in a.results.items():
        c = curves[tasks[key].curve]
        _check_result(build, view, source(c.pick.source, c.name), record, type(c), type(tasks[key]), clean)
    return any(r.get("engine") != ENGINE for r in a.results.values())


# ---------------------------------------------------------------- figure and tables
def line(fig, look, name, x, y, rows, unit, axis="y1", role="signal", **more):
    return trace(fig, look, x=x, y=y, rows=rows, label=more.pop("label", look.label), role=role, axis=axis, xUnit="°C", yUnit=unit,
                 xQuantity="Temperature", yQuantity=name, pin={"title": look.label}) | {"marker": "none", "dash": "solid", **more}


MAX_DRAWN = 8000


def thinned(x, y, rows):
    """A long curve for drawing: the first, lowest, highest and last value of each stretch. Gaps stay gaps. Results never use this."""
    n = len(x)
    if n <= MAX_DRAWN:
        return x, y, rows
    width, keep = math.ceil(n / (MAX_DRAWN // 4)), set()
    for a in range(0, n, width):
        part = range(a, min(n, a + width))
        known = [i for i in part if y[i] is not None]
        gap = next((i for i in part if y[i] is None or x[i] is None), None)
        keep.update({part[0], part[-1]} | ({min(known, key=y.__getitem__), max(known, key=y.__getitem__)} if known else set()) | ({gap} if gap is not None else set()))
    at = sorted(keep)
    return [x[i] for i in at], [y[i] for i in at], [rows[i] for i in at]


def _between(s, report):
    """A fitted line from the first to the last interval it belongs to, not over the whole range."""
    cfg, seen = report["config"], next((q for q in report["series"] if q["role"] == "signal" and q["rows"]), None)
    at = dict(zip(seen["rows"], seen["x"])) if seen else {}
    t = [at.get(r) for k in ("a", "b", "c") if k in cfg for r in cfg[k]]
    if len(t) < 4 or None in t or len(s["x"]) != 2 or s["x"][0] == s["x"][1]:
        return s["x"], s["y"]
    slope, x = (s["y"][1] - s["y"][0]) / (s["x"][1] - s["x"][0]), [min(max(t), max(min(t), v)) for v in s["x"]]
    return x, [s["y"][0] + slope * (v - s["x"][0]) for v in x]


def constructions(fig, look, result, first_row, unit, axis, shift=0., names=None):
    """Baselines and marked points of a result that have the unit of the axis."""
    out, kept = [], kept_rows(first_row, result)
    for s in result["report"]["series"]:
        if s["role"] == "signal" or s["unit"] != unit or names and s["name"] not in names:
            continue
        marker = s["role"] == "marker"
        rows = [kept[r - 1] for r in s["rows"]] if len(s["rows"]) == len(s["x"]) else []
        x, y = _between(s, result["report"]) if s["role"] == "baseline" else (s["x"], s["y"])
        out.append(line(fig, look, s["name"], x, [v + shift for v in y], rows, unit, axis, s["role"], inLegend=False,
                        **({"marker": look.marker, "dash": "none", "size": min(20, fig.marker_size * 1.6)} if marker else
                           {"dash": "dash", "width": max(.1, fig.line_width * .7)})))
    return out


def metric(result, start):
    return next((m for m in result["report"]["metrics"] if m["name"].startswith(start)), None)


def results_csv(a, source_names: dict, labels: dict) -> str:
    rows = []
    for c, t, r in a.current():
        report, cfg = r["report"], r["report"]["config"]
        cond = report["conditions"]
        omitted = len(r["omitted"])
        for m in report["metrics"]:
            rows.append([c.name, source_names.get(c.pick.source), c.pick.sheet, c.pick.source, labels[t.method], cfg["direction"],
                         t.region[0], t.region[1], omitted, cond.get("atmosphere"), m["name"], m["value"], m["unit"], report["definition"],
                         "; ".join(r["warnings"]), r["engine"]["algorithm"], r["digest"]])
    if not rows:
        raise ValueError("There is no current result to export")
    return csv_text(["curve", "source_file", "sheet", "source_sha256", "analysis", "direction", "first_file_row", "last_file_row", "rows_left_out",
                     "atmosphere", "result", "value", "unit", "definition", "warnings", "engine", "result_digest"], rows)


def curves_csv(a, source_names: dict) -> str:
    """Measured curves in the units shown, and every calculated signal, row by row."""
    rows, views = [], a.current_views()
    for c in a.curves:
        v = views.get(c.id)
        for s in v["curves"] if v else []:
            rows += [[c.name, s["name"], v["first_row"] + i, t, y, s["unit"]] for i, (t, y) in enumerate(zip(v["t"], s["y"]))]
    for c, _, r in a.current():
        kept = kept_rows(c.pick.first_row, r)
        for s in r["report"]["series"]:
            if s["role"] == "signal" and s["name"].startswith(("Raw", "Smoothed")):
                rows += [[c.name, s["name"], kept[row - 1], t, y, s["unit"]] for row, t, y in zip(s["rows"], s["x"], s["y"])]
    if not rows:
        raise ValueError("There is no curve to export")
    return csv_text(["curve", "signal", "file_row", "temperature_c", "value", "unit"], rows)
