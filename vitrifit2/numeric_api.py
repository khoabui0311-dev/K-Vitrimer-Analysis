"""CHP-ASSEMBLY-01 (M1) routes: generic numeric dataset input, plot preview, save/reopen, CSV export.

Quick Analysis uses /api/v2/numeric/preview only (nothing is written). Research saves into an existing
project/sample. Both entrances use the same parser, contract and frontend workspace.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt, StrictStr

from . import numeric_dataset as nd
from .persistence import VitriFitStore

router = APIRouter(prefix="/api/v2/numeric", tags=["Generic numeric datasets"])


def store_dependency():
    from .api import get_store
    return get_store()


class Display(BaseModel):
    model_config = ConfigDict(extra="forbid")
    x: str
    y1: str
    y2: str | None


class ManualTable(BaseModel):
    model_config = ConfigDict(extra="forbid")
    names: list[str]
    units: list[str]
    cells: list[list[str]]
    quantities: list[str] | None = None        # WB-01: optional, "" = not defined


class TextInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["paste", "manual"]
    text: str | None = None
    manual: ManualTable | None = None
    display: Display | None = None


class SaveInput(TextInput):
    request_id: str = Field(min_length=8, max_length=64)
    title: str = Field(min_length=1, max_length=200)


class WorkbookSave(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["workbook"]
    dataset: dict
    title: str = Field(min_length=1, max_length=200)
    request_id: str = Field(min_length=8, max_length=64)
    source_base64: str | None = Field(default=None, max_length=4 * ((nd.MAX_SOURCE_BYTES + 2) // 3))
    source_dataset_id: str | None = None


def _parse(kind, text, manual, template=None):
    if kind == "paste" and manual is not None or kind == "manual" and text is not None:
        raise ValueError("Send only the input that matches its kind")
    return nd.parse_input(kind, text=text, manual=manual.model_dump(exclude_none=True) if manual else None,
                          template=template)


async def _read_template(file: UploadFile) -> bytes:
    data = await file.read(nd.MAX_SOURCE_BYTES + 1)
    if len(data) > nd.MAX_SOURCE_BYTES:
        raise HTTPException(413, "Template file is above the 10 MiB limit")
    return data


def _display_form(display: str | None):
    if display is None or display == "":
        return None
    import json
    try:
        value = json.loads(display)
    except ValueError:
        raise ValueError("Display mapping must be JSON") from None
    return Display.model_validate(value).model_dump()


@router.get("/template")
def template_documentation():
    example = (f"{nd.TEMPLATE_MAGIC},{nd.TEMPLATE_VERSION}\nTime,Signal A,Signal B\ns,mV,1\n"
               "0,1.5,0.2\n1,1.7,0.25\n")
    return {"format": f"{nd.TEMPLATE_MAGIC},{nd.TEMPLATE_VERSION}", "encoding": "UTF-8, comma-separated",
            "lines": ["line 1: " + f"{nd.TEMPLATE_MAGIC},{nd.TEMPLATE_VERSION}", "line 2: one unique name per column",
                      "line 3: one explicit unit per column (1 = dimensionless)",
                      "line 4+: data rows, one finite decimal number per cell"],
            "refused": ["missing or wrong first line", "missing names or units", "empty, text, NaN or infinite cells",
                        "ragged rows", "blank lines inside the table"],
            "limits": {"columns": [2, nd.MAX_COLUMNS], "rows": nd.MAX_ROWS, "bytes": nd.MAX_SOURCE_BYTES},
            "example": example}


@router.post("/workbook/read")
async def workbook_read(file: UploadFile = File(...), sheet: str | None = Form(None)):
    """WB-01: read a CSV/XLSX sheet into cell text for the workbook. Nothing is stored or interpreted."""
    data = await file.read(nd.MAX_SOURCE_BYTES + 1)
    if len(data) > nd.MAX_SOURCE_BYTES:
        raise HTTPException(413, "The file is above the 10 MiB limit")
    table = nd.read_sheet(file.filename or "", data, sheet or None)
    return {**table, "sha256": hashlib.sha256(data).hexdigest()}


@router.post("/preview")
def preview(req: TextInput):
    columns, rows, _ = _parse(req.kind, req.text, req.manual)
    return nd.build_dataset(columns, rows, req.display.model_dump() if req.display else None)


@router.post("/preview/template")
async def preview_template(file: UploadFile = File(...), display: str | None = Form(None)):
    columns, rows, _ = nd.parse_template(await _read_template(file))
    return nd.build_dataset(columns, rows, _display_form(display))


@router.post("/export.csv")
def export_unsaved(req: TextInput):
    columns, rows, _ = _parse(req.kind, req.text, req.manual)
    return _csv(nd.build_dataset(columns, rows, req.display.model_dump() if req.display else None), "dataset")


def _save(store, sample_id, **kw):
    try:
        return nd.save_dataset(store, sample_id, **kw)
    except nd.KeyConflict as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/samples/{sample_id}/datasets", status_code=201)
def save(sample_id: str, req: SaveInput | WorkbookSave, store: VitriFitStore = Depends(store_dependency)):
    if isinstance(req, WorkbookSave):
        try:
            raw = base64.b64decode(req.source_base64, validate=True) if req.source_base64 is not None else None
        except (ValueError, binascii.Error):
            raise ValueError("Invalid workbook file encoding") from None
        return _save(store, sample_id, request_id=req.request_id, title=req.title, kind=req.kind,
                     dataset=req.dataset, upload=raw, source_dataset_id=req.source_dataset_id)
    if req.kind == "paste" and req.manual is not None or req.kind == "manual" and req.text is not None:
        raise ValueError("Send only the input that matches its kind")
    return _save(store, sample_id, request_id=req.request_id, title=req.title, kind=req.kind,
                 display=req.display.model_dump() if req.display else None, text=req.text,
                 manual=req.manual.model_dump(exclude_none=True) if req.manual else None)


@router.post("/samples/{sample_id}/datasets/template", status_code=201)
async def save_template(sample_id: str, file: UploadFile = File(...), request_id: str = Form(...),
                        title: str = Form(...), display: str | None = Form(None),
                        store: VitriFitStore = Depends(store_dependency)):
    data = await _read_template(file)
    return _save(store, sample_id, request_id=request_id, title=title, kind="template",
                 source_name=file.filename or "template.csv", display=_display_form(display), template=data)


@router.get("/samples/{sample_id}/datasets")
def list_saved(sample_id: str, store: VitriFitStore = Depends(store_dependency)):
    return nd.list_datasets(store, sample_id)


@router.get("/datasets/{dataset_id}")
def reopen(dataset_id: str, store: VitriFitStore = Depends(store_dependency)):
    return nd.get_dataset(store, dataset_id)


@router.get("/datasets/{dataset_id}/export.csv")
def export_saved(dataset_id: str, store: VitriFitStore = Depends(store_dependency)):
    rec = nd.get_dataset(store, dataset_id)
    return _csv(rec["dataset"], f"dataset_{dataset_id[:8]}")


@router.get("/datasets/{dataset_id}/source")
def original_source(dataset_id: str, store: VitriFitStore = Depends(store_dependency)):
    data, rec = nd.get_source(store, dataset_id)
    if "workbook" in rec["dataset"]:
        from urllib.parse import quote
        name = rec["source_name"] or f"workbook_{dataset_id[:8]}.json"
        return Response(data, media_type="application/octet-stream", headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + quote(name, safe="")})
    media = "application/json" if rec["input_kind"] == "manual" else "text/plain; charset=utf-8"
    return Response(data, media_type=media, headers={
        "Content-Disposition": f'attachment; filename="dataset_{dataset_id[:8]}_original.'
                               f'{"json" if rec["input_kind"] == "manual" else "txt"}"'})


def _csv(ds, stem):
    return Response(nd.dataset_csv(ds), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{stem}.csv"'})


# ---------------------------------------------------------------- CHP-ASSEMBLY-02 (M2): stress-relaxation fit
from . import numeric_relaxation as nr  # noqa: E402


class RelaxationMapping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    time: StrictStr
    modulus: StrictStr
    temperature_c: StrictFloat | StrictInt | None = None  # pre-WB-02 clients
    temperature: StrictFloat | StrictInt | None = None
    temperature_unit: Literal["°C", "K"] | None = None
    first_row: StrictInt | None = None
    last_row: StrictInt | None = None
    start_s: StrictFloat | StrictInt
    end_s: StrictFloat | StrictInt
    model: StrictStr
    plateau_mode: StrictStr
    component: Literal["characteristic", "fast", "slow"] | None = None
    fixed_plateau_mpa: StrictFloat | StrictInt | None = None
    excluded_rows: list[StrictInt] | None = None

    def checked(self):
        from .api import server_profile
        if self.component is not None and server_profile() != "full":
            raise ValueError("The relaxation series workspace requires the full profile")
        return self.model_dump(exclude_none=True)


class RelaxationPreview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset: dict
    mapping: RelaxationMapping


class RelaxationSave(BaseModel):
    fit_digest: StrictStr | None = None
    model_config = ConfigDict(extra="forbid")
    request_id: str = Field(min_length=8, max_length=64)
    mapping: RelaxationMapping


@router.post("/relaxation/preview")
def relaxation_preview(req: RelaxationPreview):
    return nr.preview(req.dataset, req.mapping.checked())


@router.post("/relaxation/export.csv")
def relaxation_export_unsaved(req: RelaxationPreview):
    return Response(nr.fit_csv(nr.preview(req.dataset, req.mapping.checked())), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="relaxation_fit.csv"'})


@router.get("/datasets/{dataset_id}/relaxation-fits")
def relaxation_list(dataset_id: str, store: VitriFitStore = Depends(store_dependency)):
    return nr.list_fits(store, dataset_id)


@router.post("/datasets/{dataset_id}/relaxation-fits", status_code=201)
def relaxation_save(dataset_id: str, req: RelaxationSave, store: VitriFitStore = Depends(store_dependency)):
    try:
        return nr.save_fit(store, dataset_id, request_id=req.request_id, mapping=req.mapping.checked(),
                           fit_digest=req.fit_digest)
    except nd.KeyConflict as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/relaxation-fits/{run_id}")
def relaxation_reopen(run_id: str, store: VitriFitStore = Depends(store_dependency)):
    return nr.get_fit(store, run_id)


@router.get("/relaxation-fits/{run_id}/export.csv")
def relaxation_export_saved(run_id: str, store: VitriFitStore = Depends(store_dependency)):
    return Response(nr.fit_csv(nr.get_fit(store, run_id)), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="relaxation_fit_{run_id[:8]}.csv"'})


class QuickTime(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    workbook_id: StrictStr = Field(min_length=1)
    title: StrictStr
    model: StrictStr
    component: Literal["characteristic", "fast", "slow"]
    plateau_mode: Literal["Zero", "Fit", "Fixed"]
    fixed_plateau_mpa: StrictFloat | None = None
    temperature_c: StrictFloat
    tau_s: StrictFloat
    r2: StrictFloat
    flags: list[StrictStr]
    flag_codes: list[StrictStr]
    mode_resolution: dict | None = None


class SeriesSelection(BaseModel):
    capture: bool = False
    preview_id: StrictStr | None = None
    model_config = ConfigDict(extra="forbid")
    kinetic_model: Literal["Arrhenius", "VFT"]
    arrhenius_policy: StrictStr = "equal_temperature_mean_ln_tau_v1"
    run_ids: list[StrictStr] = Field(default_factory=list)
    previews: list[QuickTime] = Field(default_factory=list)
    name: StrictStr | None = Field(default=None, min_length=1, max_length=200)
    # Saved run IDs, or workbook IDs for previews, that the researcher includes although unqualified.
    exploratory_run_ids: list[StrictStr] = Field(default_factory=list)


@router.post("/relaxation/kinetics")
def workbook_kinetics(req: SeriesSelection):
    from . import numeric_kinetics
    return numeric_kinetics.kinetics(store_dependency() if req.run_ids else None, **req.model_dump())


@router.get("/relaxation/kinetics/{key}")
def reopen_kinetics(key: str, store: VitriFitStore = Depends(store_dependency)):
    from . import numeric_kinetics
    return numeric_kinetics.reopen(store, key)


@router.get("/samples/{sample_id}/kinetics")
def workbook_series(sample_id: str, store: VitriFitStore = Depends(store_dependency)):
    from . import numeric_kinetics
    return numeric_kinetics.list_saved(store, sample_id)

# TH-01. The workbook payload and dataset read path are shared with relaxation.
class LocalQuadratic(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    order: int
    window_c: float


class Smoothing(LocalQuadratic):
    method: Literal["local_quadratic"]


class ThermalMapping(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    method: str
    columns: dict[str, str]
    reversal_tolerance_c: float | None = None
    cycle_rule: dict[str, float] | None = None


class ThermalSelection(ThermalMapping):
    first: int
    last: int
    direction: Literal["heating", "cooling", "cycles"]
    a: list[int] | None = None
    b: list[int] | None = None
    c: list[int] | None = None
    windows: list[list[int]] | None = Field(default=None, min_length=2, max_length=6)
    specific: bool | None = None
    inflection: LocalQuadratic | None = None
    passes_confirmed: bool | None = None
    target_c: float | None = None
    picked_row: int | None = None
    rate: dict | None = None
    mass: dict | None = None
    frequency_hz: float | None = None
    energy: bool = False
    sign: str | None = None
    baseline: str | None = None


class TgaSelection(ThermalMapping):
    method: Literal["mass", "steps", "dtg", "tangent", "maxdtg", "supplied"]
    first: int
    last: int
    direction: Literal["heating"]
    gas: str = Field(min_length=1, max_length=80)
    reference_row: int | None = None
    mass: dict | None = None
    normalize: bool | None = None
    picked_row: int | None = None
    thresholds: list[float] | None = Field(default=None, min_length=1, max_length=10)
    residue_at_c: list[float] | None = Field(default=None, min_length=1, max_length=10)
    excluded_rows: list[int] | None = Field(default=None, min_length=1, max_length=5000)
    windows: list[list[int]] | None = Field(default=None, min_length=1, max_length=50)
    a: list[int] | None = None
    b: list[int] | None = None
    derivative: Literal["temperature", "time", "signed", "loss_positive"] | None = None
    tolerance: float | None = None
    smoothing: Smoothing | None = None


Wavenumbers = Annotated[list[Annotated[str, Field(max_length=40)]], Field(min_length=2, max_length=2)]


class FtirMapping(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    method: Literal["spectrum"]
    columns: dict[str, str]
    convert: Literal["absorbance", "transmittance_percent"] | None = None


class FtirBandSelection(BaseModel):
    """Baseline anchors and integration limits in cm⁻¹, as decimal text."""
    model_config = ConfigDict(extra="forbid", strict=True)
    anchors: Wavenumbers
    band: Wavenumbers
    peak: str | None = Field(default=None, max_length=40)
    name: str | None = Field(default=None, max_length=40)


class FtirSelection(FtirMapping):
    bands: list[FtirBandSelection] = Field(min_length=1, max_length=12)
    range: Wavenumbers | None = None
    polarity: Literal["peak", "dip"] | None = None
    reference: int | None = None
    normalize: Literal["height", "area"] | None = None
    tolerance: str = Field(max_length=40)


class FtirChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    before: dict
    after: list[dict] = Field(min_length=1, max_length=8)


class ThermalSave(BaseModel):
    model_config = ConfigDict(extra="forbid")
    config: FtirSelection | TgaSelection | ThermalSelection
    digest: str
    specimen_id: str


@router.post("/thermal/trace")
def thermal_trace(dataset: dict, config: ThermalMapping):
    from .numeric_thermal import trace
    return trace(dataset, config.method, config.columns, config.reversal_tolerance_c, config.cycle_rule)


@router.post("/thermal/analyze")
def thermal_preview(dataset: dict, config: TgaSelection | ThermalSelection):
    from .numeric_thermal import analyze
    return analyze(dataset, config.model_dump(exclude_none=True))


@router.post("/ftir/trace")
def ftir_trace(dataset: dict, config: FtirMapping):
    from .numeric_ftir import trace
    return trace(dataset, config.columns, config.convert)


@router.post("/ftir/analyze")
def ftir_preview(dataset: dict, config: FtirSelection):
    from .numeric_ftir import analyze
    return analyze(dataset, config.model_dump(exclude_none=True))


@router.post("/ftir/compare")
def ftir_change(req: FtirChange):
    from .numeric_ftir import compare
    return compare(req.before, req.after)


@router.post("/datasets/{dataset_id}/thermal", status_code=201)
def save_thermal_revision(dataset_id: str, req: ThermalSave, store: VitriFitStore = Depends(store_dependency)):
    from .thermal_revisions import save
    try:
        return save(store, dataset_id, req.specimen_id, req.config.model_dump(exclude_none=True), req.digest)
    except IOError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/thermal/revisions/{analysis_id}")
def open_thermal_revision(analysis_id: str, store: VitriFitStore = Depends(store_dependency)):
    from .thermal_revisions import reopen
    try:
        return reopen(store, analysis_id)
    except IOError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/samples/{sample_id}/thermal")
def list_thermal_revisions(sample_id: str, store: VitriFitStore = Depends(store_dependency)):
    from .thermal_revisions import history
    return history(store, sample_id)
