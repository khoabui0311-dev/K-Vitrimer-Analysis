"""Local service of VitriFit 3. It keeps no state: the analysis lives in the window and in the researcher's own file."""
from __future__ import annotations

import base64
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import StrictInt, StrictStr

from . import __version__, curves, document, figures, tables
from .curves import Curve, Method, Pick, Source, Strict

PORT = 8030
DIST = Path(__file__).with_name("dist")
app = FastAPI(title="VitriFit 3", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def localhost_only(request: Request, call_next):
    """There is no user login, so other computers and other web pages are refused."""
    host = request.headers.get("host", "").lower()
    origin = request.headers.get("origin")
    if host.split(":")[0] not in ("127.0.0.1", "localhost", "testserver"):
        return JSONResponse({"detail": "Localhost access only"}, 403)
    if origin is not None and origin != f"http://{host}":
        return JSONResponse({"detail": "Untrusted request origin"}, 403)
    return await call_next(request)


@app.exception_handler(ValueError)
async def refused(request, exc):
    return JSONResponse({"detail": str(exc)}, 422)


class SheetPoints(Strict):
    source: Source
    pick: Pick


class FitRequest(Strict):
    source: Source
    curve: Curve
    method: Method


class Analysis(Strict):
    """The open analysis without the contents of its source files."""
    analysis: document.Relaxation
    source_names: dict[StrictStr, StrictStr] = {}


class Drawing(Analysis):
    figure: figures.Figure
    format: Literal["pdf", "svg", "png", "tiff"] = "pdf"
    dpi: StrictInt = 300


@app.get("/api/info")
def info():
    return {"version": __version__, "suffix": document.SUFFIX, "limits": {"points": curves.MIN_POINTS, "curves": document.MAX_CURVES},
            "reasons": document.REASONS, **figures.options()}


@app.post("/api/read")
def read(req: Source):
    return curves.read_file(req)


@app.post("/api/points")
def points(req: SheetPoints):
    return curves.points(req.source, req.pick)


@app.post("/api/fit")
def fit(req: FitRequest):
    return curves.fit(req.source, req.curve, req.method)


@app.post("/api/kinetics")
def kinetics(req: Analysis):
    return document.kinetics(req.analysis, req.source_names)


@app.post("/api/figure/preview")
def preview(req: Drawing):
    content, mime, notes = figures.render(req.analysis, req.figure, "png", preview=True)
    return {"image": f"data:{mime};base64," + base64.b64encode(content).decode(), "notes": notes}


@app.post("/api/figure")
def figure(req: Drawing):
    content, mime, _ = figures.render(req.analysis, req.figure, req.format, req.dpi)
    return Response(content, media_type=mime)


@app.post("/api/export/{table}")
def export(table: Literal["fits", "points", "kinetics"], req: Analysis):
    if table == "kinetics":
        a = req.analysis
        if not a.kinetics or a.kinetics["request"] != document.kinetic_request(a):
            raise ValueError("Calculate the kinetics first")
        text = document.kinetics_csv(a.kinetics, "")
    else:
        text = tables.fits_csv(req.analysis, req.source_names) if table == "fits" else tables.points_csv(req.analysis)
    return Response("\ufeff" + text, media_type="text/csv; charset=utf-8")


@app.post("/api/save")
def save(doc: dict[str, Any]):
    return Response(document.save(doc), media_type="application/json")


@app.post("/api/open")
async def open_file(request: Request):
    return document.open_file(await request.body())


if DIST.is_dir():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="web")
