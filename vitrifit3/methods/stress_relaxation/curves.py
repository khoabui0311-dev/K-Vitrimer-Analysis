"""One curve = two columns of one source file. Built from the file bytes on every use, never from edited copies.

`pick` says where the curve is: file rows are numbered from 1, as a spreadsheet shows them. Values are read as text and
turned into numbers by the grammar of the 2.1 workbook. Blank cells and text stay what they are, and the fit refuses
them until the researcher excludes these rows.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import Field, StrictBool, StrictInt, StrictStr

from can_relax.core.kinetic_inputs import unqualified_reason
from vitrifit2 import numeric_dataset as nd
from vitrifit2 import numeric_relaxation as nr
from vitrifit3.common import Source, Strict, canonical, digest, source_of, table

MIN_POINTS = 8  # same limit as the 2.1 interface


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
    time_zero: float | None = None  # t0 chosen by the researcher, in the time and unit of the file; None: the zero of the file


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
    loading: float | None = None  # where the file itself shows the start of the loading, as a suggestion for time_zero
    confirmed: StrictBool = False  # the researcher accepted columns, units and temperature


class Method(Strict):
    model: Literal["Single_KWW", "Maxwell", "Dual_KWW", "Two-Maxwell (Prony)"] = "Single_KWW"
    component: Literal["characteristic", "fast", "slow", ""] = "characteristic"  # "" = two modes, not chosen yet
    plateau_mode: Literal["Zero", "Fit", "Fixed"] = "Zero"
    fixed_plateau_mpa: float | None = None


def dataset(source: Source, pick: Pick) -> dict:
    """The curve as a 2.1 workbook dataset. Row 1 of the dataset is `pick.first_row` of the file."""
    if pick.time_column == pick.modulus_column:
        raise ValueError("Time and modulus must be different columns")
    ds = table(source, pick.source, pick.sheet, pick.first_row, pick.last_row, pick.decimal_comma, [
        {"id": "time", "at": pick.time_column, "name": "Time", "unit": pick.time_unit, "quantity": "Time"},
        {"id": "modulus", "at": pick.modulus_column, "name": "Relaxation modulus", "unit": pick.modulus_unit,
         "quantity": "Relaxation modulus"}])
    if pick.time_zero is None:
        return ds
    zero, rows = Decimal(repr(pick.time_zero)), []
    for t, g in ds["rows"]:
        if isinstance(t, float):
            t = float(Decimal(repr(t)) - zero)  # decimal, so that 1005.698 - 1005.598 is 0.1
        rows.append([t, g])
    return nd.check_dataset({**ds, "rows": rows, "workbook": {**ds["workbook"], "id": digest([ds["workbook"]["id"], pick.time_zero])}})


def points(source: Source, pick: Pick) -> dict:
    """The curve for display in seconds and MPa. Cells without a number are gaps."""
    ds = dataset(source, pick)
    rules = [nd.conversion("Time", pick.time_unit), nd.conversion("Relaxation modulus", pick.modulus_unit)]
    out = [[nd.convert_value(v, rule, f"Row {pick.first_row + i}") if isinstance(v, float) else None for v, rule in zip(row, rules)]
           for i, row in enumerate(ds["rows"])]
    return {"dataset_id": ds["workbook"]["id"], "rows": [pick.first_row + i for i in range(len(out))],
            "time_s": [r[0] for r in out], "modulus_mpa": [r[1] for r in out]}


def measured(curve: Curve, sources: dict) -> dict:
    """The points of the file in seconds and MPa. Needs the columns and their units, and nothing that only a fit needs."""
    lacking = [n for n, u in (("time", curve.pick.time_unit), ("modulus", curve.pick.modulus_unit)) if not u]
    if lacking:
        raise ValueError(f"Choose the unit of {' and '.join(lacking)}")
    return points(source_of(sources, curve.pick.source, curve.name or curve.id), curve.pick)


def request(curve: Curve, method: Method) -> dict:
    """Everything a fit depends on. A fit is current while this is equal to the request it was made from."""
    pick = curve.pick.model_dump()
    if pick["time_zero"] is None:  # as the interface and older files write it
        del pick["time_zero"]
    return {"pick": pick, "temperature": curve.temperature, "temperature_unit": curve.temperature_unit,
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
    after = [t for t in times if t >= 0] if pick.time_zero is not None else times
    if not after:
        raise ValueError("Every point lies before t₀. Choose an earlier t₀.")
    start = min(after) if req["start_s"] is None else req["start_s"]
    if pick.time_zero is not None and start < 0:
        raise ValueError("The time window starts before t₀")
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
