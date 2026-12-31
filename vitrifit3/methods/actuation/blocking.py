"""Blocking force: the force that a specimen of fixed length builds up while it is heated.

VitriFit 2.1 has no such calculation. The definition was chosen by the owner on 25 December 2026: the highest measured force minus the
force at the first point, and as stress that rise divided by the initial cross-section. Nothing is smoothed. Independent
qualification is pending.
"""
from __future__ import annotations

import hashlib
import math
from typing import Literal

from pydantic import Field, StrictBool, StrictInt, StrictStr

from vitrifit2.actuation import MAX_COLUMNS, MAX_ROWS, _number
from vitrifit3.common import Source, Strict, canonical, digest, sheet_cells

ENGINE = "vitrifit3-blocking-force-v1"
DEFINITION = ("Blocking force is the highest measured force minus the force at the first point. Blocking stress is that rise "
              "divided by the initial cross-section, width × thickness.")
NEWTON = {"N": 1, "mN": .001}


class ForcePick(Strict):
    source: StrictStr = Field(pattern="^[0-9a-f]{64}$")
    sheet: StrictStr | None = None
    first_row: StrictInt = Field(ge=1)
    last_row: StrictInt = Field(ge=1)
    temperature_column: StrictInt = Field(ge=0, lt=MAX_COLUMNS)
    force_column: StrictInt = Field(ge=0, lt=MAX_COLUMNS)
    temperature_unit: Literal["", "°C", "K"]
    force_unit: Literal["", "N", "mN"]
    decimal_comma: StrictBool = False


class Blocking(Strict):
    id: StrictStr = Field(pattern="^[A-Za-z0-9_-]{1,64}$")
    name: StrictStr = Field(max_length=200)
    specimen: StrictStr = Field(max_length=80)
    pick: ForcePick
    width_mm: float | None = Field(default=None, gt=0)
    thickness_mm: float | None = Field(default=None, gt=0)
    evidence: StrictStr = Field(default="", max_length=2000)
    doubts: list[StrictStr] = Field(default_factory=list, max_length=20)
    confirmed: StrictBool = False


def request(b: Blocking) -> dict:
    return {"pick": b.pick.model_dump(), "width_mm": b.width_mm, "thickness_mm": b.thickness_mm}


def _points(source: Source, pick: ForcePick) -> dict:
    data = source.data()
    if hashlib.sha256(data).hexdigest() != pick.source:
        raise ValueError(f"{source.name} is not the file this data was read from")
    if not pick.temperature_unit or not pick.force_unit:
        raise ValueError("Choose the units of temperature and force")
    if pick.temperature_column == pick.force_column:
        raise ValueError("Temperature and force must be different columns")
    cells = sheet_cells(source.name, data, pick.sheet)["cells"]
    width = len(cells[0]) if cells else 0
    if max(pick.temperature_column, pick.force_column) >= width or not 1 <= pick.first_row <= pick.last_row <= len(cells):
        raise ValueError(f"The chosen columns or rows are not in {source.name}")
    if pick.last_row - pick.first_row >= MAX_ROWS:
        raise ValueError(f"Choose up to {MAX_ROWS:,} rows")
    rows, temperature, force = [], [], []
    for n, cell in enumerate(cells[pick.first_row - 1:pick.last_row], pick.first_row):
        if not any(c.strip() for c in cell):
            continue
        t, f = (_number(cell[i], n, "," if pick.decimal_comma else ".") for i in (pick.temperature_column, pick.force_column))
        t -= 273.15 if pick.temperature_unit == "K" else 0
        if t <= -273.15:
            raise ValueError(f"Row {n}: the temperature is below absolute zero")
        rows.append(n)
        temperature.append(t)
        force.append(f * NEWTON[pick.force_unit])
    if len(rows) < 3:
        raise ValueError("At least three measured points are needed")
    return {"rows": rows, "temperature_c": temperature, "force_n": force}


def measured(source: Source, pick: ForcePick) -> dict:
    """Temperature in °C and force in N as measured. Needs no size and no confirmation."""
    return _points(source, pick)


def _build(source: Source, req: dict) -> dict:
    p = _points(source, ForcePick(**req["pick"]))
    force, temperature = p["force_n"], p["temperature_c"]
    if req["width_mm"] is None or req["thickness_mm"] is None:
        raise ValueError("Enter the width and thickness of the specimen")
    area = req["width_mm"] * req["thickness_mm"]
    if not area or not math.isfinite(area):  # a product of two possible numbers can still leave the number range
        raise ValueError("The cross-section, width × thickness, is outside the number range. Check the width and thickness in mm.")
    top = force.index(max(force))  # the first of equal highest points
    at = lambda i: {"source_row": p["rows"][i], "temperature_c": temperature[i], "force_n": force[i]}
    rise = force[top] - force[0]
    if not math.isfinite(rise / area):
        raise ValueError("The stress is outside the number range")
    warnings = []
    if force[0] < 0:
        warnings.append("The force at the first point is negative, so the specimen was not under tension there. The rise counts from that value.")
    if top == 0:
        warnings.append("The force never rises above the first point, so there is no blocking force.")
    if temperature[top] < temperature[0]:
        warnings.append("The highest force lies below the starting temperature. Check the chosen rows.")
    if top == len(force) - 1:
        warnings.append("The highest force is the last point, so the force may not have reached its maximum.")
    out = {"request": req, "engine": ENGINE, "points": p, "start": at(0), "peak": at(top), "area_mm2": area,
           "blocking_force_n": rise, "blocking_stress_mpa": rise / area, "warnings": warnings}
    return {**out, "digest": digest(out)}


def calculate(source: Source, b: Blocking) -> dict:
    if not b.confirmed:
        raise ValueError("Confirm the columns, units and size of this measurement first")
    return _build(source, request(b))


def check_result(source: Source, record: dict) -> bool:
    problem = ValueError(f"A saved blocking force does not match the data in {source.name}. The analysis file is damaged or was edited.")
    try:
        if record["engine"] == ENGINE:
            if canonical(_build(source, record["request"])) != canonical(record):
                raise problem
            return False
        body = {k: v for k, v in record.items() if k != "digest"}
        if canonical([_points(source, ForcePick(**record["request"]["pick"])), digest(body)]) != canonical([record["points"], record["digest"]]):
            raise problem
        return True
    except (KeyError, TypeError, AttributeError, IndexError, ValueError):
        raise problem from None
