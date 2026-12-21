"""Local-only sample profile and rheology endpoints for the v2 web app."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field, StrictBool, StrictInt, ConfigDict

from .record_provenance import with_provenance
from .relaxation_specimens import (experiment_specimen_links, link_curves_to_specimen, relaxation_context,
                                   specimen_relaxation)
from .persistence import VitriFitStore
from .sample_profile import (
    create_specimen, create_measurement, get_sample_profile,
    list_measurement_files, get_measurement_file,
)
from .rheology_workflow import analyze_rheology_csv, get_rheology_analysis
from .rheology_history import (
    list_rheology_analyses, reanalyze_rheology_file,
    compare_rheology_analyses, check_frequency_sweep_lvr,
)
from .rheology_manifest import export_rheology_manifest_json
from .tensile_workflow import import_tensile_csv, get_tensile_analysis, list_tensile_analyses
from .thermal_workflow import import_thermal_csv, get_thermal_analysis, list_thermal_analyses
from .thermal_workflow import (
    attach_thermal_workspace_file, open_thermal_workspace_trace, inspect_thermal_workspace_file,
    suggest_thermal_workspace_file,
    create_thermal_workspace_analysis, get_thermal_workspace_analysis,
    list_thermal_workspace_analyses, verify_thermal_workspace_analysis,
)
from .sample_manifest import export_sample_analysis_manifest
from .backup_verify import verify_backup_bytes
from .backup_restore import RestoreConflict, restore_backup_bytes
from .material_batches import (
    Conflict as MaterialConflict, batch_history, correct_batch, correct_material, create_batch, create_material,
    link_sample_to_batch, list_batches, list_materials, material_history, project_hierarchy, sample_batch_link)
from .formulations import add_formulation, batch_formulations, get_formulation

router = APIRouter(prefix="/api/v2", tags=["Sample profiles and rheology"])
MAX_UPLOAD = 50 * 1024 * 1024


def store_dependency():
    # Import lazily to avoid circular dependency with the main API module.
    from .api import get_store
    return get_store()


class ThermalRows(BaseModel):
    row_start: StrictInt
    row_end: StrictInt


class ThermalWindowInput(ThermalRows):
    direction: str


class ThermalOnsetInput(BaseModel):
    glassy: ThermalRows
    transition: ThermalRows


class ThermalMidpointInput(BaseModel):
    pre: ThermalRows
    post: ThermalRows


class ThermalLayout(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: str
    sheet: str | None
    first_row: StrictInt
    last_row: StrictInt
    delimiter: str
    decimal_mark: str
    encoding: Literal["utf-8-sig", "windows-1252", "utf-16"] = "utf-8-sig"


class ThermalSuggestInput(BaseModel):
    file_id: str
    sheet: str | None = None


class ThermalInspectInput(BaseModel):
    file_id: str
    sheet: str | None
    delimiter: str
    from_row: StrictInt = 1
    encoding: Literal["utf-8-sig", "windows-1252", "utf-16"] = "utf-8-sig"


class ThermalTraceInput(BaseModel):
    compare_only_column: str | None = None
    file_id: str
    columns: dict[str, str]
    reversal_threshold_c: float
    layout: ThermalLayout | None = None


class ThermalWorkspaceInput(ThermalTraceInput):
    window: ThermalWindowInput
    modulus_unit: str = ""
    heat_flow_unit: str = ""
    scan_rate_c_min: float | None = None
    onset_windows: ThermalOnsetInput | None = None
    midpoint_windows: ThermalMidpointInput | None = None
    parent_id: str | None = None
    label: str | None = Field(default=None, max_length=120)


class SpecimenInput(BaseModel):
    label: str = Field(min_length=1, max_length=200)
    metadata: dict = Field(default_factory=dict)


class MeasurementInput(BaseModel):
    technique: str
    method: str
    conditions: dict = Field(default_factory=dict)


class ReanalysisInput(BaseModel):
    plateau_points: int | None = None
    departure_fraction: float | None = None
    max_plateau_cv: float | None = None


class ComparisonInput(BaseModel):
    analysis_ids: list[str] = Field(min_length=2)
    required_condition_keys: list[str] = Field(min_length=1)


class ManifestInput(BaseModel):
    analysis_ids: list[str] = Field(min_length=1)
    include_results: bool = True


class LvrEvidenceInput(BaseModel):
    frequency_analysis_id: str
    lvr_analysis_id: str


@router.get("/samples/{sample_id}/profile")
def sample_profile(sample_id: str, store: VitriFitStore = Depends(store_dependency)):
    return get_sample_profile(store, sample_id)


@router.post("/samples/{sample_id}/specimens", status_code=201)
def new_specimen(sample_id: str, req: SpecimenInput,
                 store: VitriFitStore = Depends(store_dependency)):
    return {"id": create_specimen(store, sample_id, req.label, req.metadata)}


@router.post("/specimens/{specimen_id}/measurements", status_code=201)
def new_measurement(specimen_id: str, req: MeasurementInput,
                    store: VitriFitStore = Depends(store_dependency)):
    return {"id": create_measurement(
        store, specimen_id, req.technique, req.method, req.conditions)}


@router.get("/measurements/{measurement_id}/files")
def measurement_files(measurement_id: str,
                      store: VitriFitStore = Depends(store_dependency)):
    return list_measurement_files(store, measurement_id)


@router.get("/files/{file_id}/raw")
def download_raw(file_id: str, store: VitriFitStore = Depends(store_dependency)):
    # Keep downloaded filename generic; never trust an uploaded filename as a path.
    return Response(get_measurement_file(store, file_id),
                    media_type="application/octet-stream",
                    headers={"Content-Disposition": 'attachment; filename="vitrifit-original.bin"'})


@router.post("/measurements/{measurement_id}/rheology/import", status_code=201)
async def import_rheology(
    measurement_id: str,
    file: UploadFile = File(...),
    method: str = Form(...),
    columns_json: str = Form(...),
    frequency_unit: str | None = Form(None),
    modulus_unit: str | None = Form(None),
    strain_unit: str | None = Form(None),
    plateau_points: int = Form(5),
    departure_fraction: float = Form(.05),
    max_plateau_cv: float = Form(.03),
    store: VitriFitStore = Depends(store_dependency),
):
    content = await file.read(MAX_UPLOAD + 1)
    if len(content) > MAX_UPLOAD:
        raise HTTPException(413, "Upload exceeds 50 MiB")
    try:
        columns = json.loads(columns_json)
    except json.JSONDecodeError as exc:
        raise ValueError("Column mapping must be valid JSON") from exc
    if not isinstance(columns, dict):
        raise ValueError("Column mapping must be a JSON object")
    analysis_id = analyze_rheology_csv(
        store, measurement_id, Path(file.filename or "upload.csv").name,
        content, method=method, columns=columns,
        frequency_unit=frequency_unit, modulus_unit=modulus_unit,
        strain_unit=strain_unit, plateau_points=plateau_points,
        departure_fraction=departure_fraction,
        max_plateau_cv=max_plateau_cv)
    return get_rheology_analysis(store, analysis_id)


@router.get("/measurements/{measurement_id}/rheology/analyses")
def analysis_history(measurement_id: str,
                     store: VitriFitStore = Depends(store_dependency)):
    return [with_provenance(a) for a in list_rheology_analyses(store, measurement_id)]


@router.get("/rheology/analyses/{analysis_id}")
def load_analysis(analysis_id: str,
                  store: VitriFitStore = Depends(store_dependency)):
    return with_provenance(get_rheology_analysis(store, analysis_id))


@router.post("/rheology/analyses/{analysis_id}/reanalyze", status_code=201)
def reanalyze(analysis_id: str, req: ReanalysisInput,
              store: VitriFitStore = Depends(store_dependency)):
    new_id = reanalyze_rheology_file(
        store, analysis_id, plateau_points=req.plateau_points,
        departure_fraction=req.departure_fraction,
        max_plateau_cv=req.max_plateau_cv)
    return get_rheology_analysis(store, new_id)


@router.post("/rheology/compare")
def compare(req: ComparisonInput, store: VitriFitStore = Depends(store_dependency)):
    return compare_rheology_analyses(
        store, req.analysis_ids,
        required_condition_keys=req.required_condition_keys)


@router.post("/rheology/lvr-evidence")
def lvr_evidence(req: LvrEvidenceInput,
                 store: VitriFitStore = Depends(store_dependency)):
    return check_frequency_sweep_lvr(
        store, req.frequency_analysis_id, req.lvr_analysis_id)


@router.post("/rheology/manifest")
def manifest(req: ManifestInput, store: VitriFitStore = Depends(store_dependency)):
    content = export_rheology_manifest_json(
        store, req.analysis_ids, include_results=req.include_results)
    return Response(content, media_type="application/json",
                    headers={"Content-Disposition":
                             'attachment; filename="vitrifit-rheology-manifest.json"'})


@router.post("/measurements/{measurement_id}/tensile/import", status_code=201)
async def import_tensile(
    measurement_id: str,
    file: UploadFile = File(...),
    columns_json: str = Form(...),
    gauge_length_mm: float = Form(...),
    width_mm: float = Form(...),
    thickness_mm: float = Form(...),
    modulus_fit_strain_min: float = Form(.0005),
    modulus_fit_strain_max: float = Form(.005),
    calculate_true: bool = Form(True),
    force_unit: str | None = Form(None),
    displacement_unit: str | None = Form(None),
    store: VitriFitStore = Depends(store_dependency),
):
    content = await file.read(MAX_UPLOAD + 1)
    if len(content) > MAX_UPLOAD:
        raise HTTPException(413, "Upload exceeds 50 MiB")
    try:
        columns = json.loads(columns_json)
    except json.JSONDecodeError as exc:
        raise ValueError("Column mapping must be valid JSON") from exc
    if not isinstance(columns, dict):
        raise ValueError("Column mapping must be an object")
    aid = import_tensile_csv(
        store, measurement_id, Path(file.filename or "tensile.csv").name,
        content, columns=columns, gauge_length_mm=gauge_length_mm,
        width_mm=width_mm, thickness_mm=thickness_mm,
        modulus_fit_strain_min=modulus_fit_strain_min,
        modulus_fit_strain_max=modulus_fit_strain_max,
        calculate_true=calculate_true, force_unit=force_unit,
        displacement_unit=displacement_unit, require_unit_choice=True)
    return get_tensile_analysis(store, aid)


@router.get("/measurements/{measurement_id}/tensile/analyses")
def tensile_history(measurement_id: str,
                    store: VitriFitStore = Depends(store_dependency)):
    return [with_provenance(a) for a in list_tensile_analyses(store, measurement_id)]


@router.get("/tensile/analyses/{analysis_id}")
def tensile_analysis(analysis_id: str,
                     store: VitriFitStore = Depends(store_dependency)):
    return with_provenance(get_tensile_analysis(store, analysis_id))


@router.post("/measurements/{measurement_id}/thermal/import", status_code=201)
async def import_thermal(
    measurement_id: str,
    file: UploadFile = File(...),
    method: str = Form(...),
    columns_json: str = Form(...),
    modulus_unit: str = Form(""),
    heat_flow_unit: str = Form(""),
    heating_rate_c_min: float | None = Form(None),
    store: VitriFitStore = Depends(store_dependency),
):
    content = await file.read(MAX_UPLOAD + 1)
    if len(content) > MAX_UPLOAD:
        raise HTTPException(413, "Upload exceeds 50 MiB")
    try:
        columns = json.loads(columns_json)
    except json.JSONDecodeError as exc:
        raise ValueError("Column mapping must be valid JSON") from exc
    if not isinstance(columns, dict):
        raise ValueError("Column mapping must be a JSON object")
    aid = import_thermal_csv(
        store, measurement_id, Path(file.filename or "thermal.csv").name,
        content, method=method, columns=columns,
        modulus_unit=modulus_unit, heat_flow_unit=heat_flow_unit,
        heating_rate_c_min=heating_rate_c_min)
    return get_thermal_analysis(store, aid)


@router.get("/measurements/{measurement_id}/thermal/analyses")
def thermal_history(measurement_id: str,
                    store: VitriFitStore = Depends(store_dependency)):
    return [with_provenance(a) for a in list_thermal_analyses(store, measurement_id)]


@router.get("/thermal/analyses/{analysis_id}")
def thermal_analysis(analysis_id: str,
                     store: VitriFitStore = Depends(store_dependency)):
    return with_provenance(get_thermal_analysis(store, analysis_id))


@router.post("/measurements/{measurement_id}/thermal/workspace/files", status_code=201)
async def thermal_workspace_file(
    measurement_id: str, file: UploadFile = File(...),
    store: VitriFitStore = Depends(store_dependency),
):
    content = await file.read(MAX_UPLOAD + 1)
    if len(content) > MAX_UPLOAD:
        raise HTTPException(413, "Upload exceeds 50 MiB")
    return attach_thermal_workspace_file(
        store, measurement_id, Path(file.filename or "thermal.csv").name, content)


@router.post("/measurements/{measurement_id}/thermal/workspace/suggest")
def thermal_workspace_suggest(measurement_id: str, body: ThermalSuggestInput,
                              store: VitriFitStore = Depends(store_dependency)):
    return suggest_thermal_workspace_file(store, measurement_id, body.file_id, sheet=body.sheet)


@router.post("/measurements/{measurement_id}/thermal/workspace/inspect")
def thermal_workspace_inspect(measurement_id: str, body: ThermalInspectInput,
                              store: VitriFitStore = Depends(store_dependency)):
    return inspect_thermal_workspace_file(store, measurement_id, body.file_id,
        sheet=body.sheet, delimiter=body.delimiter, from_row=body.from_row, encoding=body.encoding)


@router.post("/measurements/{measurement_id}/thermal/workspace/trace")
def thermal_workspace_trace(measurement_id: str, body: ThermalTraceInput,
                            store: VitriFitStore = Depends(store_dependency)):
    return open_thermal_workspace_trace(
        store, measurement_id, body.file_id, columns=body.columns,
        reversal_threshold_c=body.reversal_threshold_c, layout=body.layout.model_dump(exclude_unset=True) if body.layout else None,
        compare_only_column=body.compare_only_column)


@router.post("/measurements/{measurement_id}/thermal/workspace/analyses", status_code=201)
def thermal_workspace_create(measurement_id: str, body: ThermalWorkspaceInput,
                             store: VitriFitStore = Depends(store_dependency)):
    return create_thermal_workspace_analysis(
        store, measurement_id, body.file_id, columns=body.columns,
        reversal_threshold_c=body.reversal_threshold_c, window=body.window.model_dump(),
        modulus_unit=body.modulus_unit, heat_flow_unit=body.heat_flow_unit,
        scan_rate_c_min=body.scan_rate_c_min,
        onset_windows=None if body.onset_windows is None else body.onset_windows.model_dump(),
        midpoint_windows=None if body.midpoint_windows is None else body.midpoint_windows.model_dump(),
        parent_id=body.parent_id, label=body.label, layout=body.layout.model_dump(exclude_unset=True) if body.layout else None)


@router.get("/measurements/{measurement_id}/thermal/workspace/analyses")
def thermal_workspace_history(measurement_id: str,
                              store: VitriFitStore = Depends(store_dependency)):
    return list_thermal_workspace_analyses(store, measurement_id)


@router.get("/thermal/workspace/analyses/{analysis_id}")
def thermal_workspace_analysis(analysis_id: str,
                               store: VitriFitStore = Depends(store_dependency)):
    return get_thermal_workspace_analysis(store, analysis_id)


@router.get("/thermal/workspace/analyses/{analysis_id}/verify")
def thermal_workspace_verify(analysis_id: str,
                             store: VitriFitStore = Depends(store_dependency)):
    return verify_thermal_workspace_analysis(store, analysis_id)


@router.post("/analyses/manifest")
def sample_manifest(req: ManifestInput,
                    store: VitriFitStore = Depends(store_dependency)):
    content = export_sample_analysis_manifest(
        store, req.analysis_ids, include_results=req.include_results)
    return Response(content, media_type="application/json",
                    headers={"Content-Disposition":
                             'attachment; filename="vitrifit-sample-analysis-manifest.json"'})


@router.post("/backup/verify")
async def verify_uploaded_backup(file: UploadFile = File(...)):
    """Validate an archive in memory; never extract or overwrite workspace."""
    # Prevent unbounded multipart uploads from exhausting local memory.
    max_archive_bytes = 512 * 1024 * 1024
    payload = await file.read(max_archive_bytes + 1)
    if len(payload) > max_archive_bytes:
        raise HTTPException(413, "Backup exceeds 512 MiB verification limit")
    try:
        return verify_backup_bytes(payload)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/backup/restore", status_code=201)
async def restore_uploaded_backup(file: UploadFile = File(...), target_dir: str = Form(...),
                                  store: VitriFitStore = Depends(store_dependency)):
    """Verify, then restore into a new empty directory; never overwrites or merges."""
    max_archive_bytes = 512 * 1024 * 1024
    payload = await file.read(max_archive_bytes + 1)
    if len(payload) > max_archive_bytes:
        raise HTTPException(413, "Backup exceeds 512 MiB restore limit")
    try:
        return restore_backup_bytes(payload, target_dir, store.root)
    except RestoreConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


# ---------------------------------------------------------------- CL-57 materials and synthesis batches
class MaterialInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)


class BatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(min_length=1, max_length=200)
    synthesis_date: str | None = None
    notes: str = Field(default="", max_length=20000)


class BatchLinkInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    batch_id: str | None
    note: str = Field(default="", max_length=4000)


def _conflict(call):
    try:
        return call()
    except MaterialConflict as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/projects/{project_id}/materials", status_code=201)
def new_material(project_id: str, req: MaterialInput, store: VitriFitStore = Depends(store_dependency)):
    return {"id": _conflict(lambda: create_material(store, project_id, req.name, req.description))}


@router.get("/projects/{project_id}/materials")
def project_materials(project_id: str, store: VitriFitStore = Depends(store_dependency)):
    return list_materials(store, project_id)


@router.post("/materials/{material_id}/batches", status_code=201)
def new_batch(material_id: str, req: BatchInput, store: VitriFitStore = Depends(store_dependency)):
    return {"id": _conflict(lambda: create_batch(store, material_id, req.label, req.synthesis_date, req.notes))}


@router.get("/materials/{material_id}/batches")
def material_batches(material_id: str, store: VitriFitStore = Depends(store_dependency)):
    return list_batches(store, material_id)


@router.post("/samples/{sample_id}/batch-link", status_code=201)
def new_batch_link(sample_id: str, req: BatchLinkInput, store: VitriFitStore = Depends(store_dependency)):
    return _conflict(lambda: link_sample_to_batch(store, sample_id, req.batch_id, req.note))


@router.get("/samples/{sample_id}/batch-link")
def get_batch_link(sample_id: str, store: VitriFitStore = Depends(store_dependency)):
    return sample_batch_link(store, sample_id)


@router.get("/projects/{project_id}/hierarchy")
def get_project_hierarchy(project_id: str, store: VitriFitStore = Depends(store_dependency)):
    return project_hierarchy(store, project_id)


# ---------------------------------------------------------------- CL-58 synthesis formulations
class FormulationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["theoretical", "actual"]
    components: list[dict]
    parent_id: str | None = None
    note: str = Field(default="", max_length=4000)


@router.post("/batches/{batch_id}/formulations", status_code=201)
def new_formulation(batch_id: str, req: FormulationInput, store: VitriFitStore = Depends(store_dependency)):
    return _conflict(lambda: add_formulation(store, batch_id, req.kind, req.components,
                                             parent_id=req.parent_id, note=req.note))


@router.get("/batches/{batch_id}/formulations")
def list_batch_formulations(batch_id: str, store: VitriFitStore = Depends(store_dependency)):
    return batch_formulations(store, batch_id)


@router.get("/formulations/{formulation_id}")
def one_formulation(formulation_id: str, store: VitriFitStore = Depends(store_dependency)):
    return get_formulation(store, formulation_id)



# ---------------------------------------------------------------- CL-62A audited material/batch corrections
class MaterialCorrectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: StrictInt
    reason: str = Field(min_length=1, max_length=4000)
    name: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=4000)


class BatchCorrectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: StrictInt
    reason: str = Field(min_length=1, max_length=4000)
    label: str | None = Field(default=None, max_length=200)
    synthesis_date: str | None = None          # explicit null records "date not recorded"
    notes: str | None = Field(default=None, max_length=20000)


def _supplied(req, fields, nullable=()):
    """Only fields present in the request are corrected; null is meaningful only where allowed."""
    out = {}
    for f in fields:
        if f in req.model_fields_set:
            value = getattr(req, f)
            if value is None and f not in nullable:
                raise HTTPException(422, f"{f} cannot be null")
            out[f] = value
    return out


@router.post("/materials/{material_id}/corrections", status_code=201)
def new_material_correction(material_id: str, req: MaterialCorrectionInput,
                            store: VitriFitStore = Depends(store_dependency)):
    fields = _supplied(req, ("name", "description"))
    return _conflict(lambda: correct_material(store, material_id, expected_revision=req.expected_revision,
                                              reason=req.reason, **fields))


@router.get("/materials/{material_id}/history")
def get_material_history(material_id: str, store: VitriFitStore = Depends(store_dependency)):
    return material_history(store, material_id)


@router.post("/batches/{batch_id}/corrections", status_code=201)
def new_batch_correction(batch_id: str, req: BatchCorrectionInput, store: VitriFitStore = Depends(store_dependency)):
    fields = _supplied(req, ("label", "synthesis_date", "notes"), nullable=("synthesis_date",))
    return _conflict(lambda: correct_batch(store, batch_id, expected_revision=req.expected_revision,
                                           reason=req.reason, **fields))


@router.get("/batches/{batch_id}/history")
def get_batch_history(batch_id: str, store: VitriFitStore = Depends(store_dependency)):
    return batch_history(store, batch_id)


# ---------------------------------------------------------------- CL-63 specimen-scoped stress relaxation
class RelaxationSpecimenLinkInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    curve_ids: list[str] = Field(min_length=1)
    specimen_id: str | None
    expected_revisions: dict[str, StrictInt]
    confirm_multiple_curves: StrictBool = False
    note: str = Field(default="", max_length=2000)


@router.get("/experiments/{experiment_id}/specimen-links")
def get_relaxation_specimen_links(experiment_id: str, store: VitriFitStore = Depends(store_dependency)):
    return experiment_specimen_links(store, experiment_id)


@router.post("/experiments/{experiment_id}/specimen-links", status_code=201)
def new_relaxation_specimen_links(experiment_id: str, req: RelaxationSpecimenLinkInput,
                                  store: VitriFitStore = Depends(store_dependency)):
    return _conflict(lambda: link_curves_to_specimen(
        store, experiment_id, curve_ids=req.curve_ids, specimen_id=req.specimen_id,
        expected_revisions=req.expected_revisions, confirm_multiple_curves=req.confirm_multiple_curves,
        note=req.note))


@router.get("/specimens/{specimen_id}/relaxation")
def get_specimen_relaxation(specimen_id: str, store: VitriFitStore = Depends(store_dependency)):
    return specimen_relaxation(store, specimen_id)


@router.get("/curves/{curve_id}/context")
def get_relaxation_context(curve_id: str, store: VitriFitStore = Depends(store_dependency)):
    return relaxation_context(store, curve_id)
