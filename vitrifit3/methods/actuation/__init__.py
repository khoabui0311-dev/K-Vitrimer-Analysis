"""LCE actuation: length against temperature, contraction per cycle, work under a constant load, blocking force, thermal stability."""
from fastapi import APIRouter
from pydantic import Field, StrictInt

from vitrifit2.actuation import LIMITATIONS
from vitrifit2.actuation_comparison import LIMITATIONS as WORK_LIMITATIONS
from vitrifit3.common import Source, Strict
from vitrifit3.methods import Method

from . import blocking, cycles, figures, stability, tables

router = APIRouter()


class TraceRequest(Strict):
    source: Source
    pick: cycles.Pick


class ThresholdRequest(TraceRequest):
    cold_c: float
    hot_c: float


class PairRequest(TraceRequest):
    first_cycle_number: StrictInt = Field(default=1, ge=1)


class CycleRequest(Strict):
    source: Source
    measurement: cycles.Measurement


class BlockingRequest(Strict):
    source: Source
    measurement: blocking.Blocking


class ForceRequest(Strict):
    source: Source
    pick: blocking.ForcePick


class StabilityRequest(Strict):
    analysis: stability.Actuation


@router.post("/points")
def points(req: TraceRequest):
    return cycles.points(req.source, req.pick)


@router.post("/force")
def force(req: ForceRequest):
    return blocking.measured(req.source, req.pick)


@router.post("/find")
def find(req: ThresholdRequest):
    return cycles.find(req.source, req.pick, req.cold_c, req.hot_c)


@router.post("/pairs")
def pairs(req: PairRequest):
    return cycles.pairs(req.source, req.pick, req.first_cycle_number)


@router.post("/cycles")
def calculate(req: CycleRequest):
    return cycles.calculate(req.source, req.measurement)


@router.post("/blocking")
def blocking_force(req: BlockingRequest):
    return blocking.calculate(req.source, req.measurement)


@router.post("/stability")
def series(req: StabilityRequest):
    return stability.calculate(req.analysis)


METHOD = Method(
    analysis=stability.Actuation, check=stability.check, router=router, figure=figures.Figure, panels=figures.panels,
    tables={"cycles": tables.cycles_csv, "curves": tables.curves_csv, "stability": tables.stability_csv,
            "blocking": tables.blocking_csv},
    measured={"raw": figures.raw_panel, "raw_force": figures.raw_force_panel},
    measured_tables={"measured": tables.measured_csv, "measured_force": tables.measured_force_csv},
    info={"definitions": [*LIMITATIONS, *WORK_LIMITATIONS[3:], blocking.DEFINITION], "measurements": stability.MAX_MEASUREMENTS})
