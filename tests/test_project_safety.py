"""A 2.1 project cannot be opened, thinned out and saved again by an older version. A copy for 2.0 is a separate file."""
import copy
import json
from pathlib import Path

import pytest

from vitrifit_dma.workspace import PROJECT_SCHEMA, PROJECT_SCHEMA_21, Workspace, WorkspaceError

OLD = json.loads((Path(__file__).parent / "fixtures" / "tensile_v45_demo.vdma").read_text(encoding="utf-8"))
SAME = lambda p: {k: v for k, v in p.items() if k != "saved_at"}


def full_project():
    ws = Workspace()
    ws.load_demo()
    ws.protocols.load_demo(ws)
    ws.tensile.load_demo()
    ws.tensile.cyclic.load_demo()
    sid = ws.tensile.order[0]
    ws.tensile.set_mechanics(sid, {"corrections": {"strain_zero": {"value": .1, "unit": "%"}}})
    return ws


def test_only_projects_with_newer_parts_get_the_name_that_2_0_refuses():
    assert (PROJECT_SCHEMA, PROJECT_SCHEMA_21) == ("vitrifit-dma-project-1", "vitrifit-dma-project-2")   # 2.0 accepts the first name only
    ws = Workspace()
    ws.load_demo()
    ws.tensile.load_demo()
    assert ws.to_project()["schema"] == PROJECT_SCHEMA and not ws.parts_21()
    for add in (lambda w: w.protocols.load_demo(w), lambda w: w.tensile.cyclic.load_demo(),
                lambda w: w.tensile.set_mechanics(w.tensile.order[0], {"corrections": {"strain_zero": {"value": .1, "unit": "%"}}})):
        one = Workspace()
        one.load_project(ws.to_project())
        add(one)
        assert one.parts_21() and one.to_project()["schema"] == PROJECT_SCHEMA_21


def test_a_full_project_survives_the_round_trip_and_the_copy_changes_nothing():
    ws = full_project()
    saved = ws.to_project()
    before = copy.deepcopy(SAME(saved))
    out = ws.compatible_copy()
    assert SAME(ws.to_project()) == before
    assert out["schema"] == PROJECT_SCHEMA and len(out["compatible_copy"]["left_out"]) >= 3
    assert out["samples"] == saved["samples"] and "protocols" not in out and "cyclic" not in out["tensile"]
    assert [{k: v for k, v in s.items() if k not in ("mechanics", "mechanics_version")} for s in saved["tensile"]["samples"]] == out["tensile"]["samples"]
    again = Workspace()
    assert all(r["data_identical"] for r in again.load_project(json.loads(json.dumps(saved))))
    assert SAME(again.to_project()) == before


def test_files_made_by_2_0_and_by_the_first_previews_still_open():
    ws = Workspace()
    assert all(r["data_identical"] for r in ws.load_project(OLD))
    assert ws.to_project()["schema"] == PROJECT_SCHEMA
    # Previews 1 to 3 wrote the newer parts under the name of 2.0.
    full = {**full_project().to_project(), "schema": PROJECT_SCHEMA}
    ws.load_project(full)
    assert ws.to_project()["schema"] == PROJECT_SCHEMA_21


def test_a_project_of_a_later_version_is_refused_and_the_open_one_stays():
    ws = full_project()
    before = SAME(ws.to_project())
    with pytest.raises(WorkspaceError, match="newer version"):
        ws.load_project({**ws.to_project(), "schema": "vitrifit-dma-project-3"})
    assert SAME(ws.to_project()) == before


def test_the_copy_is_offered_only_when_something_is_left_out():
    from fastapi.testclient import TestClient
    from vitrifit2.api import app as web
    with TestClient(web, base_url="http://127.0.0.1") as c:
        base = "/api/mechanical-studio/api/"
        c.post(base + "demo", json={})
        assert c.get(base + "project-for-2.0").status_code == 400
        c.post(base + "project", json=full_project().to_project())
        r = c.get(base + "project-for-2.0")
        assert r.status_code == 200 and "copy for 2_0.vdma" in r.headers["content-disposition"]
        assert json.loads(r.content)["compatible_copy"]["left_out"]
