"""Local (loopback) HTTP server for the VitriFit DMA app.

Run:  python -m vitrifit_dma            (opens http://127.0.0.1:8770/)
Files and results stay on this computer; the server only listens on 127.0.0.1.
"""
from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import threading
import traceback
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from . import dataio, engine, figure_transfer, figures, protocol_workspace, tensile_routes
from .workspace import Workspace, WorkspaceError, dumps

STATIC = Path(__file__).with_name("static")
MAX_BODY = 40 * 1024 * 1024
DEFAULT_PORT = 8770
PROJECT_HEADER = "X-VitriFit-Project"
STARTS_PROJECT = ("project", "new", "demo", "library/open")  # POST: replaces the open project, whichever it is
mimetypes.add_type("text/javascript", ".mjs")
mimetypes.add_type("text/javascript", ".js")


class App:
    def __init__(self, library=None):
        self.library = library  # the research library, only inside VitriFit. The standalone app has none
        self.ws = Workspace()
        self.lock = threading.Lock()


class WorkspaceRoutes:
    """Shared protocol dispatcher for standalone HTTP and the VitriFit ASGI mount."""
    # ----------------------------------------------------------- API
    def _api(self, method, path):
        ws = self.app.ws
        parts = [unquote(p) for p in path.split("/")]
        shown = self._shown_project()
        if shown and shown != ws.token and path != "state" and not (method == "POST" and path in STARTS_PROJECT):
            return self._error("This belongs to another project than the one that is open now. Nothing was changed, saved or exported. "
                               "Reload the page to see the open project", HTTPStatus.CONFLICT)
        if method == "GET" and path == "state":
            return self._json(ws.state())
        if method == "GET" and parts[0] == "trace":
            return self._json(ws.trace_view(parts[1]))
        if method == "GET" and path == "results.csv":
            return self._download(ws.results_csv().encode("utf-8-sig"), "text/csv", "dma_results.csv")
        if method == "GET" and path == "results.json":
            return self._download(dumps(ws.analysis_json()).encode("utf-8"), "application/json",
                                  "dma_results.json")
        if method == "GET" and path == "project":
            name = "".join(c if c.isalnum() or c in "-_ " else "_" for c in ws.name).strip() or "project"
            return self._download(dumps(ws.to_project()).encode("utf-8"), "application/json", f"{name}.vdma")
        if method == "GET" and path == "project-for-2.0":
            copy = ws.compatible_copy()
            if not copy["compatible_copy"]["left_out"]:
                return self._error("VitriFit 2.0 knows everything in this project. Save the project as usual")
            name = "".join(c if c.isalnum() or c in "-_ " else "_" for c in ws.name).strip() or "project"
            return self._download(dumps(copy).encode("utf-8"), "application/json", f"{name} - copy for 2_0.vdma")
        if method == "GET" and path == "format":
            return self._download(dumps(ws.format_file()).encode("utf-8"), "application/json",
                                  "figure_format.vdmafmt")
        if method == "GET" and path == "format/tensile":
            return self._download(dumps(ws.format_file("tensile")).encode("utf-8"), "application/json",
                                  "tensile_figure_format.vdmafmt")
        if parts[0] == "library":
            return self._library(method, parts[1:])
        if parts[0] == "tensile":
            return self._tensile(method, parts[1:])
        if parts[0] == "protocols":  # isothermal hold, cycles, multifrequency and batch (protocol_workspace.py)
            out = protocol_workspace.route(ws, method, parts[1:], self._body() if method == "POST" else {})
            return self._json(out[1]) if out[0] == "json" else self._download(*out[1:])
        if method != "POST" and method != "DELETE":
            return self._error("Not found", HTTPStatus.NOT_FOUND)
        body = self._body() if method == "POST" else {}
        if path == "preview":
            raw = base64.b64decode(body["data_base64"])
            return self._json(dataio.preview(raw, body.get("filename", ""), encoding=body.get("encoding"),
                                             sheet=body.get("sheet")))
        if path == "import":
            raw = base64.b64decode(body["data_base64"])
            s = ws.add_sample(raw, filename=body.get("filename", "data"), label=body.get("label", ""),
                              mapping=body["mapping"], units=body["units"], options=body["options"],
                              tan_delta_source=body.get("tan_delta_source", "computed"))
            return self._json({"sample_id": s["sample_id"], "state": ws.state()})
        if path == "demo":
            ws.load_demo()
            return self._json(ws.state())
        if path == "new":
            ws.reset()
            return self._json(ws.state())
        if path == "project":
            report = ws.load_project(body)
            return self._json({"report": report, "state": ws.state()})
        if path == "name":
            ws.name = str(body.get("name", "")).strip()[:120] or ws.name
            return self._json(ws.state())
        if parts[0] == "sample" and len(parts) == 2 and method == "DELETE":
            ws.remove(parts[1])
            return self._json(ws.state())
        if parts[0] == "sample" and len(parts) == 3 and parts[2] == "meta":
            ws.update_meta(parts[1], label=body.get("label"), visible=body.get("visible"),
                           included=body.get("included"))
            return self._json(ws.state())
        if parts[0] == "sample" and len(parts) == 3 and parts[2] == "recipe":
            ws.set_recipe(parts[1], body["recipe"])
            return self._json({"state": ws.state(), "trace": ws.trace_view(parts[1])})
        if path == "groups":
            ws.set_groups(body.get("enabled", False), body.get("groups", []))
            return self._json(ws.state())
        if path in ("figure/preview", "figure/export", "figure/transfer"):
            target = ws.tensile if body.get("figure_kind") == "tensile" else ws
            target.set_figure_format(body.get("format"), body.get("samples"))
            samples, groups = target.figure_inputs()
            fmt = target.figure_format
            if path == "figure/transfer":
                return self._json(figure_transfer.build(samples, fmt, groups, ws.name))
            if path == "figure/preview":
                png, checks = figures.preview_png(samples, fmt, groups=groups, dpi=float(body.get("dpi", 160)))
                return self._json({"png_base64": base64.b64encode(png).decode("ascii"), "checks": checks,
                                   "format": fmt, "font_used": figures.font_used(fmt),
                                   "caption_notes": figures.caption_notes(samples, fmt, groups)})
            kind = body.get("kind", "png")
            prefix = "tensile" if target is ws.tensile else "dma"
            if kind == "csv":
                return self._download(figures.plotted_data_csv(samples, fmt, groups).encode("utf-8-sig"),
                                      "text/csv", f"{prefix}_figure_data.csv")
            if kind == "caption":
                notes = figures.caption_notes(samples, fmt, groups)
                if not notes:
                    raise figures.FigureError("This figure shows no group statistics to describe")
                return self._download(("\r\n".join(notes) + "\r\n").encode("utf-8-sig"), "text/plain; charset=utf-8",
                                      f"{prefix}_{fmt['template']}_caption_notes.txt")
            data, mime, checks = figures.export(samples, fmt, kind, groups=groups)
            ext = "tif" if kind == "tiff" else kind
            return self._download(data, mime, f"{prefix}_{fmt['template']}_{fmt['width_mm']:.0f}mm.{ext}")
        if path == "format":
            fmt = ws.read_format_file(body)
            (ws.tensile if figures.template_kind(fmt["template"]) == "tensile" else ws).set_figure_format(fmt)
            return self._json(ws.state())
        return self._error("Not found", HTTPStatus.NOT_FOUND)

    def _library(self, method, parts):
        """Save to and reopen from the research library. The stored file is the same .vdma that a download gives."""
        ws, library = self.app.ws, self.app.library
        if method == "GET" and not parts:
            return self._json({"available": library is not None, "projects": library.listed() if library else [],
                               "open": ws.library_entry})
        if library is None or method != "POST":
            return self._error("Not found", HTTPStatus.NOT_FOUND)
        body = self._body()
        if parts == ["save"]:
            name = str(body.get("name") or "").strip()[:120]
            if not name:
                raise WorkspaceError("Name the project before saving it to the library")
            project = {**ws.to_project(), "name": name}
            base = None if body.get("as_new") or not ws.library_entry else ws.library_entry["id"]
            entry = library.save(dumps(project).encode("utf-8"), base)
            ws.name, ws.library_entry = name, entry
            # The page compares the stored figures with the ones it shows.
            return self._json({"entry": entry, "figures": {"dma": project["figure"], "tensile": project["tensile"].get("figure")}})
        if parts == ["open"]:
            project, entry = library.load(str(body.get("id")))
            report = ws.load_project(project)
            ws.library_entry = entry
            return self._json({"report": report, "state": ws.state(), "entry": entry})
        return self._error("Not found", HTTPStatus.NOT_FOUND)

    def _tensile(self, method, parts):
        ws, ts = self.app.ws, self.app.ws.tensile
        ext = tensile_routes.dispatch(self, method, parts)  # Tensile Studio extension routes
        if ext is not tensile_routes.NOT_MATCHED:
            return ext
        if method == "GET" and parts[0] == "trace":
            return self._json(ts.trace_view(parts[1]))
        if method == "GET" and parts == ["results.csv"]:
            return self._download(ts.results_csv().encode("utf-8-sig"), "text/csv", "tensile_results.csv")
        if method == "DELETE" and parts[0] == "sample" and len(parts) == 2:
            ts.remove(parts[1])
            return self._json(ws.state())
        if method != "POST":
            return self._error("Not found", HTTPStatus.NOT_FOUND)
        body = self._body()
        if parts == ["import"]:
            raw = base64.b64decode(body["data_base64"])
            s = ts.add_sample(raw, filename=body.get("filename", "data"), label=body.get("label", ""),
                              mapping=body["mapping"], units=body["units"], options=body["options"],
                              geometry=body.get("geometry") or {}, sources=body.get("sources"),
                              material=body.get("material"))
            return self._json({"sample_id": s["sample_id"], "state": ws.state()})
        if parts == ["groups"]:
            ts.set_groups(body.get("enabled", False), body.get("groups", []))
            return self._json(ws.state())
        if parts == ["measures"]:
            ts.set_measures(body.get("measures") or {})
            return self._json(ws.state())
        if parts[0] == "sample" and len(parts) == 3:
            sid, what = parts[1], parts[2]
            if what == "meta":
                ts.update_meta(sid, label=body.get("label"), visible=body.get("visible"),
                               included=body.get("included"))
                return self._json(ws.state())
            if what == "recipe":
                ts.set_recipe(sid, body["recipe"])
                return self._json({"state": ws.state(), "trace": ts.trace_view(sid)})
            if what == "import":
                ts.set_import(sid, geometry=body.get("geometry"), sources=body.get("sources"))
                return self._json({"state": ws.state(), "trace": ts.trace_view(sid)})
        return self._error("Not found", HTTPStatus.NOT_FOUND)



def make_handler(app: App):
    app_instance = app
    class Handler(WorkspaceRoutes, BaseHTTPRequestHandler):
        app = app_instance
        server_version = "VitriFitDMA"

        def log_message(self, fmt, *args):  # quiet console
            pass

        # ----------------------------------------------------------- plumbing
        def _send(self, status, body, ctype="application/json; charset=utf-8", headers=None):
            data = body if isinstance(body, bytes) else body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def _shown_project(self):
            return self.headers.get(PROJECT_HEADER)

        def _json(self, obj, status=HTTPStatus.OK):
            self._send(status, dumps(obj))

        def _error(self, msg, status=HTTPStatus.BAD_REQUEST):
            self._json({"error": msg}, status)

        def _download(self, data, mime, filename):
            self._send(HTTPStatus.OK, data, mime, {"Content-Disposition": f'attachment; filename="{filename}"'})

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                raise WorkspaceError("Request too large")
            raw = self.rfile.read(n) if n else b"{}"
            return json.loads(raw.decode("utf-8") or "{}")

        def _same_origin(self):
            # Refuse cross-site requests to the local API (another web page in the browser).
            origin = self.headers.get("Origin")
            host = self.headers.get("Host", "")
            return origin is None or urlparse(origin).netloc == host

        def _route(self, method):
            path = urlparse(self.path).path
            if path.startswith("/api/"):
                if method != "GET" and not self._same_origin():
                    return self._error("Cross-origin request refused", HTTPStatus.FORBIDDEN)
                try:
                    with app.lock:
                        return self._api(method, path[5:])
                except (WorkspaceError, engine.DMAError, figures.FigureError, ValueError, KeyError) as exc:
                    return self._error(str(exc))
                except Exception:  # pragma: no cover - reported to the UI, details on console
                    traceback.print_exc()
                    return self._error("Unexpected error; see the console window", HTTPStatus.INTERNAL_SERVER_ERROR)
            if method != "GET":
                return self._error("Not found", HTTPStatus.NOT_FOUND)
            rel = "index.html" if path in ("", "/") else unquote(path.lstrip("/"))
            target = (STATIC / rel).resolve()
            if STATIC.resolve() not in target.parents or not target.is_file():
                return self._error("Not found", HTTPStatus.NOT_FOUND)
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            if ctype.startswith("text/"):
                ctype += "; charset=utf-8"
            self._send(HTTPStatus.OK, target.read_bytes(), ctype)

        def do_GET(self):
            self._route("GET")

        def do_POST(self):
            self._route("POST")

        def do_DELETE(self):
            self._route("DELETE")

    return Handler


def make_server(port=DEFAULT_PORT, app=None):
    app = app or App()
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app))
    httpd.app = app
    return httpd


def main(argv=None):
    ap = argparse.ArgumentParser(description="VitriFit DMA – temperature-ramp analysis (local app)")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args(argv)
    httpd = make_server(a.port)
    url = f"http://127.0.0.1:{httpd.server_address[1]}/"
    print(f"VitriFit DMA running at {url}  (Ctrl+C to stop)")
    if not a.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
