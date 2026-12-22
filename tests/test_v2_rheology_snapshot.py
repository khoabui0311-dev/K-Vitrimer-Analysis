"""Rheology publication uses pinned coordinates, units, gaps and identities."""
from copy import deepcopy
import math

import numpy as np
import pytest

from vitrifit2.figure_composer import render_composition
from vitrifit2.rheology_snapshot import verify_curve
from vitrifit2.snapshot_panel import prepare_snapshot, verify_sources


def _fixture():
    run = dict(id="revision", dataset_id="dataset", sample_id="sample", sample_name="A",
               title="Measured sweep", workbook_id="sheet", digest="digest", source_sha256="raw",
               dataset_sha256="dataset-hash", engine={"tool_id": "RHEO-01"}, selection_sha256="sheet-hash",
               config={"excluded_rows": [5], "method": "frequency_sweep"})
    pin = {**run, "rheology_id": run["id"], "signal": "storage_modulus_pa"}
    del pin["id"]
    run["results"] = dict(source_rows=[7, 6, 4], masked_brackets=[[6, 4]],
                          x_unit="rad/s", x=[math.tau, 2*math.tau, 4*math.tau],
                          storage_modulus_pa=[1000., 1500., 2000.])
    trace = dict(pin=pin, axis="y1", role="rheology", label="A · 40 °C · G′",
                 color="#126a77", width=1.5, size=4, dash="solid", marker="circle",
                 visible=True, inLegend=True, xQuantity="Frequency", xUnit="rad/s",
                 yQuantity="Storage modulus", yUnit="Pa", rows=[7, 6, 6, 4],
                 x=[math.tau, 2*math.tau, None, 4*math.tau], y=[1000., 1500., None, 2000.])
    axis = dict(scale="log", rangeMode="auto", reverse=False, tickSpacing="")
    snap = dict(kind="workbook", axes={"x": dict(axis, unit="Hz", title="Frequency"),
                "y1": dict(axis, unit="kPa", title="G′")}, traces=[trace])
    return run, snap


def test_frozen_rheology_gaps_and_units_survive_studio_export():
    run, snap = _fixture()
    verify_curve(None, snap["traces"][0], {run["id"]: run})
    original = deepcopy(snap)
    visible, provenance, count = prepare_snapshot(snap, 0, 100000)
    assert count == 4 and provenance["sources"][0]["rheology_id"] == run["id"]
    _, x, y = visible[0]
    np.testing.assert_allclose(x, [1, 2, np.nan, 4])
    np.testing.assert_allclose(y, [1, 1.5, np.nan, 2])
    design = {"columns": 1, "panels": [{"kind": "snapshot", "snapshot": snap}]}
    svg, mime, frozen, manifest = render_composition(None, design, "svg")
    assert mime == "image/svg+xml" and b"Frequency (Hz)" in svg and b"kPa" in svg
    assert manifest["panels"][0]["sources"][0]["digest"] == run["digest"]
    assert frozen["panels"][0]["snapshot"] == snap == original
    advisory = manifest["publication_preflight"]
    assert advisory["journal"] == "acs-ami" and advisory["advisory_only"]
    rules = {c["rule"]: c for c in advisory["checks"]}
    assert "live_line_width" in rules and rules["manual_review"]["status"] == "UNKNOWN"
    assert rules["export_artifact"]["status"] == "UNKNOWN"


@pytest.mark.parametrize("change", [
    {"rows": [7, 6, 5, 4]}, {"xUnit": "Hz"}, {"yUnit": "kPa"}, {"yQuantity": "Loss modulus"},
    {"y": [1000., 1500., 1700., 2000.]}, {"x": [1., 2., None, 4.]},
])
def test_cannot_relabel_or_replace_saved_rheology_coordinates(change):
    run, snap = _fixture()
    trace = {**snap["traces"][0], **change}
    with pytest.raises(ValueError, match="coordinates"):
        verify_curve(None, trace, {run["id"]: run})


def test_project_source_cannot_drop_pin_or_edit_config():
    run, snap = _fixture()
    trace = snap["traces"][0]
    trace["pin"]["config"] = {"excluded_rows": []}
    with pytest.raises(ValueError, match="revision"):
        verify_curve(None, trace, {run["id"]: run})
    trace["pin"]["rheology_id"] = None
    with pytest.raises(ValueError, match="revision"):
        verify_sources(None, {"panels": [{"kind": "snapshot", "snapshot": snap}]})
    trace["role"] = "raw"
    with pytest.raises(ValueError, match="source pin"):
        prepare_snapshot(snap, 0, 100000)


def test_saved_rheology_plot_reopens_without_running_sweep(tmp_path, monkeypatch):
    from vitrifit2 import numeric_dataset as nd, numeric_rheology as rheo
    from vitrifit2.persistence import VitriFitStore

    store = VitriFitStore(tmp_path)
    sample = store.create_sample(store.create_project("Synthetic"), "A")
    sheet = dict(format=nd.FORMAT, workbook={"id": "sheet"}, display=dict(x="f", y1="gp", y2="gpp"),
                 columns=[dict(id="f", name="Frequency", quantity="Frequency", unit="Hz"),
                          dict(id="gp", name="Storage", quantity="Storage modulus", unit="Pa"),
                          dict(id="gpp", name="Loss", quantity="Loss modulus", unit="Pa")],
                 rows=[[None, None, None]]*3 + [[4, 2000, 100], [3, 1700, 300],
                                                 [2, 1500, 500], [1, 1000, 1000]])
    config = rheo.Config(method="frequency_sweep", x="f", storage="gp", loss="gpp", x_unit="Hz",
                         modulus_unit="Pa", first_row=4, last_row=7, excluded_rows=[5],
                         conditions={"temperature_c": 40})
    title = "Measured sweep"
    draft = rheo.preview(rheo.Preview(dataset=sheet, config=config, title=title))
    ds = nd.save_dataset(store, sample, request_id="rheology-sheet", title=title, kind="workbook", dataset=sheet)
    revision = rheo.save(rheo.Save(dataset_id=ds["id"], digest=draft["digest"], request_id="rheology-run",
                                   title=title, config=config), store)

    def forbidden(*args, **kwargs):
        pytest.fail("A saved rheology figure must never invoke the sweep engine")

    monkeypatch.setattr(rheo, "analyze_frequency_sweep", forbidden)
    _, snap = _fixture()
    trace = snap["traces"][0]
    pin = trace["pin"]
    for key in pin:
        if key != "signal":
            pin[key] = revision["id" if key == "rheology_id" else key]
    draft_design = {"columns": 1, "panels": [{"kind": "snapshot", "snapshot": snap}]}
    _, _, design, manifest = render_composition(store, draft_design, preview=True)
    verify_sources(store, design)
    figure = store.save_figure_composition("Pinned sweep", design, manifest)
    snap["axes"]["x"]["unit"] = "rad/s"
    snap["axes"]["y1"]["unit"] = "Pa"
    verify_sources(store, draft_design)
    trace["y"][0] += 1
    with pytest.raises(ValueError, match="coordinates"):
        verify_sources(store, draft_design)
    restored = VitriFitStore(tmp_path).get_figure_composition(figure["id"])
    plot = restored["design"]["panels"][0]["snapshot"]
    assert plot["traces"][0]["x"] == [math.tau, 2*math.tau, None, 4*math.tau]
    assert plot["traces"][0]["y"] == [1000, 1500, None, 2000]
    assert plot["axes"]["x"]["unit"] == "Hz" and plot["axes"]["y1"]["unit"] == "kPa"
    svg, _, _, _ = render_composition(None, restored["design"], "svg")
    assert b"Frequency (Hz)" in svg and b"kPa" in svg
    assert rheo.get_run(store, revision["id"]) == revision


def _quick():
    run, snap = _fixture()
    trace = snap["traces"][0]
    trace["pin"].update(rheology_id=None, dataset_id=None, sample_id=None, sample_name="",
                        config={**run["config"], "x_unit": "Hz"})
    return snap, trace


def test_quick_curve_is_labelled_as_unverified():
    snap, trace = _quick()
    verify_curve(None, trace, {})
    _, provenance, _ = prepare_snapshot(snap, 0, 100000)
    assert any("Not checked against a saved revision" in note for note in provenance["limitations"])
    run, saved = _fixture()
    assert not any("Not checked" in note for note in prepare_snapshot(saved, 0, 100000)[1]["limitations"])


@pytest.mark.parametrize("pin,change", [
    ({"sample_name": "A"}, {}), ({"sample_id": "sample"}, {}), ({"dataset_id": "dataset"}, {}),
    ({}, {"yUnit": "kPa"}), ({}, {"yQuantity": "Loss modulus"}), ({}, {"xUnit": "Hz"}),
    ({"config": {"x_unit": "%"}}, {}), ({"config": None}, {}), ({"config": {"x_unit": []}}, {}),
])
def test_quick_curve_cannot_claim_a_project_source_or_relabel_units(pin, change):
    _, trace = _quick()
    trace["pin"].update(pin)
    trace.update(change)
    with pytest.raises(ValueError):
        verify_curve(None, trace, {})
