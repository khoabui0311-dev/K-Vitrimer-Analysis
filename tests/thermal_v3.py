"""What the tests of DSC and TGA in VitriFit 3 share. Example files are synthetic with known answers."""
import base64
import csv
import hashlib
import io
from pathlib import Path

from fastapi.testclient import TestClient

from vitrifit2 import numeric_dataset as nd
from vitrifit3.api import app

EXAMPLES = Path(__file__).parents[1] / "examples" / "workbook"
client = TestClient(app)


class Kind:
    def __init__(self, kind):
        self.kind = kind

    def post(self, path, body, status=200):
        r = client.post(f"/api/{path}" if path in ("save", "open", "read") else f"/api/{self.kind}/{path}", **({"content": body} if isinstance(body, bytes) else {"json": body}))
        assert r.status_code == status, r.text
        return r

    def refusal(self, path, body):
        return self.post(path, body, 422).json()["detail"]

    def run(self, src, curve, task):
        return self.post("run", {"source": src, "curve": curve, "task": task}).json()

    def document(self, src, curve, tasks, figure=None):
        body = {"source": src, "curve": curve}
        analysis = {"curves": [curve], "tasks": tasks, "views": {curve["id"]: self.post("view", body).json()},
                    "results": {t["id"]: self.run(src, curve, t) for t in tasks}}
        return by_browser({"kind": self.kind, "sources": {curve["pick"]["source"]: src}, "analysis": analysis, "figure": figure or {}})

    def table(self, name, doc):
        body = {"analysis": doc["analysis"], "source_names": {k: s["name"] for k, s in doc["sources"].items()}}
        return list(csv.DictReader(io.StringIO(self.post(f"export/{name}", body).content.decode("utf-8-sig"))))


def by_browser(value):
    """The interface keeps 120.0 as 120."""
    if isinstance(value, dict):
        return {k: by_browser(v) for k, v in value.items()}
    if isinstance(value, list):
        return [by_browser(v) for v in value]
    return int(value) if isinstance(value, float) and value.is_integer() else value


def source(name, data):
    return {"name": name, "base64": base64.b64encode(data).decode()}


def example(path):
    return source(Path(path).name, (EXAMPLES / path).read_bytes())


def pick(src, columns, first=3, last=None, sheet=None, **more):
    data = base64.b64decode(src["base64"])
    cells = client.post("/api/read", json=src).json()["sheets"][0]["cells"] if last is None else []
    return {"source": hashlib.sha256(data).hexdigest(), "sheet": sheet, "first_row": first, "last_row": last or len(cells), "decimal_comma": False,
            "columns": {k: {"at": at, "unit": unit} for k, (at, unit) in columns.items()}, **more}


def rows_of(src, columns=(0, 1), first=3):
    """Numbers of the file, read without version 3."""
    return [[float(r[c]) for c in columns] for r in nd.read_sheet(src["name"], base64.b64decode(src["base64"]))["cells"][first - 1:]]


def dataset(columns, rows):
    """A 2.1 workbook dataset, built without version 3. `columns` are (id, unit, quantity)."""
    return {"format": nd.FORMAT, "workbook": {"id": "w"}, "display": {"x": columns[0][0], "y1": columns[1][0], "y2": None},
            "columns": [{"id": i, "name": i, "unit": u, "quantity": q} for i, u, q in columns], "rows": rows}


def values(result):
    return {m["name"]: m["value"] for m in result["metrics"]}


def value(result, start):
    return next(v for k, v in values(result["report"]).items() if k.startswith(start))


LOOK = {"color": "#0f5c63", "marker": "circle", "label": "Material A", "visible": True}
AXIS = {"title": "", "min": None, "max": None}
STYLE = {"width_mm": 84, "height_mm": 70, "font": "DejaVu Sans", "label_size": 8, "tick_size": 7, "legend_size": 6.5, "line_width": 1.2, "marker_size": 3,
         "open_markers": True, "legend": "best", "letters": True, "transparent": False}
