"""FS-03. Draft provenance states what was checked. Page size mode is recorded only when given."""
import copy
import json

import pytest
from fastapi.testclient import TestClient

from tests.test_fs01_figures import design
from vitrifit2 import api, numeric_dataset as nd
from vitrifit2.figure_composer import normalize_design, render_composition
from vitrifit2.persistence import VitriFitStore

ROOT = "/api/figure-compositions"


@pytest.fixture
def client(tmp_path):
    store = VitriFitStore(tmp_path)
    api.app.dependency_overrides[api.get_store] = lambda: store
    yield TestClient(api.app), store
    api.app.dependency_overrides.pop(api.get_store)


def pinned(store):
    """One panel whose first curve is a saved column and whose second has no saved source."""
    sample = store.create_sample(store.create_project("P"), "Film")
    data = {"format": nd.FORMAT, "workbook": {"id": "w"},
            "columns": [{"id": "t", "name": "Time", "quantity": "Time", "unit": "s"},
                        {"id": "g", "name": "G", "quantity": "Storage modulus", "unit": "MPa"}],
            "rows": [[0, 4], [60, 3], [120, 2], [180, 1]], "display": {"x": "t", "y1": "g", "y2": None}}
    rec = nd.save_dataset(store, sample, request_id="request-1", title="Film", kind="workbook", dataset=data)
    d = design()
    d.update(columns=1, panels=d["panels"][:1])
    trace = d["panels"][0]["snapshot"]["traces"][0]
    trace.update(y=[4, 3, 2, 1], pin={"workbook_id": "w", "title": "Film", "dataset_id": rec["id"],
                                      "dataset_sha256": rec["dataset_sha256"], "x_id": "t", "y_id": "g"})
    return d


def states(reply):
    return [s["verification"] for s in reply.json()["provenance"]["panels"][0]["sources"]]


def test_draft_record_separates_verified_and_unsaved_sources(client):
    http, store = client
    d = pinned(store)
    before = copy.deepcopy(d)
    reply = http.post(ROOT + "/provenance", json=d)
    assert reply.status_code == 200, reply.text
    assert states(reply) == ["matches_library", "not_saved"] and d == before
    pin, source = d["panels"][0]["snapshot"]["traces"][0]["pin"], reply.json()["provenance"]["panels"][0]["sources"][0]
    assert pin.items() <= source.items() and len(source["coordinates_sha256"]) == 64
    assert any("not saved in the Research Library" in w for w in reply.json()["warnings"])
    assert store.list_figure_compositions() == []
    saved = http.post(ROOT, json={**d, "name": "Saved"}).json()
    assert [s["verification"] for s in saved["provenance"]["panels"][0]["sources"]] == ["matches_library", "not_saved"]


@pytest.mark.parametrize("change,state,words", [
    (lambda t: t["y"].__setitem__(1, 3.1), "differs", "Does not match its saved source: Film"),
    (lambda t: t["pin"].update(dataset_id="0" * 32), "not_found", "Saved source not found in this library: Film")])
def test_changed_or_missing_source_is_never_called_verified(client, change, state, words):
    http, store = client
    d = pinned(store)
    change(d["panels"][0]["snapshot"]["traces"][0])
    reply = http.post(ROOT + "/provenance", json=d)
    assert states(reply) == [state, "not_saved"] and any(words in w for w in reply.json()["warnings"])
    preview = http.post(ROOT + "/preview", json=d)
    assert any(words in n for n in json.loads(preview.headers["X-VitriFit-Notices"]))
    assert http.post(ROOT, json={**d, "name": "No"}).status_code >= 400
    assert store.list_figure_compositions() == []


def test_size_mode_is_recorded_only_when_given():
    assert "pub_size_mode" not in normalize_design(design())["style"]
    images = []
    for mode in (None, "auto", "chosen"):
        d = design()
        if mode:
            d["style"]["pub_size_mode"] = mode
            assert normalize_design(d)["style"]["pub_size_mode"] == mode
        images.append(render_composition(None, d, "png", 300)[0])
    assert images[0] == images[1] == images[2]
    d["style"]["pub_size_mode"] = "other"
    with pytest.raises(ValueError, match="Page size"):
        normalize_design(d)
