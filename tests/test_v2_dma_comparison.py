"""CX-68 public safety boundary and physical-row metric regression."""
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from vitrifit2.api import app, get_store
from vitrifit2.dma_comparison import compare_dma_sources, condition, dma_workspace, observed_metric
from vitrifit2.material_publication import load_material_source
from vitrifit2.persistence import VitriFitStore
from validation.dma_comparison_browser import seed_comparison


@pytest.fixture
def comparison(tmp_path):
    store = VitriFitStore(tmp_path/"store")
    ids = seed_comparison(store)
    app.dependency_overrides[get_store] = lambda: store
    with TestClient(app) as client:
        yield store, ids, client
    app.dependency_overrides.clear()


def test_public_comparison_cannot_enable_unapproved_statistics(comparison):
    store, ids, client = comparison
    before = [load_material_source(store, aid) for aid in ids[:2]]
    payload = dict(analysis_ids=ids[:2], target_c=25., tolerance_c=.5,
                   scan_roles={aid: "first_heating" for aid in ids[:2]})
    assert {s["analysis_id"] for s in client.get("/api/dma-comparison/sources").json()} == set(ids)
    result = client.post("/api/dma-comparison/preview", json=payload)
    assert result.status_code == 200
    result = result.json()
    assert result["sources"] == before
    for metric in ("peak", "modulus"):
        assert result[metric]["summary"] is None
        assert result[metric]["eligible_for_mean"] is False
        assert result[metric]["blocking"] == ["aggregation_policy_not_approved"]
    assert result["peak"]["rows"][0]["tan_delta"] == pytest.approx(.85)
    assert result["modulus"]["rows"][0]["physical_line"] == 12
    assert client.post("/api/dma-comparison/preview", json={**payload, "calculate_summary": True}).status_code == 422
    assert [load_material_source(store, aid) for aid in ids[:2]] == before


def test_metric_provenance_tie_tolerance_and_no_mutation(comparison):
    store, ids, _ = comparison
    src = load_material_source(store, ids[0])
    before = deepcopy(src)
    exact = observed_metric(src, "storage_modulus_mpa", 25., .5)
    assert exact["actual_temperature_c"] == 25 and exact["offset_c"] == 0
    assert exact["physical_line"] == 12
    assert exact["value"] == pytest.approx(src["results"]["storage_modulus_pa"][10]/1e6)
    assert observed_metric(src, "storage_modulus_mpa", 25.25, .5)["status"] == "ambiguous_nearest"
    assert observed_metric(src, "storage_modulus_mpa", 25.2, .1)["status"] == "outside_tolerance"
    assert src == before


@pytest.mark.parametrize("value", [True, False, 0, -1, float("nan"), float("inf"), "1 Hz", [], {}])
def test_invalid_conditions_not_matches(value):
    assert condition({"frequency_hz": value}, "frequency_hz") == "invalid"


def test_public_invalid_requests_and_blob_verification(comparison):
    store, ids, client = comparison
    payload = dict(analysis_ids=ids[:2], target_c=25., tolerance_c=.5, scan_roles={})
    for patch in ({"analysis_ids": [ids[0], ids[0]]}, {"target_c": True}, {"tolerance_c": -1},
                  {"scan_roles": {ids[0]: "guessed"}}, {"scan_roles": {"unknown": "cooling"}}):
        assert client.post("/api/dma-comparison/preview", json={**payload, **patch}).status_code == 422
    src = load_material_source(store, ids[0])
    (store.blobs/src["source_sha256"]).write_bytes(b"corrupt")
    assert client.post("/api/dma-comparison/preview", json=payload).status_code == 409


def test_duplicate_reupload_and_bad_repeat_policy_refused(comparison):
    store, ids, _ = comparison
    src = load_material_source(store, ids[0])
    copy = deepcopy(src)
    copy.update(analysis_id="reupload-analysis", source_file_id="reupload-file")
    with pytest.raises(ValueError, match="Same acquisition"):
        compare_dma_sources([src, copy])
    with pytest.raises(ValueError, match="repeat policy"):
        compare_dma_sources([src], repeat_policy={src["specimen_id"]: ("choose", "missing")})


def test_no_summary_computed_on_public_path(comparison, monkeypatch):
    store, ids, _ = comparison
    import vitrifit2.dma_comparison as module
    monkeypatch.setattr(module.statistics, "stdev", lambda _: pytest.fail("Public path computed a summary"))
    out = dma_workspace(store, ids[:2], target_c=25., tolerance_c=.5,
                        scan_roles={aid: "first_heating" for aid in ids[:2]})
    assert out["peak"]["summary"] is None


def test_scan_direction_contradiction_and_optional_strain_are_disclosed(comparison):
    store, ids, _ = comparison
    source = load_material_source(store, ids[0])
    report = compare_dma_sources([source], scan_roles={ids[0]: "cooling"})
    assert "invalid:scan_role" in report["blocking"]
    # Test the public note separately from the unchanged CL-48 proposed mean criteria.
    with store._db() as db:
        db.execute("UPDATE v2_measurements SET conditions_json=? WHERE id=?",
                   ('{"frequency_hz":1,"deformation_mode":"tension","heating_rate_c_min":3}', source["measurement_id"]))
    out = dma_workspace(store, ids[:2], target_c=25., tolerance_c=.5, scan_roles={})
    assert any("Unknown or invalid strain_amplitude_percent" in n for n in out["condition_notes"])
