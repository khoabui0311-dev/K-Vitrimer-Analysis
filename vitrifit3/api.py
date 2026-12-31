"""Local service of VitriFit 3. It keeps no state: the analysis lives in the window and in the researcher's own file."""
from __future__ import annotations

import base64
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import StrictInt, StrictStr, ValidationError

from . import __version__, common, document, figures
from .common import Source, Strict
from .methods import METHODS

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


class Analysis(Strict):
    """The open analysis. The contents of the source files come along only where the measured data itself is drawn or exported."""
    analysis: dict[str, Any]
    source_names: dict[StrictStr, StrictStr] = {}
    sources: dict[StrictStr, Source] = {}


class Drawing(Analysis):
    figure: dict[str, Any]
    format: Literal["pdf", "svg", "png", "tiff"] = "pdf"
    dpi: StrictInt = 300


def _read(model, values):
    try:
        return model(**values)
    except ValidationError as exc:
        first = exc.errors()[0]
        raise ValueError(f"{' / '.join(map(str, first['loc']))}: {first['msg']}") from None


def _method(kind):
    if kind not in METHODS:
        raise ValueError("This version does not have this method")
    return METHODS[kind]


def _draw(kind, req, fmt, **more):
    method = _method(kind)
    settings = _read(method.figure, req.figure)
    analysis, measured = _read(method.analysis, req.analysis), method.measured.get(getattr(settings, "plot", None))
    snaps, notes = measured(analysis, settings, req.sources) if measured else method.panels(analysis, settings)
    return figures.render(snaps, notes, settings, fmt, req.dpi, **more)


@app.get("/api/info")
def info():
    return {"version": __version__, "suffix": document.SUFFIX, "methods": {k: m.info for k, m in METHODS.items()}, **figures.options()}


@app.post("/api/read")
def read(req: Source):
    return common.read_file(req)


@app.post("/api/save")
def save(doc: dict[str, Any]):
    return Response(document.save(doc), media_type="application/json")


@app.post("/api/open")
async def open_file(request: Request):
    return document.open_file(await request.body())


for _kind, _m in METHODS.items():
    app.include_router(_m.router, prefix=f"/api/{_kind}")


@app.post("/api/{kind}/figure/preview")
def preview(kind: str, req: Drawing):
    content, mime, notes = _draw(kind, req, "png", preview=True)
    return {"image": f"data:{mime};base64," + base64.b64encode(content).decode(), "notes": notes}


@app.post("/api/{kind}/figure")
def figure(kind: str, req: Drawing):
    content, mime, _ = _draw(kind, req, req.format)
    return Response(content, media_type=mime)


@app.post("/api/{kind}/export/{table}")
def export(kind: str, table: str, req: Analysis):
    method = _method(kind)
    if table in method.measured_tables:
        text = method.measured_tables[table](_read(method.analysis, req.analysis), req.source_names, req.sources)
    elif table in method.tables:
        text = method.tables[table](_read(method.analysis, req.analysis), req.source_names)
    else:
        raise ValueError("This method has no such table")
    return Response("\ufeff" + text, media_type="text/csv; charset=utf-8")


if DIST.is_dir():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="web")
