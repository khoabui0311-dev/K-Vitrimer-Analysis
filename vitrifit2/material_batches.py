"""Materials, synthesis batches and explicit sample-to-batch links (CL-57).

Additive only (CL-54 §1, owner-authorised for development and synthetic testing):
- New tables are created with CREATE TABLE IF NOT EXISTS; no existing table, row or id is
  altered, re-keyed or back-filled. Every pre-existing sample stays unassigned until a user
  links it explicitly.
- Materials and batches are immutable once created (no UPDATE/DELETE), so a link can never
  silently change meaning. Formulations are out of scope here.
- Sample-to-batch links are append-only revisions (revision 1, 2, ...; UNIQUE per sample);
  the highest revision is current. batch_id NULL records an explicit unassignment.
- Corrections (CL-62A, owner decision D-7) never touch those rows: each correction appends a
  full metadata snapshot to v2_material_revisions / v2_batch_revisions with a required reason
  and the revision it corrects. IDs, original metadata, links and scientific records are kept;
  readers show the newest snapshot as current metadata.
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


def ensure_correction_schema(store):
    """Correction tables are created on the first correction only, so libraries that are never
    corrected keep exactly the CL-57 table set (CL-62A)."""
    ensure_material_batch_schema(store)
    with store._db() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS v2_material_revisions (
            id TEXT PRIMARY KEY,
            material_id TEXT NOT NULL REFERENCES v2_materials(id),
            revision INTEGER NOT NULL CHECK (revision >= 1),
            name TEXT NOT NULL,
            description TEXT NOT NULL,
            reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
            created_at TEXT NOT NULL,
            UNIQUE (material_id, revision)
        );
        CREATE TABLE IF NOT EXISTS v2_batch_revisions (
            id TEXT PRIMARY KEY,
            batch_id TEXT NOT NULL REFERENCES v2_batches(id),
            revision INTEGER NOT NULL CHECK (revision >= 1),
            label TEXT NOT NULL,
            synthesis_date TEXT,
            notes TEXT NOT NULL,
            reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
            created_at TEXT NOT NULL,
            UNIQUE (batch_id, revision)
        );
        CREATE TRIGGER IF NOT EXISTS v2_material_revisions_no_update BEFORE UPDATE ON v2_material_revisions
            BEGIN SELECT RAISE(ABORT, 'Material corrections are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS v2_material_revisions_no_delete BEFORE DELETE ON v2_material_revisions
            BEGIN SELECT RAISE(ABORT, 'Material corrections are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS v2_batch_revisions_no_update BEFORE UPDATE ON v2_batch_revisions
            BEGIN SELECT RAISE(ABORT, 'Batch corrections are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS v2_batch_revisions_no_delete BEFORE DELETE ON v2_batch_revisions
            BEGIN SELECT RAISE(ABORT, 'Batch corrections are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS v2_material_revisions_sequence BEFORE INSERT ON v2_material_revisions
            WHEN NEW.revision != 1 + COALESCE((SELECT MAX(revision) FROM v2_material_revisions
                                               WHERE material_id = NEW.material_id), 0)
            BEGIN SELECT RAISE(ABORT, 'Material correction must follow the current revision'); END;
        CREATE TRIGGER IF NOT EXISTS v2_batch_revisions_sequence BEFORE INSERT ON v2_batch_revisions
            WHEN NEW.revision != 1 + COALESCE((SELECT MAX(revision) FROM v2_batch_revisions
                                               WHERE batch_id = NEW.batch_id), 0)
            BEGIN SELECT RAISE(ABORT, 'Batch correction must follow the current revision'); END;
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
        if _name_taken(db, project_id, name):
            raise Conflict(f"A material named '{name}' already exists in this project")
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
        if _label_taken(db, material_id, label):
            raise Conflict(f"A batch labelled '{label}' already exists for this material")
        try:
            db.execute("INSERT INTO v2_batches VALUES (?,?,?,?,?,?)",
                       (key, material_id, label, day, notes, _now()))
        except sqlite3.IntegrityError as exc:
            raise Conflict(f"A batch labelled '{label}' already exists for this material") from exc
    return key


def _has_table(db, table):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


def _latest(db, table, key, value):
    if not _has_table(db, table):
        return None
    return db.execute(f"SELECT * FROM {table} WHERE {key}=? ORDER BY revision DESC LIMIT 1", (value,)).fetchone()


def _revisions(db, table, key, value):
    if not _has_table(db, table):
        return []
    return db.execute(f"SELECT * FROM {table} WHERE {key}=? ORDER BY revision", (value,)).fetchall()


def _material(row, db=None):
    """Current metadata: the newest correction snapshot, else the original row (CL-62A)."""
    latest = _latest(db, "v2_material_revisions", "material_id", row["id"]) if db is not None else None
    cur = latest or row
    return {"material_id": row["id"], "project_id": row["project_id"], "name": cur["name"],
            "description": cur["description"], "created_at": row["created_at"],
            "revision": latest["revision"] if latest else 0, "corrected": latest is not None}


def _batch(row, db=None):
    latest = _latest(db, "v2_batch_revisions", "batch_id", row["id"]) if db is not None else None
    cur = latest or row
    return {"batch_id": row["id"], "material_id": row["material_id"], "label": cur["label"],
            "synthesis_date": cur["synthesis_date"], "notes": cur["notes"], "created_at": row["created_at"],
            "revision": latest["revision"] if latest else 0, "corrected": latest is not None}


def _name_taken(db, project_id, name, exclude_id=None):
    """A name is taken if any other material in the project currently has it or originally had it."""
    for row in db.execute("SELECT * FROM v2_materials WHERE project_id=?", (project_id,)):
        if row["id"] != exclude_id and name in (row["name"], _material(row, db)["name"]):
            return True
    return False


def _label_taken(db, material_id, label, exclude_id=None):
    for row in db.execute("SELECT * FROM v2_batches WHERE material_id=?", (material_id,)):
        if row["id"] != exclude_id and label in (row["label"], _batch(row, db)["label"]):
            return True
    return False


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
        return [_material(r, db) for r in rows]


def list_batches(store, material_id):
    ensure_material_batch_schema(store)
    with store._db() as db:
        store._require(db, "v2_materials", material_id)
        rows = db.execute("SELECT * FROM v2_batches WHERE material_id=? ORDER BY created_at, id",
                          (material_id,)).fetchall()
        return [_batch(r, db) for r in rows]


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
        materials = [_material(r, db) for r in db.execute(
            "SELECT * FROM v2_materials WHERE project_id=? ORDER BY created_at, id", (project_id,))]
        batches = [_batch(r, db) for r in db.execute("""SELECT b.* FROM v2_batches b JOIN v2_materials m ON m.id=b.material_id
                                WHERE m.project_id=? ORDER BY b.created_at, b.id""", (project_id,))]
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
    for node in materials:
        node["batches"] = [{**b, "samples": by_batch.get(b["batch_id"], [])}
                           for b in batches if b["material_id"] == node["material_id"]]
        tree.append(node)
    return {"project_id": project_id, "materials": tree,
            "unassigned_samples": {"label": UNASSIGNED_LABEL, "samples": unassigned}}


# ---------------------------------------------------------------- CL-62A audited corrections (D-7)
_UNSET = object()


def _expected(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("expected_revision must be the current revision number (0 = original)")
    return value


def correct_material(store, material_id, *, expected_revision, reason, name=_UNSET, description=_UNSET):
    """Append an audited correction of a material's name/description; nothing is overwritten."""
    ensure_correction_schema(store)
    expected_revision = _expected(expected_revision)
    reason = _text(reason, "Reason for correction", required=True)
    with store._db() as db:
        row = store._require(db, "v2_materials", material_id)
        cur = _material(row, db)
        if cur["revision"] != expected_revision:
            raise Conflict(f"The material was corrected meanwhile (now revision {cur['revision']}); reload and retry")
        new_name = cur["name"] if name is _UNSET else _text(name, "Material name", required=True)
        new_desc = cur["description"] if description is _UNSET else _text(description, "Material description", required=False)
        if (new_name, new_desc) == (cur["name"], cur["description"]):
            raise ValueError("Nothing to correct: the submitted metadata equals the current metadata")
        if new_name != cur["name"] and _name_taken(db, row["project_id"], new_name, exclude_id=material_id):
            raise Conflict(f"A material named '{new_name}' already exists in this project")
        try:
            db.execute("INSERT INTO v2_material_revisions VALUES (?,?,?,?,?,?,?)",
                       (uuid4().hex, material_id, cur["revision"] + 1, new_name, new_desc, reason, _now()))
        except sqlite3.IntegrityError as exc:
            raise Conflict("The material was corrected concurrently; reload and retry") from exc
    return material_history(store, material_id)


def correct_batch(store, batch_id, *, expected_revision, reason, label=_UNSET, synthesis_date=_UNSET, notes=_UNSET):
    """Append an audited correction of a batch's label, synthesis date or notes."""
    ensure_correction_schema(store)
    expected_revision = _expected(expected_revision)
    reason = _text(reason, "Reason for correction", required=True)
    with store._db() as db:
        row = store._require(db, "v2_batches", batch_id)
        cur = _batch(row, db)
        if cur["revision"] != expected_revision:
            raise Conflict(f"The batch was corrected meanwhile (now revision {cur['revision']}); reload and retry")
        new = {"label": cur["label"] if label is _UNSET else _text(label, "Batch label", required=True),
               "synthesis_date": cur["synthesis_date"] if synthesis_date is _UNSET else _synthesis_date(synthesis_date),
               "notes": cur["notes"] if notes is _UNSET else _text(notes, "Batch notes", required=False)}
        if all(new[k] == cur[k] for k in new):
            raise ValueError("Nothing to correct: the submitted metadata equals the current metadata")
        if new["label"] != cur["label"] and _label_taken(db, row["material_id"], new["label"], exclude_id=batch_id):
            raise Conflict(f"A batch labelled '{new['label']}' already exists for this material")
        try:
            db.execute("INSERT INTO v2_batch_revisions VALUES (?,?,?,?,?,?,?,?)",
                       (uuid4().hex, batch_id, cur["revision"] + 1, new["label"], new["synthesis_date"],
                        new["notes"], reason, _now()))
        except sqlite3.IntegrityError as exc:
            raise Conflict("The batch was corrected concurrently; reload and retry") from exc
    return batch_history(store, batch_id)


def _changes(before, after, fields):
    return [{"field": f, "from": before[f], "to": after[f]} for f in fields if before[f] != after[f]]


def material_history(store, material_id):
    ensure_material_batch_schema(store)
    with store._db() as db:
        row = store._require(db, "v2_materials", material_id)
        revs = _revisions(db, "v2_material_revisions", "material_id", material_id)
        current = _material(row, db)
    fields = ("name", "description")
    original = {"name": row["name"], "description": row["description"], "created_at": row["created_at"]}
    out, prev = [], original
    for r in revs:
        snap = {f: r[f] for f in fields}
        out.append({"revision": r["revision"], **snap, "reason": r["reason"], "created_at": r["created_at"],
                    "changes": _changes(prev, snap, fields)})
        prev = snap
    return {"material_id": material_id, "current": current, "original": original, "corrections": out}


def batch_history(store, batch_id):
    ensure_material_batch_schema(store)
    with store._db() as db:
        row = store._require(db, "v2_batches", batch_id)
        revs = _revisions(db, "v2_batch_revisions", "batch_id", batch_id)
        current = _batch(row, db)
    fields = ("label", "synthesis_date", "notes")
    original = {"label": row["label"], "synthesis_date": row["synthesis_date"], "notes": row["notes"],
                "created_at": row["created_at"]}
    out, prev = [], original
    for r in revs:
        snap = {f: r[f] for f in fields}
        out.append({"revision": r["revision"], **snap, "reason": r["reason"], "created_at": r["created_at"],
                    "changes": _changes(prev, snap, fields)})
        prev = snap
    return {"batch_id": batch_id, "current": current, "original": original, "corrections": out}
