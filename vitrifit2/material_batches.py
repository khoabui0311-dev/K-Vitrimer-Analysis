"""Materials, synthesis batches and explicit sample-to-batch links (CL-57).

Additive only (CL-54 §1, owner-authorised for development and synthetic testing):
- New tables are created with CREATE TABLE IF NOT EXISTS; no existing table, row or id is
  altered, re-keyed or back-filled. Every pre-existing sample stays unassigned until a user
  links it explicitly.
- Materials and batches are immutable once created (no UPDATE/DELETE), so a link can never
  silently change meaning. Formulations are out of scope here.
- Sample-to-batch links are append-only revisions (revision 1, 2, ...; UNIQUE per sample);
  the highest revision is current. batch_id NULL records an explicit unassignment.
- A sample may only be linked to a batch of a material in the sample's own project; this is
  checked in code and again by a database trigger.
"""
from __future__ import annotations

import sqlite3
from datetime import date
from uuid import uuid4

from .persistence import _now

UNASSIGNED_LABEL = "Unassigned (legacy sample)"


class Conflict(Exception):
    """The request contradicts existing records (HTTP 409)."""


def ensure_material_batch_schema(store):
    with store._db() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS v2_materials (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id),
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE (project_id, name)
        );
        CREATE TABLE IF NOT EXISTS v2_batches (
            id TEXT PRIMARY KEY,
            material_id TEXT NOT NULL REFERENCES v2_materials(id),
            label TEXT NOT NULL,
            synthesis_date TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE (material_id, label)
        );
        CREATE TABLE IF NOT EXISTS v2_sample_batch_links (
            id TEXT PRIMARY KEY,
            sample_id TEXT NOT NULL REFERENCES samples(id),
            batch_id TEXT REFERENCES v2_batches(id),
            revision INTEGER NOT NULL CHECK (revision >= 1),
            parent_id TEXT REFERENCES v2_sample_batch_links(id),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE (sample_id, revision)
        );
        CREATE INDEX IF NOT EXISTS idx_v2_materials_project ON v2_materials(project_id);
        CREATE INDEX IF NOT EXISTS idx_v2_batches_material ON v2_batches(material_id);
        CREATE INDEX IF NOT EXISTS idx_v2_links_sample ON v2_sample_batch_links(sample_id, revision);
        CREATE TRIGGER IF NOT EXISTS v2_materials_no_update BEFORE UPDATE ON v2_materials
            BEGIN SELECT RAISE(ABORT, 'Materials are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS v2_materials_no_delete BEFORE DELETE ON v2_materials
            BEGIN SELECT RAISE(ABORT, 'Materials are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS v2_batches_no_update BEFORE UPDATE ON v2_batches
            BEGIN SELECT RAISE(ABORT, 'Synthesis batches are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS v2_batches_no_delete BEFORE DELETE ON v2_batches
            BEGIN SELECT RAISE(ABORT, 'Synthesis batches are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS v2_links_no_update BEFORE UPDATE ON v2_sample_batch_links
            BEGIN SELECT RAISE(ABORT, 'Sample-batch links are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS v2_links_no_delete BEFORE DELETE ON v2_sample_batch_links
            BEGIN SELECT RAISE(ABORT, 'Sample-batch links are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS v2_links_same_project BEFORE INSERT ON v2_sample_batch_links
            WHEN NEW.batch_id IS NOT NULL AND
                 (SELECT m.project_id FROM v2_batches b JOIN v2_materials m ON m.id = b.material_id
                   WHERE b.id = NEW.batch_id)
                 IS NOT (SELECT project_id FROM samples WHERE id = NEW.sample_id)
            BEGIN SELECT RAISE(ABORT, 'Cross-project sample-batch link refused'); END;
        """)


def _text(value, field, *, required):
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValueError(f"{field} must be text")
    value = value.strip()
    if required and not value:
        raise ValueError(f"{field} required")
    return value


def _synthesis_date(value):
    if value is None or value == "":
        return None                                    # unknown date is recorded as unknown, never guessed
    if not isinstance(value, str):
        raise ValueError("synthesis_date must be an ISO date (YYYY-MM-DD)")
    try:
        parsed = date.fromisoformat(value.strip())
    except ValueError:
        raise ValueError("synthesis_date must be an ISO date (YYYY-MM-DD)") from None
    if parsed.isoformat() != value.strip():
        raise ValueError("synthesis_date must be an ISO date (YYYY-MM-DD)")
    return parsed.isoformat()


def create_material(store, project_id, name, description=""):
    ensure_material_batch_schema(store)
    name = _text(name, "Material name", required=True)
    description = _text(description, "Material description", required=False)
    key = uuid4().hex
    with store._db() as db:
        store._require(db, "projects", project_id)
        try:
            db.execute("INSERT INTO v2_materials VALUES (?,?,?,?,?)",
                       (key, project_id, name, description, _now()))
        except sqlite3.IntegrityError as exc:
            raise Conflict(f"A material named '{name}' already exists in this project") from exc
    return key


def create_batch(store, material_id, label, synthesis_date=None, notes=""):
    ensure_material_batch_schema(store)
    label = _text(label, "Batch label", required=True)
    notes = _text(notes, "Batch notes", required=False)
    day = _synthesis_date(synthesis_date)
    key = uuid4().hex
    with store._db() as db:
        store._require(db, "v2_materials", material_id)
        try:
            db.execute("INSERT INTO v2_batches VALUES (?,?,?,?,?,?)",
                       (key, material_id, label, day, notes, _now()))
        except sqlite3.IntegrityError as exc:
            raise Conflict(f"A batch labelled '{label}' already exists for this material") from exc
    return key


def _material(row):
    return {"material_id": row["id"], "project_id": row["project_id"], "name": row["name"],
            "description": row["description"], "created_at": row["created_at"]}


def _batch(row):
    return {"batch_id": row["id"], "material_id": row["material_id"], "label": row["label"],
            "synthesis_date": row["synthesis_date"], "notes": row["notes"], "created_at": row["created_at"]}


def _link(row):
    return {"link_id": row["id"], "sample_id": row["sample_id"], "batch_id": row["batch_id"],
            "revision": row["revision"], "parent_id": row["parent_id"], "note": row["note"],
            "created_at": row["created_at"]}


def list_materials(store, project_id):
    ensure_material_batch_schema(store)
    with store._db() as db:
        store._require(db, "projects", project_id)
        rows = db.execute("SELECT * FROM v2_materials WHERE project_id=? ORDER BY created_at, id",
                          (project_id,)).fetchall()
    return [_material(r) for r in rows]


def list_batches(store, material_id):
    ensure_material_batch_schema(store)
    with store._db() as db:
        store._require(db, "v2_materials", material_id)
        rows = db.execute("SELECT * FROM v2_batches WHERE material_id=? ORDER BY created_at, id",
                          (material_id,)).fetchall()
    return [_batch(r) for r in rows]


def _history(db, sample_id):
    return db.execute("SELECT * FROM v2_sample_batch_links WHERE sample_id=? ORDER BY revision",
                      (sample_id,)).fetchall()


def link_sample_to_batch(store, sample_id, batch_id, note=""):
    """Append a link revision. batch_id None records an explicit unassignment."""
    ensure_material_batch_schema(store)
    note = _text(note, "Link note", required=False)
    if batch_id is not None and (not isinstance(batch_id, str) or not batch_id):
        raise ValueError("batch_id must be a batch id or null")
    key = uuid4().hex
    with store._db() as db:
        sample = store._require(db, "samples", sample_id)
        if batch_id is not None:
            batch = store._require(db, "v2_batches", batch_id)
            material = store._require(db, "v2_materials", batch["material_id"])
            if material["project_id"] != sample["project_id"]:
                raise ValueError("Cross-project link refused: the batch's material belongs to a different "
                                 "project than the sample")
        history = _history(db, sample_id)
        current = history[-1] if history else None
        current_batch = current["batch_id"] if current else None
        if batch_id == current_batch:
            raise Conflict("Sample is already unassigned" if batch_id is None
                           else "Sample is already linked to this batch")
        revision = current["revision"] + 1 if current else 1
        try:
            db.execute("INSERT INTO v2_sample_batch_links VALUES (?,?,?,?,?,?,?)",
                       (key, sample_id, batch_id, revision, current["id"] if current else None, note, _now()))
        except sqlite3.IntegrityError as exc:              # concurrent revision of the same sample
            raise Conflict("The sample's batch link changed concurrently; reload and retry") from exc
    return sample_batch_link(store, sample_id)


def sample_batch_link(store, sample_id):
    ensure_material_batch_schema(store)
    with store._db() as db:
        store._require(db, "samples", sample_id)
        history = [_link(r) for r in _history(db, sample_id)]
    current = history[-1] if history and history[-1]["batch_id"] is not None else None
    return {"sample_id": sample_id, "assigned": current is not None,
            "current": current, "status": "assigned" if current else UNASSIGNED_LABEL,
            "history": history}


def project_hierarchy(store, project_id):
    """Read model: Material > Batch > Samples, plus samples with no current batch link."""
    ensure_material_batch_schema(store)
    with store._db() as db:
        store._require(db, "projects", project_id)
        materials = db.execute("SELECT * FROM v2_materials WHERE project_id=? ORDER BY created_at, id",
                               (project_id,)).fetchall()
        batches = db.execute("""SELECT b.* FROM v2_batches b JOIN v2_materials m ON m.id=b.material_id
                                WHERE m.project_id=? ORDER BY b.created_at, b.id""", (project_id,)).fetchall()
        samples = db.execute("SELECT id, name FROM samples WHERE project_id=? ORDER BY created_at, id",
                             (project_id,)).fetchall()
        current = {r["sample_id"]: r["batch_id"] for r in db.execute("""
            SELECT l.sample_id, l.batch_id FROM v2_sample_batch_links l
            JOIN samples s ON s.id=l.sample_id
            WHERE s.project_id=? AND l.revision=(SELECT MAX(revision) FROM v2_sample_batch_links
                                                 WHERE sample_id=l.sample_id)""", (project_id,))}
    by_batch = {}
    unassigned = []
    for s in samples:
        entry = {"sample_id": s["id"], "name": s["name"]}
        if current.get(s["id"]):
            by_batch.setdefault(current[s["id"]], []).append(entry)
        else:
            unassigned.append(entry)
    tree = []
    for m in materials:
        node = _material(m)
        node["batches"] = [{**_batch(b), "samples": by_batch.get(b["id"], [])}
                           for b in batches if b["material_id"] == m["id"]]
        tree.append(node)
    return {"project_id": project_id, "materials": tree,
            "unassigned_samples": {"label": UNASSIGNED_LABEL, "samples": unassigned}}
