"""Local-first FastAPI service for VitriFit 2.0.

Bind to 127.0.0.1 (see run_v2.py). Do not expose this unauthenticated service
to the internet or a laboratory LAN.
"""
from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path
from uuid import UUID

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictFloat, StrictBool, StrictInt, ConfigDict, field_validator

from . import figure_library
from .comparison import compare_runs, curve_series
from .arrhenius_policy import MEAN_POLICY
from .comparison_export import comparison_csv
from .comparison_points import comparison_points_csv
from .kinetic_plot_export import kinetic_plot_csv
from .kinetic_prediction import prediction_catalog, predict_saved_kinetics, prediction_csv
from .kinetic_windows import compare_saved_windows, windows_csv
from .parameter_trends import saved_parameter_trends, parameter_trends_csv
from .observed_crossings import saved_crossing_comparison, crossing_csv
from .observed_kinetics import observed_kinetics_catalog, observed_kinetics, observed_kinetics_csv
from .import_adapter import import_relaxation_upload, preview_relaxation_upload
from .record_provenance import experiment_with_provenance
from .relaxation_specimens import relaxation_context
from .persistence import NotesConflict, VitriFitStore
from .publication_export import export_publication_figure, figure_eligibility
from .science import fit_saved_curve, suggest_automatic_trim
from .fit_reliability import review_saved_fit
from .model_comparison import compare_saved_models
from .advanced_relaxation import build_tts, build_spectrum, advanced_csv
from .figure_composer import render_composition
from .material_publication import list_material_sources
from .dma_comparison import dma_catalog, dma_workspace
from .material_matrix import (create_material_matrix, list_material_matrices,
                              get_material_matrix, material_matrix_csv)
from .material_relaxation import relaxation_catalog
from .network_density import (list_network_sources, network_trace, build_network_estimate,
                              save_network_estimate, list_network_estimates, get_network_estimate, network_estimate_csv,
                              estimate_unit_notice)
from .actuation import (
    MAX_BYTES as MAX_ACTUATION_BYTES, list_actuation_measurements, attach_actuation_source,
    inspect_actuation_source, actuation_workbook_layout, actuation_trace, propose_cycles, propose_sheet_pairs, build_actuation_report,
    save_actuation_report, list_actuation_reports, get_actuation_report, actuation_csv,
)
from .actuation_comparison import cycle_catalog, compare_cycles, comparison_csv as actuation_comparison_csv
from .actuation_stability import (stability_source, build_stability_series, save_stability_series,
                                  list_stability_series, get_stability_series, stability_series_csv)
from .sample_api import router as sample_router
from .ftir_workspace import router as ftir_router
from .tga_workspace import router as tga_router
from .tv_workspace import router as tv_router
from .numeric_api import router as numeric_router
from .numeric_rheology import router as rheology_router

DATA_DIR = Path.home() / ".vitrifit2"
MAX_UPLOAD = 50 * 1024 * 1024


def get_store() -> VitriFitStore:
    return VitriFitStore(Path(os.environ.get("VITRIFIT2_DATA_DIR", DATA_DIR)))


# CHP-ASSEMBLY-01: the Structural Alpha profile (VITRIFIT2_PROFILE=alpha) serves only these API routes.
# Every other /api route -- every scientific engine not yet qualified for the alpha, the API docs and
# the OpenAPI schema -- is refused by the server, whatever the user interface shows.
_ID = r"[A-Za-z0-9_-]{1,64}"
ALPHA_ROUTES = tuple((method, re.compile(pattern)) for method, pattern in (
    ("GET", r"/api/health"), ("GET", r"/api/profile"),
    ("GET", r"/api/projects"), ("POST", r"/api/projects"),
    ("GET", rf"/api/projects/{_ID}/samples"), ("POST", rf"/api/projects/{_ID}/samples"),
    ("GET", r"/api/backup"), ("POST", r"/api/v2/backup/verify"), ("POST", r"/api/v2/backup/restore"),
    ("GET", r"/api/v2/numeric/template"), ("POST", r"/api/v2/numeric/workbook/read"),
    ("POST", r"/api/v2/numeric/preview"), ("POST", r"/api/v2/numeric/preview/template"),
    ("POST", r"/api/v2/numeric/export\.csv"),
    ("GET", rf"/api/v2/numeric/samples/{_ID}/datasets"), ("POST", rf"/api/v2/numeric/samples/{_ID}/datasets"),
    ("POST", rf"/api/v2/numeric/samples/{_ID}/datasets/template"),
    ("GET", rf"/api/v2/numeric/datasets/{_ID}"), ("GET", rf"/api/v2/numeric/datasets/{_ID}/export\.csv"),
    ("GET", rf"/api/v2/numeric/datasets/{_ID}/source"),
    # CHP-ASSEMBLY-02 (M2): stress-relaxation fit of an explicitly mapped numeric dataset (Single KWW / Maxwell).
    ("POST", r"/api/v2/numeric/relaxation/preview"), ("POST", r"/api/v2/numeric/relaxation/export\.csv"),
    ("GET", rf"/api/v2/numeric/datasets/{_ID}/relaxation-fits"),
    ("POST", rf"/api/v2/numeric/datasets/{_ID}/relaxation-fits"),
    ("GET", rf"/api/v2/numeric/relaxation-fits/{_ID}"), ("GET", rf"/api/v2/numeric/relaxation-fits/{_ID}/export\.csv"),
))
PROFILES = ("full", "alpha")


def server_profile() -> str | None:
    value = os.environ.get("VITRIFIT2_PROFILE", "full")
    return value if value in PROFILES else None


def alpha_refusal(method: str, path: str):
    """None when the request may proceed; otherwise (status, detail). Fails closed on an unknown profile."""
    profile = server_profile()
    if profile is None:
        return 503, "Unknown VITRIFIT2_PROFILE; use full or alpha"
    if profile == "full":
        return None
    if path in ("/redoc", "/docs") or path.startswith("/docs/"):
        return 404, "Not available in the Structural Alpha"
    if path == "/api" or path.startswith("/api/"):
        if any(method == m and rx.fullmatch(path) for m, rx in ALPHA_ROUTES):
            return None
        if any(rx.fullmatch(path) for _, rx in ALPHA_ROUTES):
            return 405, "Method not available in the Structural Alpha"
        return 404, "Not available in the Structural Alpha"
    if method not in ("GET", "HEAD"):
        return 405, "Method not available in the Structural Alpha"
    return None


app = FastAPI(title="VitriFit 2.0", version="0.1.0", docs_url="/api/docs",
              openapi_url="/api/openapi.json")

# This service has no user authentication: enforce local host and origin.
@app.middleware("http")
async def localhost_only(request, call_next):
    from fastapi.responses import JSONResponse as Response
    hostname = (request.headers.get("host", "").split(":")[0]).lower()
    origin = request.headers.get("origin")
    if hostname not in ("127.0.0.1", "localhost", "testserver"):
        return Response(status_code=403, content={"detail": "Localhost access only"})
    if origin and origin not in (
        "http://127.0.0.1:8000", "http://localhost:8000",
        "http://127.0.0.1:5173", "http://localhost:5173"
    ):
        return Response(status_code=403, content={"detail": "Untrusted request origin"})
    refusal = alpha_refusal(request.method, request.url.path)
    if refusal is not None:
        return Response(status_code=refusal[0], content={"detail": refusal[1]})
    return await call_next(request)


app.add_middleware(CORSMiddleware,
                   allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_credentials=False, allow_methods=["GET", "POST", "PUT"],
                   allow_headers=["Content-Type"])


@app.exception_handler(ValueError)
async def _bad_request(request, exc: ValueError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(KeyError)
async def _not_found(request, exc: KeyError):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


class Named(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class SampleNotesUpdate(BaseModel):
    text: str = Field(max_length=100_000)
    revision: int = Field(ge=0)


class Region(BaseModel):
    mode: str
    start_s: float
    end_s: float


class FitRequest(BaseModel):
    model: str = "Single_KWW"
    plateau_mode: str = "Zero"
    fixed_plateau_mpa: float = 0.0
    component: str = "characteristic"


class TTSRequest(Named):
    run_ids: list[str] = Field(min_length=2, max_length=40)
    reference_run_id: str
    normalization: str = "observed"
    exploratory_run_ids: list[str] = Field(default_factory=list)


class SpectrumRequest(Named):
    run_id: str
    modes: int = Field(default=50, ge=10, le=100)
    alpha: float = Field(default=0.1, ge=1e-6, le=100)
    subtract_tail: bool = False


class CompositionPanel(BaseModel):
    # A pasted numerical report must never be treated as an unbound calculation.
    kinetic_report: None = Field(default=None, exclude=True)
    comparison_id: str | None = None
    source_figure_id: str | None = None
    source_panel: StrictInt | None = None
    time_unit: str = "s"
    snapshot: dict | None = None
    title: str | None = Field(default=None, max_length=200)
    kind: str
    run_ids: list[str] = Field(default_factory=list, max_length=40)
    session_ids: list[str] = Field(default_factory=list, max_length=6)
    measurement_analysis_ids: list[str] = Field(default_factory=list, max_length=20)
    material_yscale: str = "auto"
    xscale: str = "auto"
    modulus: str = "observed"
    legend: bool = True
    legend_position: str = "best"
    legend_at: list[float] | None = Field(default=None, max_length=2)
    curve_styles: dict | None = None
    axis_settings: dict | None = None
    annotations: list[dict] = Field(default_factory=list, max_length=40)
    kinetic_model: str = "Arrhenius"
    arrhenius_policy: str = MEAN_POLICY
    windows: dict[str, list[float]] = Field(default_factory=dict)
    exploratory_run_ids: list[str] = Field(default_factory=list)


class LibraryName(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class CompositionDraft(BaseModel):
    columns: int = Field(ge=1, le=3)
    panels: list[CompositionPanel] = Field(min_length=1, max_length=6)
    style: dict = Field(default_factory=dict)


class NewComposition(CompositionDraft):
    name: str = Field(min_length=1, max_length=200)
    opened_name: str | None = None  # the name the page showed when it opened the figure


class ImportedFigureTemplate(BaseModel):
    format: str
    version: int
    name: str = Field(min_length=1,max_length=200)
    design: CompositionDraft


class CompareRequest(BaseModel):
    capture: StrictBool = False
    run_ids: list[str]
    mode: str
    temperature_c: float | None = None
    kinetic_model: str = "Arrhenius"
    windows: dict[str, list[float]] = Field(default_factory=dict)
    arrhenius_policy: str = MEAN_POLICY
    exploratory_run_ids: list[str] = Field(default_factory=list)


class ModelComparisonRequest(BaseModel):
    run_ids: list[str] = Field(min_length=2, max_length=12)


class SavedComparison(BaseModel):
    preview_id: str | None = None
    pin_kinetics: StrictBool | None = None
    source_comparison_id: str | None = None
    name: str
    run_ids: list[str]
    mode: str
    settings: dict = Field(default_factory=dict)


class NewPreset(BaseModel):
    name: str
    settings: dict


class FigureDraft(BaseModel):
    @field_validator("composition")
    @classmethod
    def server_reports_only(cls, value):
        if "kinetic_report" in value:
            raise ValueError("Select a saved kinetic source instead of supplying a report")
        return value

    run_ids: list[str]
    preset_id: str | None = None
    composition: dict = Field(default_factory=dict)
    overrides: dict = Field(default_factory=dict)


class NewFigure(FigureDraft):
    name: str


@app.get("/api/health")
def health():
    return {"status": "ok", "application": "VitriFit 2.0", "storage": "local"}


@app.get("/api/profile")
def profile():
    """Which server profile is running, so the interface shows only what the server serves."""
    return {"profile": server_profile()}


@app.get("/api/backup")
def export_backup(store: VitriFitStore = Depends(get_store)):
    return Response(store.export_backup_bytes(), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="vitrifit2-backup.zip"'})


@app.get("/api/projects")
def list_projects(store: VitriFitStore = Depends(get_store)):
    return store.list_projects()


@app.post("/api/projects", status_code=201)
def create_project(req: Named, store: VitriFitStore = Depends(get_store)):
    return {"id": store.create_project(req.name)}


@app.get("/api/projects/{project_id}/samples")
def list_samples(project_id: str, store: VitriFitStore = Depends(get_store)):
    return store.list_samples(project_id)


@app.post("/api/projects/{project_id}/samples", status_code=201)
def create_sample(project_id: str, req: Named, store: VitriFitStore = Depends(get_store)):
    return {"id": store.create_sample(project_id, req.name)}


@app.get("/api/samples/{sample_id}/notes")
def read_sample_notes(sample_id: str, store: VitriFitStore = Depends(get_store)):
    return store.get_sample_notes(sample_id)


@app.put("/api/samples/{sample_id}/notes")
def update_sample_notes(sample_id: str, data: SampleNotesUpdate,
                        store: VitriFitStore = Depends(get_store)):
    try:
        return store.save_sample_notes(sample_id, data.text, data.revision)
    except NotesConflict as exc:
        raise HTTPException(409, str(exc)) from exc


@app.get("/api/samples/{sample_id}/experiments")
def list_experiments(sample_id: str, store: VitriFitStore = Depends(get_store)):
    # D-5: provenance notice derived from the saved import record only; never stored.
    return [experiment_with_provenance(e) for e in store.list_experiments(sample_id)]


@app.post("/api/import-preview")
async def preview_import(file: UploadFile = File(...), declared_time_unit: str | None = Form(None)):
    """Inspect all detected curves and quality issues without saving the file."""
    content = await file.read(MAX_UPLOAD + 1)
    if len(content) > MAX_UPLOAD:
        raise HTTPException(413, f"File limit is {MAX_UPLOAD} bytes")
    return preview_relaxation_upload(Path(file.filename or "").name, content, declared_time_unit=declared_time_unit)


@app.post("/api/samples/{sample_id}/experiments", status_code=201)
async def import_experiment(sample_id: str,
                            file: UploadFile = File(...),
                            metadata: str = Form("{}"),
                            request_id: UUID | None = Form(None),
                            store: VitriFitStore = Depends(get_store)):
    content = await file.read(MAX_UPLOAD + 1)
    if len(content) > MAX_UPLOAD:
        raise HTTPException(413, f"File limit is {MAX_UPLOAD} bytes")
    try:
        meta = json.loads(metadata)
    except json.JSONDecodeError as exc:
        raise ValueError("Experiment metadata must be valid JSON") from exc
    if not isinstance(meta, dict):
        raise ValueError("Experiment metadata must be a JSON object")
    return import_relaxation_upload(store, sample_id, Path(file.filename or "").name,
                                    content, metadata=meta,
                                    request_id=str(request_id) if request_id else None)


@app.get("/api/experiments/{experiment_id}/curves")
def list_curves(experiment_id: str, store: VitriFitStore = Depends(get_store)):
    return store.list_curves(experiment_id)


@app.get("/api/curves/{curve_id}")
def get_curve(curve_id: str, store: VitriFitStore = Depends(get_store)):
    return store.get_curve(curve_id)


@app.get("/api/curves/{curve_id}/suggest-trim")
def suggest_trim(curve_id: str, store: VitriFitStore = Depends(get_store)):
    return suggest_automatic_trim(store, curve_id)


@app.post("/api/curves/{curve_id}/region")
def apply_region(curve_id: str, req: Region, store: VitriFitStore = Depends(get_store)):
    revision = store.apply_region(curve_id, req.mode, req.start_s, req.end_s)
    return {"revision_id": revision, "curve": store.get_curve(curve_id)}


@app.post("/api/curves/{curve_id}/undo")
def undo(curve_id: str, store: VitriFitStore = Depends(get_store)):
    store.undo(curve_id)
    return store.get_curve(curve_id)


@app.post("/api/curves/{curve_id}/redo")
def redo(curve_id: str, store: VitriFitStore = Depends(get_store)):
    store.redo(curve_id)
    return store.get_curve(curve_id)


@app.post("/api/curves/{curve_id}/fit", status_code=201)
def fit(curve_id: str, req: FitRequest, store: VitriFitStore = Depends(get_store)):
    return fit_saved_curve(store, curve_id, model=req.model,
                           plateau_mode=req.plateau_mode,
                           fixed_plateau_mpa=req.fixed_plateau_mpa,
                           component=req.component)


@app.get("/api/analyses")
def list_analyses(project_id: str | None = None,
                  store: VitriFitStore = Depends(get_store)):
    return store.list_analysis_runs(project_id)


@app.get("/api/analyses/{run_id}")
def analysis(run_id: str, store: VitriFitStore = Depends(get_store)):
    run = store.get_analysis(run_id)
    # CL-63 (WG-3): the run reports the specimen its curve is explicitly linked to (null if unassigned).
    return {**run, "specimen_context": relaxation_context(store, run["curve_id"])}


@app.get("/api/analyses/{run_id}/curve")
def analysis_curve(run_id: str, store: VitriFitStore = Depends(get_store)):
    record = store.get_analysis(run_id)
    series = curve_series(store, record)
    if series is None:
        raise ValueError("This revision has no retained observations")
    return {"run_id": run_id, "revision_id": record["revision_id"], **series}


@app.get("/api/analyses/{run_id}/reliability")
def list_reliability_reviews(run_id: str, store: VitriFitStore = Depends(get_store)):
    return store.list_fit_reliability_reviews(run_id)


@app.post("/api/analyses/{run_id}/reliability", status_code=201)
def create_reliability_review(run_id: str, store: VitriFitStore = Depends(get_store)):
    return review_saved_fit(store, run_id)


@app.post("/api/analyses/model-comparison")
def model_comparison(req: ModelComparisonRequest, store: VitriFitStore = Depends(get_store)):
    return compare_saved_models(store, req.run_ids)


@app.get("/api/advanced-relaxation")
def list_advanced_relaxation(store: VitriFitStore = Depends(get_store)):
    return store.list_advanced_relaxation()


@app.post("/api/advanced-relaxation/tts", status_code=201)
def create_tts(req: TTSRequest, store: VitriFitStore = Depends(get_store)):
    report = build_tts(store, req.run_ids, req.reference_run_id, req.normalization, req.exploratory_run_ids)
    return store.save_advanced_relaxation(req.name, "tts", report)


@app.post("/api/advanced-relaxation/spectrum", status_code=201)
def create_spectrum(req: SpectrumRequest, store: VitriFitStore = Depends(get_store)):
    report = build_spectrum(store, req.run_id, req.modes, req.alpha, req.subtract_tail)
    return store.save_advanced_relaxation(req.name, "spectrum", report)


@app.get("/api/advanced-relaxation/{session_id}")
def get_advanced_relaxation(session_id: str, store: VitriFitStore = Depends(get_store)):
    return store.get_advanced_relaxation(session_id)


@app.get("/api/advanced-relaxation/{session_id}/csv")
def export_advanced_relaxation(session_id: str, section: str = "points",
                               store: VitriFitStore = Depends(get_store)):
    session = store.get_advanced_relaxation(session_id)
    return Response(advanced_csv(session, section), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="vitrifit-{session["id"]}-{section}.csv"'})


@app.post("/api/compare")
def compare(req: CompareRequest, store: VitriFitStore = Depends(get_store)):
    return compare_runs(store, req.run_ids, req.mode, req.temperature_c,
                        req.kinetic_model, req.windows, req.arrhenius_policy, capture=req.capture,
                        exploratory=req.exploratory_run_ids)


@app.get("/api/comparisons")
def list_comparisons(store: VitriFitStore = Depends(get_store)):
    return store.list_comparisons()


@app.post("/api/comparisons", status_code=201)
def save_comparison(req: SavedComparison, store: VitriFitStore = Depends(get_store)):
    if {"workbook_inputs", "workbook_report"}.intersection(req.settings):
        raise ValueError("Save workbook regressions from their verified analysis runs")
    if {"project_report", "selection_only_reason"}.intersection(req.settings):
        raise ValueError("A saved project report must be computed from its analysis runs")
    settings = dict(req.settings)
    if req.mode != "kinetics" and (req.pin_kinetics or req.source_comparison_id):
        raise ValueError("Only a kinetics selection can pin a regression")
    if req.source_comparison_id:
        from .kinetic_provenance import saved_report
        settings["project_report"] = saved_report(
            store, req.run_ids, {**settings, "comparison_id": req.source_comparison_id})
    elif req.mode == "kinetics" and (req.pin_kinetics or req.preview_id):
        # Interactive saves replay the verified preview. Older callers may save a selection alone.
        settings["project_report"] = compare_runs(
            store, req.run_ids, "kinetics", kinetic_model=settings.get("kinetic_model", "Arrhenius"),
            windows=settings.get("windows") or {},
            arrhenius_policy=settings.get("arrhenius_policy", MEAN_POLICY), preview_id=req.preview_id,
            exploratory=settings.get("exploratory_run_ids") or ())
    return {"id": store.save_comparison(req.name, req.mode, req.run_ids, settings)}


@app.get("/api/comparisons/{comparison_id}")
def load_comparison(comparison_id: str, store: VitriFitStore = Depends(get_store)):
    session = store.get_comparison(comparison_id)
    if session["mode"] == "kinetics":
        from .kinetic_rules import saved_notes
        session["rule_notes"] = saved_notes(store, session["run_ids"])
    return session


@app.get("/api/comparisons/{comparison_id}/export.csv")
def export_comparison_csv(comparison_id: str,
                          store: VitriFitStore = Depends(get_store)):
    """Download a reproducible comparison table with analysis revision IDs."""
    payload = comparison_csv(store, comparison_id)
    return Response(
        content=payload.encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="vitrifit-comparison.csv"',
                 "Cache-Control": "no-store"},
    )


@app.get("/api/comparisons/{comparison_id}/points.csv")
def export_comparison_points_csv(comparison_id: str,
                                 store: VitriFitStore = Depends(get_store)):
    """Download every parsed observation from the saved curve revisions."""
    payload = comparison_points_csv(store, comparison_id)
    return Response(
        content=payload.encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="vitrifit-comparison-points.csv"',
                 "Cache-Control": "no-store"},
    )


@app.get("/api/comparisons/{comparison_id}/kinetics.csv")
def export_kinetic_plot_csv(comparison_id: str, store: VitriFitStore = Depends(get_store)):
    """Download saved kinetic plot coordinates with explicit row provenance."""
    payload = kinetic_plot_csv(store, comparison_id)
    return Response(
        content=payload.encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="vitrifit-kinetics-plot.csv"',
                 "Cache-Control": "no-store"},
    )


class KineticPredictionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sample_id: str
    temperatures_c: list = Field(min_length=1, max_length=100)
    allow_extrapolation: StrictBool
    tv: dict


@app.get("/api/comparisons/{comparison_id}/prediction-catalog")
def kinetic_prediction_catalog(comparison_id: str, store: VitriFitStore = Depends(get_store)):
    return prediction_catalog(store, comparison_id)


@app.post("/api/comparisons/{comparison_id}/predict")
def predict_kinetics(comparison_id: str, req: KineticPredictionRequest, store: VitriFitStore = Depends(get_store)):
    return predict_saved_kinetics(store, comparison_id, **req.model_dump())


@app.post("/api/comparisons/{comparison_id}/predict.csv")
def export_kinetic_prediction(comparison_id: str, req: KineticPredictionRequest, store: VitriFitStore = Depends(get_store)):
    report = predict_saved_kinetics(store, comparison_id, **req.model_dump())
    return Response(prediction_csv(report).encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="vitrifit-kinetic-prediction.csv"',
                             "Cache-Control":"no-store"})


class KineticWindowsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sample_id: str
    windows: list = Field(min_length=2, max_length=6)


@app.post("/api/comparisons/{comparison_id}/kinetic-windows")
def kinetic_windows(comparison_id: str, req: KineticWindowsRequest, store: VitriFitStore = Depends(get_store)):
    return compare_saved_windows(store, comparison_id, **req.model_dump())


@app.post("/api/comparisons/{comparison_id}/kinetic-windows.csv")
def export_kinetic_windows(comparison_id: str, req: KineticWindowsRequest, store: VitriFitStore = Depends(get_store)):
    report = compare_saved_windows(store, comparison_id, **req.model_dump())
    return Response(windows_csv(report).encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="vitrifit-kinetic-windows.csv"',
                             "Cache-Control": "no-store"})


@app.get("/api/comparisons/{comparison_id}/parameter-trends")
def parameter_trends(comparison_id: str, store: VitriFitStore = Depends(get_store)):
    return JSONResponse(saved_parameter_trends(store, comparison_id), headers={"Cache-Control":"no-store"})


@app.get("/api/comparisons/{comparison_id}/parameter-trends.csv")
def export_parameter_trends(comparison_id: str, store: VitriFitStore = Depends(get_store)):
    report = saved_parameter_trends(store, comparison_id)
    return Response(parameter_trends_csv(report).encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="vitrifit-parameter-trends.csv"',
                             "Cache-Control": "no-store"})


@app.get("/api/comparisons/{comparison_id}/relaxation-crossings")
def relaxation_crossings(comparison_id: str, threshold: str = "one_over_e", store: VitriFitStore = Depends(get_store)):
    return JSONResponse(saved_crossing_comparison(store, comparison_id, threshold),
                        headers={"Cache-Control":"no-store"})


@app.get("/api/comparisons/{comparison_id}/relaxation-crossings.csv")
def export_relaxation_crossings(comparison_id: str, threshold: str = "one_over_e", store: VitriFitStore = Depends(get_store)):
    report = saved_crossing_comparison(store, comparison_id, threshold)
    return Response(crossing_csv(report).encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="vitrifit-relaxation-crossings.csv"',
                             "Cache-Control": "no-store"})


class ObservedKineticsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sample_id: str
    threshold: str
    windows: list = Field(min_length=1, max_length=6)
    confirmed_comparable: StrictBool


@app.get("/api/comparisons/{comparison_id}/observed-kinetics-catalog")
def observed_threshold_catalog(comparison_id: str, store: VitriFitStore = Depends(get_store)):
    return JSONResponse(observed_kinetics_catalog(store, comparison_id), headers={"Cache-Control":"no-store"})


@app.post("/api/comparisons/{comparison_id}/observed-kinetics")
def observed_threshold_kinetics(comparison_id: str, req: ObservedKineticsRequest, store: VitriFitStore = Depends(get_store)):
    return JSONResponse(observed_kinetics(store, comparison_id, **req.model_dump()), headers={"Cache-Control":"no-store"})


@app.post("/api/comparisons/{comparison_id}/observed-kinetics.csv")
def export_observed_threshold_kinetics(comparison_id: str, req: ObservedKineticsRequest, store: VitriFitStore = Depends(get_store)):
    report = observed_kinetics(store, comparison_id, **req.model_dump())
    return Response(observed_kinetics_csv(report).encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="vitrifit-observed-kinetics.csv"',
                             "Cache-Control": "no-store"})


@app.get("/api/figure-templates")
def list_figure_templates(store: VitriFitStore = Depends(get_store)):
    return store.list_figure_templates()


@app.post("/api/figure-templates",status_code=201)
def save_figure_template(req: NewComposition,store: VitriFitStore = Depends(get_store)):
    return store.save_figure_template(req.name, req.model_dump())


@app.post("/api/figure-templates/import",status_code=201)
def import_figure_template(req: ImportedFigureTemplate,store: VitriFitStore = Depends(get_store)):
    if req.format!="vitrifit-layout-template" or req.version!=1:
        raise ValueError("Unsupported layout template format or version")
    return store.save_figure_template(req.name,req.design.model_dump())


@app.get("/api/figure-templates/{template_id}")
def load_figure_template(template_id: str,store: VitriFitStore = Depends(get_store)):
    return store.get_figure_template(template_id)


@app.get("/api/figure-templates/{template_id}/export")
def export_figure_template(template_id: str,store: VitriFitStore = Depends(get_store)):
    template = store.get_figure_template(template_id)
    return JSONResponse({"format":"vitrifit-layout-template","version":1,
                        "name":template["name"],"design":template["design"]},
                        headers={"Cache-Control":"no-store","Content-Disposition":
                                 f'attachment; filename="VitriFit_Layout_{template_id[:8]}.json"'})


class DmaComparisonRequest(BaseModel):
    model_config = {"extra": "forbid"}
    analysis_ids: list[str] = Field(min_length=1, max_length=40)
    target_c: StrictFloat
    tolerance_c: StrictFloat = Field(ge=0, le=5)
    scan_roles: dict[str, str] = Field(default_factory=dict)


@app.get("/api/dma-comparison/sources")
def dma_comparison_sources(store: VitriFitStore = Depends(get_store)):
    return dma_catalog(store)


@app.post("/api/dma-comparison/preview")
def preview_dma_comparison(req: DmaComparisonRequest, store: VitriFitStore = Depends(get_store)):
    try:
        return dma_workspace(store, **req.model_dump())
    except IOError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


class MaterialMatrixRequest(Named):
    analysis_ids: list[str] = Field(default_factory=list, max_length=40)
    relaxation_run_ids: list[str] = Field(default_factory=list, max_length=40)
    derive_arrhenius: StrictBool = False
    target_temperatures_c: list[StrictFloat] = Field(min_length=1, max_length=4)
    tolerance_c: StrictFloat = Field(ge=0, le=5)


@app.post("/api/material-matrices", status_code=201)
def save_material_matrix(req: MaterialMatrixRequest, store: VitriFitStore = Depends(get_store)):
    try:
        return create_material_matrix(store, req.name, req.analysis_ids,
                                      req.target_temperatures_c, req.tolerance_c,
                                      relaxation_run_ids=req.relaxation_run_ids, derive_arrhenius=req.derive_arrhenius)
    except IOError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/material-matrices/sources")
def matrix_sources(store: VitriFitStore = Depends(get_store)):
    return [{**s, "source_kind": "specimen"} for s in list_material_sources(store)] + relaxation_catalog(store)


@app.get("/api/material-matrices")
def material_matrices(store: VitriFitStore = Depends(get_store)):
    return list_material_matrices(store)


def _verified_material_matrix(store, matrix_id):
    try:
        return get_material_matrix(store, matrix_id)
    except IOError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/material-matrices/{matrix_id}")
def load_material_matrix(matrix_id: str, store: VitriFitStore = Depends(get_store)):
    return _verified_material_matrix(store, matrix_id)


@app.get("/api/material-matrices/{matrix_id}/export.csv")
def export_material_csv(matrix_id: str, store: VitriFitStore = Depends(get_store)):
    report = _verified_material_matrix(store, matrix_id)
    return Response(material_matrix_csv(report), media_type="text/csv",
                    headers={"Cache-Control": "no-store", "Content-Disposition":
                             f'attachment; filename="VitriFit_Matrix_{matrix_id[:8]}.csv"'})


@app.get("/api/material-matrices/{matrix_id}/export.json")
def export_material_json(matrix_id: str, store: VitriFitStore = Depends(get_store)):
    report = _verified_material_matrix(store, matrix_id)
    return JSONResponse(report, headers={"Cache-Control": "no-store", "Content-Disposition":
                                        f'attachment; filename="VitriFit_Matrix_{matrix_id[:8]}.json"'})


class NetworkDraft(BaseModel):
    analysis_id: str = Field(min_length=1, max_length=128)
    lower: StrictFloat
    upper: StrictFloat
    isothermal_temperature_c: StrictFloat | None = None
    density_g_cm3: StrictFloat | None = None


class NetworkSave(NetworkDraft, Named):
    expected_preview_digest: str = Field(min_length=64, max_length=64)
    physically_confirmed: StrictBool
    warnings_acknowledged: StrictBool = False


@app.get("/api/network-estimates/sources")
def network_sources(store: VitriFitStore = Depends(get_store)):
    return list_network_sources(store)


@app.get("/api/network-estimates/sources/{analysis_id}")
def load_network_trace(analysis_id: str, store: VitriFitStore = Depends(get_store)):
    try:
        return network_trace(store, analysis_id)
    except IOError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/network-estimates/preview")
def preview_network(req: NetworkDraft, store: VitriFitStore = Depends(get_store)):
    try:
        return build_network_estimate(store, **req.model_dump())
    except IOError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/network-estimates", status_code=201)
def save_network(req: NetworkSave, store: VitriFitStore = Depends(get_store)):
    try:
        return save_network_estimate(store, **req.model_dump())
    except IOError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/network-estimates")
def network_estimates(store: VitriFitStore = Depends(get_store)):
    return list_network_estimates(store)


def _verified_network(store, estimate_id):
    try:
        report = get_network_estimate(store, estimate_id)
        notice = estimate_unit_notice(store, report)
        return {**report, "unit_notice": notice} if notice else report
    except IOError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/network-estimates/{estimate_id}")
def load_network(estimate_id: str, store: VitriFitStore = Depends(get_store)):
    return _verified_network(store, estimate_id)


@app.get("/api/network-estimates/{estimate_id}/export.csv")
def export_network_csv(estimate_id: str, store: VitriFitStore = Depends(get_store)):
    return Response(network_estimate_csv(_verified_network(store, estimate_id)), media_type="text/csv",
                    headers={"Cache-Control":"no-store","Content-Disposition":
                             f'attachment; filename="VitriFit_Network_{estimate_id[:8]}.csv"'})


@app.get("/api/network-estimates/{estimate_id}/export.json")
def export_network_json(estimate_id: str, store: VitriFitStore = Depends(get_store)):
    return JSONResponse(_verified_network(store, estimate_id), headers={"Cache-Control":"no-store",
                        "Content-Disposition":f'attachment; filename="VitriFit_Network_{estimate_id[:8]}.json"'})


class ActuationSheetRange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sheet: str
    first_row: StrictInt
    last_row: StrictInt


class ActuationMapping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sheet: str | None
    delimiter: str
    decimal: str
    first_row: StrictInt
    last_row: StrictInt
    time_column: StrictInt
    temperature_column: StrictInt
    length_column: StrictInt
    time_unit: str
    temperature_unit: str
    length_unit: str
    sheet_ranges: list[ActuationSheetRange] | None = Field(default=None,min_length=2,max_length=100)


class ActuationTraceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str
    mapping: ActuationMapping


class ActuationProposal(ActuationTraceRequest):
    expected_trace_digest: str
    cold_threshold_c: StrictFloat
    hot_threshold_c: StrictFloat


class ActuationPairProposal(ActuationTraceRequest):
    expected_trace_digest: str
    first_cycle_number: StrictInt = 1


class ActuationCycle(BaseModel):
    model_config = ConfigDict(extra="forbid")
    number: StrictInt
    start: StrictInt
    hot: StrictInt
    end: StrictInt
    included: StrictBool
    reason: str = Field(max_length=500)
    cumulative_hold_h: StrictFloat | None


class ActuationDraft(ActuationTraceRequest):
    expected_trace_digest: str
    series_kind: str
    cycles: list[ActuationCycle] = Field(min_length=1,max_length=500)


class ActuationSave(ActuationDraft):
    name: str = Field(min_length=1,max_length=200)
    expected_preview_digest: str
    confirmed: StrictBool
    warnings_acknowledged: StrictBool


def _actuation_call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except IOError as exc:
        raise HTTPException(status_code=409,detail=str(exc)) from exc


@app.get("/api/actuation/measurements")
def actuation_measurements(store: VitriFitStore = Depends(get_store)):
    return list_actuation_measurements(store)


@app.post("/api/actuation/measurements/{measurement_id}/files",status_code=201)
async def new_actuation_source(measurement_id: str, file: UploadFile = File(...),
                               store: VitriFitStore = Depends(get_store)):
    raw = await file.read(MAX_ACTUATION_BYTES+1)
    if len(raw)>MAX_ACTUATION_BYTES:
        raise HTTPException(status_code=413,detail="Upload exceeds 64 MiB")
    return _actuation_call(attach_actuation_source,store,measurement_id,
                          Path(file.filename or "upload.csv").name,raw)


@app.get("/api/actuation/files/{file_id}/inspect")
def actuation_inspect(file_id: str,sheet: str | None=None,delimiter: str=",",from_row: int=1,
                      store: VitriFitStore = Depends(get_store)):
    return _actuation_call(inspect_actuation_source,store,file_id,sheet,delimiter,from_row)


@app.get("/api/actuation/files/{file_id}/layout")
def actuation_layout(file_id: str,store: VitriFitStore = Depends(get_store)):
    return _actuation_call(actuation_workbook_layout,store,file_id)


@app.post("/api/actuation/trace")
def actuation_load_trace(req: ActuationTraceRequest,store: VitriFitStore = Depends(get_store)):
    return _actuation_call(actuation_trace,store,req.file_id,**req.mapping.model_dump())


@app.post("/api/actuation/propose")
def actuation_propose(req: ActuationProposal,store: VitriFitStore = Depends(get_store)):
    trace=_actuation_call(actuation_trace,store,req.file_id,**req.mapping.model_dump())
    if trace["trace_digest"]!=req.expected_trace_digest:
        raise ValueError("Source or mapping changed since trace review")
    return propose_cycles(trace["points"],req.cold_threshold_c,req.hot_threshold_c)


@app.post("/api/actuation/propose-sheet-pairs")
def actuation_propose_sheet_pairs(req: ActuationPairProposal,store: VitriFitStore = Depends(get_store)):
    trace=_actuation_call(actuation_trace,store,req.file_id,**req.mapping.model_dump())
    if trace["trace_digest"]!=req.expected_trace_digest:
        raise ValueError("Source or mapping changed since trace review")
    return propose_sheet_pairs(trace,req.first_cycle_number)


@app.post("/api/actuation/preview")
def actuation_preview(req: ActuationDraft,store: VitriFitStore = Depends(get_store)):
    return _actuation_call(build_actuation_report,store,**req.model_dump())


@app.post("/api/actuation/reports",status_code=201)
def actuation_save(req: ActuationSave,store: VitriFitStore = Depends(get_store)):
    return _actuation_call(save_actuation_report,store,**req.model_dump())


@app.get("/api/actuation/reports")
def actuation_reports(store: VitriFitStore = Depends(get_store)):
    return list_actuation_reports(store)


@app.get("/api/actuation/reports/{report_id}")
def actuation_report(report_id: str,store: VitriFitStore = Depends(get_store)):
    return _actuation_call(get_actuation_report,store,report_id)


@app.get("/api/actuation/reports/{report_id}/export.{fmt}")
def actuation_export(report_id: str,fmt: str,store: VitriFitStore = Depends(get_store)):
    if fmt not in ("csv","trace.csv","json"):
        raise ValueError("Choose csv, trace.csv or json export")
    report=_actuation_call(get_actuation_report,store,report_id)
    headers={"Cache-Control":"no-store","Content-Disposition":f'attachment; filename="VitriFit_Actuation_{report_id[:8]}.{fmt}"'}
    if fmt=="json":
        return JSONResponse(report,headers=headers)
    return Response(actuation_csv(report,points=fmt=="trace.csv"),media_type="text/csv",headers=headers)


class ActuationComparisonRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entries: list[dict] = Field(min_length=2, max_length=10)


@app.get("/api/actuation/reports/{report_id}/cycle-catalog")
def actuation_cycle_catalog(report_id: str, store: VitriFitStore = Depends(get_store)):
    return _actuation_call(cycle_catalog, store, report_id)


@app.post("/api/actuation/compare-cycles")
def actuation_compare_cycles(req: ActuationComparisonRequest, store: VitriFitStore = Depends(get_store)):
    return _actuation_call(compare_cycles, store, req.entries)


@app.post("/api/actuation/compare-cycles.csv")
def actuation_compare_cycles_export(req: ActuationComparisonRequest, store: VitriFitStore = Depends(get_store)):
    result = _actuation_call(compare_cycles, store, req.entries)
    return Response(actuation_comparison_csv(result), media_type="text/csv", headers={
        "Cache-Control": "no-store", "Content-Disposition": 'attachment; filename="VitriFit_Actuation_Comparison.csv"'})


class StabilityEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    report_id: str
    cycle_number: StrictInt
    hold_value: StrictFloat
    included: StrictBool
    reason: str = Field(max_length=500)


class StabilityDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    exposure_kind: str
    exposure_unit: str
    entries: list[StabilityEntry] = Field(min_length=2,max_length=100)


class StabilitySave(StabilityDraft):
    name: str = Field(min_length=1,max_length=200)
    expected_preview_digest: str
    confirmed: StrictBool
    warnings_acknowledged: StrictBool


@app.get("/api/actuation/stability/sources/{report_id}")
def stability_cycle_source(report_id: str,store: VitriFitStore = Depends(get_store)):
    return _actuation_call(stability_source,store,report_id)


@app.post("/api/actuation/stability/preview")
def stability_preview(req: StabilityDraft,store: VitriFitStore = Depends(get_store)):
    return _actuation_call(build_stability_series,store,**req.model_dump())


@app.post("/api/actuation/stability/series",status_code=201)
def stability_save(req: StabilitySave,store: VitriFitStore = Depends(get_store)):
    return _actuation_call(save_stability_series,store,**req.model_dump())


@app.get("/api/actuation/stability/series")
def stability_list(store: VitriFitStore = Depends(get_store)):
    return list_stability_series(store)


@app.get("/api/actuation/stability/series/{series_id}")
def stability_get(series_id: str,store: VitriFitStore = Depends(get_store)):
    return _actuation_call(get_stability_series,store,series_id)


@app.get("/api/actuation/stability/series/{series_id}/export.{fmt}")
def stability_export(series_id: str,fmt: str,store: VitriFitStore = Depends(get_store)):
    if fmt not in ("csv","json"):
        raise ValueError("Choose CSV or JSON")
    report=_actuation_call(get_stability_series,store,series_id)
    headers={"Cache-Control":"no-store","Content-Disposition":f'attachment; filename="VitriFit_Stability_{series_id[:8]}.{fmt}"'}
    if fmt=="json":
        return JSONResponse(report,headers=headers)
    return Response(stability_series_csv(report),media_type="text/csv",headers=headers)


@app.get("/api/figure-compositions/material-sources")
def list_composition_material_sources(store: VitriFitStore = Depends(get_store)):
    return list_material_sources(store, include_workspace=True)


@app.get("/api/figure-compositions")
def list_figure_compositions(store: VitriFitStore = Depends(get_store)):
    return store.list_figure_compositions()


def _panel_notes(manifest, *fields):
    return [f"({p['panel']}) {note}" for p in manifest["panels"] for k in fields for note in p.get(k) or []]


def _notices(manifest):
    """Warnings about the sources and points of a figure. The same list goes with every preview, export and record."""
    points = [f"({p['panel']}) {word}: {e['temperature_c']} °C · {str(e['reason']).replace('_', ' ')}" for p in manifest["panels"]
              for key, word in (("excluded", "Excluded from the fit"), ("warnings", "Review")) for e in (p.get("eligibility") or {}).get(key) or []]
    return _panel_notes(manifest, "disclosures") + list(dict.fromkeys(points))


def _notice_header(manifest):
    notices = _notices(manifest)
    return {"X-VitriFit-Notices": json.dumps(notices, ensure_ascii=True)} if notices else {}


@app.post("/api/figure-compositions/provenance")
def draft_provenance(req: CompositionDraft, store: VitriFitStore = Depends(get_store)):
    """Current sources, checks and warnings of an unsaved plot. Nothing is stored."""
    from .snapshot_panel import record_sources

    if any(p.kind != "snapshot" for p in req.panels):
        raise ValueError("Save a computed composition to download its provenance")
    try:
        _, _, design, manifest = render_composition(store, req.model_dump(), "png", 300, preview=True)
    except IOError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    record_sources(store, design, manifest)
    return {"provenance": manifest, "warnings": _panel_notes(manifest, "disclosures", "limitations")}


@app.post("/api/figure-compositions/preview")
def preview_composition(req: CompositionDraft, store: VitriFitStore = Depends(get_store)):
    from .snapshot_panel import record_sources

    advisory = {}
    try:
        content, mime, _, manifest = render_composition(store, req.model_dump(), "png", 300,
                                                        preview=True, preview_checks=advisory)
    except IOError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    headers = {"Cache-Control": "no-store"}
    if advisory:
        headers["X-VitriFit-Preflight"] = json.dumps(advisory, ensure_ascii=True)
    record_sources(store, req.model_dump(), manifest)
    headers.update(_notice_header(manifest))
    return Response(content, media_type=mime, headers=headers)


@app.get("/api/figure-studio/options")
def figure_options():
    """Fonts that can be drawn on this computer, and the page rules with the source of each."""
    from .figure_layout import JOURNALS
    from .figure_text import fonts

    return {"fonts": fonts(), "journals": JOURNALS}


@app.post("/api/figure-compositions/studio-preview")
def preview_transferred(req: CompositionDraft, store: VitriFitStore = Depends(get_store)):
    """Preview with everything the editor shows beside it. Nothing is stored."""
    from .figure_layout import source_check
    from .snapshot_panel import record_sources

    advisory, studio = {}, {}
    try:
        content, _, design, manifest = render_composition(store, req.model_dump(), "png", 300, preview=True,
                                                          preview_checks=advisory, studio=studio)
    except IOError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    record_sources(store, design, manifest)
    notices = _notices(manifest)
    studio["checks"].append(source_check(notices))
    return JSONResponse({"png_base64": base64.b64encode(content).decode("ascii"), "advisory": advisory or None,
                         "notices": notices, "caption": _panel_notes(manifest, "caption_notes"), **studio},
                        headers={"Cache-Control": "no-store"})


@app.post("/api/figure-compositions/export")
def export_plot_draft(req: CompositionDraft, fmt: str, dpi: int = 300, store: VitriFitStore = Depends(get_store)):
    """Render a temporary plot from its own coordinates. The library is read only to report whether they match and
    what supports the frequency units of saved sources."""
    from .snapshot_panel import record_sources

    if any(p.kind != "snapshot" for p in req.panels):
        raise ValueError("Send a workbook or analysis plot to export an unsaved composition")
    try:
        content, mime, design, manifest = render_composition(store, req.model_dump(), fmt, dpi)
        record_sources(store, design, manifest)
    except IOError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return Response(content, media_type=mime, headers={"Cache-Control": "no-store", **_notice_header(manifest)})


def _store_composition(req, store, base_id=None):
    # Validate the full render before storing anything; save frozen design and provenance.
    from .snapshot_panel import record_sources, verify_sources

    try:
        _, _, design, manifest = render_composition(store, req.model_dump(exclude={"opened_name"}), "png", 300, preview=True)
        verify_sources(store, design)
        record_sources(store, design, manifest)
    except IOError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    try:
        return store.save_figure_composition(req.name, design, manifest, base_id=base_id,
                                             name_typed=req.opened_name is None or req.name.strip() != req.opened_name.strip())
    except figure_library.NewerVersion as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/figure-compositions", status_code=201)
def save_composition(req: NewComposition, store: VitriFitStore = Depends(get_store)):
    return _store_composition(req, store)


@app.post("/api/figure-compositions/{figure_id}/versions", status_code=201)
def save_composition_changes(figure_id: str, req: NewComposition, store: VitriFitStore = Depends(get_store)):
    """Add a version to a figure. figure_id is the latest version the person has seen."""
    return _store_composition(req, store, base_id=figure_id)


@app.get("/api/figure-library/{kind}/removed")
def list_removed(kind: str, store: VitriFitStore = Depends(get_store)):
    return figure_library.removed(store, kind)


@app.post("/api/figure-library/{kind}/{item_id}/name")
def rename_library_item(kind: str, item_id: str, req: LibraryName, store: VitriFitStore = Depends(get_store)):
    """Show another name. The stored record keeps the one it was saved with."""
    figure_library.rename(store, kind, item_id, req.name)
    return {"id": item_id}


@app.post("/api/figure-library/{kind}/{item_id}/hide")
def hide_library_item(kind: str, item_id: str, store: VitriFitStore = Depends(get_store)):
    """Take an item off the lists. The record itself stays and can be restored."""
    figure_library.remove(store, kind, item_id)
    return {"id": item_id}


@app.post("/api/figure-library/{kind}/{item_id}/restore")
def restore_library_item(kind: str, item_id: str, store: VitriFitStore = Depends(get_store)):
    figure_library.restore(store, kind, item_id)
    return {"id": item_id}


@app.get("/api/figure-compositions/{figure_id}")
def load_composition(figure_id: str, store: VitriFitStore = Depends(get_store)):
    return store.get_figure_composition(figure_id)


@app.get("/api/figure-compositions/{figure_id}/export")
def export_composition(figure_id: str, fmt: str = "tiff", dpi: int = 300, inline: bool = False,
                       store: VitriFitStore = Depends(get_store)):
    from .snapshot_panel import record_sources

    saved = store.get_figure_composition(figure_id)
    if any(p["kind"] == "kinetics" and not p.get("kinetic_report") and not p.get("comparison_id")
           for p in saved["design"]["panels"]):
        raise ValueError("This historical panel has no pinned regression. Save a new composition to export.")
    if inline and fmt != "png":
        raise ValueError("Inline preview requires PNG")
    try:
        content, mime, design, manifest = render_composition(store, saved["design"], fmt, dpi, preview=inline)
        record_sources(store, design, manifest)
    except IOError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    disposition = "inline" if inline else "attachment"
    return Response(content, media_type=mime,
                    headers={"Cache-Control": "no-store", **_notice_header(manifest), "Content-Disposition":
                             f'{disposition}; filename="VitriFit_Composition_{figure_id[:8]}.{fmt}"'})


@app.get("/api/figures/presets")
def list_presets(store: VitriFitStore = Depends(get_store)):
    return store.list_figure_presets()


@app.post("/api/figures/presets", status_code=201)
def save_preset(req: NewPreset, store: VitriFitStore = Depends(get_store)):
    return {"id": store.save_figure_preset(req.name, req.settings)}


@app.get("/api/figures/presets/{preset_id}")
def get_preset(preset_id: str, store: VitriFitStore = Depends(get_store)):
    return store.get_figure_preset(preset_id)


@app.get("/api/figures")
def list_figures(store: VitriFitStore = Depends(get_store)):
    return store.list_saved_figures()


@app.post("/api/figures", status_code=201)
def save_figure(req: NewFigure, store: VitriFitStore = Depends(get_store)):
    return {"id": store.save_figure(req.name, req.run_ids,
                                    req.preset_id, req.composition, req.overrides)}


@app.post("/api/figures/preview")
def preview_publication(req: FigureDraft, store: VitriFitStore = Depends(get_store)):
    """Render draft settings without creating a figure record."""
    content, media_type = _render_figure(store, dict(req), fmt="svg", dpi=300,
                                         browser_preview=True)
    return Response(content, media_type=media_type, headers={"Cache-Control": "no-store"})


@app.post("/api/figures/eligibility")
def draft_figure_eligibility(req: FigureDraft, store: VitriFitStore = Depends(get_store)):
    # A draft has no older choice to keep: unqualified fits stay out unless named.
    return figure_eligibility(store, req.run_ids, {"exploratory_run_ids": [], **req.composition})


@app.get("/api/figures/{figure_id}/eligibility")
def saved_figure_eligibility(figure_id: str, store: VitriFitStore = Depends(get_store)):
    figure = store.get_figure(figure_id)
    return figure_eligibility(store, figure["run_ids"], figure["composition"])


@app.get("/api/figures/{figure_id}")
def get_figure(figure_id: str, store: VitriFitStore = Depends(get_store)):
    return store.get_figure(figure_id)


def _render_figure(store: VitriFitStore, figure: dict, fmt: str, dpi: int,
                   *, browser_preview: bool = False) -> tuple[bytes, str]:
    settings = {}
    if figure["preset_id"]:
        settings.update(store.get_figure_preset(figure["preset_id"])["settings"])
    settings.update(figure["overrides"])
    if browser_preview:
        settings["pub_colorspace"] = "RGB"
    composition = figure["composition"]
    kind = {"curves": "relaxation", "relaxation": "relaxation",
            "kinetics": "kinetics", "fixed_temperature": "fixed_temperature",
            "eyring": "eyring", "van_t_hoff": "van_t_hoff"}.get(
                composition.get("plot_type", "relaxation"))
    if kind is None:
        raise ValueError("Unknown figure-composition plot type")
    report = composition.get("kinetic_report")
    if kind == "kinetics" and report is None:
        if figure.get("id") and not composition.get("comparison_id"):
            raise ValueError("This historical figure has no pinned regression. Save a new kinetic figure to export.")
        from .kinetic_provenance import saved_report
        report = saved_report(store, figure["run_ids"], composition)
    return export_publication_figure(
        store, figure["run_ids"], kind, settings, fmt=fmt, dpi=dpi,
        kinetic_model=composition.get("kinetic_model", "Arrhenius"),
        windows=composition.get("windows", {}),
        temperature_c=composition.get("temperature_c"),
        arrhenius_policy=composition.get("arrhenius_policy", MEAN_POLICY), kinetic_report=report,
        exploratory=(composition.get("exploratory_run_ids") if figure.get("id")
                     else composition.get("exploratory_run_ids") or []))


@app.get("/api/figures/{figure_id}/export")
def export_saved_publication(figure_id: str, fmt: str = "tiff",
                             dpi: int = 300, inline: bool = False,
                             store: VitriFitStore = Depends(get_store)):
    """Export a saved manuscript figure with the exact pinned fit revisions."""
    content, media_type = _render_figure(store, store.get_figure(figure_id), fmt, dpi,
                                         browser_preview=inline and fmt == "svg")
    extension = "jpg" if fmt == "jpeg" else fmt
    disposition = "inline" if inline and fmt == "svg" else "attachment"
    return Response(content, media_type=media_type,
                    headers={"Content-Disposition":
                             f'{disposition}; filename="VitriFit_Figure_{figure_id[:8]}.{extension}"'})


app.include_router(sample_router)
app.include_router(ftir_router)
app.include_router(tga_router)
app.include_router(tv_router)
app.include_router(numeric_router)
app.include_router(rheology_router)

# Full-profile only: the parent alpha allowlist refuses every mechanical-studio path.
from vitrifit_dma.asgi import create_studio
app.mount("/api/mechanical-studio", create_studio(), name="mechanical-studio")

# In production, serve the prebuilt React interface from the same origin.
# In development, Vite proxies /api to the localhost backend.
UI_DIST = Path(__file__).resolve().parent / "web" / "dist"
if UI_DIST.is_dir():
    app.mount("/", StaticFiles(directory=str(UI_DIST), html=True), name="web")

