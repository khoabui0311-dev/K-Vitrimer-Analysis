"""Structural Alpha M1 server profile (CHP-ASSEMBLY-01).

Builds a separate FastAPI app that registers ONLY an explicit allowlist of the
existing CL68 routes plus the generic numeric dataset routes. Every other
route (all scientific analysis endpoints) is not registered, so it answers 404
and is absent from the OpenAPI document. The full app in ``api.py`` is not
changed. The alpha refuses to start without an explicit disposable library
directory (VITRIFIT2_DATA_DIR) and never uses the default ~/.vitrifit2.
"""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from fastapi.staticfiles import StaticFiles

from . import api as full
from .sample_api import router as sample_router
from .generic_datasets import router as generic_router

PROFILE = "structural-alpha-m1"

# (method, path) pairs reused unchanged from the CL68 app.
ALLOWED = {
    ("GET", "/api/backup"),
    ("GET", "/api/projects"), ("POST", "/api/projects"),
    ("GET", "/api/projects/{project_id}/samples"), ("POST", "/api/projects/{project_id}/samples"),
    ("POST", "/api/v2/backup/verify"), ("POST", "/api/v2/backup/restore"),
}


def _check_library() -> Path:
    value = os.environ.get("VITRIFIT2_DATA_DIR", "").strip()
    if not value:
        raise RuntimeError("Structural Alpha needs an explicit disposable VITRIFIT2_DATA_DIR")
    root = Path(value).expanduser().resolve()
    if root == (Path.home() / ".vitrifit2").resolve():
        raise RuntimeError("Structural Alpha refuses the default library ~/.vitrifit2")
    return root


def build_app() -> FastAPI:
    _check_library()
    app = FastAPI(title="VitriFit Structural Alpha (M1)", version="0.1.0-alpha",
                  docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.middleware("http")(full.localhost_only)
    app.add_exception_handler(ValueError, lambda r, e: JSONResponse(status_code=422, content={"detail": str(e)}))
    app.add_exception_handler(KeyError, lambda r, e: JSONResponse(status_code=404, content={"detail": str(e)}))

    @app.get("/api/health")
    def health():
        return {"status": "ok", "application": "VitriFit 2.0", "storage": "local",
                "profile": PROFILE, "library": "disposable"}

    seen = set()
    # Direct app routes plus the sample router that api.py includes (backup verify/restore).
    for route in [*full.app.router.routes, *sample_router.routes]:
        if isinstance(route, APIRoute):
            pairs = {(method, route.path) for method in route.methods}
            if pairs <= ALLOWED:          # a route is copied only if ALL its methods are allowed
                app.router.routes.append(route)
                seen |= pairs
    missing = ALLOWED - seen
    if missing:
        raise RuntimeError(f"Alpha allowlist routes not found in the base app: {sorted(missing)}")
    app.include_router(generic_router)

    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
    def not_enabled(rest: str):
        # Any API path outside the allowlist is not part of the alpha (instead of the static mount's 405).
        return JSONResponse(status_code=404, content={"detail": "Not available in Structural Alpha M1"})
    if full.UI_DIST.is_dir():
        app.mount("/", StaticFiles(directory=str(full.UI_DIST), html=True), name="web")
    return app


app = build_app()
