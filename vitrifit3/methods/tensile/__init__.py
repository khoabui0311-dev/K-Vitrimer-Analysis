"""Tensile tests: stress–strain curves, modulus, strength, break, toughness, yield, declared corrections, and loading cycles."""
from typing import Any

from fastapi import APIRouter, Request
from pydantic import StrictBool

from vitrifit3.common import Source, Strict
from vitrifit3.methods import Method
from vitrifit_dma.tensile import DEFINITIONS
from vitrifit_dma.tensile_cyclic import MAX_CYCLIC, default_recipe
from vitrifit_dma.tensile_mechanics import DEFINITIONS as MORE
from vitrifit_dma.tensile_mechanics import default_mechanics

from . import cyclic, figures, legacy, specimens, tables

router = APIRouter()


class SpecimenRequest(Strict):
    source: Source
    specimen: specimens.Specimen
    measures: specimens.Measures = specimens.Measures()


class AnalyzeRequest(SpecimenRequest):
    strict: StrictBool = False  # refuse impossible settings while the researcher enters them


class CrossingRequest(SpecimenRequest):
    stored: dict[str, Any] | None = None  # the settings before this choice


class CyclicRequest(Strict):
    source: Source
    test: specimens.Cyclic


class ProposalRequest(CyclicRequest):
    min_amplitude: float  # the smallest change of strain that counts as a reversal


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
    return {"means": specimens.summary(req.analysis), "representatives": specimens.representatives(req.analysis), "cyclic": cyclic.compare(req.analysis)}


@router.post("/cyclic/analyze")
def analyze_cyclic(req: CyclicRequest):
    return cyclic.analyze(req.source, req.test)


@router.post("/cyclic/unusable")
def unusable_cyclic(req: CyclicRequest):
    return {"found": specimens.unusable(req.source, req.test.specimen)}


@router.post("/cyclic/propose")
def propose_cycles(req: ProposalRequest):
    return cyclic.propose(req.source, req.test, req.min_amplitude)


@router.post("/legacy")
async def open_studio_file(request: Request):
    return legacy.convert(await request.body())


def check(a: specimens.Tensile, sources: dict) -> bool:
    old = [specimens.check(a, sources), cyclic.check(a, sources)]
    return any(old)


METHOD = Method(
    analysis=specimens.Tensile, check=check, router=router, figure=figures.Figure, panels=figures.panels,
    tables={"results": tables.results_csv, "means": tables.means_csv, "curves": tables.curves_csv, "cycles": tables.cycles_csv,
            "cycle_means": tables.cycle_means_csv},
    upgrade=specimens.upgrade, info={"specimens": specimens.MAX_SPECIMENS, "definitions": {**DEFINITIONS, **MORE}, "mechanics": default_mechanics(),
          "cyclic": MAX_CYCLIC, "cycles": default_recipe()})
