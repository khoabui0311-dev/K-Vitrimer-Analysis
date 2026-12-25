"""Versions, names and removal of saved figures, layout templates and styles.

A saved record is never changed or erased: other analyses can refer to it by its ID. Saving changes adds a version.
Names and removal are kept beside the records, so older libraries open as they are and older app versions still
read every record.
"""
from __future__ import annotations

from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS figure_versions (
    figure_id TEXT PRIMARY KEY REFERENCES figure_compositions(id),
    project_id TEXT NOT NULL REFERENCES figure_compositions(id),
    version INTEGER NOT NULL, UNIQUE(project_id, version)
);
CREATE TABLE IF NOT EXISTS figure_labels (
    kind TEXT NOT NULL, item_id TEXT NOT NULL, name TEXT, removed_at TEXT, PRIMARY KEY(kind, item_id)
);
"""
TABLES = {"figures": "figure_compositions", "templates": "figure_layout_templates", "styles": "figure_presets"}


class NewerVersion(Exception):
    """Somebody saved this figure after it was opened."""


def _name(name):
    if not isinstance(name, str) or not name.strip() or len(name) > 200:
        raise ValueError("Choose a name up to 200 characters")
    return name.strip()


def _project(db, figure_id):
    """A figure without a version entry is version 1 of its own project."""
    row = db.execute("SELECT project_id, version FROM figure_versions WHERE figure_id=?", (figure_id,)).fetchone()
    return (row["project_id"], row["version"]) if row else (figure_id, 1)


def _versions(db, project_id):
    later = db.execute("""SELECT v.figure_id AS id, v.version, c.created_at FROM figure_versions v JOIN figure_compositions c
                          ON c.id=v.figure_id WHERE v.project_id=? ORDER BY v.version""", (project_id,)).fetchall()
    first = db.execute("SELECT id, created_at FROM figure_compositions WHERE id=?", (project_id,)).fetchone()
    return [{"id": first["id"], "version": 1, "created_at": first["created_at"]}, *(dict(r) for r in later)]


def _item(store, db, kind, item_id):
    if kind not in TABLES:
        raise ValueError("Choose figures, templates or styles")
    store._require(db, TABLES[kind], item_id)
    return _project(db, item_id)[0] if kind == "figures" else item_id


def _set(db, kind, item_id, **value):
    (column, content), = value.items()
    db.execute(f"INSERT INTO figure_labels (kind, item_id, {column}) VALUES (?,?,?) "
               f"ON CONFLICT(kind, item_id) DO UPDATE SET {column}=excluded.{column}", (kind, item_id, content))


def labels(db, kind):
    return {r["item_id"]: dict(r) for r in db.execute("SELECT item_id, name, removed_at FROM figure_labels WHERE kind=?", (kind,))}


def shown(db, kind, rows, removed=False):
    """Listed records with their present name. Removed ones are listed only on request."""
    known, out = labels(db, kind), []
    for row in rows:
        label = known.get(row["id"], {})
        if bool(label.get("removed_at")) == removed:
            out.append({**row, "name": label.get("name") or row["name"]})
    return out


def projects(db, removed=False):
    """One entry for each figure project: its latest version, newest first."""
    rows = [dict(r) for r in db.execute("SELECT id, name, created_at FROM figure_compositions")]
    entry = {r["figure_id"]: (r["project_id"], r["version"]) for r in db.execute("SELECT * FROM figure_versions")}
    latest = {}
    for row in rows:
        project, version = entry.get(row["id"], (row["id"], 1))
        if version > latest.get(project, {"version": 0})["version"]:
            latest[project] = {**row, "version": version}
    by_project = shown(db, "figures", [{**row, "id": project, "latest": row["id"]} for project, row in latest.items()], removed)
    out = [{"id": r["latest"], "name": r["name"], "created_at": r["created_at"], "version": r["version"]} for r in by_project]
    return sorted(out, key=lambda r: (r["created_at"], r["id"]), reverse=True)


def describe(db, figure_id, own_name):
    project, version = _project(db, figure_id)
    label = labels(db, "figures").get(project, {})
    versions = _versions(db, project)
    return {"name": label.get("name") or own_name, "version": version, "versions": versions,
            "latest_id": versions[-1]["id"], "removed": bool(label.get("removed_at"))}


def add_version(db, store, figure_id, base_id, name, name_typed=True):
    """Make a record that was just stored the next version of the figure whose latest version is base_id.

    A name that was not typed in this page never replaces the one the figure got elsewhere in the meantime."""
    store._require(db, "figure_compositions", base_id)
    project, _ = _project(db, base_id)
    versions = _versions(db, project)
    if versions[-1]["id"] != base_id:
        raise NewerVersion("A newer version of this figure was saved after you opened it. Reopen it, or save your changes as a copy.")
    label = labels(db, "figures").get(project, {})
    if label.get("removed_at"):
        raise NewerVersion("This figure was deleted. Restore it, or save your changes as a copy.")
    db.execute("INSERT INTO figure_versions VALUES (?,?,?)", (figure_id, project, versions[-1]["version"] + 1))
    if name_typed or not label.get("name"):
        _set(db, "figures", project, name=_name(name))


def rename(store, kind, item_id, name):
    with store._db() as db:
        _set(db, kind, _item(store, db, kind, item_id), name=_name(name))


def remove(store, kind, item_id):
    with store._db() as db:
        _set(db, kind, _item(store, db, kind, item_id), removed_at=datetime.now(timezone.utc).isoformat())


def restore(store, kind, item_id):
    with store._db() as db:
        _set(db, kind, _item(store, db, kind, item_id), removed_at=None)


def removed(store, kind):
    if kind not in TABLES:
        raise ValueError("Choose figures, templates or styles")
    with store._db() as db:
        if kind == "figures":
            return projects(db, removed=True)
        return shown(db, kind, [dict(r) for r in db.execute(f"SELECT id, name, created_at FROM {TABLES[kind]} ORDER BY created_at DESC")], True)
