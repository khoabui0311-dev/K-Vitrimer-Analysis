"""FS-02. Clipped points, missing units and unsaved sources are disclosed without changing the plot."""
import copy
import json

from fastapi.testclient import TestClient

from tests.test_fs01_figures import design, panel
from vitrifit2 import api
from vitrifit2.persistence import VitriFitStore
from vitrifit2.snapshot_panel import prepare_snapshot


def saved_panel():
    snap = panel()["snapshot"]
    for t in snap["traces"]:
        t["pin"] = {"workbook_id": "w", "dataset_id": "d", "title": "Film"}
    return snap


def notes(snap):
    before = copy.deepcopy(snap)
    traces, meta, _ = prepare_snapshot(snap, 0, 100)
    assert snap == before
    return traces, meta


def test_saved_complete_plot_has_no_disclosures():
    assert notes(saved_panel())[1]["disclosures"] == []


def test_points_outside_manual_limits_in_display_units():
    snap = saved_panel()
    # Display minutes. Rows at 0, 1, 2 and 3 min; the limits touch 1 and 3 exactly.
    snap["axes"]["x"].update(rangeMode="manual", min=1, max=3)
    traces, meta = notes(snap)
    assert [t[1].tolist() for t in traces] == [[0, 1, 2, 3]]*2
    assert [d.split(",")[0] for d in meta["disclosures"]] == [
        "Storage · 1 of 3 point(s) outside the axis limits", "Loss factor · 1 of 4 point(s) outside the axis limits"]
    snap["axes"]["x"].update(rangeMode="auto")
    snap["axes"]["y2"].update(rangeMode="manual", min=.1, max=.5)
    assert [d.split(",")[0] for d in notes(snap)[1]["disclosures"]] == [
        "Loss factor · 3 of 4 point(s) outside the axis limits"]
    snap["traces"][1]["visible"] = False
    assert notes(snap)[1]["disclosures"] == []


def test_log_limits_ignore_rounding_and_masked_points():
    snap = saved_panel()
    snap["axes"]["x"].update(scale="log", rangeMode="manual", min=1, max=2)
    # Zero has no log position, so it is a gap, not a clipped point.
    assert "Storage · 1 of 2" in notes(snap)[1]["disclosures"][0]


def test_many_clipped_curves_are_summarised():
    snap = saved_panel()
    snap["traces"] = [dict(snap["traces"][0], label="x"*300) for _ in range(80)]
    snap["axes"]["x"].update(rangeMode="manual", min=0, max=2)
    found = prepare_snapshot(snap, 0, 1000)[1]["disclosures"]
    assert len(found) == 5 and found[-1].startswith("76 more curve(s) · 76 point(s)")
    assert max(map(len, found)) < 200


def test_missing_units_and_unsaved_sources():
    snap = saved_panel()
    snap["traces"][0].update(yUnit="unit not set")
    snap["axes"]["y1"].update(unit="unit not set")
    snap["traces"][1]["pin"] = {"workbook_id": "quick", "title": "Trial"}
    assert notes(snap)[1]["disclosures"] == [
        "Unit not set: Storage (Y). Set it in the source workbook.",
        "Source not saved in the Research Library: Trial. Coordinates cannot be verified."]


def test_preview_header_and_unchanged_limitations(tmp_path):
    store = VitriFitStore(tmp_path)
    api.app.dependency_overrides[api.get_store] = lambda: store
    try:
        reply = TestClient(api.app).post("/api/figure-compositions/preview", json=design())
        assert reply.status_code == 200, reply.text
        found = json.loads(reply.headers["X-VitriFit-Notices"])
        assert [n[:4] for n in found] == ["(a) ", "(b) "] and all("not saved" in n for n in found)
    finally:
        api.app.dependency_overrides.pop(api.get_store)
    assert not any("saved" in n for n in prepare_snapshot(panel()["snapshot"], 0, 100)[1]["limitations"])
