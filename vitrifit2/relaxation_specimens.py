"""Specimen-scoped stress relaxation (CL-63; CL-51 G6 and WG-3).

Relaxation experiments are imported against a sample (legacy path). This module lets a user
link individual relaxation curves explicitly to a physical specimen of that same sample, so a
relaxation result sits beside the DMA, rheology and tensile measurements of that specimen.

Rules (owner brief CL-63; additive schema authorised for development and synthetic testing):
- Additive only: one new append-only table, created on the first link. No existing table,
  row, file, fit or id is altered. Every existing curve stays unassigned until a user links it.
- Links are explicit and per curve. Nothing is inferred from file names, curve ids or
  temperatures; the server never proposes a specimen.
- A specimen may only receive curves of an experiment imported against the specimen's own
  sample (checked in code and by a database trigger).
- A specimen holding more than one relaxation curve requires explicit confirmation from the
  user that these curves come from that one specimen (``confirm_multiple_curves``); the
  confirmation is stored on each link row.
- Link revisions are append-only (revision 1, 2, ... per curve; the highest is current;
  specimen_id NULL records an explicit unassignment). Every revision needs the revision the
  user saw (``expected_revisions``) so a stale screen cannot overwrite a newer link.
- Linking never changes curve data, processing revisions, fits or kinetics. Aggregation stays
  disabled: links only provide context.
"""
from __future__ import annotations

import sqlite3
from uuid import uuid4

from .material_batches import Conflict, _batch, _has_table, _material, sample_batch_link
from .persistence import _now
from .sample_profile import ensure_sample_profile_schema

TABLE = "v2_relaxation_specimen_links"
UNASSIGNED = "Unassigned (sample-level relaxation)"


def ensure_relaxation_specimen_schema(store):
    ensure_sample_profile_schema(store)
    with store._db() as db:
        db.executescript(f"""
        CREATE TABLE IF NOT EXISTS {TABLE} (
            id TEXT PRIMARY KEY,
            curve_id TEXT NOT NULL REFERENCES curves(id),
            specimen_id TEXT REFERENCES v2_specimens(id),
            revision INTEGER NOT NULL CHECK (revision >= 1),
            parent_id TEXT REFERENCES {TABLE}(id),
            multi_curve_confirmed INTEGER NOT NULL CHECK (multi_curve_confirmed IN (0, 1)),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE (curve_id, revision)
        );
        CREATE INDEX IF NOT EXISTS idx_v2_relax_links_specimen ON {TABLE}(specimen_id);
        CREATE TRIGGER IF NOT EXISTS v2_relax_links_no_update BEFORE UPDATE ON {TABLE}
            BEGIN SELECT RAISE(ABORT, 'relaxation specimen links are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS v2_relax_links_no_delete BEFORE DELETE ON {TABLE}
            BEGIN SELECT RAISE(ABORT, 'relaxation specimen links are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS v2_relax_links_sequence BEFORE INSERT ON {TABLE}
            WHEN NEW.revision != 1 + COALESCE((SELECT MAX(revision) FROM {TABLE} WHERE curve_id=NEW.curve_id), 0)
            BEGIN SELECT RAISE(ABORT, 'relaxation specimen link revisions must be sequential'); END;
        CREATE TRIGGER IF NOT EXISTS v2_relax_links_same_sample BEFORE INSERT ON {TABLE}
            WHEN NEW.specimen_id IS NOT NULL AND
                 (SELECT sample_id FROM v2_specimens WHERE id=NEW.specimen_id) IS NOT
                 (SELECT e.sample_id FROM curves c JOIN experiments e ON e.id=c.experiment_id WHERE c.id=NEW.curve_id)
            BEGIN SELECT RAISE(ABORT, 'a relaxation curve can only be linked to a specimen of its own sample'); END;
        """)


# ------------------------------------------------------------------ reads
def _history(db, curve_id):
    if not _has_table(db, TABLE):
        return []
    return db.execute(f"""SELECT l.*, s.label AS specimen_label FROM {TABLE} l
                          LEFT JOIN v2_specimens s ON s.id=l.specimen_id
                          WHERE l.curve_id=? ORDER BY l.revision""", (curve_id,)).fetchall()


def _row(r):
    return {"link_id": r["id"], "revision": r["revision"], "specimen_id": r["specimen_id"],
            "specimen_label": r["specimen_label"], "parent_id": r["parent_id"],
            "multi_curve_confirmed": bool(r["multi_curve_confirmed"]), "note": r["note"],
            "created_at": r["created_at"]}


def _curve_entry(db, curve):
    history = [_row(r) for r in _history(db, curve["id"])]
    current = history[-1] if history and history[-1]["specimen_id"] else None
    return {"curve_id": curve["id"], "source_curve_id": curve["source_curve_id"],
            "temperature_c": curve["temperature_c"], "revision": history[-1]["revision"] if history else 0,
            "current": current, "status": "linked" if current else UNASSIGNED, "history": history}


def _specimens(db, sample_id):
    if not _has_table(db, "v2_specimens"):
        return []
    return [{"specimen_id": r["id"], "label": r["label"]} for r in db.execute(
        "SELECT id, label FROM v2_specimens WHERE sample_id=? ORDER BY created_at, id", (sample_id,))]


def experiment_specimen_links(store, experiment_id):
    with store._db() as db:
        exp = store._require(db, "experiments", experiment_id)
        curves = db.execute("SELECT * FROM curves WHERE experiment_id=? ORDER BY created_at, id",
                            (experiment_id,)).fetchall()
        return {"experiment_id": experiment_id, "sample_id": exp["sample_id"],
                "original_filename": exp["original_filename"],
                "curves": [_curve_entry(db, c) for c in curves],
                "specimens": _specimens(db, exp["sample_id"])}


def _current_curves(db, specimen_id):
    """Curves whose newest link revision points at this specimen."""
    if not _has_table(db, TABLE):
        return []
    return db.execute(f"""
        SELECT l.*, c.experiment_id, c.source_curve_id, c.temperature_c, e.original_filename
          FROM {TABLE} l JOIN curves c ON c.id=l.curve_id JOIN experiments e ON e.id=c.experiment_id
         WHERE l.specimen_id=? AND l.revision=(SELECT MAX(revision) FROM {TABLE} WHERE curve_id=l.curve_id)
         ORDER BY l.created_at, l.id""", (specimen_id,)).fetchall()


def specimen_relaxation(store, specimen_id):
    ensure_sample_profile_schema(store)
    with store._db() as db:
        spec = store._require(db, "v2_specimens", specimen_id)
        rows = _current_curves(db, specimen_id)
        curves = []
        for r in rows:
            runs = [x["id"] for x in db.execute(
                "SELECT id FROM analysis_runs WHERE curve_id=? ORDER BY created_at, id", (r["curve_id"],))]
            curves.append({"curve_id": r["curve_id"], "experiment_id": r["experiment_id"],
                           "original_filename": r["original_filename"], "source_curve_id": r["source_curve_id"],
                           "temperature_c": r["temperature_c"], "link_revision": r["revision"],
                           "linked_at": r["created_at"], "multi_curve_confirmed": bool(r["multi_curve_confirmed"]),
                           "note": r["note"], "run_ids": runs})
    return {"specimen_id": specimen_id, "label": spec["label"], "sample_id": spec["sample_id"],
            "relaxation_curve_count": len(curves), "curves": curves,
            "aggregation": "disabled_pending_owner_criteria"}


def relaxation_context(store, curve_id):
    """Specimen, sample, batch and material context of one relaxation curve (display only)."""
    with store._db() as db:
        curve = store._require(db, "curves", curve_id)
        exp = store._require(db, "experiments", curve["experiment_id"])
        sample = store._require(db, "samples", exp["sample_id"])
        entry = _curve_entry(db, curve)
    batch = material = None
    with store._db() as db:
        has_links = _has_table(db, "v2_sample_batch_links")      # reading never creates tables
    link = sample_batch_link(store, sample["id"])["current"] if has_links else None
    if link:
        with store._db() as db:
            b = _batch(store._require(db, "v2_batches", link["batch_id"]), db)
            m = _material(store._require(db, "v2_materials", b["material_id"]), db)
        batch = {"batch_id": b["batch_id"], "label": b["label"]}
        material = {"material_id": m["material_id"], "name": m["name"]}
    current = entry["current"]
    return {"curve_id": curve_id, "experiment_id": exp["id"],
            "specimen": ({"specimen_id": current["specimen_id"], "label": current["specimen_label"],
                          "link_revision": current["revision"]} if current else None),
            "specimen_status": entry["status"], "link_revision": entry["revision"],
            "sample": {"sample_id": sample["id"], "name": sample["name"]},
            "batch": batch, "material": material}


# ------------------------------------------------------------------ writes
def link_curves_to_specimen(store, experiment_id, *, curve_ids, specimen_id, expected_revisions,
                            confirm_multiple_curves=False, note=""):
    """Append one link revision per curve. specimen_id None records an explicit unassignment."""
    if not isinstance(curve_ids, list) or not curve_ids or not all(isinstance(c, str) and c for c in curve_ids):
        raise ValueError("Choose at least one relaxation curve")
    if len(set(curve_ids)) != len(curve_ids):
        raise ValueError("A curve is listed more than once")
    if specimen_id is not None and (not isinstance(specimen_id, str) or not specimen_id):
        raise ValueError("specimen_id must be a specimen id or null")
    if not isinstance(expected_revisions, dict) or set(expected_revisions) != set(curve_ids) or not all(
            isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in expected_revisions.values()):
        raise ValueError("expected_revisions must give the current link revision (0 if never linked) for every curve")
    if not isinstance(note, str) or len(note) > 2000:
        raise ValueError("Link note must be text of at most 2000 characters")
    if confirm_multiple_curves not in (True, False):
        raise ValueError("confirm_multiple_curves must be true or false")
    ensure_relaxation_specimen_schema(store)
    with store._db() as db:
        db.execute("BEGIN IMMEDIATE")
        exp = store._require(db, "experiments", experiment_id)
        curves = {}
        for cid in curve_ids:
            curve = store._require(db, "curves", cid)
            if curve["experiment_id"] != experiment_id:
                raise ValueError("Every curve must belong to this relaxation experiment")
            curves[cid] = curve
        if specimen_id is not None:
            spec = store._require(db, "v2_specimens", specimen_id)
            if spec["sample_id"] != exp["sample_id"]:
                raise ValueError("This specimen belongs to a different sample than the relaxation experiment; "
                                 "link curves only to specimens of the sample they were imported for")
            already = {r["curve_id"] for r in _current_curves(db, specimen_id)}
            total = already | set(curve_ids)
            if len(total) > 1 and confirm_multiple_curves is not True:
                raise ValueError(
                    f"This would give specimen {spec['label']!r} {len(total)} relaxation curves. Confirm explicitly "
                    "that these curves were measured on this one specimen (confirm_multiple_curves).")
        rows = []
        for cid in curve_ids:
            history = _history(db, cid)
            current = history[-1] if history else None
            revision = current["revision"] if current else 0
            if expected_revisions[cid] != revision:
                raise Conflict(f"The specimen link of curve {curves[cid]['source_curve_id']} changed "
                               "(another window saved a newer link); reload and review it")
            if (current["specimen_id"] if current else None) == specimen_id:
                raise Conflict(f"Curve {curves[cid]['source_curve_id']} is already "
                               + ("unassigned" if specimen_id is None else "linked to this specimen"))
            rows.append((uuid4().hex, cid, specimen_id, revision + 1, current["id"] if current else None,
                         1 if (specimen_id is not None and confirm_multiple_curves) else 0, note.strip(), _now()))
        try:
            db.executemany(f"INSERT INTO {TABLE} VALUES (?,?,?,?,?,?,?,?)", rows)
        except sqlite3.IntegrityError as exc:
            raise Conflict("The specimen links changed concurrently; reload and retry") from exc
    return experiment_specimen_links(store, experiment_id)

