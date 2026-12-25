"""IR (FTIR): spectra, bands with their ratios, and comparison."""
from fastapi import APIRouter

from vitrifit3.common import Source, Strict
from vitrifit3.methods import Method

from . import bands, figures, reading, spectra, tables

router = APIRouter()


class SpectrumRequest(Strict):
    source: Source
    pick: spectra.Pick
    convert: bands.Settings.model_fields["convert"].annotation = ""


class MeasureRequest(Strict):
    source: Source
    spectrum: spectra.Spectrum
    settings: bands.Settings


class CompareRequest(Strict):
    before: dict
    after: list[dict]


@router.post("/read")
def read(req: Source):
    return reading.read_file(req)


@router.post("/spectrum")
def spectrum(req: SpectrumRequest):
    return spectra.trace(req.source, req.pick, req.convert)


@router.post("/measure")
def measure(req: MeasureRequest):
    return bands.measure(req.source, req.spectrum, req.settings)


@router.post("/compare")
def compare(req: CompareRequest):
    """Per spectrum its changes, or the reason why it cannot be compared."""
    out = []
    for r in req.after:
        try:
            out.append(bands.nf.compare(req.before, [r])["changes"][0])
        except ValueError as exc:
            out.append(str(exc))
    return {"changes": out}


METHOD = Method(
    analysis=bands.Ftir, check=bands.check, router=router, figure=figures.Figure, panels=figures.panels,
    tables={"bands": tables.bands_csv, "spectra": tables.spectra_csv}, info={"spectra": bands.MAX_SPECTRA})
