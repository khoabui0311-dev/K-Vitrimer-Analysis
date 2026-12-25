"""DMA & Tensile Studio projects kept in the research library.

A saved version is the exact .vdma file: its bytes go unchanged into the content-addressed raw_blobs store and one row
names them. Saved versions are never changed; saving again adds a version. The table is additive and is created by the
first save, so a library that never keeps a studio project stays as it was. The studio itself reads the file and
recalculates every result, exactly as it does for a .vdma file on disk.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3

from .numeric_dataset import _write_blob
from .persistence import _id, _now

TABLE = "v2_studio_projects"
SCHEMA_PREFIX = "vitrifit-dma-project-"
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS {TABLE} (
    id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES {TABLE}(id), version INTEGER NOT NULL,
    name TEXT NOT NULL, file_sha256 TEXT NOT NULL, file_bytes INTEGER NOT NULL, project_schema TEXT NOT NULL,
    contents_json TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(project_id, version)
);
CREATE TRIGGER IF NOT EXISTS {TABLE}_immutable_u BEFORE UPDATE ON {TABLE}
BEGIN SELECT RAISE(ABORT, 'saved studio projects are immutable'); END;
CREATE TRIGGER IF NOT EXISTS {TABLE}_immutable_d BEFORE DELETE ON {TABLE}
BEGIN SELECT RAISE(ABORT, 'saved studio projects are immutable'); END;
"""


def has_table(db) -> bool:
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone() is not None


def _project(data: bytes) -> dict:
    project = json.loads(data)
    if not isinstance(project, dict) or not str(project.get("schema")).startswith(SCHEMA_PREFIX):
        raise ValueError("Not a DMA & Tensile Studio project")
    return project


def _contents(project: dict) -> dict:
    tensile, protocols = project.get("tensile") or {}, project.get("protocols") or {}
    return {"dma": len(project.get("samples") or []), "tensile": len(tensile.get("samples") or []),
            "cyclic": len((tensile.get("cyclic") or {}).get("samples") or []),
            "protocols": len(protocols.get("datasets") or [])}


def _meta(row) -> dict:
    return {"id": row["id"], "project_id": row["project_id"], "version": row["version"], "name": row["name"],
            "file_bytes": row["file_bytes"], "contents": json.loads(row["contents_json"]), "created_at": row["created_at"]}


def _read(store, row) -> bytes:
    try:
        data = (store.blobs / row["file_sha256"]).read_bytes()
    except FileNotFoundError as exc:
        raise ValueError("The stored file of this studio project is missing from the library") from exc
    if hashlib.sha256(data).hexdigest() != row["file_sha256"]:
        raise ValueError("The stored file of this studio project fails its SHA-256 check")
    return data


def save(store, data: bytes, base_id: str | None = None) -> dict:
    """Add a project, or with base_id its next version. Saving the unchanged latest version again adds nothing."""
    project = _project(data)
    name = str(project.get("name") or "").strip()
    if not name:
        raise ValueError("Name the project before saving it to the library")
    with store._db() as db:
        db.executescript(SCHEMA)
    key = _id()
    with store._db() as db:
        db.execute("BEGIN IMMEDIATE")
        project_id, version = key, 1
        if base_id is not None:
            base = store._require(db, TABLE, base_id)
            latest = db.execute(f"SELECT * FROM {TABLE} WHERE project_id=? ORDER BY version DESC LIMIT 1",
                                (base["project_id"],)).fetchone()
            if latest["id"] != base_id:
                raise ValueError(f"The library already holds version {latest['version']} of this project, and version "
                                 f"{base['version']} is open. Save yours as a new project, or open the latest version")
            before = _project(_read(store, latest))
            if {**before, "saved_at": None} == {**project, "saved_at": None}:
                return {**_meta(latest), "unchanged": True}
            project_id, version = base["project_id"], latest["version"] + 1
        digest = _write_blob(store, data)  # before its row: a row must never name a file that is not there
        db.execute(f"INSERT INTO {TABLE} VALUES (?,?,?,?,?,?,?,?,?)",
                   (key, project_id, version, name, digest, len(data), project["schema"],
                    json.dumps(_contents(project), sort_keys=True), _now()))
        return {**_meta(store._require(db, TABLE, key)), "unchanged": False}


def listed(store) -> list[dict]:
    """One entry for each project, the last saved first, with all its versions (newest first)."""
    with store._db() as db:
        if not has_table(db):
            return []
        rows = [_meta(r) for r in db.execute(f"SELECT * FROM {TABLE} ORDER BY created_at DESC, version DESC")]
    projects = {}
    for row in rows:
        projects.setdefault(row["project_id"], []).append(row)
    return [{**versions[0], "versions": versions} for versions in projects.values()]


def load(store, item_id: str) -> tuple[dict, dict]:
    """The stored project and its library entry, after the SHA-256 check."""
    with store._db() as db:
        row = has_table(db) and db.execute(f"SELECT * FROM {TABLE} WHERE id=?", (item_id,)).fetchone()
    if not row:
        raise ValueError("The library has no such studio project")
    return _project(_read(store, row)), _meta(row)


# ---------------------------------------------------------------- backup
def archived_hashes(db) -> set[str]:
    return {r[0] for r in db.execute(f"SELECT DISTINCT file_sha256 FROM {TABLE}")} if has_table(db) else set()


def verify_archived(db, blobs) -> int:
    """Every saved version has its file in the archive, complete and readable as a studio project."""
    count = 0
    for name, digest, size, schema in db.execute(f"SELECT name, file_sha256, file_bytes, project_schema FROM {TABLE}"):
        if digest not in blobs or len(blobs[digest]) != size:
            raise ValueError(f"Archived studio project '{name}' lost its file")
        if _project(blobs[digest])["schema"] != schema:
            raise ValueError(f"Archived studio project '{name}' does not match its file")
        count += 1
    return count


class StudioLibrary:
    """What the studio may do with the library. The store is looked up for each request, like in the rest of the API."""

    def __init__(self, get_store):
        self.get_store = get_store

    def _run(self, action, *args):
        try:
            return action(self.get_store(), *args)
        except (OSError, sqlite3.Error) as exc:
            raise ValueError(f"The library could not be read or written: {exc}") from exc

    def listed(self):
        return self._run(listed)

    def save(self, data, base_id=None):
        return self._run(save, data, base_id)

    def load(self, item_id):
        return self._run(load, item_id)
