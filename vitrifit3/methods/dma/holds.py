"""One isothermal hold = a time sweep at one temperature: how much of E′, E″ or tan δ is kept, and how fast it changes.

Every number comes from `vitrifit_dma.protocols`, the protocol engine of 2.1. Values are averaged by its rule: only holds with
the same settings and the same measured temperature, or one within the tolerance of the researcher.
"""
from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field, StrictBool, StrictInt, StrictStr

from vitrifit3.common import Source, Strict, canonical, digest, table
from vitrifit_dma import protocols as P

Column = Annotated[StrictInt, Field(ge=0, le=16383)]
SIGNALS = ("storage", "loss", "tan_delta")


class HoldPick(Strict):
    source: StrictStr = Field(pattern="^[0-9a-f]{64}$")
    sheet: StrictStr | None = None
    first_row: StrictInt = Field(ge=1)
    last_row: StrictInt = Field(ge=1)
    decimal_comma: StrictBool = False
    time_column: Column
    time_unit: StrictStr
    temperature_column: Column | None = None
    temperature_unit: StrictStr = ""
    storage_column: Column | None = None
    storage_unit: StrictStr = ""
    loss_column: Column | None = None
    loss_unit: StrictStr = ""
    tan_column: Column | None = None


class HoldRecipe(Strict):
    """The settings of the engine. Times are in the time unit of the file, temperatures in its temperature unit."""
    signal: Literal["", "storage", "loss", "tan_delta"] = ""
    start: float | None = None
    duration: float | None = Field(default=None, gt=0)
    reference_time: float | None = None
    method: Literal["", "exact_row", "linear_consecutive"] = ""
    max_step: float | None = Field(default=None, gt=0)
    evaluation_times: list[float] = Field(default_factory=list, max_length=20)
    slope_interval: Annotated[list[float], Field(min_length=2, max_length=2)] | None = None
    temperature_setpoint: float | None = None
    drift_limit: float | None = Field(default=None, gt=0)


class Hold(Strict):
    id: StrictStr = Field(pattern="^[A-Za-z0-9_-]{1,64}$")
    name: StrictStr = Field(max_length=200)
    material: StrictStr = Field(default="", max_length=80)
    pick: HoldPick
    modulus_kind: Literal["tensile", "shear"] = "tensile"
    excluded_rows: list[StrictInt] = Field(default_factory=list)
    recipe: HoldRecipe = Field(default_factory=HoldRecipe)
    included: StrictBool = True
    doubts: list[StrictStr] = Field(default_factory=list, max_length=20)
    confirmed: StrictBool = False


def request(h: Hold) -> dict:
    return {"pick": h.pick.model_dump(), "modulus_kind": h.modulus_kind, "excluded_rows": sorted(h.excluded_rows), "recipe": h.recipe.model_dump()}


def included(a) -> list:
    """(hold, record) of every hold with a current result that enters figures and tables."""
    return [(h, a.hold_results[h.id]) for h in a.holds
            if h.included and h.id in a.hold_results and a.hold_results[h.id].get("request") == request(h) and a.hold_results[h.id]["result"]]


def columns(source: Source, pick: HoldPick) -> tuple[list[int], dict, dict]:
    """(row numbers of the file, {role: cells}, {role: unit})."""
    parts = [(role, at, unit) for role, at, unit in (
        ("time", pick.time_column, pick.time_unit), ("temperature", pick.temperature_column, pick.temperature_unit), ("storage", pick.storage_column, pick.storage_unit),
        ("loss", pick.loss_column, pick.loss_unit), ("tan_delta", pick.tan_column, "1")) if at is not None]
    if len({p[1] for p in parts}) != len(parts):
        raise ValueError("Each quantity needs its own column")
    if not any(p[0] in SIGNALS for p in parts):
        raise ValueError("Choose a column for E′, E″ or tan δ")
    for role, _, unit in parts:
        if unit not in P.UNIT_CHOICES[role]:
            raise ValueError(f"Choose the unit of the {P.ROLE_QUANTITY[role]} column")
    ds = table(source, pick.source, pick.sheet, pick.first_row, pick.last_row, pick.decimal_comma,
               [{"id": role, "at": at, "name": P.ROLE_QUANTITY[role], "unit": unit, "quantity": P.ROLE_QUANTITY[role]} for role, at, unit in parts])
    return ([pick.first_row + i for i in range(len(ds["rows"]))], {p[0]: [r[k] for r in ds["rows"]] for k, p in enumerate(parts)},
            {p[0]: p[2] for p in parts})


def _refused(role, v):
    """Why the 2.1 import refuses this cell, or None. An empty cell is a gap and no error."""
    if isinstance(v, str):
        return "with text"
    if v is not None and role == "storage" and v <= 0:
        return "with a storage modulus at or below zero"
    if v is not None and role in ("loss", "tan_delta") and v < 0:
        return "with a loss modulus or tan δ below zero"
    return None


def unusable(source: Source, h: Hold) -> list[dict]:
    rows, cells, _ = columns(source, h.pick)
    left, found = set(h.excluded_rows), {}
    for i, row in enumerate(rows):
        reason = next((r for role, v in cells.items() if (r := _refused(role, v[i]))), None)
        if reason and row not in left:
            found.setdefault(reason, []).append(row)
    return [{"reason": k, "rows": v} for k, v in found.items()]


def build(source: Source, req: dict) -> dict:
    """The dataset of the 2.1 protocol engine. A row that is left out becomes a gap, so nothing is read across it."""
    pick, left = HoldPick(**req["pick"]), set(req["excluded_rows"])
    rows, cells, units = columns(source, pick)
    if len(left) != len(req["excluded_rows"]) or not left <= set(rows):
        raise ValueError("An excluded row is outside this measurement")
    data = {role: [None if row in left else v for row, v in zip(rows, values)] for role, values in cells.items()}
    for role, values in data.items():
        bad = next(((row, r) for row, v in zip(rows, values) if (r := _refused(role, v))), None)
        if bad:
            raise ValueError(f"File row {bad[0]} is a row {bad[1]}. Leave this row out or correct the file.")
    if units.get("temperature") == "K" and any(v is not None and v <= 0 for v in data["temperature"]):
        raise ValueError("Kelvin temperatures must be positive")
    out = {"schema": P.DATA_SCHEMA, "dataset_id": "hold", "label": "hold", "row_ids": [str(r) for r in rows], "columns": data, "declared_units": units,
           "modulus_kind": req["modulus_kind"], "symbols": P.MODULUS_KINDS[req["modulus_kind"]], "source": {"original_sha256": pick.source}}
    return out | {"data_sha256": P.digest({k: out[k] for k in ("row_ids", "columns", "declared_units", "modulus_kind")})}


def _curve(data):
    return {"rows": [int(r) for r in data["row_ids"]], "units": data["declared_units"], **data["columns"]}


def _signature(record):
    return digest({k: v for k, v in record.items() if k != "result_digest"})


def recipe_of(req):
    """The settings in the form of the engine. What was not chosen is absent, and the engine names it."""
    r = {k: v for k, v in req["recipe"].items() if v not in (None, "", [])}
    return r if r.get("method") == "linear_consecutive" else {k: v for k, v in r.items() if k != "max_step"}


def analyze(source: Source, h: Hold) -> dict:
    """The 2.1 results. While a setting is missing, the record holds the curve and says what to choose."""
    if not h.confirmed:
        raise ValueError("Confirm the columns and units of this hold first")
    req = request(h)
    data, result, reason = build(source, req), None, None
    try:
        result = P.analyze_hold(data, recipe_of(req))
    except P.ProtocolError as exc:
        reason = str(exc)
    record = {"request": req, "engine_version": P.PROTOCOL_VERSION, "data_sha256": data["data_sha256"], "curve": _curve(data), "result": result, "reason": reason,
              "rows": P.hold_summary_rows(result) + P.hold_temperature_rows(result) if result else []}
    return {**record, "result_digest": _signature(record)}


def summary(a) -> list[dict]:
    """Mean and SD (n − 1) per material. The engine withholds a mean when settings or measured temperatures differ, and says why."""
    out, names, done = [], {h.id: h.name for h in a.holds}, included(a)
    for material in dict.fromkeys(h.material.strip() for h, _ in done if h.material.strip()):
        rows = []
        for h, record in done:
            if h.material.strip() != material:
                continue
            res = record["result"]
            found = P._hold_pool_keys(res, P.hold_summary_rows(res))
            reasons = [f"{r['label']}: {r['reason']}" for r in found if not r["valid"]]
            rows.append({"sample_id": h.id, "status": "invalid" if reasons else "valid", "reasons": reasons, "results": found,
                         "modulus_kind": h.modulus_kind, "measured_temperature": res["measured_temperature"]})
        report = P._batch_report("hold", None, None, rows, {}, {}, [], P.temperature_tolerance(a.hold_tolerance_c))
        left = [r["sample_id"] for r in rows if r["status"] == "invalid"]
        for m in report["summaries"]:
            reason = m["reason"]
            for i in sorted(names, key=len, reverse=True):  # the engine names a hold by its id
                reason = reason and reason.replace(i, names[i])
            out.append({"material": material, "label": m["label"], "quantity": "", "definition_id": m["definition_id"], **{k: m[k] for k in ("unit", "valid", "mean", "sd", "n")},
                        "reason": reason, "samples": [names[i] for i in m["samples"] or []], "skipped": [names[i] for i in [*(m["skipped"] or []), *left]]})
    return out


def check_holds(a, sources: dict) -> bool:
    """Refuses results that do not belong to their data. True if another version of the engine made them."""
    ids = [h.id for h in a.holds]
    if len(set(ids)) != len(ids) or set(a.hold_results) - set(ids):
        raise ValueError("The analysis file names a hold twice or keeps a result without its hold")
    for h in a.holds:
        if h.pick.source not in sources:
            raise ValueError(f"The source file of {h.name or h.id} is missing")
        record = a.hold_results.get(h.id)
        if record is None:
            continue
        try:
            data = build(sources[record["request"]["pick"]["source"]], record["request"])
            same = (record["result_digest"] == _signature(record) and record["data_sha256"] == data["data_sha256"]
                    and canonical(record["curve"]) == canonical(_curve(data)))
        except (KeyError, TypeError, AttributeError, IndexError, ValueError):
            same = False
        if not same:
            raise ValueError(f"The saved result of {h.name or h.id} does not match its data. The analysis file is damaged or was edited.")
    return any(r["engine_version"] != P.PROTOCOL_VERSION for r in a.hold_results.values())


def rows_csv(a) -> list[list]:
    return [[h.material, h.name, r["label"], r["quantity"], r["value"], r["unit"], r["valid"], r["reason"], r.get("time_s"), r.get("source_rows"), r["definition_id"],
             h.pick.source, record["data_sha256"], " ".join(map(str, h.excluded_rows)), " | ".join(record["result"]["warnings"]), record["engine_version"]]
            for h, record in included(a) for r in record["rows"]]
