"""CL-62A: audited material and batch metadata corrections (owner decision D-7; synthetic data only).

  A  API behaviour (current metadata, required reason, expected revision, uniqueness, validation)
  P  persistence and integrity (append-only, originals untouched, reopen, backup/restore)
  C  compatibility (ids, links, formulations, analyses, existing libraries)
"""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from tests.test_cl54_backup_restore import library  # noqa: F401
from tests.test_cl57_material_batches import _batch, _link, _material, _project, _sample, _snapshot
from vitrifit2.api import app, get_store

V2 = "/api/v2"
REV_TABLES = {"v2_material_revisions", "v2_batch_revisions"}


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path / "ws"))
    c = TestClient(app)
    pid = _project(c)
    mid = _material(c, pid, "System A", description="epoxy vitrimer")
    bid = _batch(c, mid, "A-1", synthesis_date="2026-03-02", notes="cured 4 h")
    return c, pid, mid, bid


def _fix_material(c, mid, **body):
    return c.post(f"{V2}/materials/{mid}/corrections", json=body)


def _fix_batch(c, bid, **body):
    return c.post(f"{V2}/batches/{bid}/corrections", json=body)


# ============================================================ A. API behaviour
def test_a1_material_correction_changes_current_metadata_and_keeps_the_original(world):
    c, pid, mid, _ = world
    r = _fix_material(c, mid, expected_revision=0, name="System A (DGEBA/GA)", reason="naming convention")
    assert r.status_code == 201, r.text
    h = r.json()
    assert h["current"]["material_id"] == mid and h["current"]["name"] == "System A (DGEBA/GA)"
    assert h["current"]["description"] == "epoxy vitrimer"                         # unspecified field carried over
    assert (h["current"]["revision"], h["current"]["corrected"]) == (1, True)
    assert h["original"]["name"] == "System A" and h["original"]["description"] == "epoxy vitrimer"
    assert h["corrections"] == [{**h["corrections"][0], "revision": 1, "name": "System A (DGEBA/GA)",
                                 "reason": "naming convention",
                                 "changes": [{"field": "name", "from": "System A", "to": "System A (DGEBA/GA)"}]}]
    assert [m["name"] for m in c.get(f"{V2}/projects/{pid}/materials").json()] == ["System A (DGEBA/GA)"]
    assert c.get(f"{V2}/projects/{pid}/hierarchy").json()["materials"][0]["name"] == "System A (DGEBA/GA)"
    assert c.get(f"{V2}/materials/{mid}/history").json() == h


def test_a2_batch_correction_of_label_date_and_notes_with_history(world):
    c, pid, mid, bid = world
    h1 = _fix_batch(c, bid, expected_revision=0, synthesis_date="2026-03-03", reason="date read from lab notebook").json()
    h2 = _fix_batch(c, bid, expected_revision=1, label="A-1b", notes="cured 4 h at 150 °C", reason="label mix-up").json()
    h3 = _fix_batch(c, bid, expected_revision=2, synthesis_date=None, reason="date not verifiable").json()
    assert h1["current"]["synthesis_date"] == "2026-03-03"
    assert h3["current"] == {**h3["current"], "batch_id": bid, "label": "A-1b", "synthesis_date": None,
                             "notes": "cured 4 h at 150 °C", "revision": 3, "corrected": True}
    assert h3["original"] == {**h3["original"], "label": "A-1", "synthesis_date": "2026-03-02", "notes": "cured 4 h"}
    assert [[x["field"] for x in r["changes"]] for r in h3["corrections"]] == [["synthesis_date"], ["label", "notes"], ["synthesis_date"]]
    assert [r["reason"] for r in h3["corrections"]] == ["date read from lab notebook", "label mix-up", "date not verifiable"]
    listed = c.get(f"{V2}/materials/{mid}/batches").json()[0]
    assert (listed["label"], listed["synthesis_date"], listed["revision"]) == ("A-1b", None, 3)


@pytest.mark.parametrize("body, code, text", [
    ({"expected_revision": 0, "name": "X"}, 422, "reason"),                       # reason required
    ({"expected_revision": 0, "name": "X", "reason": "   "}, 422, "Reason"),
    ({"expected_revision": 0, "reason": "nothing"}, 422, "Nothing to correct"),
    ({"expected_revision": 0, "name": "System A", "reason": "same"}, 422, "Nothing to correct"),
    ({"expected_revision": 0, "name": "", "reason": "blank"}, 422, "name required"),
    ({"expected_revision": 0, "name": None, "reason": "null"}, 422, "cannot be null"),
    ({"expected_revision": 3, "name": "X", "reason": "stale"}, 409, "reload"),
    ({"expected_revision": -1, "name": "X", "reason": "bad"}, 422, "expected_revision"),
    ({"name": "X", "reason": "missing revision"}, 422, "expected_revision"),
    ({"expected_revision": 0, "name": "X", "reason": "r", "project_id": "other"}, 422, "extra"),
])
def test_a3_material_corrections_are_validated(world, body, code, text):
    c, _, mid, _ = world
    r = _fix_material(c, mid, **body)
    assert r.status_code == code and text in r.text, r.text
    assert c.get(f"{V2}/materials/{mid}/history").json()["corrections"] == []


@pytest.mark.parametrize("body, code, text", [
    ({"expected_revision": 0, "synthesis_date": "2026-02-30", "reason": "r"}, 422, "ISO date"),
    ({"expected_revision": 0, "label": "", "reason": "r"}, 422, "label required"),
    ({"expected_revision": 0, "notes": None, "reason": "r"}, 422, "cannot be null"),
    ({"expected_revision": 0, "synthesis_date": "2026-03-02", "reason": "same"}, 422, "Nothing to correct"),
    ({"expected_revision": 1, "label": "A-9", "reason": "stale"}, 409, "reload"),
])
def test_a4_batch_corrections_are_validated(world, body, code, text):
    c, _, _, bid = world
    r = _fix_batch(c, bid, **body)
    assert r.status_code == code and text in r.text, r.text
    assert c.get(f"{V2}/batches/{bid}/history").json()["corrections"] == []


def test_a5_names_stay_unique_across_current_and_original_metadata(world):
    c, pid, mid, bid = world
    other = _material(c, pid, "System B")
    assert _fix_material(c, other, expected_revision=0, name="System A", reason="r").status_code == 409
    assert _fix_material(c, mid, expected_revision=0, name="System C", reason="rename").status_code == 201
    # The original name stays reserved (history must not become ambiguous); the new name is taken.
    assert c.post(f"{V2}/projects/{pid}/materials", json={"name": "System A"}).status_code == 409
    assert c.post(f"{V2}/projects/{pid}/materials", json={"name": "System C"}).status_code == 409
    assert _fix_material(c, other, expected_revision=0, name="System C", reason="r").status_code == 409
    # Renaming back to its own original name is allowed.
    assert _fix_material(c, mid, expected_revision=1, name="System A", reason="revert").status_code == 201
    b2 = _batch(c, mid, "A-2")
    assert _fix_batch(c, b2, expected_revision=0, label="A-1", reason="r").status_code == 409
    assert _fix_batch(c, bid, expected_revision=0, label="A-1x", reason="r").status_code == 201
    assert c.post(f"{V2}/materials/{mid}/batches", json={"label": "A-1x"}).status_code == 409
    assert _batch(c, _material(c, pid, "System D"), "A-1")                    # other material: unaffected


def test_a6_unknown_ids_are_not_found(world):
    c, *_ = world
    assert _fix_material(c, "nope", expected_revision=0, name="X", reason="r").status_code == 404
    assert _fix_batch(c, "nope", expected_revision=0, label="X", reason="r").status_code == 404
    assert c.get(f"{V2}/materials/nope/history").status_code == 404
    assert c.get(f"{V2}/batches/nope/history").status_code == 404


# ============================================================ P. persistence and integrity
def test_p1_original_rows_are_untouched_and_corrections_are_append_only(world):
    c, _, mid, bid = world
    with get_store()._db() as db:
        original = (tuple(db.execute("SELECT * FROM v2_materials").fetchone()), tuple(db.execute("SELECT * FROM v2_batches").fetchone()))
    _fix_material(c, mid, expected_revision=0, description="corrected", reason="r")
    _fix_batch(c, bid, expected_revision=0, notes="corrected", reason="r")
    with get_store()._db() as db:
        assert (tuple(db.execute("SELECT * FROM v2_materials").fetchone()), tuple(db.execute("SELECT * FROM v2_batches").fetchone())) == original
    for sql in ("UPDATE v2_material_revisions SET name='x'", "DELETE FROM v2_material_revisions",
                "UPDATE v2_batch_revisions SET label='x'", "DELETE FROM v2_batch_revisions",
                "UPDATE v2_materials SET name='x'", "DELETE FROM v2_batches",
                # a revision that skips or repeats a number, or has no reason, is refused by the database
                f"INSERT INTO v2_material_revisions VALUES ('r9','{mid}',3,'x','','r','now')",
                f"INSERT INTO v2_material_revisions VALUES ('r8','{mid}',1,'x','','r','now')",
                f"INSERT INTO v2_batch_revisions VALUES ('r7','{bid}',2,'x',NULL,'','  ','now')"):
        with pytest.raises(sqlite3.IntegrityError):
            with get_store()._db() as db:
                db.execute(sql)
    assert len(c.get(f"{V2}/materials/{mid}/history").json()["corrections"]) == 1


def test_p2_corrections_persist_across_reopen_and_backup_restore(library, tmp_path):
    c, store, root = library
    pid = c.get("/api/projects").json()[0]["id"]
    mid = _material(c, pid, "System A")
    bid = _batch(c, mid, "A-1")
    _fix_material(c, mid, expected_revision=0, name="System A'", reason="r1")
    _fix_batch(c, bid, expected_revision=0, synthesis_date="2026-01-01", reason="r2")
    histories = (c.get(f"{V2}/materials/{mid}/history").json(), c.get(f"{V2}/batches/{bid}/history").json())
    from vitrifit2.material_batches import batch_history, material_history
    from vitrifit2.persistence import VitriFitStore
    reopened = VitriFitStore(root)
    assert (material_history(reopened, mid), batch_history(reopened, bid)) == histories
    payload = c.get("/api/backup").content
    target = tmp_path / "restored"
    assert c.post(f"{V2}/backup/restore", files={"file": ("b.zip", payload, "application/zip")},
                  data={"target_dir": str(target)}).status_code == 201
    restored = VitriFitStore(target)
    assert (material_history(restored, mid), batch_history(restored, bid)) == histories


# ============================================================ C. compatibility
def test_c1_corrections_change_no_id_link_formulation_or_analysis(library):
    c, store, root = library
    db_path = root / "vitrifit.sqlite3"
    pid = c.get("/api/projects").json()[0]["id"]
    sid = c.get(f"/api/projects/{pid}/samples").json()[0]["id"]
    mid = _material(c, pid, "System A")
    bid = _batch(c, mid, "A-1")
    assert _link(c, sid, bid).status_code == 201
    c.post(f"{V2}/batches/{bid}/formulations", json={"kind": "theoretical", "components": [
        {"name": "DGEBA", "role": "monomer", "amount": 10, "unit": "g"}]})
    before = _snapshot(db_path, exclude=REV_TABLES)
    link, formulations = c.get(f"{V2}/samples/{sid}/batch-link").json(), c.get(f"{V2}/batches/{bid}/formulations").json()
    profile = c.get(f"{V2}/samples/{sid}/profile").json()
    _fix_material(c, mid, expected_revision=0, name="System A (corrected)", reason="r")
    _fix_batch(c, bid, expected_revision=0, label="A-1 (corrected)", reason="r")
    assert _snapshot(db_path, exclude=REV_TABLES) == before                   # every other row byte-identical
    assert c.get(f"{V2}/samples/{sid}/batch-link").json() == link
    assert c.get(f"{V2}/batches/{bid}/formulations").json() == formulations
    assert c.get(f"{V2}/samples/{sid}/profile").json() == profile
    tree = c.get(f"{V2}/projects/{pid}/hierarchy").json()["materials"][0]
    assert (tree["material_id"], tree["name"]) == (mid, "System A (corrected)")
    assert (tree["batches"][0]["batch_id"], tree["batches"][0]["label"]) == (bid, "A-1 (corrected)")
    assert [s["sample_id"] for s in tree["batches"][0]["samples"]] == [sid]


def test_c2_uncorrected_library_gains_no_tables_and_reports_revision_zero(library):
    c, store, root = library
    pid = c.get("/api/projects").json()[0]["id"]
    mid = _material(c, pid, "System A")
    _batch(c, mid, "A-1")
    c.get(f"{V2}/materials/{mid}/history")
    c.get(f"{V2}/projects/{pid}/hierarchy")
    with sqlite3.connect(root / "vitrifit.sqlite3") as db:
        tables = {t for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert not REV_TABLES & tables                                            # created only on first correction
    m = c.get(f"{V2}/projects/{pid}/hierarchy").json()["materials"][0]
    assert (m["revision"], m["corrected"], m["batches"][0]["revision"], m["batches"][0]["corrected"]) == (0, False, 0, False)
