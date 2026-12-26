"""FS-05 CP4. Saved figures: versions, names, removal. A stored record and its sources are never rewritten."""
import json
import sqlite3
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor

import pytest

from tests.test_fs03_figure_records import client, pinned  # noqa: F401
from tests.test_fs05_editing import calculated, fits  # noqa: F401
from tests.test_v2_figure_composer import fixture  # noqa: F401
from vitrifit2.persistence import VitriFitStore

ROOT = "/api/figure-compositions"
LIB = "/api/figure-library"


def rows(store):
    """Every table except the two that hold versions, names and removal."""
    with store._db() as db:
        names = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        return {n: [tuple(r) for r in db.execute(f"SELECT * FROM {n} ORDER BY 1,2")] for n in names
                if n not in ("figure_versions", "figure_labels")}


def coloured(design, color):
    d = json.loads(json.dumps(design))
    d["panels"][0]["snapshot"]["traces"][0]["color"] = color
    return d


@pytest.fixture
def saved(client):  # noqa: F811
    http, store = client
    d = pinned(store)
    reply = http.post(ROOT, json={**d, "name": "Fig 1"})
    assert reply.status_code == 201, reply.text
    return http, store, d, reply.json()


def listed(http):
    return [(f["name"], f["id"], f["version"]) for f in http.get(ROOT).json()]


def test_saving_changes_adds_a_version_and_keeps_the_first(saved):
    http, store, d, first = saved
    before = rows(store)
    second = http.post(f"{ROOT}/{first['id']}/versions", json={**coloured(d, "#123456"), "name": "Fig 1, revised"})
    assert second.status_code == 201, second.text
    second = second.json()
    assert second["version"] == 2 and second["latest_id"] == second["id"] != first["id"]
    assert listed(http) == [("Fig 1, revised", second["id"], 2)]
    after = rows(store)
    for table, content in before.items():
        assert after[table][:len(content)] == content or set(content) <= set(after[table])  # nothing rewritten
    old = http.get(f"{ROOT}/{first['id']}").json()
    assert old["design"] == first["design"] and old["provenance"] == first["provenance"]
    assert (old["version"], old["latest_id"], [v["version"] for v in old["versions"]]) == (1, second["id"], [1, 2])


def test_changes_to_an_outdated_figure_are_refused_and_store_nothing(saved):
    http, store, d, first = saved
    http.post(f"{ROOT}/{first['id']}/versions", json={**d, "name": "Fig 1"})
    before = rows(store)
    reply = http.post(f"{ROOT}/{first['id']}/versions", json={**d, "name": "Fig 1"})
    assert reply.status_code == 409 and "newer version" in reply.json()["detail"]
    assert rows(store) == before
    assert http.post(f"{ROOT}/unknown/versions", json={**d, "name": "x"}).status_code == 404
    assert http.post(f"{ROOT}/{first['id']}/versions", json={**d, "name": " "}).status_code == 422
    assert rows(store) == before


def test_two_people_saving_at_once_get_one_version(saved):
    http, store, _, first = saved

    def save(i):
        try:
            return store.save_figure_composition(f"n{i}", first["design"], first["provenance"], base_id=first["id"])["version"]
        except Exception as exc:
            return type(exc).__name__
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(save, range(6)))
    assert results.count(2) == 1 and set(results) <= {2, "NewerVersion", "OperationalError"}, results
    assert len(rows(store)["figure_compositions"]) == 2


def test_a_copy_is_independent(saved):
    http, store, d, first = saved
    copy = http.post(ROOT, json={**d, "name": "Fig 1 (copy)"}).json()
    assert copy["version"] == 1 and copy["latest_id"] == copy["id"]
    http.post(f"{ROOT}/{copy['id']}/versions", json={**d, "name": "Fig 1 (copy)"})
    assert sorted(listed(http))[0] == ("Fig 1", first["id"], 1) and len(listed(http)) == 2


def test_rename_delete_and_restore_touch_no_record(saved):
    http, store, d, first = saved
    second = http.post(f"{ROOT}/{first['id']}/versions", json={**d, "name": "Fig 1"}).json()
    before = rows(store)
    assert http.post(f"{LIB}/figures/{second['id']}/name", json={"name": " Figure S1 "}).status_code == 200
    assert listed(http) == [("Figure S1", second["id"], 2)] and http.get(f"{ROOT}/{first['id']}").json()["name"] == "Figure S1"
    assert http.post(f"{LIB}/figures/{second['id']}/name", json={"name": ""}).status_code == 422
    assert http.post(f"{LIB}/figures/{second['id']}/hide").status_code == 200
    assert listed(http) == [] and [f["id"] for f in http.get(f"{LIB}/figures/removed").json()] == [second["id"]]
    # Records that point to a version still open and export it.
    assert http.get(f"{ROOT}/{first['id']}").json()["removed"] is True
    assert http.get(f"{ROOT}/{first['id']}/export?fmt=svg").status_code == 200
    refused = http.post(f"{ROOT}/{second['id']}/versions", json={**d, "name": "Fig 1"})
    assert refused.status_code == 409 and "deleted" in refused.json()["detail"]
    assert rows(store) == before
    assert http.post(f"{LIB}/figures/{first['id']}/restore").status_code == 200
    assert listed(http) == [("Figure S1", second["id"], 2)] and http.get(f"{LIB}/figures/removed").json() == []
    assert http.post(f"{LIB}/figures/nothing/hide").status_code == 404 and http.post(f"{LIB}/projects/x/hide").status_code == 422


@pytest.mark.parametrize("kind", ["templates", "styles"])
def test_templates_and_styles_are_renamed_deleted_and_restored(client, kind):  # noqa: F811
    http, store = client
    if kind == "styles":
        key, path = store.save_figure_preset("House", {"pub_w": 9}), "/api/figures/presets"
    else:
        key, path = store.save_figure_template("House", {"columns": 1, "panels": [{"kind": "relaxation"}], "style": {}})["id"], "/api/figure-templates"
    before = rows(store)
    http.post(f"{LIB}/{kind}/{key}/name", json={"name": "Lab"})
    assert [p["name"] for p in http.get(path).json()] == ["Lab"] and http.get(f"{path}/{key}").json()["name"] == "Lab"
    http.post(f"{LIB}/{kind}/{key}/hide")
    assert http.get(path).json() == [] and http.get(f"{LIB}/{kind}/removed").json()[0]["name"] == "Lab"
    assert http.get(f"{path}/{key}").status_code == 200  # a saved figure can still refer to it
    http.post(f"{LIB}/{kind}/{key}/restore")
    assert [p["id"] for p in http.get(path).json()] == [key] and rows(store) == before


def test_a_library_from_an_older_version_opens_unchanged(saved):
    http, store, d, first = saved
    before = rows(store)
    with closing(sqlite3.connect(store.db_path)) as db:  # the tables did not exist before
        db.executescript("DROP TABLE figure_versions; DROP TABLE figure_labels;")
    for _ in range(2):  # opening twice changes nothing more
        again = VitriFitStore(store.root)
        assert rows(again) == before
    old = again.get_figure_composition(first["id"])
    assert (old["name"], old["version"], old["latest_id"], old["design"]) == ("Fig 1", 1, first["id"], first["design"])
    second = again.save_figure_composition("Fig 1", first["design"], first["provenance"], base_id=first["id"])
    assert second["version"] == 2 and again.get_figure_composition(first["id"])["design"] == first["design"]


def test_an_analysis_that_names_a_version_keeps_reading_that_version(fits):  # noqa: F811
    store, runs = fits
    from vitrifit2.figure_composer import render_composition
    _, _, design, manifest = render_composition(store, calculated(runs, "kinetics"), "png", 300, preview=True)
    first = store.save_figure_composition("K", design, manifest)
    fewer = render_composition(store, calculated(runs[:2], "kinetics"), "png", 300, preview=True)
    second = store.save_figure_composition("K", fewer[2], fewer[3], base_id=first["id"])
    from vitrifit2 import figure_library
    figure_library.remove(store, "figures", second["id"])
    bound = calculated(runs, "kinetics", source_figure_id=first["id"], source_panel=0)
    report = render_composition(store, bound, "png", 300, preview=True)[2]["panels"][0]["kinetic_report"]
    assert report == first["design"]["panels"][0]["kinetic_report"]


def test_a_name_given_elsewhere_survives_saved_changes_unless_another_one_is_typed(saved):
    """P2-16: the page still shows "Fig 1" when the figure was renamed in another window."""
    http, store, d, first = saved
    http.post(f"{LIB}/figures/{first['id']}/name", json={"name": "Figure S1"})
    kept = http.post(f"{ROOT}/{first['id']}/versions", json={**d, "name": "Fig 1", "opened_name": "Fig 1"}).json()
    assert kept["name"] == "Figure S1" and "opened_name" not in kept["design"]
    typed = http.post(f"{ROOT}/{kept['id']}/versions", json={**d, "name": "Figure 7", "opened_name": "Figure S1"}).json()
    assert typed["name"] == "Figure 7"
