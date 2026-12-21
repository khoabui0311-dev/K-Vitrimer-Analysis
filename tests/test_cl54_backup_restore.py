"""CL-54: backup and restore acceptance (test/docs only, synthetic data).

  B  implemented backup/verify behaviour that must not regress
  R  in-app restore into a new library (CL-55; contract from CL-51 WG-1, docs/v2/proposals/CL54_BETA_PREPARATION.md §3)

The manual extract-and-reopen round trip is covered by tests/test_cl51_lab_workflow.py (w12); not repeated here.
"""
import hashlib
import io
import json
import math
import os
import sqlite3
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from fastapi.testclient import TestClient

from vitrifit2.api import app, get_store
from vitrifit2.backup_verify import verify_backup_bytes

DMA_COLS = {"temperature_c": "T", "storage_modulus": "Ep", "loss_modulus": "Epp"}


def _dma():
    rows = ["T,Ep,Epp"] + [f"{t},{5 + 2000 / (1 + math.exp((t - 60) / 8))},{100 + 400 * math.exp(-((t - 65) / 10) ** 2)}"
                           for t in range(0, 141)]
    return "\n".join(rows).encode()


def _relaxation(tc=150):
    rows = "\n".join(f"{t},{2 * math.exp(-t / 300)}" for t in (1, 3, 10, 30, 100, 300, 1000))
    return f"{tc},\nTime (s),Modulus (MPa)\n{rows}\n".encode()


@pytest.fixture
def library(tmp_path, monkeypatch):
    """A library holding every kind of raw upload the app stores today."""
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path / "ws"))
    c = TestClient(app)
    pid = c.post("/api/projects", json={"name": "P"}).json()["id"]
    sid = c.post(f"/api/projects/{pid}/samples", json={"name": "System A / Batch 1"}).json()["id"]
    assert c.post(f"/api/samples/{sid}/experiments", files={"file": ("r.csv", _relaxation(), "text/csv")}).status_code < 300
    spec = c.post(f"/api/v2/samples/{sid}/specimens", json={"label": "A1-1"}).json()["id"]
    dma = c.post(f"/api/v2/specimens/{spec}/measurements", json={"technique": "DMA", "method": "temperature_ramp",
                                                                  "conditions": {}}).json()["id"]
    fid = c.post(f"/api/v2/measurements/{dma}/thermal/workspace/files",
                 files={"file": ("dma.csv", _dma(), "text/csv")}).json()["file_id"]
    assert c.post(f"/api/v2/measurements/{dma}/thermal/workspace/analyses", json={
        "file_id": fid, "columns": DMA_COLS, "reversal_threshold_c": 5, "modulus_unit": "MPa",
        "window": {"row_start": 0, "row_end": 140, "direction": "heating"}}).status_code < 300
    ten = c.post(f"/api/v2/specimens/{spec}/measurements", json={"technique": "Tensile", "method": "tensile_test",
                                                                  "conditions": {}}).json()["id"]
    raw_t = b"extension_mm,load_N\n0,0\n0.01,2\n0.02,4\n0.03,6\n0.04,8\n"
    assert c.post(f"/api/v2/measurements/{ten}/tensile/import", files={"file": ("t.csv", raw_t, "text/csv")},
                  data={"columns_json": json.dumps({"displacement_mm": "extension_mm", "force_n": "load_N"}),
                        "gauge_length_mm": "20", "width_mm": "4", "thickness_mm": "2"}).status_code == 201
    return c, get_store(), tmp_path / "ws"


def _sha_columns(db):
    """Every (table, column) whose name says it holds a SHA-256 of an original file."""
    out = []
    for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'"):
        for col in db.execute(f"PRAGMA table_info('{table}')"):
            if "sha256" in col[1].lower():
                out.append((table, col[1]))
    return out


def _rewrite(payload, *, drop=(), replace=None, add=None):
    """Return a new ZIP with entries dropped, replaced or added (replace/add: {name: bytes})."""
    replace, add = replace or {}, add or {}
    src, out = ZipFile(io.BytesIO(payload)), io.BytesIO()
    with ZipFile(out, "w", ZIP_DEFLATED) as dst:
        for name in src.namelist():
            if name in drop:
                continue
            dst.writestr(name, replace.get(name, src.read(name)))
        for name, data in add.items():
            dst.writestr(name, data)
    return out.getvalue()


# ============================================================ B. implemented behaviour
def test_b1_every_referenced_original_file_is_in_the_backup(library):
    """Future-proof: a new table that stores original-file hashes must also be backed up."""
    c, store, _ = library
    payload = c.get("/api/backup").content
    with ZipFile(io.BytesIO(payload)) as z:
        archived = set(json.loads(z.read("manifest.json"))["original_file_hashes"])
        assert {n for n in z.namelist() if n.startswith("raw_blobs/")} == {"raw_blobs/" + h for h in archived}
    with store._db() as db:
        columns = _sha_columns(db)
        referenced = {v for t, col in columns for (v,) in db.execute(f'SELECT DISTINCT "{col}" FROM "{t}"') if v}
    assert len(columns) >= 2 and len(referenced) >= 3        # relaxation, DMA and tensile uploads
    missing = referenced - archived
    assert not missing, f"original files referenced in the database but absent from the backup: {missing}"


def test_b2_backup_verifies_and_verification_writes_nothing(library):
    c, _, root = library
    payload = c.get("/api/backup").content
    before = sorted((p.relative_to(root).as_posix(), p.stat().st_size) for p in root.rglob("*") if p.is_file())
    r = c.post("/api/v2/backup/verify", files={"file": ("b.zip", payload, "application/zip")})
    assert r.status_code == 200 and r.json()["status"] == "verified" and r.json()["database_integrity"] == "ok"
    after = sorted((p.relative_to(root).as_posix(), p.stat().st_size) for p in root.rglob("*") if p.is_file())
    assert after == before


@pytest.mark.parametrize("damage", ["tampered_blob", "missing_blob", "path_traversal_entry", "extra_entry",
                                    "unreferenced_declared_hash", "corrupt_database", "missing_manifest",
                                    "unknown_format"])
def test_b3_damaged_or_unsafe_archives_are_refused(library, damage):
    c, _, _ = library
    payload = c.get("/api/backup").content
    z = ZipFile(io.BytesIO(payload))
    manifest = json.loads(z.read("manifest.json"))
    blob = "raw_blobs/" + manifest["original_file_hashes"][0]
    fake = hashlib.sha256(b"not referenced").hexdigest()
    bad = {
        "tampered_blob": lambda: _rewrite(payload, replace={blob: z.read(blob) + b"\n"}),
        "missing_blob": lambda: _rewrite(payload, drop={blob}),
        "path_traversal_entry": lambda: _rewrite(payload, add={"../outside.txt": b"x"}),
        "extra_entry": lambda: _rewrite(payload, add={"raw_blobs/notes.txt": b"x"}),
        "unreferenced_declared_hash": lambda: _rewrite(payload, replace={"manifest.json": json.dumps(
            {**manifest, "original_file_hashes": manifest["original_file_hashes"] + [fake]}).encode()},
            add={"raw_blobs/" + fake: b"not referenced"}),
        "corrupt_database": lambda: _rewrite(payload, replace={"vitrifit.sqlite3": z.read("vitrifit.sqlite3")[:4096]}),
        "missing_manifest": lambda: _rewrite(payload, drop={"manifest.json"}),
        "unknown_format": lambda: _rewrite(payload, replace={"manifest.json": json.dumps(
            {**manifest, "format": "vitrifit2-backup-v99"}).encode()}),
    }[damage]()
    with pytest.raises(ValueError):
        verify_backup_bytes(bad)
    r = c.post("/api/v2/backup/verify", files={"file": ("b.zip", bad, "application/zip")})
    assert r.status_code == 422, (damage, r.status_code, r.text[:200])


def test_b4_export_refuses_a_library_with_a_corrupt_original_file(library):
    """A backup that silently omits or carries a damaged original must never be produced."""
    c, store, _ = library
    with store._db() as db:
        digest = db.execute("SELECT sha256 FROM v2_measurement_files LIMIT 1").fetchone()[0]
    path = store.blobs / digest
    path.write_bytes(path.read_bytes() + b"tampered")
    r = TestClient(app, raise_server_exceptions=False).get("/api/backup")
    assert r.status_code >= 400 and r.headers.get("content-type", "").startswith("application/zip") is False


def test_b5_backup_snapshot_reopens_read_only_with_identical_record_counts(library, tmp_path):
    c, store, _ = library
    payload = c.get("/api/backup").content
    snap = tmp_path / "snap.sqlite3"
    snap.write_bytes(ZipFile(io.BytesIO(payload)).read("vitrifit.sqlite3"))
    tables = ("projects", "samples", "experiments", "v2_specimens", "v2_measurements",
              "v2_measurement_files", "v2_measurement_analyses")
    with store._db() as live, sqlite3.connect(f"file:{snap}?mode=ro", uri=True) as copy:
        for t in tables:
            n_live = live.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            assert n_live > 0 and n_live == copy.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0], t


# ============================================================ R. restore contract (CL-55)
RESTORE = "/api/v2/backup/restore"


def _restore(c, payload, target):
    return c.post(RESTORE, files={"file": ("b.zip", payload, "application/zip")}, data={"target_dir": str(target)})


def test_r1_restore_creates_a_new_library_that_verifies_and_matches(library, tmp_path):
    c, store, _ = library
    payload = c.get("/api/backup").content
    target = tmp_path / "restored"
    r = _restore(c, payload, target)
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "restored" and r.json()["verified_before_restore"] is True
    os.environ["VITRIFIT2_DATA_DIR"] = str(target)
    try:
        again = TestClient(app).get("/api/backup").content
        assert verify_backup_bytes(again)["status"] == "verified"
        old = json.loads(ZipFile(io.BytesIO(payload)).read("manifest.json"))["original_file_hashes"]
        new = json.loads(ZipFile(io.BytesIO(again)).read("manifest.json"))["original_file_hashes"]
        assert old == new
    finally:
        os.environ["VITRIFIT2_DATA_DIR"] = str(store.root if hasattr(store, "root") else tmp_path / "ws")


@pytest.mark.parametrize("where", ["current_library", "non_empty_directory"])
def test_r2_restore_refuses_to_overwrite(library, tmp_path, where):
    c, _, root = library
    payload = c.get("/api/backup").content
    target = root if where == "current_library" else tmp_path / "busy"
    target.mkdir(exist_ok=True)
    (target / "keep.txt").write_text("existing")
    before = sorted(p.name for p in target.iterdir())
    r = _restore(c, payload, target)
    assert r.status_code == 409 and sorted(p.name for p in target.iterdir()) == before


def test_r3_restore_of_a_damaged_archive_writes_nothing(library, tmp_path):
    c, _, _ = library
    payload = c.get("/api/backup").content
    bad = _rewrite(payload, drop={n for n in ZipFile(io.BytesIO(payload)).namelist() if n.startswith("raw_blobs/")})
    target = tmp_path / "restored"
    r = _restore(c, bad, target)
    assert r.status_code == 422 and not target.exists()


def test_r4_restore_preserves_database_and_saved_analyses_byte_for_byte(library, tmp_path):
    """CL-55: an empty target directory is accepted; the snapshot and originals are copied unchanged."""
    c, _, _ = library
    payload = c.get("/api/backup").content
    target = tmp_path / "empty"
    target.mkdir()
    assert _restore(c, payload, target).status_code == 201
    z = ZipFile(io.BytesIO(payload))
    assert (target / "vitrifit.sqlite3").read_bytes() == z.read("vitrifit.sqlite3")
    for h in json.loads(z.read("manifest.json"))["original_file_hashes"]:
        assert (target / "raw_blobs" / h).read_bytes() == z.read("raw_blobs/" + h)
    assert sorted(p.name for p in tmp_path.iterdir() if p.name.startswith(".")) == []   # no staging left
    with sqlite3.connect(f"file:{target / 'vitrifit.sqlite3'}?mode=ro", uri=True) as db:
        assert db.execute("SELECT COUNT(*) FROM v2_measurement_analyses").fetchone()[0] > 0
