"""Stress relaxation: fits at several temperatures, then Arrhenius or VFT."""
from fastapi import APIRouter
from pydantic import StrictStr

from vitrifit3.common import Source, Strict
from vitrifit3.methods import Method

from . import curves, figures, kinetics, tables

router = APIRouter()


class SheetPoints(Strict):
    source: Source
    pick: curves.Pick


class FitRequest(Strict):
    source: Source
    curve: curves.Curve
    method: curves.Method


class KineticsRequest(Strict):
    analysis: kinetics.Relaxation
    source_names: dict[StrictStr, StrictStr] = {}


@router.post("/points")
def points(req: SheetPoints):
    return curves.points(req.source, req.pick)


@router.post("/fit")
def fit(req: FitRequest):
    return curves.fit(req.source, req.curve, req.method)


@router.post("/kinetics")
def regression(req: KineticsRequest):
    return kinetics.kinetics(req.analysis, req.source_names)


METHOD = Method(
    analysis=kinetics.Relaxation, check=kinetics.check, router=router, figure=figures.Figure, panels=figures.panels,
    tables={"fits": tables.fits_csv, "points": tables.points_csv, "kinetics": tables.kinetics_csv},
    info={"reasons": kinetics.REASONS, "curves": kinetics.MAX_CURVES})
