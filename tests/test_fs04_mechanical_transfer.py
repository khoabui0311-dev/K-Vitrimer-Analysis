"""FS-04. Plots of the DMA & Tensile Studio reach Figure Studio without changed values."""
import copy
import json

import numpy as np
import pytest
from fastapi.testclient import TestClient

from vitrifit2 import api
from vitrifit2.figure_composer import render_composition
from vitrifit2.persistence import VitriFitStore
from vitrifit2.snapshot_panel import _factor, prepare_snapshot
from vitrifit_dma import figure_transfer, figures
from vitrifit_dma.workspace import Workspace

STYLE = {"pub_preset": "Custom", "pub_w": 17., "pub_h": 18.}


@pytest.fixture(scope="module")
def ws():
    ws = Workspace()
    ws.load_demo()
    ws.averaging = ws.tensile.averaging = True
    return ws


def sent(ws, template, **fmt):
    target = ws.tensile if template[0] == "T" else ws
    target.set_figure_format({"template": template, **fmt})
    samples, groups = target.figure_inputs()
    transfer = figure_transfer.build(samples, target.figure_format, groups, ws.name)
    # The browser parses the reply and writes it again: 20.0 becomes 20.
    whole = lambda v: int(v) if isinstance(v, float) and v.is_integer() else (
        {k: whole(x) for k, x in v.items()} if isinstance(v, dict) else [whole(x) for x in v] if isinstance(v, list) else v)
    return whole(json.loads(json.dumps(transfer))), samples, groups


def design(panels):
    return {"columns": min(2, len(panels)), "style": STYLE,
            "panels": [{"kind": "snapshot", "snapshot": p, "legend": False} for p in panels]}


@pytest.mark.parametrize("template,panels", [("F1", 1), ("F2", 2), ("F3", 1), ("F4", 2), ("T1", 1), ("T2", 4), ("T3", 1), ("T4", 1)])
def test_every_template_transfers_and_renders(ws, template, panels):
    transfer, _, _ = sent(ws, template)
    assert len(transfer["panels"]) == panels
    content, _, _, manifest = render_composition(None, design(transfer["panels"]), "svg")
    assert content.startswith(b"<?xml")
    for source in (s for p in manifest["panels"] for s in p["sources"]):
        assert source["sent_sha256"] and source["project"] == ws.name and source["unit"]


def test_curves_are_the_stored_values_with_their_identity(ws):
    transfer, samples, _ = sent(ws, "T1")
    curves = [t for t in transfer["panels"][0]["traces"] if t["role"] == "signal"]
    for curve, s in zip(curves, samples, strict=True):
        trace, n = s["trace"], len(curve["x"])
        end = trace["row_ids"].index(s["analysis"]["recipe"]["break_row_id"]) + 1
        assert n == end and curve["x"] == trace["strain"][:n] and curve["y"] == trace["stress_pa"][:n]
        assert curve["rows"] == [int(r.split("-")[1]) for r in trace["row_ids"][:n]]
        assert (curve["xUnit"], curve["yUnit"]) == ("fraction", "Pa")
        assert curve["pin"]["dataset_sha256"] == trace["data_sha256"]
        assert curve["pin"]["source_sha256"] == trace["source"]["original_sha256"]
        assert curve["pin"]["rows_after_break_not_sent"] == len(trace["row_ids"]) - end
    visible, _, _ = prepare_snapshot(transfer["panels"][0], 0, 100_000)
    np.testing.assert_allclose(visible[0][1], np.array(samples[0]["trace"]["strain"][:len(visible[0][1])]) * 100, rtol=1e-14)


def test_statistics_equal_the_studio(ws):
    transfer, samples, groups = sent(ws, "T4", bar_property="toughness")
    _, summaries = figures.tensile_summary_table(samples, groups)
    for trace, expected in zip(transfer["panels"][0]["traces"], (g["toughness"] for g in summaries), strict=True):
        assert trace["stats"] == {"n": expected["n"], "mean": expected["mean"], "sd": expected["sd"]}
        assert [m["specimen"] for m in trace["pin"]["members"]] == expected["samples"]
        assert trace["yUnit"] == "J/m³" and transfer["panels"][0]["axes"]["y1"]["unit"] == "MJ/m³"
    _, provenance, _ = prepare_snapshot(transfer["panels"][0], 0, 100_000)
    assert "(n = 3)" in provenance["caption_notes"][-1] and "n − 1" in provenance["caption_notes"][1]
    assert provenance["sources"][0]["stats"]["n"] == 3
    assert _factor("J/m³", "MJ/m³") == pytest.approx(1e-6)


@pytest.mark.parametrize("change", [
    lambda t: t["y"].__setitem__(0, t["y"][0] * 1.0001), lambda t: t["stats"].__setitem__("sd", 1),
    lambda t: t["stats"].__setitem__("n", 9), lambda t: t.__setitem__("yUnit", "MPa"), lambda t: t["pin"].pop("sent_sha256")])
def test_changed_numbers_are_refused(ws, change):
    panel = copy.deepcopy(sent(ws, "T4")[0]["panels"][0])
    change(panel["traces"][0])
    with pytest.raises(ValueError):
        prepare_snapshot(panel, 0, 100_000)


def test_labels_and_styles_stay_editable(ws):
    panel = copy.deepcopy(sent(ws, "T4")[0]["panels"][0])
    panel["traces"][0].update(label="Renamed", color="#123456")
    panel["statistics"]["display"] = "points"
    panel["traces"].reverse()
    prepare_snapshot(panel, 0, 100_000)
    panel["statistics"]["display"] = "bar"
    panel["axes"]["y1"]["scale"] = "log"
    with pytest.raises(ValueError, match="linear Y"):
        prepare_snapshot(panel, 0, 100_000)


def test_save_reopen_and_export_keep_the_plot(ws, tmp_path):
    store = VitriFitStore(tmp_path / "v.sqlite")
    api.app.dependency_overrides[api.get_store] = lambda: store
    try:
        client = TestClient(api.app)
        body = {**design(sent(ws, "T2")[0]["panels"]), "name": "Summary"}
        preview = client.post("/api/figure-compositions/studio-preview", json=body).json()
        assert "Save that project file" in preview["notices"][0] and len(preview["caption"]) == 12
        reply = client.post("/api/figure-compositions", json=body)
        assert reply.status_code == 201, reply.text
        saved = client.get("/api/figure-compositions/" + reply.json()["id"]).json()
        assert [p["snapshot"] for p in saved["design"]["panels"]] == [p["snapshot"] for p in body["panels"]]
        assert {s["verification"] for p in saved["provenance"]["panels"] for s in p["sources"]} == {"not_saved"}
        for fmt in ("svg", "pdf", "png", "tiff"):
            assert client.get(f"/api/figure-compositions/{saved['id']}/export?fmt={fmt}&dpi=300").status_code == 200
        body["panels"][0]["snapshot"]["traces"][0]["y"][0] *= 2
        assert client.post("/api/figure-compositions", json=body).status_code == 422
    finally:
        api.app.dependency_overrides.pop(api.get_store, None)
