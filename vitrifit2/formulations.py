"""Theoretical and actual synthesis formulations per batch (CL-58; CL-54 §1).

Additive and append-only:
- One table, v2_formulations, created with CREATE TABLE IF NOT EXISTS. No existing table is altered.
- Theoretical (planned) and actual (as weighed / dispensed) formulations are separate revision
  chains per batch. An actual formulation is only ever created from its own explicitly entered
  components: nothing is copied, defaulted or inferred from the theoretical one.
- Every revision is immutable (triggers refuse UPDATE/DELETE). A correction is a new revision
  whose parent_id must be the current head of the same batch and kind; the database enforces
  the parent's ownership as well.
- Amounts are stored exactly as entered, in the unit entered; nothing is converted or normalised.
"""
from __future__ import annotations

import json
import math
import sqlite3
from uuid import uuid4

from .material_batches import Conflict, ensure_material_batch_schema
from .persistence import _now

KINDS = ("theoretical", "actual")
ABSOLUTE_UNITS = ("g", "mg", "mol", "mmol")
RELATIVE_UNITS = ("eq", "wt%", "mol%", "phr")          # meaningful only against a stated basis
UNITS = ABSOLUTE_UNITS + RELATIVE_UNITS
PERCENT_UNITS = ("wt%", "mol%")
ROLES = ("monomer", "crosslinker", "hardener", "catalyst", "initiator", "solvent", "filler", "additive", "other")
MAX_COMPONENTS = 50


def ensure_formulation_schema(store):
    ensure_material_batch_schema(store)
    with store._db() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS v2_formulations (
            id TEXT PRIMARY KEY,
            batch_id TEXT NOT NULL REFERENCES v2_batches(id),
            kind TEXT NOT NULL CHECK (kind IN ('theoretical', 'actual')),
            revision INTEGER NOT NULL CHECK (revision >= 1),
            parent_id TEXT REFERENCES v2_formulations(id),
            components_json TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE (batch_id, kind, revision)
        );
        CREATE INDEX IF NOT EXISTS idx_v2_formulations_batch ON v2_formulations(batch_id, kind, revision);
        CREATE TRIGGER IF NOT EXISTS v2_formulations_no_update BEFORE UPDATE ON v2_formulations
            BEGIN SELECT RAISE(ABORT, 'Formulation revisions are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS v2_formulations_no_delete BEFORE DELETE ON v2_formulations
            BEGIN SELECT RAISE(ABORT, 'Formulation revisions are immutable'); END;
        CREATE TRIGGER IF NOT EXISTS v2_formulations_parent_owner BEFORE INSERT ON v2_formulations
            WHEN (NEW.revision = 1 AND NEW.parent_id IS NOT NULL)
              OR (NEW.revision > 1 AND (NEW.parent_id IS NULL OR NOT EXISTS (
                    SELECT 1 FROM v2_formulations p WHERE p.id = NEW.parent_id AND p.batch_id = NEW.batch_id
                      AND p.kind = NEW.kind AND p.revision = NEW.revision - 1)))
            BEGIN SELECT RAISE(ABORT, 'Formulation parent must be the previous revision of the same batch and kind'); END;
        """)


def _text(value, field, *, required, limit):
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValueError(f"{field} must be text")
    value = value.strip()
    if required and not value:
        raise ValueError(f"{field} required")
    if len(value) > limit:
        raise ValueError(f"{field} is too long")
    return value


def validate_components(components):
    """Return canonical components or raise ValueError naming the component and the problem."""
    if not isinstance(components, list) or not components:
        raise ValueError("At least one component is required")
    if len(components) > MAX_COMPONENTS:
        raise ValueError(f"At most {MAX_COMPONENTS} components")
    allowed = {"name", "role", "amount", "unit", "basis"}
    out, names = [], set()
    for i, raw in enumerate(components, 1):
        if not isinstance(raw, dict):
            raise ValueError(f"Component {i} must be an object")
        extra = set(raw) - allowed
        if extra:
            raise ValueError(f"Component {i}: unknown fields {sorted(extra)}")
        name = _text(raw.get("name"), f"Component {i} name", required=True, limit=200)
        label = f"Component '{name}'"
        if name.casefold() in names:
            raise ValueError(f"{label} is listed twice")
        names.add(name.casefold())
        role = raw.get("role")
        if role not in ROLES:
            raise ValueError(f"{label}: role must be one of {', '.join(ROLES)}")
        unit = raw.get("unit")
        if unit not in UNITS:
            raise ValueError(f"{label}: unit is required and must be one of {', '.join(UNITS)}")
        amount = raw.get("amount")
        if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(amount):
            raise ValueError(f"{label}: amount must be a finite number")
        if amount <= 0:
            raise ValueError(f"{label}: amount must be positive (omit components that were not added)")
        if unit in PERCENT_UNITS and amount > 100:
            raise ValueError(f"{label}: {unit} cannot exceed 100")
        basis = _text(raw.get("basis"), f"{label} basis", required=False, limit=300)
        if unit in RELATIVE_UNITS and not basis:
            raise ValueError(f"{label}: {unit} requires an explicit calculation basis "
                             "(for example 'relative to epoxide groups' or 'per 100 g resin')")
        if unit in ABSOLUTE_UNITS and basis:
            raise ValueError(f"{label}: a basis applies only to relative units ({', '.join(RELATIVE_UNITS)})")
        out.append({"name": name, "role": role, "amount": amount, "unit": unit, "basis": basis or None})
    totals = {}
    for c in out:
        if c["unit"] in PERCENT_UNITS:
            key = (c["unit"], c["basis"])
            totals[key] = totals.get(key, 0.0) + c["amount"]
    for (unit, basis), total in totals.items():
        if total > 100 + 1e-9:
            raise ValueError(f"{unit} components on basis '{basis}' sum to {total:g}, above 100")
    return out


def _record(row):
    return {"formulation_id": row["id"], "batch_id": row["batch_id"], "kind": row["kind"],
            "revision": row["revision"], "parent_id": row["parent_id"],
            "components": json.loads(row["components_json"]), "note": row["note"],
            "created_at": row["created_at"]}


def _chain(db, batch_id, kind):
    return db.execute("SELECT * FROM v2_formulations WHERE batch_id=? AND kind=? ORDER BY revision",
                      (batch_id, kind)).fetchall()


def add_formulation(store, batch_id, kind, components, *, parent_id=None, note=""):
    """Append a formulation revision. parent_id must name the current head (None for the first)."""
    ensure_formulation_schema(store)
    if kind not in KINDS:
        raise ValueError("kind must be 'theoretical' or 'actual'")
    canonical = validate_components(components)
    note = _text(note, "Formulation note", required=False, limit=4000)
    if parent_id is not None and (not isinstance(parent_id, str) or not parent_id):
        raise ValueError("parent_id must be a formulation id or null")
    key = uuid4().hex
    with store._db() as db:
        store._require(db, "v2_batches", batch_id)
        if parent_id is not None:
            parent = store._require(db, "v2_formulations", parent_id)
            if parent["batch_id"] != batch_id or parent["kind"] != kind:
                raise ValueError("parent_id belongs to a different batch or formulation kind")
        chain = _chain(db, batch_id, kind)
        head = chain[-1] if chain else None
        if head is None and parent_id is not None:
            raise ValueError("The first formulation revision has no parent")
        if head is not None and parent_id != head["id"]:
            raise Conflict(f"A newer {kind} revision exists (revision {head['revision']}); "
                           "pass its id as parent_id to correct it")
        try:
            db.execute("INSERT INTO v2_formulations VALUES (?,?,?,?,?,?,?,?)",
                       (key, batch_id, kind, head["revision"] + 1 if head else 1, parent_id,
                        json.dumps(canonical, allow_nan=False, separators=(",", ":")), note, _now()))
        except sqlite3.IntegrityError as exc:
            raise Conflict("The formulation changed concurrently; reload and retry") from exc
        return _record(db.execute("SELECT * FROM v2_formulations WHERE id=?", (key,)).fetchone())


def batch_formulations(store, batch_id):
    ensure_formulation_schema(store)
    with store._db() as db:
        store._require(db, "v2_batches", batch_id)
        out = {"batch_id": batch_id}
        for kind in KINDS:
            history = [_record(r) for r in _chain(db, batch_id, kind)]
            out[kind] = {"current": history[-1] if history else None, "history": history}
    return out


def get_formulation(store, formulation_id):
    ensure_formulation_schema(store)
    with store._db() as db:
        return _record(store._require(db, "v2_formulations", formulation_id))
