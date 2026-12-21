"""Regression gate: actual frontend thermal route manifest must resolve in the mounted API."""
import json
import re
from pathlib import Path

from vitrifit2.api import app

SRC = Path(__file__).resolve().parents[1] / "vitrifit2/web/src"


def test_thermal_ui_routes():
    manifest = json.loads((SRC / "thermalRoutes.json").read_text(encoding="utf-8"))
    paths = app.openapi()["paths"]
    assert set(manifest) == {"files", "inspect", "suggest", "trace", "history", "create", "verify"}
    for name, spec in manifest.items():
        path = "/api" + spec["path"]
        assert path in paths, (name, path)
        assert spec["method"].lower() in paths[path], (name, spec)
    # Every live workspace request goes through the manifest, never a parallel
    # untested API prefix. Test file includes the real source, not a copy.
    component = (SRC / "ThermalWorkspace.tsx").read_text(encoding="utf-8")
    assert not re.search(r"\bapi\s*(?:<|\()", component)
    for name in manifest:
        assert re.search(r'\bthermalRequest(?:<[^\n]*?>)?\("' + name + r'"\s*,', component), name
    print("PASS all six thermal UI route/method pairs resolve in actual FastAPI OpenAPI")


if __name__ == "__main__":
    test_thermal_ui_routes()
