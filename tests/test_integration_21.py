"""DMA protocols (#59), Tensile extension (#63) and Figure Studio with generic plots (#64) in one build.

Each part has its own tests. These cover only what none of them could see alone. Synthetic data only.
"""
import copy
import hashlib
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests import gp01_helpers as gp
from tests.test_dma_protocols import cycle_spec, cycles_ws, full_ws
from tests.test_rheology_unit_evidence import env, old, review_sweeps, table, workbook  # noqa: F401
from vitrifit2 import figure_composer, unit_evidence
from vitrifit_dma import figure_transfer, tensile_compare, tensile_mechanics
from vitrifit_dma.asgi import create_studio
from vitrifit_dma.workspace import Workspace

ROOT = "/api/figure-compositions"
VENDOR = Path(__file__).parents[1] / "vitrifit_dma/vendor"
FIXTURES = Path(__file__).parent / "fixtures"


def stored(ws):
    """What a save and reopen must keep, through JSON as in a file."""
    return json.loads(json.dumps({k: v for k, v in ws.to_project().items() if k != "saved_at"}))


@pytest.fixture
def studio():
    """A project that uses DMA protocols, tensile corrections and cyclic tests at the same time."""
    ws = full_ws()
    ws.tensile.load_demo()
    ws.tensile.cyclic.load_demo()
    ws.tensile.set_mechanics("Film A-1", {"corrections": {"strain_zero": {"value": .1, "unit": "%"}}, "offset_yield": {"offset": .002}})
    return ws


# ---------------------------------------------------------------- pins

@pytest.mark.parametrize("pins", ["protocol_pins.json", "mechanics_pins.json"])
def test_vendored_tools_equal_their_pins(pins):
    entries = [v for v in json.loads((VENDOR / pins).read_text("utf-8")).values() if isinstance(v, dict) and "blob" in v]
    found = entries or [json.loads((VENDOR / pins).read_text("utf-8"))]
    names = {"protocol_pins.json": "kpa_dma_protocols.py", "mechanics_pins.json": "kpa_tensile_mech.py"}
    data = (VENDOR / names[pins]).read_bytes().replace(b"\r\n", b"\n")
    assert [e["blob"] for e in found] == [hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()]


# ---------------------------------------------------------------- one project

def test_one_project_keeps_protocols_corrections_and_cycles(studio):
    project = stored(studio)
    again = Workspace()
    assert all(r["data_identical"] for r in again.load_project(copy.deepcopy(project)))
    assert stored(again) == project
    assert again.protocols.state(again)["analyses"] == studio.protocols.state(studio)["analyses"]
    assert json.dumps(again.tensile.state()) == json.dumps(studio.tensile.state())
    assert again.tensile.samples["Film A-1"]["mechanics"]["offset_yield"]["offset"] == .002
    assert len(again.tensile.cyclic.order) == 2


@pytest.mark.parametrize("name", ["dma_protocols_baseline/baseline_45.vdma", "tensile_v45_demo.vdma"])
def test_projects_of_2_0_gain_no_keys_until_a_new_feature_is_used(name):
    before = json.loads((FIXTURES / name).read_text("utf-8"))
    ws = Workspace()
    ws.load_project(copy.deepcopy(before))
    assert stored(ws) == {k: v for k, v in before.items() if k != "saved_at"}
    sid = ws.tensile.order[0]
    ws.tensile.set_mechanics(sid, {"secant": {"strain_a": 0, "strain_b": .01, "reference": "origin"}})
    used = {s["sample_id"] for s in stored(ws)["tensile"]["samples"] if "mechanics" in s}
    assert used == {sid} and "cyclic" not in stored(ws)["tensile"] and "protocols" not in stored(ws)
    ws.tensile.set_mechanics(sid, tensile_mechanics.default_mechanics())
    assert stored(ws) == {k: v for k, v in before.items() if k != "saved_at"}


def test_projects_with_the_empty_keys_of_63_open_unchanged():
    ws = Workspace()
    ws.tensile.load_demo()
    project = stored(ws)
    for s in project["tensile"]["samples"]:
        s["mechanics"] = tensile_mechanics.default_mechanics()
    project["tensile"]["cyclic"] = {"engine_version": "vitrifit-tensile-cyclic-1", "samples": []}
    again = Workspace()
    again.load_project(project)
    assert json.dumps(again.tensile.state()) == json.dumps(ws.tensile.state())


def test_an_edit_makes_only_its_own_results_stale(studio):
    protocols = lambda: {a["id"]: bool(a["stale_reason"]) for a in studio.protocols.state(studio)["analyses"]}
    shown = {sid: studio.tensile.mechanics_view(sid)["inputs_sha256"] for sid in studio.tensile.order}
    revision = studio.protocols.sources_revision(studio)
    assert not any(protocols().values())
    # A tensile edit refuses the tensile transfer and leaves every protocol result current.
    studio.tensile.set_recipe("Film A-1", {**studio.tensile.samples["Film A-1"]["recipe"], "modulus": {"strain_low": .004, "strain_high": .01}})
    with pytest.raises(tensile_compare.CompareError, match="changed since it was displayed"):
        tensile_compare.figure_transfer(studio.tensile, kind="monotonic", sample_ids=["Film A-1"], expected=shown)
    assert not any(protocols().values()) and studio.protocols.sources_revision(studio) == revision
    # A DMA source that goes away withholds the cycles that used it and leaves tensile results as they are.
    state = json.dumps(studio.tensile.state())
    studio.remove("Cyc")
    assert [a["id"] for a in studio.protocols.state(studio)["analyses"] if a["stale_reason"]] == \
        [a["id"] for a in studio.protocols.state(studio)["analyses"] if a["kind"] == "cycles"] != []
    assert json.dumps(studio.tensile.state()) == state


def test_one_server_answers_every_route():
    client = TestClient(create_studio())
    assert client.post("/api/protocols/demo", json={}).status_code == 200
    assert client.post("/api/tensile/cyclic/demo", json={}).status_code == 200
    assert client.post("/api/demo", json={}).status_code == 200
    state = client.get("/api/state").json()
    assert len(state["samples"]) == 4 and len(state["tensile"]["samples"]) == 6
    dma = client.post("/api/figure/transfer", json={"format": {"template": "F2"}, "samples": None, "figure_kind": "dma"}).json()
    raw = client.post("/api/tensile/figure-transfer", json={"kind": "monotonic", "sample_ids": ["Film A-1"]}).json()
    # Both use one message type. The web app tells them apart by these keys.
    assert set(dma) >= {"name", "panels"} and "plot" not in dma
    assert set(raw) >= {"name", "plot"} and "panels" not in raw
    page = client.get("/").text
    assert re.findall(r'data-tab="(\w+)"', page) == ["data", "dma", "tensile", "tmech", "protocols", "figure"]
    for asset in ("protocols.js", "protocols.css", "tensile_ext.js", "app.js"):
        assert client.get("/" + asset).status_code == 200


# ---------------------------------------------------------------- one figure

def mixed(studio):
    """DMA ramp, corrected tensile curve, cyclic curve and a generic plot with three Y axes."""
    f = studio.figure_format | {"template": "F2"}
    studio.set_figure_format(f)
    samples, groups = studio.figure_inputs()
    ts = studio.tensile
    generic = gp.plot([gp.trace(0, [1, 2, 3], [1, 2, 3]), gp.trace(1, [1, 2, 3], [300, 200, 500], axis="y2", yUnit="°C", yQuantity="Temperature"),
                       gp.trace(2, [1, 2, 3], [.1, .2, .4], axis="y3", yUnit="%", yQuantity="Strain")],
                      y2=gp.axis("Temperature", "°C"), y3=gp.axis("Strain", "%"))
    return [figure_transfer.build(samples, studio.figure_format, groups, studio.name)["panels"][0],
            tensile_compare.figure_transfer(ts, kind="monotonic", sample_ids=["Film A-1"], basis="corrected")["plot"],
            tensile_compare.figure_transfer(ts, kind="cyclic", sample_ids=ts.cyclic.order)["plot"], generic]


def test_plots_of_all_parts_share_one_saved_figure(env, studio):  # noqa: F811
    client = env[0]
    design = json.loads(json.dumps(gp.design(*mixed(studio), style={"pub_w": 18, "pub_h": 16})))
    saved = client.post(ROOT, json={**design, "name": "All parts"})
    assert saved.status_code == 201, saved.text
    saved = saved.json()
    record = client.get(f"{ROOT}/{saved['id']}").json()
    assert [p["snapshot"] for p in record["design"]["panels"]] == [p["snapshot"] for p in design["panels"]]
    dma, corrected, cyclic, generic = (p["sources"] for p in record["provenance"]["panels"])
    trace = studio.samples[dma[0]["specimen"]]["trace"]
    assert (dma[0]["source_sha256"], dma[0]["dataset_sha256"]) == (trace["source"]["original_sha256"], trace["data_sha256"])
    trace = studio.tensile.samples["Film A-1"]["trace"]
    assert corrected[0]["raw_data_sha256"] == trace["data_sha256"] != corrected[0]["data_sha256"]
    assert corrected[0]["basis"] == "corrected" and corrected[0]["corrections"] == ["strain_zero"]
    assert corrected[0]["source_sha256"] == trace["source"]["original_sha256"]
    assert [s["specimen_id"] for s in cyclic] == studio.tensile.cyclic.order
    assert [s["axis"] for s in generic] == ["y1", "y2", "y3"]
    for fmt, start in (("svg", b"<?xml"), ("pdf", b"%PDF"), ("png", b"\x89PNG"), ("tiff", (b"II", b"MM"))):
        for reply in (client.get(f"{ROOT}/{saved['id']}/export?fmt={fmt}"), client.post(f"{ROOT}/export?fmt={fmt}", json=design)):
            assert reply.status_code == 200 and reply.content.startswith(start), fmt
            notices = " ".join(json.loads(reply.headers["X-VitriFit-Notices"]))
            assert "Source kept in the DMA & Tensile Studio project" in notices and "not saved in the Research Library" in notices


# ---------------------------------------------------------------- frequency units (#50) in generic plots (#64)

def generic_sweep(ds, x="Hz"):
    """G′ against frequency of a saved sheet, as "Plot columns" builds it."""
    data = ds["dataset"]
    fx, fy = data["columns"][:2]
    cells = list(zip(*data["rows"]))
    return gp.plot([gp.trace(0, cells[0], cells[1], xUnit=fx["unit"], yUnit=fy["unit"], xQuantity=fx["quantity"], yQuantity=fy["quantity"],
                             pin={"workbook_id": data["workbook"]["id"], "dataset_id": ds["id"], "dataset_sha256": ds["dataset_sha256"],
                                  "x_id": fx["id"], "y_id": fy["id"], "title": "Sweep"})],
                   x=gp.axis("Frequency", fx["unit"]), y1=gp.axis("Modulus", fy["unit"]))


@pytest.mark.parametrize("header,noticed,marked", [("f (Hz)", False, False), ("f (pHz)", True, True)])
def test_generic_plots_carry_the_unit_evidence_of_their_columns(env, header, noticed, marked):  # noqa: F811
    client, _, sample, specimen_id = env
    f, _ = review_sweeps(specimen_id)
    f["dataset"]["columns"][0]["name"] = "Frequency"
    ds = workbook(client, sample, f, 0, raw=table([([header], "x"), (["Gp"], "g"), (["Gpp"], "l")]))
    design = json.loads(json.dumps(gp.design(generic_sweep(ds))))
    saved = client.post(ROOT, json={**design, "name": "G"})
    assert saved.status_code == 201, saved.text
    saved = saved.json()
    panel = saved["provenance"]["panels"][0]
    assert panel["sources"][0]["verification"] == "matches_library"
    assert [e["status"] for e in panel["unit_evidence"]] == ["contradictory" if noticed else "stated"]
    for reply in (client.get(f"{ROOT}/{saved['id']}/export?fmt=svg"), client.post(ROOT + "/export?fmt=svg", json=design)):
        assert any(header in n for n in json.loads(reply.headers.get("X-VitriFit-Notices", "[]"))) is noticed
        text = " ".join(re.findall(r">([^<>]+)<", reply.text))
        assert ("Frequency scale not verified" in text) is marked


@pytest.mark.parametrize("style", [{"pub_shared_legend": "below"}, {"pub_shared_legend": "below", "pub_margin_mm": 0}, {"pub_plot_w_mm": 60},
                                   {"pub_plot_w_mm": 60, "pub_plot_h_mm": 50, "pub_shared_legend": "below"}, {"pub_shared_legend": "right"}, {}])
def test_the_unit_warning_covers_neither_legend_nor_axes(monkeypatch, style):
    record = [{"label": "a", "status": "contradictory", "unit": "Hz", "original_header": "f (pHz)", "message": "x"}]
    monkeypatch.setattr(unit_evidence, "figure_notices", lambda *a: (record, ["n"]))
    checked, write = [], figure_composer.figure_bytes

    def look(fig, *args, **kwargs):
        renderer = fig.canvas.get_renderer()
        note = fig._supxlabel.get_window_extent(renderer)
        others = [e.get_window_extent(renderer) for e in fig.legends] + [a.get_tightbbox(renderer) for a in fig.axes]
        checked.append(note.y0 >= -1 and not any(note.overlaps(b) for b in others))
        return write(fig, *args, **kwargs)

    monkeypatch.setattr(figure_composer, "figure_bytes", look)
    snap = gp.plot([gp.trace(0, [1, 2, 3], [1, 2, 3]), gp.trace(1, [1, 2, 3], [3, 2, 5], axis="y2")], y2=gp.axis("B"))
    figure_composer.render_composition(object(), gp.design(snap, legend=True, style={"pub_w": 17, "pub_h": 14, **style}), "svg", 300)
    assert checked == [True]


def test_cycle_specs_stay_bound_to_rows_beside_tensile_data():
    ws = cycles_ws()
    ws.tensile.cyclic.load_demo()
    ws.protocols.save(ws, "cycles", cycle_spec(), "Heating")
    again = Workspace()
    again.load_project(stored(ws))
    entries = again.protocols.get("P1")["spec"]["entries"]
    assert all(e["row_id_start"] and e["row_id_end"] for e in entries)
    assert again.protocols.state(again)["analyses"][0]["stale_reason"] is None
