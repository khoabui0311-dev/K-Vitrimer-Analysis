"""DMA: temperature ramps, heating and cooling runs side by side, ramps at several frequencies, and isothermal holds."""
from fastapi import APIRouter, Request
from pydantic import StrictStr

from vitrifit3.common import Source, Strict
from vitrifit3.methods import Method
from vitrifit_dma.engine import DEFINITIONS

from . import compare, figures, holds, legacy, samples, tables

router = APIRouter()


class SampleRequest(Strict):
    source: Source
    sample: samples.Sample


class HoldRequest(Strict):
    source: Source
    hold: holds.Hold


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
    return {"means": samples.summary(req.analysis), "hold_means": holds.summary(req.analysis)}


@router.post("/holds/analyze")
def analyze_hold(req: HoldRequest):
    return holds.analyze(req.source, req.hold)


@router.post("/holds/unusable")
def unusable_hold(req: HoldRequest):
    return {"found": holds.unusable(req.source, req.hold)}


@router.post("/compare")
def comparison(req: SummaryRequest):
    return {"cycles": compare.cycles(req.analysis), "frequencies": compare.frequencies(req.analysis)}


@router.post("/legacy")
async def open_studio_file(request: Request):
    return legacy.convert(await request.body())


METHOD = Method(
    analysis=samples.Dma, check=samples.check, router=router, figure=figures.Figure, panels=figures.panels,
    tables={"results": tables.results_csv, "means": tables.means_csv, "curves": tables.curves_csv, "holds": tables.holds_csv,
            "hold_means": tables.hold_means_csv, "cycles": tables.cycles_csv, "frequencies": tables.frequencies_csv},
    upgrade=samples.upgrade, info={"samples": samples.MAX_SAMPLES, "definitions": DEFINITIONS})
