"""Unit evidence (#50) and source checks (#51) must both reach every figure route."""
import copy
import json

import pytest

from tests.test_rheology_unit_evidence import env, figure, old, review_sweeps, revision, saved_rows, table, workbook  # noqa: F401
from vitrifit2 import numeric_dataset as nd

ROOT = "/api/figure-compositions"


@pytest.fixture
def pinned(env, old):  # noqa: F811
    client, store, sample, specimen_id = env
    f, _ = review_sweeps(specimen_id)
    f["dataset"]["columns"][0]["name"] = "Frequency"
    ds = workbook(client, sample, f, 0, raw=table([(["f (pHz)"], "x"), (["Gp"], "g"), (["Gpp"], "l")]))
    with old():
        run = revision(client, ds["id"], f, 0)
    return client, store, ds["id"], figure(run)


def test_both_notices_reach_preview_record_and_saved_figure(pinned):
    client, store, _, design = pinned
    traces = design["panels"][0]["snapshot"]["traces"]
    traces.append(copy.deepcopy(traces[0]))
    traces[1]["y"][0] *= 2    # this curve no longer equals its source
    before = saved_rows(store)
    preview = client.post(ROOT + "/preview", json=design)
    assert preview.status_code == 200, preview.text
    record = client.post(ROOT + "/provenance", json=design).json()
    for notices in (json.loads(preview.headers["X-VitriFit-Notices"]), record["warnings"]):
        assert any("pHz" in n for n in notices) and any("Does not match its saved source" in n for n in notices), notices
    panel = record["provenance"]["panels"][0]
    assert [s["verification"] for s in panel["sources"]] == ["matches_library", "differs"]
    assert panel["unit_evidence"][0]["status"] == "contradictory"
    traces.pop()
    saved = client.post(ROOT, json={**design, "name": "A"}).json()["provenance"]["panels"][0]
    assert {s["verification"] for s in saved["sources"]} == {"matches_library"}
    assert any("pHz" in n for n in saved["disclosures"])
    assert saved_rows(store) == before


def test_damaged_source_is_refused_alike_by_every_route(pinned):
    client, store, dataset_id, design = pinned
    path = store.blobs / nd.get_source(store, dataset_id)[1]["source_sha256"]
    path.chmod(0o644)
    path.write_bytes(b"changed")
    replies = [client.post(ROOT + route, json=design) for route in ("/preview", "/provenance", "/export?fmt=png")]
    assert [r.status_code for r in replies] == [409]*3
