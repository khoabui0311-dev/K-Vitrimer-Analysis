"""One curve = two columns of one source file. Built from the file bytes on every use, never from edited copies.

`pick` says where the curve is: file rows are numbered from 1, as a spreadsheet shows them. Values are read as text and
turned into numbers by the grammar of the 2.1 workbook. Blank cells and text stay what they are, and the fit refuses
them until the researcher excludes these rows.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import math
import re
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr

from can_relax.core.kinetic_inputs import unqualified_reason
from vitrifit2 import numeric_dataset as nd
from vitrifit2 import numeric_relaxation as nr

MIN_POINTS = 8  # same limit as the 2.1 interface
MAX_SHEETS = 60
_COMMA = re.compile(r"[+-]?\d*,\d+(?:[eE][+-]?\d+)?")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Pick(Strict):
    source: StrictStr = Field(pattern="^[0-9a-f]{64}$")
    sheet: StrictStr | None = None
    first_row: StrictInt = Field(ge=1)
    last_row: StrictInt = Field(ge=1)
    time_column: StrictInt = Field(ge=0, le=16383)
    modulus_column: StrictInt = Field(ge=0, le=16383)
    time_unit: StrictStr
    modulus_unit: StrictStr
    decimal_comma: StrictBool = False


class Curve(Strict):
    id: StrictStr = Field(pattern="^[A-Za-z0-9_-]{1,64}$")
    name: StrictStr = Field(max_length=200)
    series: StrictStr = Field(max_length=80)
    pick: Pick
    temperature: float | None = None
    temperature_unit: Literal["°C", "K"] = "°C"
    start_s: float | None = None
    end_s: float | None = None
    excluded_rows: list[StrictInt] = Field(default_factory=list)
    in_kinetics: StrictBool = True
    evidence: StrictStr = Field(default="", max_length=2000)  # what the file states about this curve, for display
    doubts: list[StrictStr] = Field(default_factory=list, max_length=20)  # what was read but needs the researcher's look
    confirmed: StrictBool = False  # the researcher accepted columns, units and temperature


class Method(Strict):
    model: Literal["Single_KWW", "Maxwell", "Dual_KWW", "Two-Maxwell (Prony)"] = "Single_KWW"
    component: Literal["characteristic", "fast", "slow", ""] = "characteristic"  # "" = two modes, not chosen yet
    plateau_mode: Literal["Zero", "Fit", "Fixed"] = "Zero"
    fixed_plateau_mpa: float | None = None


class Source(Strict):
    name: StrictStr = Field(min_length=1, max_length=255)
    base64: StrictStr

    def data(self) -> bytes:
        try:
            return base64.b64decode(self.base64, validate=True)
        except (binascii.Error, ValueError):
            raise ValueError(f"The contents of {self.name} are damaged") from None


def _whole(value):
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {k: _whole(v) for k, v in value.items()}
    return [_whole(v) for v in value] if isinstance(value, (list, tuple)) else value


def canonical(value) -> str:
    """Canonical JSON in which 120.0 and 120 are one number, because the interface writes 120.0 as 120."""
    return nd.canonical(_whole(value))


def digest(value) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


@lru_cache(maxsize=32)
def _sheet(name, data, sheet):
    return nd.read_sheet(name, data, sheet)


def read_file(source: Source) -> dict:
    """Every sheet as text cells. Nothing is interpreted here."""
    data = source.data()
    first = _sheet(source.name, data, None)
    names = first["sheets"] or [None]
    if len(names) > MAX_SHEETS:
        raise ValueError(f"{source.name} has {len(names)} sheets. Split it into files with up to {MAX_SHEETS} sheets.")
    sheets = [first if n == first["sheet"] else _sheet(source.name, data, n) for n in names]
    return {"name": source.name, "sha256": hashlib.sha256(data).hexdigest(),
            "sheets": [{"sheet": s["sheet"], "cells": s["cells"], "notes": s["notes"]} for s in sheets]}


def _value(text, decimal_comma):
    text = text.strip()
    if not text:
        return None
    number = text.replace(",", ".") if decimal_comma and _COMMA.fullmatch(text) else text
    if nd._NUMBER.fullmatch(number) and math.isfinite(float(number)):
        return float(number)
    return text


def dataset(source: Source, pick: Pick) -> dict:
    """The curve as a 2.1 workbook dataset. Row 1 of the dataset is `pick.first_row` of the file."""
    data = source.data()
    if hashlib.sha256(data).hexdigest() != pick.source:
        raise ValueError(f"{source.name} is not the file this curve was read from")
    cells = _sheet(source.name, data, pick.sheet)["cells"]
    width = len(cells[0]) if cells else 0
    if pick.time_column == pick.modulus_column:
        raise ValueError("Time and modulus must be different columns")
    if max(pick.time_column, pick.modulus_column) >= width or not pick.first_row <= pick.last_row <= len(cells):
        raise ValueError(f"The chosen columns or rows are not in {source.name}")
    rows = [[_value(r[c], pick.decimal_comma) for c in (pick.time_column, pick.modulus_column)]
            for r in cells[pick.first_row - 1:pick.last_row]]
    while rows and rows[-1] == [None, None]:  # a shorter curve beside a longer one
        rows.pop()
    if not rows:
        raise ValueError("These columns are empty")
    place = [pick.source, pick.sheet, pick.first_row, len(rows), pick.time_column, pick.modulus_column]
    return nd.check_dataset({
        "format": nd.FORMAT,
        "workbook": {"id": digest(place),
                     "source": {"name": source.name, "sheet": pick.sheet, "sha256": pick.source}},
        "columns": [{"id": "time", "name": "Time", "unit": pick.time_unit, "quantity": "Time"},
                    {"id": "modulus", "name": "Relaxation modulus", "unit": pick.modulus_unit, "quantity": "Relaxation modulus"}],
        "rows": rows, "display": {"x": "time", "y1": "modulus", "y2": None}})


def points(source: Source, pick: Pick) -> dict:
    """The curve for display in seconds and MPa. Cells without a number are gaps."""
    ds = dataset(source, pick)
    rules = [nd.conversion("Time", pick.time_unit), nd.conversion("Relaxation modulus", pick.modulus_unit)]
    out = [[nd.convert_value(v, rule, f"Row {pick.first_row + i}") if isinstance(v, float) else None for v, rule in zip(row, rules)]
           for i, row in enumerate(ds["rows"])]
    return {"dataset_id": ds["workbook"]["id"], "rows": [pick.first_row + i for i in range(len(out))],
            "time_s": [r[0] for r in out], "modulus_mpa": [r[1] for r in out]}


def request(curve: Curve, method: Method) -> dict:
    """Everything a fit depends on. A fit is current while this is equal to the request it was made from."""
    return {"pick": curve.pick.model_dump(), "temperature": curve.temperature, "temperature_unit": curve.temperature_unit,
            "start_s": curve.start_s, "end_s": curve.end_s, "excluded_rows": sorted(curve.excluded_rows),
            "method": method.model_dump()}


def _list(rows):
    return ", ".join(map(str, rows[:5])) + (f" and {len(rows) - 5} more" if len(rows) > 5 else "")


def mapping(source: Source, req: dict) -> tuple[dict, dict]:
    """(dataset, mapping of the 2.1 engine) with every refusal in the row numbers of the file."""
    pick = Pick(**req["pick"])
    ds = dataset(source, pick)
    shown = points(source, pick)
    if req["temperature"] is None:
        raise ValueError("Enter the test temperature")
    excluded = set(req["excluded_rows"])
    if len(excluded) != len(req["excluded_rows"]) or not excluded <= set(shown["rows"]):
        raise ValueError("An excluded row is outside this curve")
    kept = [(r, t, g) for r, t, g in zip(shown["rows"], shown["time_s"], shown["modulus_mpa"]) if r not in excluded]
    missing = [r for r, t, _ in kept if t is None]
    if missing:
        raise ValueError(f"No time in file row(s) {_list(missing)}. Exclude these rows or correct the file.")
    times = [t for _, t, _ in kept]
    if not times:
        raise ValueError("All rows are excluded")
    start = min(times) if req["start_s"] is None else req["start_s"]
    end = max(times) if req["end_s"] is None else req["end_s"]
    window = [(r, g) for r, t, g in kept if start <= t <= end]
    bad = [r for r, g in window if g is None or g <= 0]
    if bad:
        raise ValueError(f"No positive modulus in file row(s) {_list(bad)}. Exclude these rows or narrow the time window.")
    if len(window) < MIN_POINTS:
        raise ValueError(f"The time window holds {len(window)} points. A fit needs at least {MIN_POINTS}.")
    method = req["method"]
    if not method["component"]:
        raise ValueError("Choose the fast or the slow relaxation time")
    fixed = method["plateau_mode"] == "Fixed"
    if fixed and method["fixed_plateau_mpa"] is None:
        raise ValueError("Enter the fixed plateau in MPa")
    return ds, {"time": "time", "modulus": "modulus", "temperature": req["temperature"], "temperature_unit": req["temperature_unit"],
                "first_row": 1, "last_row": len(ds["rows"]), "start_s": start, "end_s": end,
                "excluded_rows": sorted(r - pick.first_row + 1 for r in excluded),
                **{k: method[k] for k in ("model", "component", "plateau_mode")},
                **({"fixed_plateau_mpa": method["fixed_plateau_mpa"]} if fixed else {})}


def fit(source: Source, curve: Curve, method: Method) -> dict:
    """The 2.1 fit, with the request it answers."""
    if not curve.confirmed:
        raise ValueError("Confirm the columns, units and temperature of this curve first")
    req = request(curve, method)
    out = nr.preview(*mapping(source, req))
    return {"request": req, "unqualified": unqualified(out), **{k: v for k, v in out.items() if k not in ("saved", "csv")},
            "fit_digest": digest([out["mapping"], out["results"]])}


def unqualified(fit: dict):
    """Why this time may not enter a regression without the researcher's choice, by the shared rule. None if nothing is flagged."""
    return unqualified_reason({"model": fit["mapping"]["model"], "results": fit["results"]})


def check_fit(source: Source, record: dict) -> None:
    """A stored fit must still be about the data in its source file. Nothing is fitted again."""
    problem = ValueError(f"A saved fit does not match its data in {source.name}. The analysis file is damaged or was edited.")
    try:
        req = request(Curve(id="check", name="", series="", **{k: v for k, v in record["request"].items() if k != "method"}),
                      Method(**record["request"]["method"]))
        ds, rule = mapping(source, req)
        clean, t, g, mask = nr.check_mapping(rule, ds)
        expected = {"workbook_id": ds["workbook"]["id"], "mapping": clean, "time_s": t.tolist(), "modulus_mpa": g.tolist(),
                    "mask": mask.tolist(), "selection": nr._selection(clean, mask),
                    "fit_digest": digest([clean, record["results"]]), "unqualified": unqualified(record)}
        stored = {k: record[k] for k in expected}
        grid = nr.with_grid({**record})["grid"]
    except (KeyError, TypeError, AttributeError, IndexError, ValueError):
        raise problem from None
    if req != record["request"] or canonical([expected, grid]) != canonical([stored, record["grid"]]):
        raise problem
