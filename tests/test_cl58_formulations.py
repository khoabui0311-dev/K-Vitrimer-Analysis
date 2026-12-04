"""CL-58: theoretical and actual synthesis formulations per batch (synthetic data only).

  F  formulation behaviour (separate kinds, independent actual entry, validation, revisions, immutability)
  C  compatibility (existing records, CL-57 hierarchy, backup/verify/restore)
"""
import math
import sqlite3

import pytest
from fastapi.testclient import TestClient

from tests.test_cl54_backup_restore import library  # noqa: F401
from tests.test_cl57_material_batches import NEW_TABLES as CL57_TABLES, _batch, _link, _material, _project, _sample, _snapshot
from vitrifit2.api import app, get_store
from vitrifit2.backup_verify import verify_backup_bytes
from vitrifit2.formulations import validate_components

V2 = "/api/v2"
ALL_NEW = CL57_TABLES | {"v2_formulations"}

THEORY = [{"name": "DGEBA", "role": "monomer", "amount": 10.0, "unit": "g"},
          {"name": "Glutaric anhydride", "role": "hardener", "amount": 0.9, "unit": "eq", "basis": "relative to epoxide groups"},
          {"name": "Zn(acac)2", "role": "catalyst", "amount": 5, "unit": "mol%", "basis": "relative to anhydride"}]
ACTUAL = [{"name": "DGEBA", "role": "monomer", "amount": 10.03, "unit": "g"},
          {"name": "Glutaric anhydride", "role": "hardener", "amount": 3.212, "unit": "g"},
          {"name": "Zn(acac)2", "role": "catalyst", "amount": 0.401, "unit": "g"}]


@pytest.fixture
def batch(tmp_path, monkeypatch):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path / "ws"))
    c = TestClient(app)
    pid = _project(c)
    return c, _batch(c, _material(c, pid), "B1")


def _post(c, bid, kind, components, **kw):
    return c.post(f"{V2}/batches/{bid}/formulations", json={"kind": kind, "components": components, **kw})


# ============================================================ F. formulation behaviour
def test_f1_theoretical_and_actual_are_stored_separately(batch):
    c, bid = batch
    t = _post(c, bid, "theoretical", THEORY, note="target stoichiometry")
    a = _post(c, bid, "actual", ACTUAL, note="weighed on balance B2")
    assert t.status_code == 201 and a.status_code == 201, (t.text, a.text)
    out = c.get(f"{V2}/batches/{bid}/formulations").json()
    assert out["theoretical"]["current"]["components"] == [{**x, "basis": x.get("basis")} for x in THEORY]
    assert out["actual"]["current"]["components"] == [{**x, "basis": None} for x in ACTUAL]
    assert out["theoretical"]["current"]["note"] == "target stoichiometry"
    assert out["actual"]["current"]["formulation_id"] != out["theoretical"]["current"]["formulation_id"]
    assert [len(out[k]["history"]) for k in ("theoretical", "actual")] == [1, 1]
    assert c.get(f"{V2}/formulations/{a.json()['formulation_id']}").json()["kind"] == "actual"


def test_f2_actual_is_never_assumed_from_theoretical(batch):
    c, bid = batch
    assert _post(c, bid, "theoretical", THEORY).status_code == 201
    out = c.get(f"{V2}/batches/{bid}/formulations").json()
    assert out["actual"] == {"current": None, "history": []}         # nothing created or copied
    for body in ({"kind": "actual"}, {"kind": "actual", "components": []},
                 {"kind": "actual", "components": None}, {"kind": "actual", "components": THEORY, "copy_from": "theoretical"}):
        assert c.post(f"{V2}/batches/{bid}/formulations", json=body).status_code == 422, body
    missing_amount = [{k: v for k, v in ACTUAL[0].items() if k != "amount"}]
    assert _post(c, bid, "actual", missing_amount).status_code == 422
    assert c.get(f"{V2}/batches/{bid}/formulations").json()["actual"]["history"] == []


@pytest.mark.parametrize("component, message", [
    ({"name": "X", "role": "monomer", "amount": 1, "unit": "kg"}, "unit is required"),
    ({"name": "X", "role": "monomer", "amount": 1}, "unit is required"),
    ({"name": "X", "role": "monomer", "amount": 1, "unit": "G"}, "unit is required"),
    ({"name": "X", "role": "solute", "amount": 1, "unit": "g"}, "role must be"),
    ({"name": "", "role": "monomer", "amount": 1, "unit": "g"}, "name required"),
    ({"name": "X", "role": "monomer", "amount": 0, "unit": "g"}, "positive"),
    ({"name": "X", "role": "monomer", "amount": -2, "unit": "g"}, "positive"),
    ({"name": "X", "role": "monomer", "amount": "1.0", "unit": "g"}, "finite number"),
    ({"name": "X", "role": "monomer", "amount": True, "unit": "g"}, "finite number"),
    ({"name": "X", "role": "hardener", "amount": 1, "unit": "eq"}, "explicit calculation basis"),
    ({"name": "X", "role": "catalyst", "amount": 2, "unit": "mol%", "basis": "  "}, "explicit calculation basis"),
    ({"name": "X", "role": "filler", "amount": 5, "unit": "phr"}, "explicit calculation basis"),
    ({"name": "X", "role": "filler", "amount": 120, "unit": "wt%", "basis": "of total"}, "cannot exceed 100"),
    ({"name": "X", "role": "monomer", "amount": 1, "unit": "g", "basis": "per epoxide"}, "only to relative units"),
    ({"name": "X", "role": "monomer", "amount": 1, "unit": "g", "purity": 0.98}, "unknown fields"),
])
def test_f3_component_quantities_units_and_basis_are_validated(batch, component, message):
    c, bid = batch
    r = _post(c, bid, "theoretical", [component])
    assert r.status_code == 422 and message in r.text, r.text
    assert c.get(f"{V2}/batches/{bid}/formulations").json()["theoretical"]["history"] == []


def test_f3b_whole_formulation_checks():
    for bad in (float("nan"), float("inf"), -math.inf):              # not expressible in JSON; checked directly
        with pytest.raises(ValueError, match="finite"):
            validate_components([{"name": "X", "role": "monomer", "amount": bad, "unit": "g"}])
    with pytest.raises(ValueError, match="listed twice"):
        validate_components([THEORY[0], {**THEORY[0], "name": "dgeba"}])
    with pytest.raises(ValueError, match="above 100"):
        validate_components([{"name": "A", "role": "monomer", "amount": 70, "unit": "wt%", "basis": "of total"},
                             {"name": "B", "role": "hardener", "amount": 40, "unit": "wt%", "basis": "of total"}])
    ok = validate_components([{"name": "A", "role": "monomer", "amount": 70, "unit": "wt%", "basis": "of total"},
                              {"name": "B", "role": "filler", "amount": 40, "unit": "wt%", "basis": "of resin"}])
    assert [x["amount"] for x in ok] == [70, 40]                     # different bases are not summed
    with pytest.raises(ValueError, match="At least one"):
        validate_components([])


def test_f4_revisions_form_an_owned_chain(batch):
    c, bid = batch
    r1 = _post(c, bid, "actual", ACTUAL).json()
    # A correction must name the current head; a missing or stale parent is refused.
    assert _post(c, bid, "actual", ACTUAL).status_code == 409
    fixed = [{**ACTUAL[0], "amount": 10.30}] + ACTUAL[1:]
    r2 = _post(c, bid, "actual", fixed, parent_id=r1["formulation_id"], note="transcription error corrected")
    assert r2.status_code == 201, r2.text
    r2 = r2.json()
    assert (r2["revision"], r2["parent_id"], r2["note"]) == (2, r1["formulation_id"], "transcription error corrected")
    assert _post(c, bid, "actual", ACTUAL, parent_id=r1["formulation_id"]).status_code == 409   # stale parent
    # Ownership: a parent from another kind or another batch is refused.
    t1 = _post(c, bid, "theoretical", THEORY).json()
    assert _post(c, bid, "actual", ACTUAL, parent_id=t1["formulation_id"]).status_code == 422
    other = _batch(c, _material(c, _project(c, "P2")), "B9")
    assert _post(c, other, "actual", ACTUAL, parent_id=r2["formulation_id"]).status_code == 422
    assert _post(c, other, "actual", ACTUAL, parent_id="nope").status_code == 404
    hist = c.get(f"{V2}/batches/{bid}/formulations").json()["actual"]["history"]
    assert [h["revision"] for h in hist] == [1, 2] and hist[0]["components"][0]["amount"] == 10.03
    assert hist[0]["created_at"] <= hist[1]["created_at"]
    assert c.get(f"{V2}/batches/{bid}/formulations").json()["actual"]["current"]["components"][0]["amount"] == 10.30


def test_f5_revisions_are_immutable_and_parent_ownership_is_enforced_by_the_database(batch):
    c, bid = batch
    r1 = _post(c, bid, "actual", ACTUAL).json()
    t1 = _post(c, bid, "theoretical", THEORY).json()
    for sql in ("UPDATE v2_formulations SET components_json='[]'", "DELETE FROM v2_formulations"):
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            with get_store()._db() as db:
                db.execute(sql)
    for rev, parent in ((2, t1["formulation_id"]), (2, None), (1, r1["formulation_id"]), (3, r1["formulation_id"])):
        with pytest.raises(sqlite3.IntegrityError):
            with get_store()._db() as db:
                db.execute("INSERT INTO v2_formulations VALUES ('x',?, 'actual', ?, ?, '[]', '', 'now')",
                           (bid, rev, parent))
    assert len(c.get(f"{V2}/batches/{bid}/formulations").json()["actual"]["history"]) == 1


def test_f6_unknown_batch_kind_and_formulation(batch):
    c, bid = batch
    assert _post(c, "nope", "theoretical", THEORY).status_code == 404
    assert _post(c, bid, "planned", THEORY).status_code == 422
    assert c.get(f"{V2}/formulations/nope").status_code == 404
    assert c.get(f"{V2}/batches/nope/formulations").status_code == 404


# ============================================================ C. compatibility
def test_c1_formulations_change_no_existing_record_or_hierarchy(library):
    c, store, root = library
    db_path = root / "vitrifit.sqlite3"
    pid = c.get("/api/projects").json()[0]["id"]
    sid = c.get(f"/api/projects/{pid}/samples").json()[0]["id"]
    bid = _batch(c, _material(c, pid), "B1", synthesis_date="2026-02-01")
    assert _link(c, sid, bid).status_code == 201
    before, hierarchy = _snapshot(db_path, exclude={"v2_formulations"}), c.get(f"{V2}/projects/{pid}/hierarchy").json()
    profile = c.get(f"{V2}/samples/{sid}/profile").json()
    t = _post(c, bid, "theoretical", THEORY).json()
    _post(c, bid, "theoretical", THEORY[:2], parent_id=t["formulation_id"])
    _post(c, bid, "actual", ACTUAL)
    assert _snapshot(db_path, exclude={"v2_formulations"}) == before   # incl. CL-57 tables and all analyses
    assert c.get(f"{V2}/projects/{pid}/hierarchy").json() == hierarchy
    assert c.get(f"{V2}/samples/{sid}/profile").json() == profile


def test_c2_existing_library_without_formulations_opens_unchanged(library):
    c, store, root = library
    db_path = root / "vitrifit.sqlite3"
    before = _snapshot(db_path, exclude=ALL_NEW)
    pid = c.get("/api/projects").json()[0]["id"]
    bid = _batch(c, _material(c, pid))
    assert c.get(f"{V2}/batches/{bid}/formulations").json() == {
        "batch_id": bid, "theoretical": {"current": None, "history": []}, "actual": {"current": None, "history": []}}
    assert _snapshot(db_path, exclude=ALL_NEW) == before


def test_c3_backup_verify_and_restore_carry_formulations(library, tmp_path):
    c, store, root = library
    pid = c.get("/api/projects").json()[0]["id"]
    bid = _batch(c, _material(c, pid))
    t = _post(c, bid, "theoretical", THEORY).json()
    _post(c, bid, "theoretical", THEORY, parent_id=t["formulation_id"], note="unchanged re-entry")
    _post(c, bid, "actual", ACTUAL)
    expected = c.get(f"{V2}/batches/{bid}/formulations").json()
    payload = c.get("/api/backup").content
    assert verify_backup_bytes(payload)["status"] == "verified"
    target = tmp_path / "restored"
    assert c.post(f"{V2}/backup/restore", files={"file": ("b.zip", payload, "application/zip")},
                  data={"target_dir": str(target)}).status_code == 201
    from vitrifit2.formulations import batch_formulations
    from vitrifit2.persistence import VitriFitStore
    assert batch_formulations(VitriFitStore(target), bid) == expected
