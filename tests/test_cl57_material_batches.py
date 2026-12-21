"""CL-57: materials, synthesis batches and explicit sample-to-batch links (synthetic data only).

  H  hierarchy behaviour (materials > batches > linked samples, revision history, cross-project refusal)
  M  migration and compatibility (pre-existing libraries, ids, records, backup/restore)
"""
import io
import json
import sqlite3
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from tests.test_cl54_backup_restore import library  # noqa: F401  (fixture: relaxation, DMA analysis, tensile)
from vitrifit2.api import app, get_store
from vitrifit2.backup_verify import verify_backup_bytes

NEW_TABLES = {"v2_materials", "v2_batches", "v2_sample_batch_links"}
V2 = "/api/v2"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path / "ws"))
    return TestClient(app)


def _project(c, name="P"):
    return c.post("/api/projects", json={"name": name}).json()["id"]


def _sample(c, pid, name="S"):
    return c.post(f"/api/projects/{pid}/samples", json={"name": name}).json()["id"]


def _material(c, pid, name="System A", **kw):
    r = c.post(f"{V2}/projects/{pid}/materials", json={"name": name, **kw})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _batch(c, mid, label="B1", **kw):
    r = c.post(f"{V2}/materials/{mid}/batches", json={"label": label, **kw})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _link(c, sid, bid, note=""):
    return c.post(f"{V2}/samples/{sid}/batch-link", json={"batch_id": bid, "note": note})


def _snapshot(db_path, exclude=NEW_TABLES):
    """Every row of every pre-existing table, in a stable order."""
    with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as db:
        tables = sorted(t for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
                        if t not in exclude and not t.startswith("sqlite_"))
        return {t: sorted(map(repr, db.execute(f'SELECT * FROM "{t}"').fetchall())) for t in tables}


# ============================================================ H. hierarchy
def test_h1_multiple_materials_and_batches_form_the_project_hierarchy(client):
    c = client
    pid = _project(c)
    a, b = _material(c, pid, "System A", description="epoxy-anhydride"), _material(c, pid, "System B")
    a1, a2 = _batch(c, a, "A-1", synthesis_date="2026-03-02", notes="cured 4 h at 150 °C"), _batch(c, a, "A-2")
    b1 = _batch(c, b, "B-1")
    s1, s2, s3 = _sample(c, pid, "s1"), _sample(c, pid, "s2"), _sample(c, pid, "s3")
    assert _link(c, s1, a1).status_code == 201 and _link(c, s2, b1).status_code == 201

    assert [m["name"] for m in c.get(f"{V2}/projects/{pid}/materials").json()] == ["System A", "System B"]
    batches = c.get(f"{V2}/materials/{a}/batches").json()
    assert [x["label"] for x in batches] == ["A-1", "A-2"]
    assert batches[0]["synthesis_date"] == "2026-03-02" and batches[0]["notes"] == "cured 4 h at 150 °C"
    assert batches[1]["synthesis_date"] is None and batches[1]["notes"] == ""

    h = c.get(f"{V2}/projects/{pid}/hierarchy").json()
    tree = {m["name"]: {x["label"]: [s["sample_id"] for s in x["samples"]] for x in m["batches"]} for m in h["materials"]}
    assert tree == {"System A": {"A-1": [s1], "A-2": []}, "System B": {"B-1": [s2]}}
    assert h["unassigned_samples"]["label"] == "Unassigned (legacy sample)"
    assert [s["sample_id"] for s in h["unassigned_samples"]["samples"]] == [s3]
    assert a2  # an empty batch is listed, never hidden


@pytest.mark.parametrize("bad", ["2026-13-01", "01/02/2026", "2026-1-5", "yesterday", "2026-02-30"])
def test_h2_synthesis_date_must_be_an_iso_calendar_date(client, bad):
    c = client
    mid = _material(c, _project(c))
    r = c.post(f"{V2}/materials/{mid}/batches", json={"label": "X", "synthesis_date": bad})
    assert r.status_code == 422, (bad, r.text)
    assert c.get(f"{V2}/materials/{mid}/batches").json() == []


def test_h3_names_are_unique_within_their_parent_only(client):
    c = client
    p1, p2 = _project(c, "P1"), _project(c, "P2")
    m1 = _material(c, p1, "System A")
    assert c.post(f"{V2}/projects/{p1}/materials", json={"name": "System A"}).status_code == 409
    _material(c, p2, "System A")                                     # same name, other project: allowed
    _batch(c, m1, "B1")
    assert c.post(f"{V2}/materials/{m1}/batches", json={"label": "B1"}).status_code == 409
    _batch(c, _material(c, p1, "System B"), "B1")                    # same label, other material: allowed
    for url, body in ((f"{V2}/projects/{p1}/materials", {"name": "  "}),
                      (f"{V2}/materials/{m1}/batches", {"label": ""}),
                      (f"{V2}/materials/{m1}/batches", {"label": "B9", "unexpected": 1})):
        assert c.post(url, json=body).status_code == 422, body


def test_h4_links_are_explicit_revisions_with_full_history(client):
    c = client
    pid = _project(c)
    m = _material(c, pid)
    b1, b2 = _batch(c, m, "B1"), _batch(c, m, "B2")
    sid = _sample(c, pid)
    first = c.get(f"{V2}/samples/{sid}/batch-link").json()
    assert first["assigned"] is False and first["status"] == "Unassigned (legacy sample)" and first["history"] == []
    assert _link(c, sid, None).status_code == 409                    # already unassigned: nothing recorded
    assert _link(c, sid, b1, "initial assignment").status_code == 201
    assert _link(c, sid, b1).status_code == 409                      # no duplicate revision
    assert _link(c, sid, b2, "label mix-up corrected").status_code == 201
    r = _link(c, sid, None, "batch uncertain")
    assert r.status_code == 201
    out = r.json()
    hist = out["history"]
    assert [(x["revision"], x["batch_id"], x["note"]) for x in hist] == [
        (1, b1, "initial assignment"), (2, b2, "label mix-up corrected"), (3, None, "batch uncertain")]
    assert hist[0]["parent_id"] is None and hist[1]["parent_id"] == hist[0]["link_id"] \
        and hist[2]["parent_id"] == hist[1]["link_id"]
    assert out["assigned"] is False and out["current"] is None
    assert _link(c, sid, b1).json()["current"]["batch_id"] == b1     # re-linking appends revision 4
    assert len(c.get(f"{V2}/samples/{sid}/batch-link").json()["history"]) == 4


def test_h5_cross_project_links_are_refused_in_api_and_database(client):
    c = client
    p1, p2 = _project(c, "P1"), _project(c, "P2")
    foreign = _batch(c, _material(c, p2))
    sid = _sample(c, p1)
    r = _link(c, sid, foreign)
    assert r.status_code == 422 and "Cross-project" in r.text
    assert c.get(f"{V2}/samples/{sid}/batch-link").json()["history"] == []
    with pytest.raises(sqlite3.IntegrityError, match="Cross-project"):
        with get_store()._db() as db:                                # bypassing the API is refused too
            db.execute("INSERT INTO v2_sample_batch_links VALUES ('x',?,?,1,NULL,'', 'now')", (sid, foreign))


def test_h6_materials_batches_and_links_cannot_be_edited_or_deleted(client):
    c = client
    pid = _project(c)
    m = _material(c, pid)
    b = _batch(c, m)
    sid = _sample(c, pid)
    _link(c, sid, b)
    with get_store()._db() as db:
        before = {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in NEW_TABLES}
    for sql in ("UPDATE v2_materials SET name='renamed'", "DELETE FROM v2_materials",
                "UPDATE v2_batches SET synthesis_date='2000-01-01'", "DELETE FROM v2_batches",
                "UPDATE v2_sample_batch_links SET batch_id=NULL", "DELETE FROM v2_sample_batch_links"):
        with pytest.raises(sqlite3.IntegrityError):
            with get_store()._db() as db:
                db.execute(sql)
    with get_store()._db() as db:
        assert {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in NEW_TABLES} == before


def test_h7_unknown_ids_are_not_found(client):
    c = client
    pid = _project(c)
    sid = _sample(c, pid)
    assert c.post(f"{V2}/projects/nope/materials", json={"name": "A"}).status_code == 404
    assert c.post(f"{V2}/materials/nope/batches", json={"label": "B"}).status_code == 404
    assert _link(c, sid, "nope").status_code == 404
    assert _link(c, "nope", None).status_code == 404
    assert c.get(f"{V2}/projects/nope/hierarchy").status_code == 404


# ============================================================ M. migration and compatibility
def test_m1_existing_library_opens_unchanged_with_every_sample_unassigned(library):
    c, store, root = library
    db_path = root / "vitrifit.sqlite3"
    with sqlite3.connect(db_path) as db:
        assert not NEW_TABLES & {t for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    before = _snapshot(db_path)
    pid = c.get("/api/projects").json()[0]["id"]
    sample_ids = [s["id"] for s in c.get(f"/api/projects/{pid}/samples").json()]

    h = c.get(f"{V2}/projects/{pid}/hierarchy").json()               # first touch creates the new tables
    assert h["materials"] == []
    assert [s["sample_id"] for s in h["unassigned_samples"]["samples"]] == sample_ids
    for t in NEW_TABLES:                                             # nothing assigned automatically
        with sqlite3.connect(db_path) as db:
            assert db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] == 0, t
    assert _snapshot(db_path) == before                              # every pre-existing row and id unchanged


def test_m2_linking_changes_no_existing_record_or_analysis(library):
    c, store, root = library
    db_path = root / "vitrifit.sqlite3"
    pid = c.get("/api/projects").json()[0]["id"]
    sid = c.get(f"/api/projects/{pid}/samples").json()[0]["id"]
    profile_before = c.get(f"{V2}/samples/{sid}/profile").json()
    before = _snapshot(db_path)
    bid = _batch(c, _material(c, pid), "Batch 1", synthesis_date="2026-01-15", notes="synthetic")
    assert _link(c, sid, bid).status_code == 201
    assert _link(c, sid, None).status_code == 201
    assert _snapshot(db_path) == before
    assert c.get(f"{V2}/samples/{sid}/profile").json() == profile_before


def test_m3_schema_creation_is_idempotent_across_reopen(library):
    c, store, root = library
    pid = c.get("/api/projects").json()[0]["id"]
    sid = c.get(f"/api/projects/{pid}/samples").json()[0]["id"]
    bid = _batch(c, _material(c, pid))
    _link(c, sid, bid)
    from vitrifit2.material_batches import ensure_material_batch_schema, sample_batch_link
    from vitrifit2.persistence import VitriFitStore
    for _ in range(2):
        reopened = VitriFitStore(root)
        ensure_material_batch_schema(reopened)
        assert sample_batch_link(reopened, sid)["current"]["batch_id"] == bid


def test_m4_backup_verify_and_restore_carry_the_hierarchy(library, tmp_path):
    c, store, root = library
    pid = c.get("/api/projects").json()[0]["id"]
    sid = c.get(f"/api/projects/{pid}/samples").json()[0]["id"]
    bid = _batch(c, _material(c, pid), "Batch 1", synthesis_date="2026-01-15")
    _link(c, sid, bid, "explicit")
    hierarchy = c.get(f"{V2}/projects/{pid}/hierarchy").json()
    payload = c.get("/api/backup").content
    assert verify_backup_bytes(payload)["status"] == "verified"
    with ZipFile(io.BytesIO(payload)) as z:
        assert json.loads(z.read("manifest.json"))["format"] == "vitrifit2-backup-v2"
    target = tmp_path / "restored"
    assert c.post(f"{V2}/backup/restore", files={"file": ("b.zip", payload, "application/zip")},
                  data={"target_dir": str(target)}).status_code == 201
    from vitrifit2.material_batches import project_hierarchy
    from vitrifit2.persistence import VitriFitStore
    assert project_hierarchy(VitriFitStore(target), pid) == hierarchy
