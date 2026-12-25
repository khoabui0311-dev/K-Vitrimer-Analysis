"""One measurement = time, temperature and absolute length of one run, from one sheet or from sheets that follow each other.

The trace, the cycle proposals, the strains and the work are those of VitriFit 2.1 (`vitrifit2.actuation` and
`vitrifit2.actuation_comparison`). Cycle ends are measured points that the researcher confirmed, as places in the trace counted from 1.
"""
from __future__ import annotations

import hashlib
from functools import lru_cache
from typing import Literal

from pydantic import Field, StrictBool, StrictInt, StrictStr

from vitrifit2 import actuation
from vitrifit2.actuation_comparison import _work
from vitrifit3.common import Source, Strict, _sheets, canonical, digest, sheet_cells

ENGINE = actuation.FORMAT
TIME, TEMPERATURE = {"s": "s", "min": "min", "h": "h"}, {"°C": "C", "K": "K"}
LENGTH = {"mm": "mm", "cm": "cm", "µm": "um"}
FORCE, STRESS = "constant_force_cold_area", "constant_nominal_stress_cold_area"


class SheetRows(Strict):
    sheet: StrictStr | None = None
    first_row: StrictInt = Field(ge=1)
    last_row: StrictInt = Field(ge=1)


class Pick(Strict):
    source: StrictStr = Field(pattern="^[0-9a-f]{64}$")
    sheets: list[SheetRows] = Field(min_length=1, max_length=actuation.MAX_WORKBOOK_SHEETS)
    time_column: StrictInt = Field(ge=0, lt=actuation.MAX_COLUMNS)
    temperature_column: StrictInt = Field(ge=0, lt=actuation.MAX_COLUMNS)
    length_column: StrictInt = Field(ge=0, lt=actuation.MAX_COLUMNS)
    time_unit: Literal["", "s", "min", "h"]
    temperature_unit: Literal["", "°C", "K"]
    length_unit: Literal["", "mm", "cm", "µm"]
    decimal_comma: StrictBool = False


class Cycle(Strict):
    number: StrictInt = Field(ge=1)
    start: StrictInt = Field(ge=1)
    hot: StrictInt = Field(ge=1)
    end: StrictInt = Field(ge=1)
    included: StrictBool = True
    reason: StrictStr = Field(default="", max_length=500)
    force_n: float | None = None
    cold_area_mm2: float | None = None
    stress_mpa: float | None = None


class Load(Strict):
    mode: Literal["none", "constant_force_cold_area", "constant_nominal_stress_cold_area"] = "none"
    confirmed: StrictBool = False  # constant tensile load in both directions, area and stress at the cold start


class Measurement(Strict):
    id: StrictStr = Field(pattern="^[A-Za-z0-9_-]{1,64}$")
    name: StrictStr = Field(max_length=200)
    specimen: StrictStr = Field(max_length=80)
    pick: Pick
    cold_c: float | None = None  # the limits that the researcher last searched cycles with
    hot_c: float | None = None
    cycles: list[Cycle] = Field(default_factory=list, max_length=actuation.MAX_CYCLES)
    load: Load = Load()
    evidence: StrictStr = Field(default="", max_length=2000)
    doubts: list[StrictStr] = Field(default_factory=list, max_length=20)
    confirmed: StrictBool = False


def mapping(pick: Pick) -> dict:
    """The column mapping of 2.1. Columns count from 1 there."""
    missing = [n for n, u in (("time", pick.time_unit), ("temperature", pick.temperature_unit), ("length", pick.length_unit)) if not u]
    if missing:
        raise ValueError(f"Choose the unit of {' and '.join(missing)}")
    first, many = pick.sheets[0], len(pick.sheets) > 1
    return {"sheet": None if many else first.sheet, "delimiter": ",", "decimal": "," if pick.decimal_comma else ".",
            "first_row": first.first_row, "last_row": first.last_row, "time_column": pick.time_column + 1,
            "temperature_column": pick.temperature_column + 1, "length_column": pick.length_column + 1, "time_unit": TIME[pick.time_unit],
            "temperature_unit": TEMPERATURE[pick.temperature_unit], "length_unit": LENGTH[pick.length_unit],
            **({"sheet_ranges": [s.model_dump() for s in pick.sheets]} if many else {})}


@lru_cache(maxsize=4)
def _trace(name, data, key):
    pick = Pick.model_validate_json(key)
    names = [s.sheet for s in pick.sheets]
    if len(names) > 1:
        known = [s["sheet"] for s in _sheets(name, data)]
        if len(set(names)) != len(names) or not set(names) <= set(known):
            raise ValueError(f"The chosen sheets are not in {name}")
        actuation.check_sheet_sequence(names, known)
    if sum(s.last_row - s.first_row + 1 for s in pick.sheets) > actuation.MAX_WORKBOOK_ROWS:
        raise ValueError(f"These sheets hold more than {actuation.MAX_WORKBOOK_ROWS:,} rows. Choose fewer sheets.")
    many = len(names) > 1
    tables = ((s.sheet if many else None, s.first_row, s.last_row, enumerate(sheet_cells(name, data, s.sheet)["cells"], 1)) for s in pick.sheets)
    return actuation.trace_from_tables({"sha256": pick.source}, mapping(pick), tables)


def trace(source: Source, pick: Pick) -> dict:
    """The normalized trace of 2.1, built from the file bytes. Do not change the returned object."""
    data = source.data()
    if hashlib.sha256(data).hexdigest() != pick.source:
        raise ValueError(f"{source.name} is not the file this data was read from")
    return _trace(source.name, data, pick.model_dump_json())


def _columns(t: dict) -> dict:
    p = t["points"]
    return {"trace_digest": t["trace_digest"], "rows": [q["source_row"] for q in p],
            **{k: [q[k] for q in p] for k in ("time_s", "temperature_c", "length_mm")},
            "sheets": [{k: s[k] for k in ("sheet", "first_index", "last_index")} for s in t.get("sheet_segments", [])]}


def points(source: Source, pick: Pick) -> dict:
    """The trace for display in s, °C and mm. `sheets` tells which points come from which sheet when there are several."""
    t = trace(source, pick)
    return {**_columns(t), "blank_rows": len(t["skipped_blank_rows"]) + len(t.get("skipped_blank_locations", []))}


def _found(proposal):
    return {"cycles": [{k: c[k] for k in ("number", "start", "hot", "end")} for c in proposal["cycles"]],
            "unfinished": proposal.get("unfinished_excursion", False)}


def find(source: Source, pick: Pick, cold_c: float, hot_c: float) -> dict:
    return _found(actuation.propose_cycles(trace(source, pick)["points"], cold_c, hot_c))


def pairs(source: Source, pick: Pick, first_cycle_number: int = 1) -> dict:
    return _found(actuation.propose_sheet_pairs(trace(source, pick), first_cycle_number))


def _load(m: Measurement, c: Cycle) -> dict:
    """The load of one cycle for the 2.1 engine. Without a confirmed and complete load there is no work."""
    fields = {FORCE: ("force_n", "cold_area_mm2"), STRESS: ("stress_mpa",)}.get(m.load.mode, ())
    values = {k: getattr(c, k) for k in fields}
    if not fields or not m.load.confirmed or not c.included or None in values.values():
        return {"mode": "none"}
    return {"mode": m.load.mode, "confirmed": True, **values}


def request(m: Measurement) -> dict:
    """Everything the cycle results depend on. They are current while this is equal to the request they were made from."""
    return {"pick": m.pick.model_dump(), "cycles": [{**{k: getattr(c, k) for k in ("number", "start", "hot", "end", "included", "reason")},
                                                     "load": _load(m, c)} for c in m.cycles]}


def _build(source: Source, req: dict) -> dict:
    t = trace(source, Pick(**req["pick"]))
    report = actuation.report_from_trace(t, "continuous_cycles", [
        {**{k: c[k] for k in ("number", "start", "hot", "end", "included", "reason")}, "cumulative_hold_h": None} for c in req["cycles"]])
    rows = [{**{k: v for k, v in row.items() if k != "cumulative_hold_h"},
             "work": _work(c["load"], *(row[k]["length_mm"] for k in ("cold_start", "hot_endpoint", "cold_end")))}
            for row, c in zip(report["cycles"], req["cycles"])]
    out = {"request": req, "engine": ENGINE, "points": _columns(t), "cycles": rows, "summary": report["summary"], "warnings": report["warnings"]}
    return {**out, "digest": digest(out)}


def calculate(source: Source, m: Measurement) -> dict:
    if not m.confirmed:
        raise ValueError("Confirm the columns and units of this measurement first")
    if not m.cycles:
        raise ValueError("Define at least one cycle")
    if any(not c.included and not c.reason.strip() for c in m.cycles):
        raise ValueError("Write why a cycle is left out")
    return _build(source, request(m))


def check_result(source: Source, record: dict) -> bool:
    """Refuses stored results that do not belong to the source file. True when another engine version made them.

    The results are ratios of measured lengths, not a fit, so results of this engine version are compared with the definition itself.
    Results of another version are shown as saved, and their points and cycle ends must be those of the file.
    """
    problem = ValueError(f"Saved cycles do not match the data in {source.name}. The analysis file is damaged or was edited.")
    try:
        if record["engine"] == ENGINE:
            if canonical(_build(source, record["request"])) != canonical(record):
                raise problem
            return False
        t = trace(source, Pick(**record["request"]["pick"]))
        ends = [[t["points"][c[k] - 1] for k in ("start", "hot", "end")] for c in record["request"]["cycles"]]
        stored = [[c[k] for k in ("cold_start", "hot_endpoint", "cold_end")] for c in record["cycles"]]
        body = {k: v for k, v in record.items() if k != "digest"}
        if canonical([_columns(t), ends, digest(body)]) != canonical([record["points"], stored, record["digest"]]):
            raise problem
        return True
    except (KeyError, TypeError, AttributeError, IndexError, ValueError):
        raise problem from None
