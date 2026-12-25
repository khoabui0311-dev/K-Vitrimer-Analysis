"""DMA temperature ramps: E′, E″ and tan δ, glass transition, plateau moduli and crosslink density."""
from fastapi import APIRouter, Request
from pydantic import StrictStr

from vitrifit3.common import Source, Strict
from vitrifit3.methods import Method
from vitrifit_dma.engine import DEFINITIONS

from . import figures, legacy, samples, tables

router = APIRouter()


class SampleRequest(Strict):
    source: Source
    sample: samples.Sample


class SummaryRequest(Strict):
    analysis: samples.Dma
    source_names: dict[StrictStr, StrictStr] = {}


@router.post("/analyze")
def analyze(req: SampleRequest):
    return samples.analyze(req.source, req.sample)


@router.post("/unusable")
def unusable(req: SampleRequest):
    return {"found": samples.unusable(req.source, req.sample)}


@router.post("/summary")
def summary(req: SummaryRequest):
    return {"means": samples.summary(req.analysis)}


@router.post("/legacy")
async def open_studio_file(request: Request):
    return legacy.convert(await request.body())


METHOD = Method(
    analysis=samples.Dma, check=samples.check, router=router, figure=figures.Figure, panels=figures.panels,
    tables={"results": tables.results_csv, "means": tables.means_csv, "curves": tables.curves_csv},
    info={"samples": samples.MAX_SAMPLES, "definitions": DEFINITIONS})
