"""Oscillatory shear: frequency sweeps with crossover and viscosity, strain and stress sweeps with the linear range."""
from typing import Literal

from fastapi import APIRouter
from pydantic import StrictStr

from vitrifit3.common import Source, Strict
from vitrifit3.methods import Method

from . import figures, sweeps, tables

router = APIRouter()


class PointsRequest(Strict):
    source: Source
    kind: Literal["frequency", "strain", "stress"]
    pick: sweeps.Pick


class SweepRequest(Strict):
    source: Source
    sweep: sweeps.Sweep
    screening: sweeps.Screening


class CheckRequest(Strict):
    analysis: sweeps.Rheology
    sweep: StrictStr
    sources: dict[StrictStr, Source]


@router.post("/points")
def points(req: PointsRequest):
    return sweeps.points(req.source, req.kind, req.pick)


@router.post("/analyse")
def analyse(req: SweepRequest):
    return sweeps.analyse(req.source, req.sweep, req.screening)


@router.post("/lvr")
def lvr(req: CheckRequest):
    return sweeps.compare(req.analysis, req.sweep, req.sources)


METHOD = Method(
    analysis=sweeps.Rheology, check=sweeps.check, router=router, figure=figures.Figure, panels=figures.panels,
    tables={"results": tables.results_csv, "points": tables.points_csv, "checks": tables.checks_csv}, info={"sweeps": sweeps.MAX_SWEEPS})
