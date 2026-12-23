"""Write library.zip with the frozen VitriFit #45 code. Synthetic data only.

Run from a checkout of 04451494ed494c0836507bf152a77ab6e00870a2, never from a later version:
    python /path/to/make_library.py /path/to/library.zip
"""
import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, os.getcwd())
import numpy as np  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from vitrifit2 import science  # noqa: E402
from vitrifit2.api import app, get_store  # noqa: E402
from vitrifit2.persistence import VitriFitStore  # noqa: E402

T = np.geomspace(.25, 8000., 60)


def modulus(kind, scale):
    if kind == "single":
        return 2*np.exp(-(T/(700*scale))**.75)
    fast, slow = (1., 1.) if kind == "prony" else (.59, .87)
    return .84*np.exp(-(T/(11*scale))**fast) + 1.16*np.exp(-(T/(820*scale))**slow)


with tempfile.TemporaryDirectory() as folder:
    store = VitriFitStore(folder)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    def post(path, **body):
        response = client.post("/api" + path, json=body)
        assert response.status_code < 300, response.text
        return response.json()

    project, index = store.create_project("Frozen"), {}
    for kind, model in [("dual", "Dual_KWW"), ("single", "Single_KWW"), ("prony", "Two-Maxwell (Prony)")]:
        sample, runs = store.create_sample(project, kind), []
        for temperature, scale in [(105., 1.), (125., .68), (145., .39)]:
            curve = store.import_experiment(sample, kind + ".csv", f"{kind}{temperature}".encode(), [dict(
                source_curve_id="c", temperature_c=temperature, time_s=T.tolist(),
                modulus_mpa=modulus(kind, scale).tolist())])["curve_ids"][0]
            runs.append(science.fit_saved_curve(store, curve, model, component="characteristic" if kind == "single" else "slow")["run_id"])
        preview = post("/compare", run_ids=runs, mode="kinetics", capture=True)
        comparison = post("/comparisons", name=kind, mode="kinetics", run_ids=runs, pin_kinetics=True,
                          preview_id=preview["preview_id"], settings={"kinetic_model": "Arrhenius"})["id"]
        figures = {name: post("/figures", name=f"{kind} {name}", run_ids=runs, composition=spec)["id"] for name, spec in {
            "direct": {"plot_type": "kinetics"}, "comparison": {"plot_type": "kinetics", "comparison_id": comparison},
            "eyring": {"plot_type": "eyring"}}.items()}
        panels = [dict(kind="kinetics", run_ids=runs), dict(kind="kinetics", run_ids=runs, comparison_id=comparison)]
        figures["panels"] = post("/figure-compositions", name=kind + " panels", columns=2, panels=panels, style={})["id"]
        index[kind] = {"sample": sample, "runs": runs, "comparison": comparison, "figures": figures}
    with zipfile.ZipFile(sys.argv[1], "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("index.json", json.dumps(index, indent=1))
        for path in sorted(Path(folder).rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(folder))
