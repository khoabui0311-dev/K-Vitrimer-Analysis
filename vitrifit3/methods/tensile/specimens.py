"""One tensile test = columns of one source file, the size of the specimen, what the researcher measures, and the result.

Every number comes from `vitrifit_dma.tensile` and `vitrifit_dma.tensile_mechanics`, the engines of the DMA & Tensile Studio
in 2.1. The curve is built from the file bytes on every use. Its row IDs are the row numbers of the file.
"""
from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field, StrictBool, StrictInt, StrictStr

from vitrifit3.common import Source, Strict, canonical, digest, table
from vitrifit_dma import engine, tensile, tensile_compare, tensile_cyclic
from vitrifit_dma import tensile_mechanics as tm
from vitrifit_dma.vendor import kpa_tensile_mech as mech
from vitrifit_dma.vendor.kpa_tensile_mech import MechError

MAX_SPECIMENS = 60
Column = Annotated[StrictInt, Field(ge=0, le=16383)]
Row = Annotated[StrictInt, Field(ge=1)]
Size = Annotated[float, Field(gt=0)]
CURVE = ("strain", "stress_pa")


class Pick(Strict):
    source: StrictStr = Field(pattern="^[0-9a-f]{64}$")
    sheet: StrictStr | None = None
    first_row: Row
    last_row: Row
    decimal_comma: StrictBool = False
    stress_from: Literal["force", "stress"]
    stress_column: Column  # the column that `stress_from` names
    stress_unit: StrictStr
    strain_from: Literal["length", "displacement", "strain"]
    strain_column: Column
    strain_unit: StrictStr
    time_column: Column | None = None  # only for loading cycles, to give their duration and the rests between them
    time_unit: StrictStr = ""


class Window(Strict):
    strain_low: float
    strain_high: float


class Specimen(Strict):
    id: StrictStr = Field(pattern="^[A-Za-z0-9_-]{1,64}$")
    name: StrictStr = Field(max_length=200)
    material: StrictStr = Field(default="", max_length=80)
    pick: Pick
    width_mm: Size | None = None
    thickness_mm: Size | None = None
    length_mm: Size | None = None  # L0
    excluded_rows: list[StrictInt] = Field(default_factory=list)
    modulus: Window | None = None
    break_row: Row | None = None  # the measured row that the researcher marks. Nothing finds it automatically.
    mechanics: dict[StrictStr, Any] = Field(default_factory=tm.default_mechanics)
    included: StrictBool = True
    doubts: list[StrictStr] = Field(default_factory=list, max_length=20)
    confirmed: StrictBool = False


class Measures(Strict):
    """One choice for every specimen, so that materials compare like with like."""
    strain: Literal["engineering", "true"] = "engineering"
    stress: Literal["engineering", "true"] = "engineering"
    window: Window | None = None  # work and mean stress of every specimen between the same two strains


class CycleCompare(Strict):
    """Which cycle of each specimen is compared, and how alike the peak strains must be."""
    cycle: StrictInt = Field(default=1, ge=1)
    target_peak_strain: float | None = None
    peak_tolerance: float = Field(default=0, ge=0)


class Cyclic(Strict):
    """A specimen whose test loads and unloads. Pick, size and rows are those of any tensile test."""
    specimen: Specimen
    recipe: dict[StrictStr, Any] = Field(default_factory=tensile_cyclic.default_recipe)


class Tensile(Strict):
    specimens: list[Specimen] = Field(default_factory=list, max_length=MAX_SPECIMENS)
    measures: Measures = Field(default_factory=Measures)
    basis: Literal["raw", "corrected"] = "raw"  # which curve enters tables and figures
    representatives: dict[StrictStr, StrictStr] = Field(default_factory=dict)  # material -> the specimen that the researcher chose
    results: dict[StrictStr, dict[str, Any]] = Field(default_factory=dict)
    cyclic: list[Cyclic] = Field(default_factory=list, max_length=tensile_cyclic.MAX_CYCLIC)
    cyclic_results: dict[StrictStr, dict[str, Any]] = Field(default_factory=dict)
    cycle_compare: CycleCompare = Field(default_factory=CycleCompare)

    def current(self) -> dict:
        """Results that still answer the settings on screen, by specimen."""
        return {s.id: self.results[s.id] for s in self.specimens
                if s.id in self.results and self.results[s.id].get("request") == request(s, self.measures)}

    def included(self) -> list:
        """(specimen, result) of everything that enters figures and tables."""
        found = self.current()
        return [(s, found[s.id]) for s in self.specimens if s.included and s.id in found]


def request(s: Specimen, measures: Measures) -> dict:
    """Everything a result depends on. A result is current while this is equal to the request it was made from."""
    return {"pick": s.pick.model_dump(), "width_mm": s.width_mm, "thickness_mm": s.thickness_mm, "length_mm": s.length_mm,
            "excluded_rows": sorted(s.excluded_rows), "modulus": s.modulus and s.modulus.model_dump(), "break_row": s.break_row,
            "mechanics": s.mechanics, "measures": measures.model_dump()}


def recipe_of(req: dict) -> dict:
    return {"modulus": req["modulus"], "break_row_id": None if req["break_row"] is None else str(req["break_row"])}


def columns(source: Source, pick: Pick) -> tuple[list[int], dict]:
    """(row numbers of the file, {"stress": cells, "strain": cells}) as the file has them."""
    if pick.stress_column == pick.strain_column:
        raise ValueError("Stress and strain need their own columns")
    parts = [("stress", pick.stress_column, pick.stress_unit, pick.stress_from.capitalize()),
             ("strain", pick.strain_column, pick.strain_unit, pick.strain_from.capitalize())]
    if pick.time_column is not None:
        parts.append(("time", pick.time_column, pick.time_unit, "Time"))
        if pick.time_column in (pick.stress_column, pick.strain_column):
            raise ValueError("Time needs its own column")
    ds = table(source, pick.source, pick.sheet, pick.first_row, pick.last_row, pick.decimal_comma,
               [{"id": role, "at": at, "name": quantity, "unit": unit, "quantity": quantity} for role, at, unit, quantity in parts])
    return [pick.first_row + i for i in range(len(ds["rows"]))], {p[0]: [r[k] for r in ds["rows"]] for k, p in enumerate(parts)}


def unusable(source: Source, s: Specimen) -> list[dict]:
    """Rows without a number. They stay in the file. Only the researcher leaves them out."""
    rows, cells = columns(source, s.pick)
    left = set(s.excluded_rows)
    found = [r for i, r in enumerate(rows) if r not in left and any(not isinstance(v[i], float) for v in cells.values())]
    return [{"reason": "without a number", "rows": found}] if found else []


def build(source: Source, req: dict) -> dict:
    """The curve of the 2.1 engine in Pa and mm/mm."""
    pick, left = Pick(**req["pick"]), set(req["excluded_rows"])
    rows, cells = columns(source, pick)
    if len(left) != len(req["excluded_rows"]) or not left <= set(range(pick.first_row, pick.last_row + 1)):
        raise ValueError("An excluded row is outside this test")
    keep = [i for i, r in enumerate(rows) if r not in left]
    text = next((rows[i] for i in keep for v in cells.values() if isinstance(v[i], str)), None)
    if text is not None:
        raise ValueError(f"File row {text} holds text where a number is expected. Leave this row out or correct the file.")
    return tensile.build_trace(
        sample_id="specimen", label="specimen", row_ids=[str(rows[i]) for i in keep],
        geometry={"width_mm": req["width_mm"], "thickness_mm": req["thickness_mm"], "gauge_length_mm": req["length_mm"]},
        stress_source=pick.stress_from, strain_source=pick.strain_from,
        **({"time": [cells["time"][i] for i in keep], "time_unit": pick.time_unit} if "time" in cells else {}),
        strain_measure=req["measures"]["strain"], stress_measure=req["measures"]["stress"],
        **{pick.stress_from: [cells["stress"][i] for i in keep], f"{pick.stress_from}_unit": pick.stress_unit,
           pick.strain_from: [cells["strain"][i] for i in keep], f"{pick.strain_from}_unit": pick.strain_unit})


def _curve(trace):
    return {"rows": [int(r) for r in trace["row_ids"]], **{k: trace[k] for k in CURVE}}


def _signature(record):
    return digest({k: v for k, v in record.items() if k != "result_digest"})


def _window_items(trace, recipe, window) -> list[dict]:
    """The rows that a 2.1 comparison over a common strain window gives for one specimen."""
    end, marked = tensile_compare._break_end(trace, recipe)
    r = mech.window_work(trace["strain"], trace["stress_pa"], end=end, **window)
    warnings = r.get("warnings", []) + ([] if marked else ["No break selected: window checked against all rows"])
    return [{"quantity": quantity, "label": label, "unit": unit, "value": r.get(key) if r["available"] else None, "valid": r["available"], "reason": r["reason"],
             "definition_id": r["definition_id"], "warnings": warnings}
            for quantity, label, unit, key in (("window_work", "W window", "J/m³", "value"), ("window_stress_low", "σ(ε low)", "Pa", "stress_low"),
                                               ("window_stress_high", "σ(ε high)", "Pa", "stress_high"), ("window_mean_stress", "mean σ window", "Pa", "mean_stress"))]


def _results(source, req, strict):
    """The curve and all results. Corrections make a second curve beside the measured one."""
    trace, recipe = build(source, req), recipe_of(req)
    found = tensile.analyze(trace, recipe)
    more = tm.analyze(trace, recipe, req["mechanics"], strict=strict)
    raw = {"curve": _curve(trace), "data_sha256": trace["data_sha256"], "items": found["items"], "methods": more["raw"]["methods"]}
    window = req["measures"].get("window")
    if window:
        window = tensile_compare._window(window)
        raw["methods"] = raw["methods"] + _window_items(trace, recipe, window)
    corrected = None
    if more["corrected"]:
        curve = tm.basis_trace(trace, recipe, req["mechanics"], "corrected")
        found_c = more["corrected"]["analysis"]
        corrected = {"curve": _curve(curve), "data_sha256": curve["data_sha256"], "items": found_c["items"], "methods": more["corrected"]["methods"],
                     "history": more["corrected"]["history"]}
        if window:
            corrected["methods"] = corrected["methods"] + _window_items(curve, recipe, window)
        found = {**found, "errors": found["errors"] + [e for e in found_c["errors"] if e not in found["errors"]]}
    return {"engine_version": f"{tensile.TENSILE_ENGINE_VERSION}, {tm.MECHANICS_VERSION}", "stress_origin": trace["stress_origin"],
            "strain_origin": trace["strain_origin"], "raw": raw, "corrected": corrected, "errors": found["errors"] + more["errors"],
            "warnings": found["warnings"], "notes": more["notes"]}


def analyze(source: Source, s: Specimen, measures: Measures, strict=False) -> dict:
    """The 2.1 results for the settings of this specimen, with the request they answer."""
    if not s.confirmed:
        raise ValueError("Confirm the columns, units and size of this specimen first")
    req = request(s, measures)
    record = {"request": req, **_results(source, req, strict)}
    return {**record, "result_digest": _signature(record)}


def crossing(source: Source, s: Specimen, measures: Measures, stored: dict | None) -> dict:
    """The settings as the engine keeps them. A chosen crossing of the offset line is stored with the crossings it was chosen from."""
    req = request(s, measures)
    return tm.with_selection(build(source, req), recipe_of(req), s.mechanics, stored)


def basis_of(a: Tensile, record: dict) -> dict | None:
    """The part of a result that enters tables and figures. None when the corrected curve is asked for and there is none."""
    return record[a.basis]


def rows_of(a: Tensile, s: Specimen, record: dict) -> list[dict]:
    """Flat result rows with the settings each value was made with, as 2.1 compares them."""
    part = basis_of(a, record)
    if part is None:
        return []
    history = part.get("history") or []
    # `_parameters` reads only these two keys of a curve.
    curve = {"corrections": history, "toe_fit": any(h["kind"] == "toe" for h in history)}
    recipe, m, out = recipe_of(record["request"]), tm.validate(record["request"]["mechanics"]), []
    items = tensile.summary_rows({"sample_id": s.id, "items": part["items"]})
    by_quantity = {i["quantity"]: i for i in part["items"]}
    for r in [*items, *({"sample_id": s.id, "value": None, "reason": None, **m} for m in part["methods"])]:
        source, extra = by_quantity.get(r["quantity"], r), {}
        if r["quantity"].startswith("window_"):
            w = record["request"]["measures"]["window"]
            extra = {"window": tm.percent(w["strain_low"], w["strain_high"])}
        out.append({k: r.get(k) for k in ("sample_id", "label", "quantity", "value", "unit", "valid", "reason", "definition_id")}
                   | {"warnings": source.get("warnings", []), "parameters": tensile_compare._parameters(source, curve, recipe, m) | extra})
    return out


def summary(a: Tensile) -> list[dict]:
    """Mean and SD (n − 1) per material by the 2.1 rule: only values with the same settings and the same basis are averaged."""
    names, rows, members = {s.id: s.name for s in a.specimens}, [], {}
    for s, record in a.included():
        if s.material.strip():
            members.setdefault(s.material.strip(), []).append(s.id)
            rows += [{**r, "specimen_id": r["sample_id"], "symbol": r["label"], "strains": {}} for r in rows_of(a, s, record)]
    present = [{"specimen_id": i} for i in {r["specimen_id"] for r in rows}]
    return [{"material": g["group"], "label": g["symbol"], "samples": [names[i] for i in g["used"]],
             "skipped": [names[i] for i in g["skipped_invalid"] + g["not_compared"]],
             "not_pooled": [{"name": names[x["specimen_id"]], "reason": x["reason"]} for x in g["not_pooled"]],
             **{k: g[k] for k in ("quantity", "unit", "valid", "reason", "mean", "sd", "n", "parameters", "warnings", "definition_id")}}
            for g in tensile_compare._groups(list(members.items()), rows, present, [])]


def representatives(a: Tensile) -> list[dict]:
    """Per material the specimen nearest to the means, the choice of the researcher, and the one that is drawn."""
    out, names = [], {s.id: s.name for s in a.specimens}
    found = [(s, basis_of(a, r)) for s, r in a.included() if s.material.strip()]
    for material in dict.fromkeys(s.material.strip() for s, _ in found):
        members = [(s.id, part) for s, part in found if s.material.strip() == material and part]
        proposal = tensile.representative_proposal(members)
        chosen = a.representatives.get(material)
        chosen = chosen if chosen in {i for i, _ in members} else None
        out.append({"material": material, "proposed": proposal["proposed"], "chosen": chosen, "used": chosen or proposal["proposed"],
                    "reason": proposal["reason"], "warnings": proposal.get("warnings", []), "skipped": [names[i] for i in proposal["skipped"]]})
    return out


def upgrade(saved: dict) -> dict:
    """An analysis of an older version with the settings that came later, at their defaults. The numbers of a result stay as they are."""
    def pick(p):
        return {"time_column": None, "time_unit": "", **p}

    a = {**Tensile().model_dump(), **saved}
    a["measures"] = {"window": None, **a["measures"]}
    a["specimens"] = [{**s, "pick": pick(s["pick"])} for s in a["specimens"]]
    a["results"] = {}
    for key, record in saved.get("results", {}).items():
        req = record["request"]
        new = {**req, "pick": pick(req["pick"]), "measures": {"window": None, **req["measures"]}}
        if new != req:
            record = {**record, "request": new}
            record["result_digest"] = _signature(record)
        a["results"][key] = record
    return a


def check(a: Tensile, sources: dict) -> bool:
    """Refuses results that do not belong to their data. True if another version of the engine made them."""
    ids = [s.id for s in a.specimens]
    if len(set(ids)) != len(ids) or set(a.results) - set(ids):
        raise ValueError("The analysis file names a specimen twice or keeps a result without its specimen")
    for s in a.specimens:
        if s.pick.source not in sources:
            raise ValueError(f"The source file of {s.name or s.id} is missing")
        columns(sources[s.pick.source], s.pick)
        try:
            tm.validate(s.mechanics)
        except engine.DMAError as exc:
            raise ValueError(f"{s.name or s.id}: {exc}") from None
        record = a.results.get(s.id)
        if record is None:
            continue
        try:
            req = record["request"]
            trace = build(sources[req["pick"]["source"]], req)
            same = (record["result_digest"] == _signature(record) and record["raw"]["data_sha256"] == trace["data_sha256"]
                    and canonical(record["raw"]["curve"]) == canonical(_curve(trace)))
            if same and record["corrected"]:
                curve = tm.basis_trace(trace, recipe_of(req), req["mechanics"], "corrected")
                same = canonical(record["corrected"]["curve"]) == canonical(_curve(curve))
        except (KeyError, TypeError, AttributeError, IndexError, ValueError, MechError):
            same = False
        if not same:
            raise ValueError(f"The saved result of {s.name or s.id} does not match its data. The analysis file is damaged or was edited.")
    return any(r["engine_version"] != f"{tensile.TENSILE_ENGINE_VERSION}, {tm.MECHANICS_VERSION}" for r in a.results.values())
