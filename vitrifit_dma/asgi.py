"""Mount the local DMA/Tensile studio on the existing VitriFit server.

The parent's local-only and alpha-profile middleware remains authoritative.
The studio has the same single local workspace semantics as the standalone app;
users explicitly save a .vdma file, or a version in the research library when the
parent passes one (vitrifit2/studio_library.py).
"""
from fastapi import FastAPI, Request
from fastapi.responses import Response, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from urllib.parse import quote
import json
from .server import App, WorkspaceRoutes, STATIC, MAX_BODY, PROJECT_HEADER
from .workspace import WorkspaceError, dumps
from . import engine, figures

class Dispatcher(WorkspaceRoutes):
    def __init__(self, app, body, shown=None):
        self.app, self.body, self.shown = app, body, shown

    def _shown_project(self):
        return self.shown

    def _body(self):
        return self.body

    def _json(self, obj, status=200):
        return Response(dumps(obj), status_code=status, media_type="application/json")

    def _error(self, msg, status=400):
        return self._json({"error": msg}, status)

    def _download(self, data, mime, filename):
        return Response(data, media_type=mime, headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
        })


def sent_path(scope, decoded):
    """The path below /api/ as the browser sent it. The dispatcher decodes each part once, so that a "/" or "%" inside
    a specimen ID stays part of that ID. The decoded path no longer tells them apart."""
    raw, root = (scope.get("raw_path") or b"").decode("latin-1").split("?")[0], quote(scope.get("root_path") or "")
    if raw.startswith(root + "/api/"):
        return raw[len(root) + 5:]
    return quote(decoded)


def create_studio(library=None):
    studio = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    state = App(library)

    def dispatch(method, path, body, shown):
        with state.lock:
            handler = Dispatcher(state, body, shown)
            try:
                response = handler._api(method, path)
            except (WorkspaceError, engine.DMAError, figures.FigureError, ValueError, KeyError, IndexError, TypeError) as exc:
                response = handler._error(str(exc))
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Content-Type-Options"] = "nosniff"
            return response

    @studio.api_route("/api/{path:path}", methods=["GET", "POST", "DELETE"])
    async def api(request: Request, path: str):
        # Also enforce local access if this application is served on its own.
        if request.url.hostname not in ("127.0.0.1", "localhost", "testserver"):
            return JSONResponse({"error": "Localhost access only"}, status_code=403)
        if request.headers.get("origin") not in (None, f"{request.url.scheme}://{request.headers.get('host')}"):
            return JSONResponse({"error": "Cross-origin request refused"}, status_code=403)
        body = {}
        if request.method == "POST":
            raw = bytearray()
            async for chunk in request.stream():
                if len(raw) + len(chunk) > MAX_BODY:
                    return JSONResponse({"error": "Request too large"}, status_code=413)
                raw.extend(chunk)
            try:
                body = json.loads(raw or b"{}")
                if not isinstance(body, dict):
                    raise ValueError("JSON object required")
            except (ValueError, UnicodeError) as exc:
                return JSONResponse({"error": str(exc)}, status_code=400)
        return await run_in_threadpool(dispatch, request.method, sent_path(request.scope, path), body,
                                       request.headers.get(PROJECT_HEADER))

    studio.mount("/", StaticFiles(directory=str(STATIC), html=True), name="studio")
    return studio
