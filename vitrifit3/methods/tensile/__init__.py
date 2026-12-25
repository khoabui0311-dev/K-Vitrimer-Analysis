"""Tensile tests: stress–strain curves, modulus, strength, break, toughness, yield and declared corrections."""
from typing import Any

from fastapi import APIRouter, Request
from pydantic import StrictBool

from vitrifit3.common import Source, Strict
from vitrifit3.methods import Method
from vitrifit_dma.tensile import DEFINITIONS
from vitrifit_dma.tensile_mechanics import DEFINITIONS as MORE
from vitrifit_dma.tensile_mechanics import default_mechanics

from . import figures, legacy, specimens, tables

router = APIRouter()


class SpecimenRequest(Strict):
    source: Source
    specimen: specimens.Specimen
    measures: specimens.Measures = specimens.Measures()


class AnalyzeRequest(SpecimenRequest):
    strict: StrictBool = False  # refuse impossible settings while the researcher enters them


class CrossingRequest(SpecimenRequest):
    stored: dict[str, Any] | None = None  # the settings before this choice


class SummaryRequest(Strict):
    analysis: specimens.Tensile


@router.post("/analyze")
def analyze(req: AnalyzeRequest):
    return specimens.analyze(req.source, req.specimen, req.measures, req.strict)


@router.post("/unusable")
def unusable(req: SpecimenRequest):
    return {"found": specimens.unusable(req.source, req.specimen)}


@router.post("/crossing")
def crossing(req: CrossingRequest):
    return {"mechanics": specimens.crossing(req.source, req.specimen, req.measures, req.stored)}


@router.post("/summary")
def summary(req: SummaryRequest):
    return {"means": specimens.summary(req.analysis), "representatives": specimens.representatives(req.analysis)}


@router.post("/legacy")
async def open_studio_file(request: Request):
    return legacy.convert(await request.body())


METHOD = Method(
    analysis=specimens.Tensile, check=specimens.check, router=router, figure=figures.Figure, panels=figures.panels,
    tables={"results": tables.results_csv, "means": tables.means_csv, "curves": tables.curves_csv},
    info={"specimens": specimens.MAX_SPECIMENS, "definitions": {**DEFINITIONS, **MORE}, "mechanics": default_mechanics()})
