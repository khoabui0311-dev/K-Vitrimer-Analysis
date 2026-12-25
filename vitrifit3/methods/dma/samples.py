"""One DMA temperature ramp = columns of one source file, what the researcher measures on it, and the result.

Every number comes from `vitrifit_dma.engine`, the engine of the DMA & Tensile Studio in 2.1. The trace is built from the
file bytes on every use. Its row IDs are the row numbers of the file.
"""
from __future__ import annotations

from math import isclose
from typing import Annotated, Any, Literal

from pydantic import Field, StrictBool, StrictInt, StrictStr

from vitrifit3.common import Source, Strict, canonical, digest, table
from vitrifit_dma import engine

from .holds import Hold, check_holds

MAX_SAMPLES = 60
Range = Annotated[list[float], Field(min_length=2, max_length=2)]
Column = Annotated[StrictInt, Field(ge=0, le=16383)]


class Pick(Strict):
    source: StrictStr = Field(pattern="^[0-9a-f]{64}$")
    sheet: StrictStr | None = None
    first_row: StrictInt = Field(ge=1)
    last_row: StrictInt = Field(ge=1)
    decimal_comma: StrictBool = False
    temperature_column: Column
    temperature_unit: StrictStr
    storage_column: Column
    storage_unit: StrictStr
    loss_column: Column | None = None
    loss_unit: StrictStr = ""
    tan_column: Column | None = None
    time_column: Column | None = None
    time_unit: StrictStr = ""
    frequency: float | None = Field(default=None, gt=0)  # stated by the file or by the researcher. Only the Arrhenius fit uses it.
    frequency_unit: Literal["", "Hz", "rad/s"] = ""
    frequency_column: Column | None = None  # with a column, only its rows at `frequency` belong to this ramp


class Peak(Strict):
    label: StrictStr = Field(min_length=1, max_length=40)
    t_low: float
    t_high: float


class Onset(Strict):
    glassy: Range
    transition: Range


class Modulus(Strict):
    """E′ at one temperature, or its mean between two."""
    mode: Literal["point", "window"]
    temperature_c: float | None = None
    t_low: float | None = None
    t_high: float | None = None


class Recipe(Strict):
    """What to measure, in the terms of the engine. Nothing is chosen until the researcher chooses it."""
    segment: StrictInt = Field(default=0, ge=0)
    reversal_threshold_c: float = Field(default=2.0, gt=0)
    peaks: list[Peak] = Field(default_factory=list, max_length=12)
    loss_peaks: list[Peak] = Field(default_factory=list, max_length=12)
    onset: Onset | None = None
    glassy_modulus: Modulus | None = None
    rubbery_modulus: Modulus | None = None
    density_g_cm3: float | None = Field(default=None, gt=0)
    peak_shape_baseline: Literal["zero", "linear"] = "zero"


class Sample(Strict):
    id: StrictStr = Field(pattern="^[A-Za-z0-9_-]{1,64}$")
    name: StrictStr = Field(max_length=200)
    material: StrictStr = Field(default="", max_length=80)
    pick: Pick
    tan_source: Literal["computed", "measured"] = "computed"  # tan δ = E″/E′, or the column of the instrument
    excluded_rows: list[StrictInt] = Field(default_factory=list)
    recipe: Recipe = Field(default_factory=Recipe)
    included: StrictBool = True
    doubts: list[StrictStr] = Field(default_factory=list, max_length=20)
    confirmed: StrictBool = False


class Transition(Strict):
    """One transition, read in the same way on every run that is compared."""
    kind: Literal["tan_delta_peak", "loss_peak", "onset"]
    label: StrictStr = Field(min_length=1, max_length=40)
    t_low: float | None = None
    t_high: float | None = None
    glassy: Range | None = None
    transition: Range | None = None


class Run(Strict):
    """One heating or cooling run of a sample. Its rows are stored, so that it never moves to other rows by itself."""
    sample: StrictStr
    segment: StrictInt = Field(ge=0)
    first_row: StrictInt
    last_row: StrictInt
    reference: StrictBool = False


class Cycles(Strict):
    reversal_threshold_c: float = Field(default=2.0, gt=0)
    runs: list[Run] = Field(default_factory=list, max_length=200)
    temperatures_c: list[float] = Field(default_factory=list, max_length=20)
    method: Literal["", "exact_row", "linear_consecutive"] = ""
    max_step_c: float | None = Field(default=None, gt=0)
    transitions: list[Transition] = Field(default_factory=list, max_length=12)


class FrequencyFit(Strict):
    """ln f against 1/T. Nothing is fitted before the researcher chooses the result and the points."""
    definition: StrictStr = ""  # label of the transition that gives the temperatures
    points: list[StrictStr] = Field(default_factory=list, max_length=MAX_SAMPLES)


class Dma(Strict):
    samples: list[Sample] = Field(default_factory=list, max_length=MAX_SAMPLES)
    results: dict[StrictStr, dict[str, Any]] = Field(default_factory=dict)
    cycles: Cycles = Field(default_factory=Cycles)
    frequency_fit: FrequencyFit = Field(default_factory=FrequencyFit)
    holds: list[Hold] = Field(default_factory=list, max_length=MAX_SAMPLES)
    hold_results: dict[StrictStr, dict[str, Any]] = Field(default_factory=dict)
    hold_tolerance_c: float | None = Field(default=None, ge=0)  # how far measured hold temperatures may differ in one mean

    def current(self) -> dict:
        """Results that still answer the settings on screen, by sample."""
        return {s.id: self.results[s.id] for s in self.samples
                if s.id in self.results and self.results[s.id].get("request") == request(s)}

    def included(self) -> list:
        """(sample, result) of everything that enters figures and tables."""
        found = self.current()
        return [(s, found[s.id]) for s in self.samples if s.included and s.id in found]


def request(s: Sample) -> dict:
    """Everything a result depends on. A result is current while this is equal to the request it was made from."""
    return {"pick": s.pick.model_dump(), "tan_source": s.tan_source, "excluded_rows": sorted(s.excluded_rows), "recipe": s.recipe.model_dump()}


def columns(source: Source, pick: Pick) -> tuple[list[int], dict]:
    """(row numbers of the file, {role: cells}) as the file has them."""
    parts = [(role, at, unit, quantity) for role, at, unit, quantity in (
        ("temperature", pick.temperature_column, pick.temperature_unit, "Temperature"), ("storage", pick.storage_column, pick.storage_unit, "Storage modulus"),
        ("loss", pick.loss_column, pick.loss_unit, "Loss modulus"), ("tan_delta", pick.tan_column, "1", "Loss factor"),
        ("time", pick.time_column, pick.time_unit, "Time"), ("frequency", pick.frequency_column, pick.frequency_unit, "Frequency")) if at is not None]
    if len({p[1] for p in parts}) != len(parts):
        raise ValueError("Each quantity needs its own column")
    ds = table(source, pick.source, pick.sheet, pick.first_row, pick.last_row, pick.decimal_comma,
               [{"id": role, "at": at, "name": quantity, "unit": unit, "quantity": quantity} for role, at, unit, quantity in parts])
    names, own = [p[0] for p in parts], enumerate(ds["rows"], pick.first_row)
    if "frequency" in names:
        at = names.index("frequency")
        own = [(row, cells) for row, cells in own if isinstance(cells[at], float) and pick.frequency and isclose(cells[at], pick.frequency, rel_tol=1e-6)]  # instruments round the last digit
        if not own:
            raise ValueError("No row has this frequency. Choose the frequency column and its value again.")
    own = list(own)
    return [row for row, _ in own], {name: [cells[k] for _, cells in own] for k, name in enumerate(names) if name != "frequency"}


def unusable(source: Source, s: Sample) -> list[dict]:
    """Rows that the engine refuses, by reason. They stay in the file. Only the researcher leaves them out."""
    rows, cells = columns(source, s.pick)
    left = set(s.excluded_rows)
    tests = [("without a number", lambda i: any(not isinstance(v[i], float) for v in cells.values())),
             ("with E′ at or below zero", lambda i: cells["storage"][i] <= 0),
             ("with E″ below zero", lambda i: "loss" in cells and cells["loss"][i] < 0),
             ("with tan δ below zero", lambda i: "tan_delta" in cells and cells["tan_delta"][i] < 0)]
    out, seen = [], set()
    for reason, bad in tests:
        found = [r for i, r in enumerate(rows) if r not in left and r not in seen and bad(i)]
        seen |= set(found)
        if found:
            out.append({"reason": reason, "rows": found})
    return out


def build(source: Source, req: dict) -> dict:
    """The trace of the 2.1 engine in °C and Pa."""
    pick, left = Pick(**req["pick"]), set(req["excluded_rows"])
    rows, cells = columns(source, pick)
    if len(left) != len(req["excluded_rows"]) or not left <= set(range(pick.first_row, pick.last_row + 1)):
        raise ValueError("An excluded row is outside this measurement")
    keep = [i for i, r in enumerate(rows) if r not in left]
    text = next((rows[i] for i in keep for v in cells.values() if isinstance(v[i], str)), None)
    if text is not None:
        raise ValueError(f"File row {text} holds text where a number is expected. Leave this row out or correct the file.")
    data = {role: [v[i] for i in keep] for role, v in cells.items()}
    unit = pick.storage_unit
    if "loss" in data and pick.loss_unit != unit:  # the engine takes one unit for both moduli
        for role, own in (("storage", pick.storage_unit), ("loss", pick.loss_unit)):
            if own not in engine.MODULUS_SCALES:
                raise ValueError("Choose the units of E′ and E″")
            data[role] = [None if v is None else v * engine.MODULUS_SCALES[own] for v in data[role]]
        unit = "Pa"
    return engine.build_trace(
        sample_id="sample", label="sample", row_ids=[str(rows[i]) for i in keep], temperature=data["temperature"], storage=data["storage"],
        loss=data.get("loss"), tan_delta=data.get("tan_delta"), time=data.get("time"), temperature_unit=pick.temperature_unit,
        modulus_unit=unit, time_unit=pick.time_unit, tan_delta_source=req["tan_source"])


def _curve(trace):
    return {"rows": [int(r) for r in trace["row_ids"]], **{k: trace[k] for k in ("temperature_c", "storage_pa", "loss_pa", "tan_delta", "time_s")}}


def _signature(record):
    return digest({k: v for k, v in record.items() if k != "result_digest"})


def recipe_of(req):
    """The recipe in the form of the engine, which reads the parts of a modulus by its mode."""
    r = dict(req["recipe"])
    for k in ("glassy_modulus", "rubbery_modulus"):
        r[k] = r[k] and {a: b for a, b in r[k].items() if b is not None}
        if r[k] and set(r[k]) != ({"mode", "temperature_c"} if r[k]["mode"] == "point" else {"mode", "t_low", "t_high"}):
            raise ValueError("Enter the temperatures for E′ " + ("glassy" if k == "glassy_modulus" else "rubbery"))
    return r


def analyze(source: Source, s: Sample) -> dict:
    """The 2.1 results for the settings of this sample, with the request they answer."""
    if not s.confirmed:
        raise ValueError("Confirm the columns and units of this sample first")
    req = request(s)
    trace = build(source, req)
    found = engine.analyze(trace, recipe_of(req))
    record = {"request": req, "engine_version": found["engine_version"], "data_sha256": trace["data_sha256"], "curve": _curve(trace),
              "candidates": engine.tan_delta_peak_candidates(trace, found["segment"]), "loss_origin": trace["loss_origin"],
              "rows": [{k: v for k, v in r.items() if k != "sample_id"} for r in engine.summary_rows(found)],
              **{k: found[k] for k in ("segment", "segments", "heating_rate", "items", "errors", "warnings")}}
    return {**record, "result_digest": _signature(record)}


def rows_of(s: Sample, record: dict) -> list[dict]:
    """Flat result rows as 2.1 lists them."""
    return [{"sample_id": s.id, **r} for r in record["rows"]]


def groups(a: Dma) -> dict:
    """The name under which each sample is averaged: its material, and the frequency when the material was measured at several."""
    def at(s):
        return f"{s.pick.frequency:.6g} {s.pick.frequency_unit}" if s.pick.frequency else "frequency not given"
    named, seen = [s for s, _ in a.included() if s.material.strip()], {}
    for s in named:
        seen.setdefault(s.material.strip(), set()).add(at(s))
    return {s.id: s.material.strip() + (f", {at(s)}" if len(seen[s.material.strip()]) > 1 else "") for s in named}


def summary(a: Dma) -> list[dict]:
    """Mean and SD (n − 1) of each result per material, by the 2.1 rule. Invalid values are named, never used."""
    out, names, group = [], {s.id: s.name for s in a.samples}, groups(a)
    for material in dict.fromkeys(group.values()):
        by_label: dict = {}
        for s, record in a.included():
            if group.get(s.id) == material:
                for r in rows_of(s, record):
                    by_label.setdefault((r["label"], r["quantity"], r["unit"]), []).append((s.id, r))
        for (label, quantity, unit), values in by_label.items():
            m = engine.replicate_summary(values)
            out.append({"material": material, "label": label, "quantity": quantity, "unit": unit, "definition_id": m["definition_id"],
                        **{k: m.get(k) for k in ("valid", "reason", "mean", "sd", "n")},
                        "samples": [names[i] for i in m["samples"]], "skipped": [names[i] for i in m["skipped"]]})
    return out


def upgrade(saved: dict) -> dict:
    """An analysis of an older version with the settings that came later, at their defaults. The numbers of a result stay as they are."""
    a = {**Dma().model_dump(), **saved}
    more = {"frequency": None, "frequency_unit": "", "frequency_column": None}
    a["samples"] = [{**s, "pick": {**more, **s["pick"]}} for s in a["samples"]]
    a["results"] = {}
    for key, record in saved.get("results", {}).items():
        curve, pick = record["curve"], {**more, **record["request"]["pick"]}
        if "time_s" not in curve and pick.get("time_column") is not None:
            continue  # its times are only in the source, so this sample is calculated again
        if "time_s" not in curve or pick != record["request"]["pick"]:
            record = {**record, "curve": {"time_s": None, **curve}, "request": {**record["request"], "pick": pick}}
            record["result_digest"] = _signature(record)
        a["results"][key] = record
    return a


def check(a: Dma, sources: dict) -> bool:
    """Refuses results that do not belong to their data. True if another version of the engine made them."""
    old_holds = check_holds(a, sources)
    ids = [s.id for s in a.samples]
    if len(set(ids)) != len(ids) or set(a.results) - set(ids):
        raise ValueError("The analysis file names a sample twice or keeps a result without its sample")
    for s in a.samples:
        if s.pick.source not in sources:
            raise ValueError(f"The source file of {s.name or s.id} is missing")
        columns(sources[s.pick.source], s.pick)
        record = a.results.get(s.id)
        if record is None:
            continue
        try:
            trace = build(sources[record["request"]["pick"]["source"]], record["request"])
            curve = _curve(trace)
            if "time_s" not in record["curve"]:
                del curve["time_s"]  # saved before results held it
            same = (record["result_digest"] == _signature(record) and record["data_sha256"] == trace["data_sha256"]
                    and canonical(record["curve"]) == canonical(curve))
        except (KeyError, TypeError, AttributeError, IndexError, ValueError):
            same = False
        if not same:
            raise ValueError(f"The saved result of {s.name or s.id} does not match its data. The analysis file is damaged or was edited.")
    return old_holds or any(r["engine_version"] != engine.ENGINE_VERSION for r in a.results.values())
