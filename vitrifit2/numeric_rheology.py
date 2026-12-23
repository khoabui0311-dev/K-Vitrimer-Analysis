"""One workbook adapter for Quick Analysis and immutable project rheology revisions."""
from __future__ import annotations

import hashlib
import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from vitrifit_dma.vendor.kpa_ols import fit_xy
from vitrifit_dma.vendor.kpa_table_import import snapshot
from . import numeric_dataset as nd
from .rheology_columns import reject_underflow, shear_header
from .numeric_api import store_dependency
from .persistence import _id, _now
from .rheology_vendor import ENGINE
from .rheology_vendor.kpa_numeric import parse_number
from .rheology_vendor.kpa_rheology import (
    analyze_amplitude_sweep, analyze_frequency_sweep, screen_frequency_points,
)
from .sample_profile import ensure_sample_profile_schema
from .unit_evidence import BLOCKING, result as unit_result, sweep_evidence

router = APIRouter(prefix="/api/v2/numeric/rheology", tags=["Oscillatory shear"])
TABLE = "v2_workbook_rheology"
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS {TABLE} (
    id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES {nd.TABLE}(id),
    request_id TEXT NOT NULL UNIQUE, report TEXT NOT NULL, sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS rheology_dataset_idx ON {TABLE}(dataset_id);
CREATE TRIGGER IF NOT EXISTS rheology_immutable_u BEFORE UPDATE ON {TABLE}
BEGIN SELECT RAISE(ABORT, 'saved rheology revisions are immutable'); END;
CREATE TRIGGER IF NOT EXISTS rheology_immutable_d BEFORE DELETE ON {TABLE}
BEGIN SELECT RAISE(ABORT, 'saved rheology revisions are immutable'); END;
"""


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False, str_strip_whitespace=True)


class Conditions(StrictModel):
    temperature_c: float | None = Field(default=None, gt=-273.15)
    frequency_hz: float | None = Field(default=None, gt=0)
    strain_percent: float | None = Field(default=None, gt=0)
    specimen_id: str = Field(default="", max_length=128)
    geometry_id: str = Field(default="", max_length=200)
    material_state_id: str = Field(default="", max_length=200)


class Config(StrictModel):
    method: Literal["amplitude_sweep", "frequency_sweep"]
    x: str
    storage: str
    loss: str
    x_unit: Literal["%", "fraction", "Pa", "kPa", "MPa", "Hz", "rad/s"]
    modulus_unit: Literal["Pa", "kPa", "MPa"]
    first_row: int = Field(ge=1)
    last_row: int = Field(ge=1, le=nd.MAX_ROWS)
    excluded_rows: list[int] = Field(default_factory=list, max_length=nd.MAX_ROWS)
    plateau_start_row: int | None = None
    plateau_end_row: int | None = None
    reference_trend: bool = False
    departure_fraction: float = Field(default=.05, gt=0, lt=1)
    max_plateau_cv: float = Field(default=.03, gt=0, lt=1)
    quality_flags: list[str] = Field(default_factory=list, max_length=30)
    conditions: Conditions


class Analysis(StrictModel):
    config: Config
    title: str = Field(min_length=1, max_length=200)


class Preview(Analysis):
    dataset: dict


class Save(Analysis):
    dataset_id: str
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    request_id: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")


class Revision(StrictModel):
    id: str = Field(min_length=1, max_length=128)


class Comparison(StrictModel):
    frequency: Revision | Preview
    amplitude: Revision | Preview


def _digest(obj):
    return hashlib.sha256(nd.canonical(obj).encode()).hexdigest()


def _mapped_sheet(ds, c):
    nd.check_dataset(ds)
    if "workbook" not in ds or not c.first_row <= c.last_row <= len(ds["rows"]):
        raise ValueError("Select a region within a workbook dataset")
    if len({c.x, c.storage, c.loss}) != 3:
        raise ValueError("Choose distinct shear sweep columns")
    frequency = c.method == "frequency_sweep"
    if frequency != (c.x_unit in ("Hz", "rad/s")):
        raise ValueError("Axis units must match the sweep method")
    if frequency and (c.plateau_start_row is not None or c.plateau_end_row is not None
                      or c.reference_trend or c.quality_flags or c.conditions.frequency_hz is not None):
        raise ValueError("Reference plateau and fixed frequency belong to amplitude sweeps")
    if not frequency and c.conditions.strain_percent is not None:
        raise ValueError("Fixed strain belongs to frequency sweeps")
    if any(v is not None and not c.first_row <= v <= c.last_row
           for v in (c.plateau_start_row, c.plateau_end_row)):
        raise ValueError("Choose reference rows inside the analysis region")

    allowed_x = ({"frequency", "angular frequency"} if frequency else
                 {"strain"} if c.x_unit in ("%", "fraction") else {"stress"})
    rows = range(c.first_row, c.last_row+1)
    masked = set(c.excluded_rows)
    mapped = []
    for key, quantities, unit in ((c.x, allowed_x, c.x_unit),
                                  (c.storage, {"storage modulus"}, c.modulus_unit),
                                  (c.loss, {"loss modulus"}, c.modulus_unit)):
        index = next((i for i, col in enumerate(ds["columns"]) if col["id"] == key), None)
        if index is None:
            raise ValueError("Missing mapped rheology column")
        col = ds["columns"][index]
        if (col.get("quantity", "").casefold() not in quantities
                or ("fraction" if col["unit"] == "1" else col["unit"]) != unit):
            raise ValueError(f"Check workbook quantity and source unit for {key}")
        if col["quantity"].casefold() == "angular frequency" and unit == "Hz":
            raise ValueError("Angular frequency is measured in rad/s. Use the quantity Frequency for data in Hz.")
        name = col["name"].strip()
        role = {c.storage: "storage_modulus", c.loss: "loss_modulus", c.x: "axis"}[key]
        shear_header(name, unit, role)
        values = []
        for row in rows:
            value = ds["rows"][row-1][index]
            if isinstance(value, str):
                try:
                    value = reject_underflow(value, parse_number(value, decimal="."))
                except ValueError:
                    if row not in masked:
                        raise ValueError(f"Invalid value in {key}, workbook row {row}") from None
                    value = None
            if value is None and row not in masked:
                raise ValueError(f"Missing value in {key}, row {row}. Exclude the row or supply a value.")
            values.append(float(value) if value is not None else None)
        mapped.append(dict(id=key, label=name or key, quantity=col["quantity"], unit=unit, values=values))
    return snapshot(ds["workbook"]["id"], 0, map(str, rows), mapped, map(str, c.excluded_rows))


@router.post("/preview")
def preview(req: Preview, store=Depends(store_dependency)):
    c = req.config
    book = _mapped_sheet(req.dataset, c)
    # A display name can be edited. The unit is also checked against the header the instrument wrote.
    evidence = sweep_evidence(store, req.dataset, c.model_dump())
    if evidence["status"] == "contradictory":
        raise ValueError(evidence["message"])
    columns = [column["values"] for column in book["columns"]]
    options = dict(source_rows=list(map(int, book["row_ids"])),
                   excluded_rows=list(map(int, book["excluded"])), modulus_unit=c.modulus_unit)
    if c.method == "frequency_sweep":
        results = analyze_frequency_sweep(*columns, frequency_unit=c.x_unit, **options)
    else:
        results = analyze_amplitude_sweep(
            *columns, amplitude_unit=c.x_unit, plateau_start_row=c.plateau_start_row,
            plateau_end_row=c.plateau_end_row, departure_fraction=c.departure_fraction,
            max_plateau_cv=c.max_plateau_cv, quality_flags=c.quality_flags, **options)
        # Optional diagnostic only. The median reference and departure rule are unchanged.
        if c.reference_trend and results["plateau_modulus_pa"] is not None:
            reference = set(results["plateau_source_rows"])
            indices = [i for i, row in enumerate(results["source_rows"]) if row in reference]
            trend = fit_xy([results["x"][i] for i in indices],
                           [results["storage_modulus_pa"][i] for i in indices])
            results["reference_trend"] = dict(**trend, tool_id="ANA-OLS-01",
                                              source_rows=results["plateau_source_rows"],
                                              slope_unit="Pa/" + results["x_unit"])
    analysis = dict(engine=ENGINE, workbook_id=book["dataset_id"], selection_sha256=book["sha256"],
                    config=c.model_dump(), results=results)
    source = req.dataset["workbook"].get("source") or {}
    return dict(**analysis, digest=_digest(analysis), title=req.title, id=None, sample_id=None,
                sample_name="", dataset_id=None, dataset_sha256=_digest(req.dataset),
                source_sha256=source.get("sha256"), unit_evidence=evidence)


def _schema(store):
    nd.ensure_schema(store)
    with store._db() as db:
        db.executescript(SCHEMA)


def _read(row, dataset):
    report = json.loads(row["report"])
    if (_digest(report) != row["sha256"] or report["id"] != row["id"]
            or report["dataset_id"] != row["dataset_id"] or report["created_at"] != row["created_at"]
            or any(report[k] != dataset[k] for k in ("sample_id", "dataset_sha256", "source_sha256"))):
        raise ValueError("Saved rheology revision failed its integrity check")
    return report


def get_run(store, run_id):
    """Verify the immutable workbook and original bytes. Never rerun saved science."""
    _schema(store)
    with store._db() as db:
        row = store._require(db, TABLE, run_id)
    return _read(row, nd.get_dataset(store, row["dataset_id"]))


@router.get("/runs/{run_id}")
def reopen(run_id: str, store=Depends(store_dependency)):
    """The saved record as it was written. A record without unit evidence gets it in this reply only."""
    report = get_run(store, run_id)
    return report if "unit_evidence" in report else {**report, "unit_evidence": saved_unit_evidence(store, report)}


@router.post("/save", status_code=201)
def save(req: Save, store=Depends(store_dependency)):
    _schema(store)
    dataset = nd.get_dataset(store, req.dataset_id)
    report = preview(Preview(config=req.config, title=req.title, dataset=dataset["dataset"]), store)
    if report["digest"] != req.digest:
        raise HTTPException(409, "Workbook data or settings changed. Preview the selected revision again.")
    sample = dataset["sample_id"]
    specimen = req.config.conditions.specimen_id
    if specimen:
        ensure_sample_profile_schema(store)
    with store._db() as db:
        db.execute("BEGIN IMMEDIATE")
        prior = db.execute(f"SELECT * FROM {TABLE} WHERE request_id=?", (req.request_id,)).fetchone()
        if prior:
            if prior["dataset_id"] == req.dataset_id:
                previous = _read(prior, dataset)
                if previous["digest"] == req.digest and previous["title"] == req.title:
                    return previous
            raise HTTPException(409, "Request ID already used for a different revision")
        if specimen and store._require(db, "v2_specimens", specimen)["sample_id"] != sample:
            raise ValueError("The specimen belongs to another sample")
        report.update(id=_id(), created_at=_now(), sample_id=sample, dataset_id=req.dataset_id,
                      sample_name=store._require(db, "samples", sample)["name"],
                      dataset_sha256=dataset["dataset_sha256"], source_sha256=dataset["source_sha256"])
        db.execute(f"INSERT INTO {TABLE} VALUES (?,?,?,?,?,?)",
                   (report["id"], req.dataset_id, req.request_id, nd.canonical(report),
                    _digest(report), report["created_at"]))
    return report


@router.get("/runs")
def history(sample_id: str | None = None, store=Depends(store_dependency)):
    _schema(store)
    where = "WHERE d.sample_id=?" if sample_id else ""
    with store._db() as db:
        return [dict(row) for row in db.execute(f"""
            SELECT r.id,r.dataset_id,d.sample_id,r.created_at,
              json_extract(r.report,'$.sample_name') sample_name,
              json_extract(r.report,'$.title') title,
              json_extract(r.report,'$.config.method') method,
              json_extract(r.report,'$.config.conditions.temperature_c') temperature_c
            FROM {TABLE} r JOIN {nd.TABLE} d ON d.id=r.dataset_id
            {where} ORDER BY r.created_at DESC,r.rowid DESC""", (sample_id,) if sample_id else ())]


def saved_unit_evidence(store, report):
    """Recheck a saved revision's workbook and original file with today's rules. Nothing is rewritten."""
    dataset, config = nd.get_dataset(store, report["dataset_id"])["dataset"], report["config"]
    try:
        _mapped_sheet(dataset, Config(**config))
    except ValueError as exc:
        name = next((c["name"] for c in dataset["columns"] if c["id"] == config["x"]), "")
        return unit_result("contradictory", config["x_unit"], name, str(exc))
    return sweep_evidence(store, dataset, config)


@router.post("/compatibility")
def compatibility(req: Comparison, store=Depends(store_dependency)):
    def resolve(ref, method):
        report = get_run(store, ref.id) if isinstance(ref, Revision) else preview(ref, store)
        if report["config"]["method"] != method:
            raise ValueError("Select a frequency sweep and an amplitude sweep")
        return report

    f = resolve(req.frequency, "frequency_sweep")
    a = resolve(req.amplitude, "amplitude_sweep")
    result = screen_frequency_points(f["results"], a["results"], frequency_conditions=f["config"]["conditions"],
                                     amplitude_conditions=a["config"]["conditions"])
    # An unsaved sweep has just been checked in preview. A saved one is always checked again.
    result["unit_evidence"] = {
        key: saved_unit_evidence(store, report) if isinstance(ref, Revision) else report["unit_evidence"]
        for key, ref, report in (("frequency", req.frequency, f), ("amplitude", req.amplitude, a))}
    for label, evidence in result["unit_evidence"].items():
        if evidence["status"] in BLOCKING:
            for row in result["rows"]:
                row.update(status="not_directly_verified",
                           reason=f"The saved {label} sweep cannot support verification: {evidence['message']}")
            break
        if evidence["status"] != "stated":
            result["warning"] += f" {label.capitalize()} sweep: {evidence['message']}"
    return result
