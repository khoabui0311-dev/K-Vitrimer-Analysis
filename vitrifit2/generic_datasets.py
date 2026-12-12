"""Structural Alpha M1: generic numeric datasets (CHP-ASSEMBLY-01).

A generic dataset is an explicit numeric table: stable column IDs, names and
units declared by the user, ordered finite rows. It carries NO scientific
meaning, is never stored as a relaxation curve or measurement, and runs no
analysis engine. Every save is a new immutable row in an additive catalog
table; the exact source (uploaded CSV bytes or a JSON snapshot of the pasted /
manually entered cells) is kept as a content-addressed raw blob, reusing the
existing ``VitriFitStore`` blob convention.

Inputs never get repaired: a missing cell, a non-numeric or non-finite value,
a wrong template version or a missing unit refuses the whole input with a
specific message. Row order is preserved exactly.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from .persistence import VitriFitStore, _id, _json, _now

TEMPLATE_FORMAT = "vitrifit-numeric-table-v1"
PAYLOAD_FORMAT = "vitrifit-generic-dataset-v1"
MAX_COLUMNS = 12
MAX_ROWS = 100_000
MAX_SOURCE_BYTES = 10 * 1024 * 1024

_COLUMN_ID = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
# Plain decimal / scientific notation only. Python's float() would also accept
# "nan", "inf", "1_000" and surrounding whitespace; those are refused here.
_NUMBER = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")
_TEXT = re.compile(r"^[^\x00-\x1f\x7f,]+$")



def ensure_schema(store: VitriFitStore) -> None:
    with store._db() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS generic_datasets (
            id TEXT PRIMARY KEY, sample_id TEXT NOT NULL REFERENCES samples(id),
            name TEXT NOT NULL, format TEXT NOT NULL, source_kind TEXT NOT NULL,
            source_filename TEXT NOT NULL, source_sha256 TEXT NOT NULL,
            payload_json TEXT NOT NULL, payload_sha256 TEXT NOT NULL,
            created_at TEXT NOT NULL)""")
        # Same database-level append-only rule as record_immutability (CL-62B).
        for op in ("update", "delete"):
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS generic_datasets_no_{op}
                BEFORE {op.upper()} ON generic_datasets
                BEGIN SELECT RAISE(ABORT, 'saved generic datasets are immutable'); END""")


# ----------------------------------------------------------------- validation
def _check_columns(columns) -> list[dict]:
    if not isinstance(columns, list) or not 2 <= len(columns) <= MAX_COLUMNS:
        raise ValueError(f"Declare between 2 and {MAX_COLUMNS} columns")
    out, seen = [], set()
    for i, col in enumerate(columns, 1):
        if not isinstance(col, dict) or set(col) != {"id", "name", "unit"}:
            raise ValueError(f"Column {i}: exactly id, name and unit are required")
        cid, name, unit = (col[k] if isinstance(col[k], str) else "" for k in ("id", "name", "unit"))
        if not _COLUMN_ID.fullmatch(cid):
            raise ValueError(f"Column {i}: ID '{cid}' must be lowercase letters, digits or _ and start with a letter")
        if cid in seen:
            raise ValueError(f"Column {i}: duplicate column ID '{cid}'")
        if not name.strip() or len(name) > 100 or not _TEXT.fullmatch(name):
            raise ValueError(f"Column {i} ({cid}): a name is required (no commas or control characters)")
        if not unit.strip() or len(unit) > 20 or not _TEXT.fullmatch(unit) or unit != unit.strip():
            raise ValueError(f"Column {i} ({cid}): an explicit unit is required; use 1 for dimensionless")
        seen.add(cid)
        out.append({"id": cid, "name": name, "unit": unit})
    return out


def _check_rows(columns: list[dict], rows, first_line: int = 1) -> list[list[float]]:
    if not isinstance(rows, list) or len(rows) < 2:
        raise ValueError("At least two data rows are required")
    if len(rows) > MAX_ROWS:
        raise ValueError(f"At most {MAX_ROWS} rows are supported")
    width, values = len(columns), [[] for _ in columns]
    for r, row in enumerate(rows):
        line = first_line + r
        if not isinstance(row, list) or len(row) != width:
            got = len(row) if isinstance(row, list) else 0
            raise ValueError(f"Row {line}: expected {width} values, found {got}. Nothing was saved or repaired.")
        for c, cell in enumerate(row):
            if not isinstance(cell, str) or not _NUMBER.fullmatch(cell):
                raise ValueError(f"Row {line}, column {columns[c]['id']}: '{cell}' is not a finite decimal number")
            number = float(cell)
            if number != number or number in (float("inf"), float("-inf")):
                raise ValueError(f"Row {line}, column {columns[c]['id']}: value is not finite")
            values[c].append(number)
    return values


def _payload(columns: list[dict], values: list[list[float]]) -> dict:
    return {"format": PAYLOAD_FORMAT, "row_count": len(values[0]),
            "columns": [{**col, "values": vals} for col, vals in zip(columns, values)]}


def payload_sha256(payload: dict) -> str:
    return hashlib.sha256(_json(payload).encode()).hexdigest()


# --------------------------------------------------------------------- inputs
def parse_template_csv(raw: bytes) -> dict:
    """Parse the documented template (docs/v2/ALPHA_M1_NUMERIC_WORKSPACE.md)."""
    if not raw:
        raise ValueError("The CSV file is empty")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("The CSV template must be UTF-8 encoded") from exc
    lines = list(csv.reader(io.StringIO(text, newline="")))
    while lines and lines[-1] == []:
        lines.pop()
    def head(n, label):
        if len(lines) <= n or not lines[n] or lines[n][0] != label:
            raise ValueError(f"Template line {n + 1} must start with '{label}'")
        return lines[n][1:]
    fmt = head(0, "format")
    if fmt != [TEMPLATE_FORMAT]:
        raise ValueError(f"Unsupported template version {','.join(fmt) or '(none)'}; expected {TEMPLATE_FORMAT}")
    ids, names, units = head(1, "column_id"), head(2, "name"), head(3, "unit")
    if not len(ids) == len(names) == len(units):
        raise ValueError("Template lines column_id, name and unit must have the same number of entries")
    if len(lines) < 5 or lines[4] != ["data"]:
        raise ValueError("Template line 5 must be exactly 'data'")
    columns = _check_columns([{"id": i, "name": n, "unit": u} for i, n, u in zip(ids, names, units)])
    return _payload(columns, _check_rows(columns, lines[5:], first_line=6))


def parse_paste(columns, text) -> dict:
    """Pasted rows: one row per line, values separated by tabs or commas (not both)."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Paste at least two rows of numbers")
    checked = _check_columns(columns)
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    while lines and lines[-1] == "":
        lines.pop()
    sep = "\t" if "\t" in text else ","
    if sep == "\t" and "," in text:
        raise ValueError("Pasted data mixes tabs and commas; use one separator (decimal comma is not supported)")
    return _payload(checked, _check_rows(checked, [line.split(sep) for line in lines]))


def parse_manual(columns, cells) -> dict:
    checked = _check_columns(columns)
    return _payload(checked, _check_rows(checked, cells))


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: str = Field(pattern="^(csv_template|paste|manual)$")
    filename: str = Field(default="", max_length=200)
    csv_text: str | None = Field(default=None, max_length=MAX_SOURCE_BYTES)
    columns: list[dict] | None = None
    text: str | None = Field(default=None, max_length=MAX_SOURCE_BYTES)
    cells: list[list[str]] | None = None


def resolve_source(source: Source) -> tuple[dict, bytes, str]:
    """Return (payload, exact source bytes to preserve, source filename)."""
    if source.kind == "csv_template":
        if source.csv_text is None:
            raise ValueError("csv_text is required for a CSV template")
        raw = source.csv_text.encode("utf-8")
        return parse_template_csv(raw), raw, source.filename or "template.csv"
    if source.kind == "paste":
        payload = parse_paste(source.columns, source.text)
        snapshot = {"kind": "paste", "columns": source.columns, "text": source.text}
        return payload, _json(snapshot).encode(), "pasted-table.json"
    payload = parse_manual(source.columns, source.cells)
    snapshot = {"kind": "manual", "columns": source.columns, "cells": source.cells}
    return payload, _json(snapshot).encode(), "manual-table.json"


def template_csv(payload: dict) -> str:
    """Export in the import template format, so the export re-imports unchanged."""
    cols = payload["columns"]
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["format", TEMPLATE_FORMAT])
    w.writerow(["column_id"] + [c["id"] for c in cols])
    w.writerow(["name"] + [c["name"] for c in cols])
    w.writerow(["unit"] + [c["unit"] for c in cols])
    w.writerow(["data"])
    for r in range(payload["row_count"]):
        w.writerow([repr(c["values"][r]) for c in cols])
    return buf.getvalue()


# ---------------------------------------------------------------- persistence
def save_dataset(store: VitriFitStore, sample_id: str, name: str, source: Source) -> dict:
    if not name.strip():
        raise ValueError("Dataset name is required")
    payload, raw, filename = resolve_source(source)
    ensure_schema(store)
    digest = store.put_blob(raw)
    key, sha = _id(), payload_sha256(payload)
    with store._db() as db:
        db.execute("BEGIN IMMEDIATE")
        store._require(db, "samples", sample_id)
        db.execute("INSERT INTO generic_datasets VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (key, sample_id, name.strip(), PAYLOAD_FORMAT, source.kind, filename,
                    digest, _json(payload), sha, _now()))
    return get_dataset(store, key)


def list_datasets(store: VitriFitStore, sample_id: str) -> list[dict]:
    ensure_schema(store)
    with store._db() as db:
        store._require(db, "samples", sample_id)
        return [dict(r) for r in db.execute(
            """SELECT id, name, source_kind, source_filename, payload_sha256, created_at
               FROM generic_datasets WHERE sample_id=? ORDER BY created_at, id""", (sample_id,))]


def get_dataset(store: VitriFitStore, dataset_id: str) -> dict:
    ensure_schema(store)
    with store._db() as db:
        row = store._require(db, "generic_datasets", dataset_id)
        sample = db.execute("SELECT s.name AS sample, p.name AS project, p.id AS project_id FROM samples s "
                            "JOIN projects p ON p.id=s.project_id WHERE s.id=?", (row["sample_id"],)).fetchone()
    payload = json.loads(row["payload_json"])
    if payload_sha256(payload) != row["payload_sha256"]:
        raise IOError("Saved dataset integrity check failed")
    source = store.get_blob(row["source_sha256"])
    return {"id": row["id"], "name": row["name"], "sample_id": row["sample_id"],
            "sample_name": sample["sample"], "project_id": sample["project_id"], "project_name": sample["project"],
            "source_kind": row["source_kind"], "source_filename": row["source_filename"],
            "source_sha256": row["source_sha256"], "source_bytes": len(source),
            "payload_sha256": row["payload_sha256"], "created_at": row["created_at"], "dataset": payload}


# ----------------------------------------------------------------------- HTTP
def _store() -> VitriFitStore:
    from .api import get_store
    return get_store()


router = APIRouter(prefix="/api/generic-datasets", tags=["Structural Alpha generic numeric data"])


class SaveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sample_id: str
    name: str = Field(min_length=1, max_length=200)
    source: Source


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Source


def _csv_response(text: str, name: str) -> Response:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", name)[:60] or "dataset"
    return Response(text, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{safe}.csv"'})


@router.post("/preview")
def preview(req: PreviewRequest):
    """Validate an unsaved Quick Analysis table on the server; nothing is stored."""
    payload, raw, _ = resolve_source(req.source)
    return {"dataset": payload, "payload_sha256": payload_sha256(payload),
            "source_sha256": hashlib.sha256(raw).hexdigest(), "saved": False}


@router.post("/export.csv")
def export_unsaved(req: PreviewRequest):
    payload, _, _ = resolve_source(req.source)
    return _csv_response(template_csv(payload), "unsaved-numeric-table")


@router.post("", status_code=201)
def create(req: SaveRequest, store: VitriFitStore = Depends(_store)):
    return save_dataset(store, req.sample_id, req.name, req.source)


@router.get("/by-sample/{sample_id}")
def by_sample(sample_id: str, store: VitriFitStore = Depends(_store)):
    return list_datasets(store, sample_id)


@router.get("/{dataset_id}")
def read(dataset_id: str, store: VitriFitStore = Depends(_store)):
    return get_dataset(store, dataset_id)


@router.get("/{dataset_id}/source")
def source_bytes(dataset_id: str, store: VitriFitStore = Depends(_store)):
    record = get_dataset(store, dataset_id)
    return Response(store.get_blob(record["source_sha256"]), media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{record["source_filename"]}"'})


@router.get("/{dataset_id}/export.csv")
def export_saved(dataset_id: str, store: VitriFitStore = Depends(_store)):
    record = get_dataset(store, dataset_id)
    return _csv_response(template_csv(record["dataset"]), record["name"])
