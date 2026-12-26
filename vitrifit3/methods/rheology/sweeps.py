"""One sweep = an amplitude or frequency column with G′ and G″, built from the file bytes on every use.

Rows are numbered as in the file here and in every refusal. The 2.1 engine counts from the first data row, so rows inside
its results have to be moved by `first_row - 1` before they are shown.
"""
from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import Field, StrictBool, StrictInt, StrictStr

from vitrifit2 import numeric_dataset as nd
from vitrifit2 import numeric_rheology as nr
from vitrifit2 import unit_evidence as ue
from vitrifit3.common import Source, Strict, canonical, digest, sheet_cells, table

MAX_SWEEPS = 40
UNITS = {"frequency": ("rad/s", "Hz"), "strain": ("%", "fraction"), "stress": ("Pa", "kPa", "MPa")}
PASCAL = {"Pa": 1., "kPa": 1e3, "MPa": 1e6}  # the factors of the engine
NAMES = {"frequency": "Frequency", "strain": "Strain", "stress": "Stress"}
Text = StrictStr


class Pick(Strict):
    source: Text = Field(pattern="^[0-9a-f]{64}$")
    sheet: Text | None = None
    first_row: StrictInt = Field(ge=1)
    last_row: StrictInt = Field(ge=1)
    x_column: StrictInt = Field(ge=0, le=16383)
    storage_column: StrictInt = Field(ge=0, le=16383)
    loss_column: StrictInt = Field(ge=0, le=16383)
    x_unit: Text
    modulus_unit: Text  # of G′
    loss_unit: Text  # of G″: an instrument can write G′ in MPa and G″ in Pa
    decimal_comma: StrictBool = False


class Conditions(Strict):
    """What was held constant. Empty means unknown, and an LVR check then verifies nothing."""
    temperature: float | None = None
    temperature_unit: Literal["°C", "K"] = "°C"
    frequency: float | None = Field(default=None, gt=0)  # of a strain or stress sweep
    frequency_unit: Literal["rad/s", "Hz"] = "rad/s"
    strain_percent: float | None = Field(default=None, gt=0)  # of a frequency sweep
    specimen: Text = Field(default="", max_length=128)
    geometry: Text = Field(default="", max_length=200)
    state: Text = Field(default="", max_length=200)


class Sweep(Strict):
    id: Text = Field(pattern="^[A-Za-z0-9_-]{1,64}$")
    name: Text = Field(max_length=200)
    kind: Literal["frequency", "strain", "stress"]
    pick: Pick
    conditions: Conditions = Field(default_factory=Conditions)
    excluded_rows: list[StrictInt] = Field(default_factory=list)
    reference: tuple[StrictInt, StrictInt] | None = None  # first and last file row of the G′ reference; None = the five lowest amplitudes
    flags: list[Text] = Field(default_factory=list, max_length=30)
    lvr_sweep: Text = ""  # for a frequency sweep: the strain or stress sweep that it is checked against
    evidence: Text = Field(default="", max_length=2000)
    doubts: list[Text] = Field(default_factory=list, max_length=20)
    confirmed: StrictBool = False


class Screening(Strict):
    """One rule for every strain and stress sweep of the analysis."""
    departure_fraction: float = Field(default=.05, gt=0, lt=1)
    max_plateau_cv: float = Field(default=.03, gt=0, lt=1)
    reference_trend: StrictBool = False


class Rheology(Strict):
    sweeps: list[Sweep] = Field(default_factory=list, max_length=MAX_SWEEPS)
    screening: Screening = Field(default_factory=Screening)
    results: dict[Text, dict[str, Any]] = Field(default_factory=dict)
    checks: dict[Text, dict[str, Any]] = Field(default_factory=dict)  # LVR check of each frequency sweep

    def current(self) -> dict:
        """Results that still answer the settings on screen, by sweep."""
        return {s.id: self.results[s.id] for s in self.sweeps
                if s.id in self.results and self.results[s.id].get("request") == request(s, self.screening)}

    def current_checks(self) -> dict:
        now = self.current()
        return {s.id: self.checks[s.id] for s in self.sweeps if s.id in self.checks and s.id in now and s.lvr_sweep in now
                and self.checks[s.id].get("request") == check_request(now[s.id], now[s.lvr_sweep])}


def dataset(source: Source, kind: str, pick: Pick) -> dict:
    """The sweep as a 2.1 workbook dataset with the header cells of the file, against which 2.1 checks the units."""
    if len({pick.x_column, pick.storage_column, pick.loss_column}) != 3:
        raise ValueError(f"{NAMES[kind]}, G′ and G″ must be three different columns")
    if pick.x_unit not in UNITS[kind]:
        raise ValueError(f"Choose the unit of the {kind}")
    if pick.modulus_unit not in PASCAL or pick.loss_unit not in PASCAL:
        raise ValueError("Choose the unit of G′ and G″: Pa, kPa or MPa")
    at = {"x": pick.x_column, "storage": pick.storage_column, "loss": pick.loss_column}
    unit = {"x": pick.x_unit, "storage": pick.modulus_unit, "loss": pick.loss_unit}
    quantity = {"x": NAMES[kind], "storage": "Storage modulus", "loss": "Loss modulus"}
    ds = table(source, pick.source, pick.sheet, pick.first_row, pick.last_row, pick.decimal_comma,
               [{"id": k, "at": at[k], "name": quantity[k], "unit": unit[k], "quantity": quantity[k]} for k in at])
    grid = sheet_cells(source.name, source.data(), pick.sheet)["cells"]
    numbers = [[ue._number(row[i]) for row in grid] for i in range(len(grid[0]))]
    headers = {}
    for key, i in at.items():
        cells = ue._header(grid, numbers, i, ue._header_ends(grid, numbers, i)[pick.first_row - 1])
        if cells:
            headers[key] = cells[:3]
    if headers:
        ds["workbook"]["headers"] = headers
    return nd.check_dataset(ds)


def _one_unit(ds: dict, pick: Pick) -> tuple[dict, str]:
    """2.1 takes one unit for both moduli. Different units are checked against their own headers here, then both become Pa."""
    if pick.modulus_unit == pick.loss_unit:
        return ds, pick.modulus_unit
    headers = dict(ds["workbook"].get("headers", {}))
    for key, unit in (("storage", pick.modulus_unit), ("loss", pick.loss_unit)):
        evidence = ue._cells_evidence(headers.pop(key, None), unit, key + "_modulus")
        if evidence["status"] == "contradictory":
            raise ValueError(evidence["message"])
    size = (1., PASCAL[pick.modulus_unit], PASCAL[pick.loss_unit])
    rows = [[v * f if isinstance(v, float) else v for v, f in zip(row, size)] for row in ds["rows"]]
    columns = [ds["columns"][0], *({**c, "unit": "Pa"} for c in ds["columns"][1:])]
    workbook = {k: v for k, v in ds["workbook"].items() if k != "headers"}
    return {**ds, "columns": columns, "rows": rows, "workbook": {**workbook, **({"headers": headers} if headers else {})}}, "Pa"


def points(source: Source, kind: str, pick: Pick) -> dict:
    """The measured values in the units of the file, for display. Cells without a number are gaps."""
    ds = dataset(source, kind, pick)
    x, storage, loss = ([v if isinstance(v, float) else None for v in column] for column in zip(*ds["rows"]))
    return {"rows": [pick.first_row + i for i in range(len(x))], "x": x, "storage": storage, "loss": loss}


def request(s: Sweep, screening: Screening) -> dict:
    """Everything a result depends on. A result is current while this is equal to the request it was made from."""
    c = s.conditions
    out = {"kind": s.kind, "pick": s.pick.model_dump(), "excluded_rows": sorted(s.excluded_rows), "temperature": c.temperature,
           "temperature_unit": c.temperature_unit, "specimen": c.specimen.strip(), "geometry": c.geometry.strip(), "state": c.state.strip()}
    if s.kind == "frequency":
        return {**out, "strain_percent": c.strain_percent}
    return {**out, "frequency": c.frequency, "frequency_unit": c.frequency_unit, "reference": list(s.reference) if s.reference else None,
            "flags": list(s.flags), "screening": screening.model_dump()}


def _list(rows):
    return ", ".join(map(str, rows[:5])) + (f" and {len(rows) - 5} more" if len(rows) > 5 else "")


def mapping(source: Source, req: dict) -> tuple[dict, dict]:
    """(dataset, config of the 2.1 engine) with every refusal in the row numbers of the file."""
    kind, pick = req["kind"], Pick(**req["pick"])
    ds, first = dataset(source, kind, pick), pick.first_row - 1
    count, excluded = len(ds["rows"]), set(req["excluded_rows"])
    if len(excluded) != len(req["excluded_rows"]) or not all(first < r <= first + count for r in excluded):
        raise ValueError("A row that is left out is outside this sweep")
    kept = [(first + i, row) for i, row in enumerate(ds["rows"], 1) if first + i not in excluded]
    bad = [r for r, row in kept if any(not isinstance(v, float) for v in row) or row[0] <= 0 or row[1] <= 0 or row[2] < 0]
    if bad:
        raise ValueError(f"No positive {kind}, G′ or G″ in file row(s) {_list(bad)}. Leave these rows out or correct the file.")
    seen: dict = {}
    for r, row in kept:
        if row[0] in seen:
            raise ValueError(f"File rows {seen[row[0]]} and {r} have the same {kind}. Choose the rows of one sweep, or leave one of them out.")
        seen[row[0]] = r
    ds, modulus_unit = _one_unit(ds, pick)
    kelvin, temperature = nd.conversion("Temperature", req["temperature_unit"]), req["temperature"]
    conditions = {"temperature_c": None if temperature is None else temperature + kelvin["offset"],
                  "specimen_id": req["specimen"], "geometry_id": req["geometry"], "material_state_id": req["state"]}
    config = {"x": "x", "storage": "storage", "loss": "loss", "x_unit": pick.x_unit, "modulus_unit": modulus_unit, "first_row": 1,
              "last_row": count, "excluded_rows": sorted(r - first for r in excluded)}
    if kind == "frequency":
        return ds, {**config, "method": "frequency_sweep", "conditions": {**conditions, "strain_percent": req["strain_percent"]}}
    hz, reference = req["frequency"], req["reference"]
    if hz is not None and req["frequency_unit"] == "rad/s":
        hz = hz / (2 * math.pi)  # as the engine converts the frequencies of a sweep
    if reference and not first < reference[0] <= reference[1] <= first + count:
        raise ValueError("The reference rows are outside this sweep")
    return ds, {**config, **req["screening"], "method": "amplitude_sweep", "quality_flags": req["flags"],
                "plateau_start_row": reference[0] - first if reference else None, "plateau_end_row": reference[1] - first if reference else None,
                "conditions": {**conditions, "frequency_hz": hz}}


def _preview(source, req):
    ds, config = mapping(source, req)
    return nr.Preview(dataset=ds, config=config, title="Sweep")


KEPT = ("engine", "workbook_id", "selection_sha256", "config", "results")


def analyse(source: Source, sweep: Sweep, screening: Screening) -> dict:
    """The 2.1 result, with the request it answers."""
    if not sweep.confirmed:
        raise ValueError("Confirm the columns and units of this sweep first")
    req = request(sweep, screening)
    out = nr.preview(_preview(source, req), None)
    return {"request": req, **{k: out[k] for k in (*KEPT, "unit_evidence")}, "digest": digest([out[k] for k in (*KEPT, "unit_evidence")])}


def check_request(frequency: dict, amplitude: dict) -> dict:
    return {"frequency": frequency["digest"], "amplitude": amplitude["digest"]}


def compare(a: Rheology, key: str, sources: dict) -> dict:
    """The 2.1 check of each measured frequency against the LVR of the chosen strain or stress sweep."""
    now, sweeps = a.current(), {s.id: s for s in a.sweeps}
    f = sweeps.get(key)
    if f is None or f.kind != "frequency" or f.lvr_sweep not in sweeps or sweeps[f.lvr_sweep].kind == "frequency":
        raise ValueError("Choose a frequency sweep and a strain or stress sweep")
    if key not in now or f.lvr_sweep not in now:
        raise ValueError("One of the two sweeps has no current result")
    parts = {"frequency": now[key], "amplitude": now[f.lvr_sweep]}
    out = nr.compatibility(nr.Comparison(**{k: _preview(sources[r["request"]["pick"]["source"]], r["request"]) for k, r in parts.items()}), None)
    req = check_request(**parts)
    return {"request": req, **out, "digest": digest([req, out])}


def _check_result(source: Source, record: dict) -> None:
    """A stored result must still be about the data in its source file. Nothing is calculated again."""
    problem = ValueError(f"A saved result does not match its data in {source.name}. The analysis file is damaged or was edited.")
    try:
        ds, config = mapping(source, record["request"])
        config = nr.Config(**config)
        book = nr._mapped_sheet(ds, config)
        expected = [ds["workbook"]["id"], book["sha256"], config.model_dump(), digest([record[k] for k in (*KEPT, "unit_evidence")])]
        same = canonical(expected) == canonical([record[k] for k in ("workbook_id", "selection_sha256", "config", "digest")])
    except (KeyError, TypeError, AttributeError, IndexError, ValueError):
        same = False
    if not same:
        raise problem


def check(a: Rheology, sources: dict) -> bool:
    """Refuses results that do not belong to their data. True if another version of the engine made them."""
    sweeps = {s.id: s for s in a.sweeps}
    if len(sweeps) != len(a.sweeps) or set(a.results) - set(sweeps) or set(a.checks) - set(sweeps):
        raise ValueError("The analysis file names a sweep twice or keeps a result without its sweep")
    for s in a.sweeps:
        if s.pick.source not in sources:
            raise ValueError(f"The source file of {s.name or s.id} is missing")
        if s.lvr_sweep and (s.lvr_sweep not in sweeps or sweeps[s.lvr_sweep].kind == "frequency"):
            raise ValueError(f"The strain or stress sweep that {s.name or s.id} is checked against is missing")
        if s.confirmed:
            dataset(sources[s.pick.source], s.kind, s.pick)
        if s.id in a.results:
            _check_result(sources[s.pick.source], a.results[s.id])
    for key, record in a.checks.items():
        if record.get("digest") != digest([record.get("request"), {k: v for k, v in record.items() if k not in ("request", "digest")}]):
            raise ValueError(f"The saved LVR check of {sweeps[key].name or key} is damaged or was edited")
    return any(r["engine"] != nr.ENGINE for r in a.results.values())
