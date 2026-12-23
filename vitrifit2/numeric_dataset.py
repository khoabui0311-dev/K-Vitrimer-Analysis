"""Generic numeric dataset. Workbook records add stable keys and optional source provenance.
Workbook rows can contain missing values (None) and unparsed text. Only the selected observations
are required to be numeric at the scientific boundary. The original strict input routes follow:

One logical contract for three equivalent input routes (paste, manual table, documented CSV template v1):
  {format, columns: [{id, name, unit}], rows: [[finite numbers]], display: {x, y1, y2}}
* Column IDs are stable ("c1".."cN" in source order); names and units are explicit and required (use "1" for a
  dimensionless quantity). No scientific meaning, quantity or unit conversion is inferred.
* Every data cell must be one finite decimal number. Anything else -- empty cells, text, NaN/inf, ragged rows, blank
  lines between rows -- is refused with its row and column. Nothing is repaired, coerced, sorted or dropped.
* The display mapping (X, Y1, optional Y2) is separate from the data; one column per axis, no column twice.
* A save is immutable: the original input bytes (paste text, template file bytes, or the manual table as canonical
  JSON) are stored content-addressed in the existing raw_blobs store, and the parsed dataset is stored with its
  SHA-256. Reopen re-verifies both. Saved datasets live in one additive table; nothing existing is migrated.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import sys
import uuid
from datetime import datetime, timezone

from vitrifit_dma.vendor import kpa_table_import

FORMAT = "vitrifit-numeric-dataset-v1"
TEMPLATE_MAGIC = "#vitrifit-numeric-template"
TEMPLATE_VERSION = "v1"
KINDS = ("paste", "manual", "template")
MAX_COLUMNS = 32
MAX_ROWS = 100_000
MAX_SOURCE_BYTES = 10 * 1024 * 1024
TABLE = "v2_generic_datasets"
_NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
_APPENDED = re.compile(r"(.+?) \[(\d+)–(\d+)\](?: \+ |$)")
_EDGES = re.compile(r"^[\s\ufeff]+|[\s\ufeff]+$")
_REQUEST = re.compile(r"[A-Za-z0-9_-]{8,64}")

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS {TABLE} (
    id TEXT PRIMARY KEY, sample_id TEXT NOT NULL REFERENCES samples(id), title TEXT NOT NULL,
    input_kind TEXT NOT NULL CHECK (input_kind IN ('paste','manual','template')), source_name TEXT,
    source_sha256 TEXT NOT NULL, source_bytes INTEGER NOT NULL, dataset_json TEXT NOT NULL,
    dataset_sha256 TEXT NOT NULL, format TEXT NOT NULL, request_id TEXT NOT NULL UNIQUE,
    payload_sha256 TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS {TABLE}_immutable_u BEFORE UPDATE ON {TABLE}
BEGIN SELECT RAISE(ABORT, 'saved numeric datasets are immutable'); END;
CREATE TRIGGER IF NOT EXISTS {TABLE}_immutable_d BEFORE DELETE ON {TABLE}
BEGIN SELECT RAISE(ABORT, 'saved numeric datasets are immutable'); END;
"""


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


# ---------------------------------------------------------------- parsing (all routes end in _table)
def _cell_number(text, row, col):
    if not isinstance(text, str):
        raise ValueError(f"Row {row}, column {col}: a cell must be text to be read as a number")
    t = text.strip()
    if not _NUMBER.fullmatch(t):
        raise ValueError(f"Row {row}, column {col}: '{text[:40]}' is not a finite decimal number "
                         "(no blanks, text, NaN or infinity; nothing is repaired)")
    value = float(t)
    if not math.isfinite(value):
        raise ValueError(f"Row {row}, column {col}: '{text[:40]}' is outside the finite number range")
    return value


def _table(names, units, cells, first_data_row, quantities=None):
    """names/units: list[str]; cells: list[list[str]] in source order. Returns (columns, rows).

    WB-01: optional `quantities` (one per column, "" = not defined). A defined physical quantity is stored as
    the column's "quantity"; an undefined one is simply absent. Nothing is inferred from names or units."""
    n = len(names)
    if not 2 <= n <= MAX_COLUMNS:
        raise ValueError(f"A dataset needs 2 to {MAX_COLUMNS} columns (found {n})")
    if len(units) != n:
        raise ValueError(f"The unit row has {len(units)} cells; the name row has {n}")
    if quantities is not None and (not isinstance(quantities, list) or len(quantities) != n):
        raise ValueError(f"The quantity row needs exactly {n} cells (empty = not defined)")
    columns = []
    for i, (name, unit) in enumerate(zip(names, units), start=1):
        name = name.strip() if isinstance(name, str) else ""
        unit = unit.strip() if isinstance(unit, str) else ""
        if not name or len(name) > 80:
            raise ValueError(f"Column {i} needs a name (1-80 characters)")
        if not unit or len(unit) > 24:
            raise ValueError(f"Column {i} ('{name}') needs an explicit unit (1-24 characters; use 1 if "
                             "dimensionless)")
        column = {"id": f"c{i}", "name": name, "unit": unit}
        if quantities is not None:
            q = quantities[i - 1]
            if not isinstance(q, str) or len(q.strip()) > 80:
                raise ValueError(f"Column {i} ('{name}'): the physical quantity must be text of at most 80 characters")
            if q.strip():
                column["quantity"] = q.strip()
        columns.append(column)
    if len({c["name"] for c in columns}) != n:
        raise ValueError("Column names must be unique")
    if not cells:
        raise ValueError("No data rows")
    if len(cells) > MAX_ROWS:
        raise ValueError(f"More than {MAX_ROWS} data rows")
    rows = []
    for r, raw in enumerate(cells, start=first_data_row):
        if len(raw) != n:
            raise ValueError(f"Row {r} has {len(raw)} cells; every row needs exactly {n} (no padding or "
                             "truncation is applied)")
        rows.append([_cell_number(v, r, c) for c, v in enumerate(raw, start=1)])
    return columns, rows


def _lines(text):
    lines = text.split("\n")
    lines = [ln[:-1] if ln.endswith("\r") else ln for ln in lines]
    while lines and lines[-1] == "":           # only the final line terminator(s); interior blanks are refused
        lines.pop()
    return lines


def _split(text, delimiter):
    return [r for r in csv.reader(io.StringIO("\n".join(text)), delimiter=delimiter, strict=True)]


def parse_paste(text):
    """Spreadsheet paste: names line, units line, then data; tab-separated (comma if the text has no tab)."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Paste text is required")
    if len(text.encode("utf-8")) > MAX_SOURCE_BYTES:
        raise ValueError("Paste is above the 10 MiB limit")
    lines = _lines(text)
    delimiter = "\t" if "\t" in text else ","
    if len(lines) < 3:
        raise ValueError("Paste needs a names line, a units line and at least one data line")
    for i, ln in enumerate(lines, start=1):
        if ln.strip() == "":
            raise ValueError(f"Line {i} is blank; blank lines inside the table are not skipped")
    table = _split(lines, delimiter)
    columns, rows = _table(table[0], table[1], table[2:], 3)
    return columns, rows, text.encode("utf-8")


def parse_template(data):
    """Documented CSV template v1 (UTF-8, comma): line 1 '#vitrifit-numeric-template,v1', line 2 names,
    line 3 units, then data rows."""
    if not isinstance(data, bytes) or not data:
        raise ValueError("Template file bytes are required")
    if len(data) > MAX_SOURCE_BYTES:
        raise ValueError("Template file is above the 10 MiB limit")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("The template must be UTF-8 text") from None
    lines = _lines(text)
    if not lines:
        raise ValueError("Empty template")
    head = next(csv.reader([lines[0]]))
    if not head or head[0].strip() != TEMPLATE_MAGIC:
        raise ValueError(f"Not a VitriFit numeric template: line 1 must be '{TEMPLATE_MAGIC},{TEMPLATE_VERSION}'")
    if len(head) < 2 or head[1].strip() != TEMPLATE_VERSION or any(c.strip() for c in head[2:]):
        raise ValueError(f"Unsupported template version '{','.join(head[1:]).strip()}'; only "
                         f"{TEMPLATE_VERSION} is supported")
    if len(lines) < 4:
        raise ValueError("The template needs a names line, a units line and at least one data line")
    for i, ln in enumerate(lines, start=1):
        if ln.strip() == "":
            raise ValueError(f"Line {i} is blank; blank lines inside the table are not skipped")
    table = _split(lines[1:], ",")
    columns, rows = _table(table[0], table[1], table[2:], 4)
    return columns, rows, data


def parse_manual(table):
    """Manual table entered cell by cell: {names: [...], units: [...], cells: [[text, ...], ...]} and, from the
    WB-01 workbook, optionally quantities: [...] (one per column, "" = not defined)."""
    if not isinstance(table, dict) or set(table) not in ({"names", "units", "cells"},
                                                         {"names", "units", "cells", "quantities"}):
        raise ValueError("A manual table needs exactly names, units and cells (and optionally quantities)")
    names, units, cells = table["names"], table["units"], table["cells"]
    quantities = table.get("quantities")
    if not all(isinstance(x, list) for x in (names, units, cells)) or not all(isinstance(r, list) for r in cells):
        raise ValueError("Manual names, units and cells must be lists")
    columns, rows = _table(names, units, cells, 1, quantities)
    source = {"names": names, "units": units, "cells": cells}
    if quantities is not None:
        source["quantities"] = quantities
    original = canonical(source).encode("utf-8")
    return columns, rows, original


def parse_input(kind, *, text=None, template=None, manual=None):
    if kind == "paste":
        return parse_paste(text)
    if kind == "template":
        return parse_template(template)
    if kind == "manual":
        return parse_manual(manual)
    raise ValueError("Input kind must be paste, manual or template")


def default_display(columns):
    return {"x": "c1", "y1": "c2", "y2": "c3" if len(columns) > 2 else None}


def validate_display(display, columns):
    ids = [c["id"] for c in columns]
    if not isinstance(display, dict) or set(display) != {"x", "y1", "y2"}:
        raise ValueError("Display mapping needs exactly x, y1 and y2 (y2 may be null)")
    x, y1, y2 = display["x"], display["y1"], display["y2"]
    if x not in ids or y1 not in ids or (y2 is not None and y2 not in ids):
        raise ValueError("Display mapping names an unknown column")
    if len({x, y1} | ({y2} if y2 else set())) != 2 + (y2 is not None):
        raise ValueError("A column can be shown on only one axis")
    return {"x": x, "y1": y1, "y2": y2}


def build_dataset(columns, rows, display=None):
    return {"format": FORMAT, "columns": columns, "rows": rows,
            "display": validate_display(display if display is not None else default_display(columns), columns)}


def _check_workbook(ds, cols):
    """Validate identity and shape without assigning scientific meaning to a table."""
    meta = ds["workbook"]
    if (not isinstance(meta, dict) or set(meta) - {"id", "source", "headers"}
            or not isinstance(meta.get("id"), str) or not re.fullmatch(r"[\w-]{1,64}", meta["id"])):
        raise ValueError("Invalid workbook dataset identity")
    src = meta.get("source")
    if src is not None:
        if (not isinstance(src, dict) or set(src) != {"name", "sheet", "sha256"}
                or not isinstance(src["name"], str) or not 1 <= len(src["name"]) <= 255
                or not src["name"].lower().endswith(SHEET_SUFFIXES) or re.search(r"[/\\\x00-\x1f]", src["name"])
                or not isinstance(src["sha256"], str) or not re.fullmatch("[0-9a-f]{64}", src["sha256"])
                or (src["sheet"] is not None and (not isinstance(src["sheet"], str) or len(src["sheet"]) > 255))):
            raise ValueError("Invalid workbook source identity")
    # Column key -> header cells as imported (name, then unit). Display names may change later, these never do.
    headers = meta.get("headers", {})
    if (not isinstance(headers, dict) or set(headers) - {c["id"] for c in cols if isinstance(c["id"], str)}
            or any(not isinstance(v, list) or not 1 <= len(v) <= 3
                   or any(not isinstance(t, str) or not t.strip() or len(t) > 32767 for t in v) for v in headers.values())):
        raise ValueError("Invalid imported column headers")
    if not 2 <= len(cols) <= MAX_COLUMNS:
        raise ValueError(f"A saved workbook needs 2 to {MAX_COLUMNS} columns")
    for c in cols:
        if (not isinstance(c["id"], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", c["id"])
                or any(not isinstance(c[k], str) or c[k].strip() != c[k] or len(c[k]) > limit
                       for k, limit in (("unit", 24), ("name", 80), ("quantity", 80)) if k in c)):
            raise ValueError("Invalid workbook column identity or metadata")
    if len({c["id"] for c in cols}) != len(cols):
        raise ValueError("Duplicate column identity")


def check_dataset(ds):
    """Full re-validation of a stored or archived dataset object (never trusts its producer)."""
    if (not isinstance(ds, dict) or set(ds) - {"workbook"} != {"format", "columns", "rows", "display"}
            or ds["format"] != FORMAT):
        raise ValueError("Unknown numeric dataset format")
    cols = ds["columns"]
    if not isinstance(cols, list) or not all(isinstance(c, dict) and set(c) in (
            {"id", "name", "unit"}, {"id", "name", "unit", "quantity"}) for c in cols):
        raise ValueError("Malformed dataset columns")
    quantities = [c.get("quantity", "") for c in cols] if any("quantity" in c for c in cols) else None
    if any("quantity" in c and (not isinstance(c["quantity"], str) or not c["quantity"].strip()) for c in cols):
        raise ValueError("Malformed dataset columns")
    workbook = "workbook" in ds
    if workbook:
        _check_workbook(ds, cols)
    else:
        columns, _ = _table([c["name"] for c in cols], [c["unit"] for c in cols], [["0"] * len(cols)], 1, quantities)
        if columns != cols:
            raise ValueError("Dataset column IDs, names or units are not canonical")
    rows = ds["rows"]
    if not isinstance(rows, list) or not rows or len(rows) > MAX_ROWS:
        raise ValueError("Dataset rows are missing or above the limit")
    for r, row in enumerate(rows, start=1):
        if not isinstance(row, list) or len(row) != len(cols):
            raise ValueError(f"Dataset row {r} needs {len(cols)} cells")
        for v in row:
            if workbook and (v is None or isinstance(v, str)):
                continue
            if type(v) not in (int, float) or not -sys.float_info.max <= v <= sys.float_info.max:
                raise ValueError(f"Dataset row {r} contains a non-finite value")
    validate_display(ds["display"], cols)
    return ds


# Only explicit scientific declarations enter this boundary. Display axes never enter it.
_MODULUS = ("MPa", {"Pa": 1e-6, "kPa": 1e-3, "MPa": 1., "GPa": 1000.})
_FRACTION = ("1", {"1": 1., "%": .01})
_UNITS = {
    "time": ("s", {"s": 1., "min": 60., "h": 3600.}),
    "temperature": ("°C", {"°C": 1., "K": 1.}),
    "relaxation modulus": _MODULUS, "storage modulus": _MODULUS, "loss modulus": _MODULUS,
    "shear modulus": _MODULUS, "tensile modulus": _MODULUS,
    "dimensionless": _FRACTION, "normalized modulus": _FRACTION, "strain": _FRACTION,
    "loss factor (tan δ)": _FRACTION, "loss factor": _FRACTION, "tan delta": _FRACTION, "tan δ": _FRACTION,
    "heat flow": ("mW", {"W": 1000., "mW": 1.}),
    "mass-normalized heat flow": ("W/g", {"W/g": 1., "mW/mg": 1., "mW/g": .001, "W/kg": .001}),
    "scan rate": ("K/s", {"K/min": 1/60, "°C/min": 1/60, "K/s": 1., "°C/s": 1.}),
    "sample mass": ("mg", {"mg": 1., "g": 1000., "µg": .001}),
    "mass": ("mg", {"mg": 1., "g": 1000., "µg": .001}),
    "relative mass": ("%", {"%": 1., "1": 100., "fraction": 100.}),
    "mass percentage": ("%", {"%": 1.}),
    "wavenumber": ("cm⁻¹", {"cm⁻¹": 1., "cm^-1": 1., "cm-1": 1., "1/cm": 1., "m⁻¹": .01, "m^-1": .01}),
    "absorbance": ("AU", {"AU": 1., "1": 1.}),
    "transmittance": ("%", {"%": 1., "%T": 1., "fraction": 100., "1": 100.}),
    "arbitrary intensity": ("a.u.", {"a.u.": 1., "1": 1.}),
}
# Spellings of one unit. A column name may use either next to its declared unit.
_SPELLINGS = {"cm^-1": "cm⁻¹", "cm-1": "cm⁻¹", "1/cm": "cm⁻¹", "m^-1": "m⁻¹", "%T": "%"}
# TH-02. A supplied derivative keeps its own mass basis and axis. K and °C are equal as differences.
_DTG_UNITS = {
    f"{num}/{den}": (f"{basis}/{axis}", scale/div)
    for num, basis, scale in (("mg", "mg", 1.), ("g", "mg", 1000.), ("%", "%", 1.))
    for den, axis, div in (("°C", "°C", 1.), ("K", "°C", 1.), ("s", "s", 1.), ("min", "s", 60.))
}
_KNOWN_UNITS = {u for _, units in _UNITS.values() for u in units} | set(_DTG_UNITS)


def conversion(quantity, unit):
    """Source value × factor + offset, in the engine's unit. Unit symbols are case-sensitive."""
    spec = _UNITS.get(quantity.casefold())
    if isinstance(unit, str) and (not spec or unit not in spec[1]):
        unit = re.sub(r"\s*/\s*", "/", unit)  # Instrument exports write "% / °C".
    if quantity.casefold() == "dtg" and unit in _DTG_UNITS:
        spec = (_DTG_UNITS[unit][0], {unit: _DTG_UNITS[unit][1]})
    if not spec or unit not in spec[1]:
        raise ValueError(f"{quantity} is incompatible with unit '{unit or 'not set'}'. Correct the unit in the workbook.")
    return {"quantity": quantity, "from": unit, "to": spec[0], "factor": spec[1][unit],
            "offset": -273.15 if unit == "K" else 0.}


def scientific_column(column, required, *, legacy=False):
    """An old positional mapping can declare a missing quantity. It cannot override a declaration."""
    quantity = column.get("quantity") or (required if legacy else "")
    name = column["name"] or column["id"]
    if quantity.casefold() != required.casefold():
        raise ValueError(f"Column '{name}' requires {required}, found '{quantity or 'not set'}'. "
                         "Correct the quantity or select a different column.")
    if legacy and column["unit"] not in _UNITS[required.casefold()][1]:
        if required == "Time":
            raise ValueError("The time column must be elapsed time in 's', 'min' or 'h'")
        raise ValueError("The modulus column must be absolute relaxation modulus in 'MPa', 'Pa', 'kPa' or 'GPa'")
    # Only flag explicit unit labels. Never derive a unit or quantity from a name.
    label = re.search(r"[\[(]\s*([^()\[\]]+?)\s*[\])]$", name)
    if label and label[1] in _KNOWN_UNITS and \
            _SPELLINGS.get(label[1], label[1]) != _SPELLINGS.get(column["unit"], column["unit"]):
        raise ValueError(f"Column '{name}' conflicts with unit '{column['unit']}'. Correct the name or unit.")
    return {"id": column["id"], "name": name, **conversion(quantity, column["unit"])}


def convert_value(value, rule, where):
    if type(value) not in (float, int) or not -sys.float_info.max <= value <= sys.float_info.max:
        raise ValueError(f"{where} needs a finite number. Correct the cell or explicitly narrow the selected rows.")
    result = value * rule["factor"] + rule["offset"]
    if not math.isfinite(result) or (value and not result and not rule["offset"]):
        raise ValueError(f"{where} cannot be represented in {rule['to']}")
    return result


def dataset_csv(ds) -> str:
    """Keep the original numeric-only template. Workbook JSON also preserves quantities and gaps."""
    if "workbook" in ds and (any(not c["name"] or not c["unit"] for c in ds["columns"])
                             or len({c["name"] for c in ds["columns"]}) != len(ds["columns"])
                             or any(type(v) not in (int, float) for r in ds["rows"] for v in r)):
        raise ValueError("Use JSON for incomplete datasets. CSV v1 requires named, unit-labelled numeric columns.")
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow([TEMPLATE_MAGIC, TEMPLATE_VERSION])
    w.writerow([c["name"] for c in ds["columns"]])
    w.writerow([c["unit"] for c in ds["columns"]])
    for row in ds["rows"]:
        w.writerow([repr(float(v)) for v in row])
    return out.getvalue()


# ---------------------------------------------------------------- storage (additive table, existing blob store)
def ensure_schema(store):
    with store._db() as db:
        db.executescript(SCHEMA)


def _write_blob(store, data: bytes) -> str:
    digest = _sha(data)
    target = store.blobs / digest
    if target.exists():
        if _sha(target.read_bytes()) != digest:
            raise IOError("Existing content-addressed raw blob is corrupt")
        return digest
    temp = store.blobs / f".{digest}.{uuid.uuid4().hex}.tmp"
    try:
        temp.write_bytes(data)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)
    return digest


def save_dataset(store, sample_id, *, request_id, title, kind, source_name=None, display=None, text=None,
                 template=None, manual=None, dataset=None, upload=None, source_dataset_id=None):
    if not isinstance(request_id, str) or not _REQUEST.fullmatch(request_id):
        raise ValueError("A save request ID (8-64 characters [A-Za-z0-9_-]) is required")
    if not isinstance(title, str) or not title.strip() or len(title) > 200:
        raise ValueError("A title (1-200 characters) is required")
    if kind == "template":
        if not isinstance(source_name, str) or not source_name.strip() or len(source_name) > 255:
            raise ValueError("The template file name is required")
    elif source_name is not None:
        raise ValueError("Only a template file has a source file name")
    if kind == "workbook":
        ds = check_dataset(dataset)
        if "workbook" not in ds:
            raise ValueError("A workbook dataset identity is required")
        src = ds["workbook"].get("source")
        if src:
            if source_dataset_id is not None:
                original, prior = get_source(store, source_dataset_id)
                before = dict(prior["dataset"].get("workbook") or {})
                if "headers" in before:    # a deleted column takes its header with it
                    keys = {c["id"] for c in ds["columns"]}
                    before["headers"] = {k: v for k, v in before["headers"].items() if k in keys}
                if upload is not None or before != ds["workbook"]:
                    raise ValueError("The source does not match the previous workbook revision")
            else:
                original = upload
            if not original or len(original) > MAX_SOURCE_BYTES or _sha(original) != src["sha256"]:
                raise ValueError("Original workbook file is missing or its SHA-256 does not match")
            source_name = src["name"]
            _check_source_headers(src, original, ds["workbook"].get("headers"))
        else:
            if upload is not None or source_dataset_id is not None:
                raise ValueError("Missing workbook file identity")
            original = canonical(ds).encode()
        # A workbook is the editable manual table in the existing SQL contract. Its source
        # identity lives in the hashed JSON, including for previously created libraries.
        kind = "manual"
    else:
        columns, rows, original = parse_input(kind, text=text, template=template, manual=manual)
        ds = build_dataset(columns, rows, display)
    ds_json = canonical(ds)
    payload = _sha(canonical({"sample_id": sample_id, "title": title.strip(), "kind": kind,
                              "source_name": source_name, "source_sha256": _sha(original),
                              "dataset_sha256": _sha(ds_json.encode("utf-8"))}).encode("utf-8"))
    ensure_schema(store)
    with store._db() as db:
        store._require(db, "samples", sample_id)
        prior = db.execute(f"SELECT * FROM {TABLE} WHERE request_id=?", (request_id,)).fetchone()
    if prior is not None:
        if prior["payload_sha256"] != payload:
            raise KeyConflict("This request ID was already used for a different save")
        return get_dataset(store, prior["id"])
    digest = _write_blob(store, original)
    key = uuid.uuid4().hex
    with store._db() as db:
        db.execute("BEGIN IMMEDIATE")
        prior = db.execute(f"SELECT * FROM {TABLE} WHERE request_id=?", (request_id,)).fetchone()
        if prior is None:
            db.execute(f"INSERT INTO {TABLE} VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (key, sample_id, title.strip(), kind, source_name, digest, len(original), ds_json,
                        _sha(ds_json.encode("utf-8")), FORMAT, request_id, payload,
                        datetime.now(timezone.utc).isoformat()))
    if prior is not None:
        if prior["payload_sha256"] != payload:
            raise KeyConflict("This request ID was already used for a different save")
        key = prior["id"]
    return get_dataset(store, key)


def source_grid(source, data):
    """The cells an import step read, including sheets appended as "Name [1–10] + Next [11–20]"."""
    try:
        return read_sheet(source["name"], data, source["sheet"])["cells"]
    except ValueError:
        parts = list(_APPENDED.finditer(source["sheet"] or ""))
        if not parts or "".join(p[0] for p in parts) != source["sheet"]:
            raise
        grids = [read_sheet(source["name"], data, p[1])["cells"] for p in parts]
        return grids[0] + [row for p, g in zip(parts[1:], grids[1:]) for row in g[len(g)-(int(p[3])-int(p[2])+1):]]


def _check_source_headers(source, data, headers):
    """Recorded headers must be written in one column of the original file, so they cannot be renamed on the way."""
    if not headers:
        return
    columns = [{_EDGES.sub("", c) for c in column} for column in zip(*source_grid(source, data))]
    for cells in headers.values():
        if not any({_EDGES.sub("", c) for c in cells} <= column for column in columns):
            raise ValueError(f"The imported header {' / '.join(cells)[:80]} is not in the original file. Import the file again.")


class KeyConflict(Exception):
    """Same request ID, different payload (HTTP 409)."""


def _meta(row):
    return {"id": row["id"], "sample_id": row["sample_id"], "title": row["title"], "input_kind": row["input_kind"],
            "source_name": row["source_name"], "source_sha256": row["source_sha256"],
            "source_bytes": row["source_bytes"], "dataset_sha256": row["dataset_sha256"], "format": row["format"],
            "created_at": row["created_at"]}


def list_datasets(store, sample_id):
    ensure_schema(store)
    with store._db() as db:
        store._require(db, "samples", sample_id)
        return [_meta(r) for r in db.execute(f"SELECT * FROM {TABLE} WHERE sample_id=? ORDER BY created_at, id",
                                             (sample_id,))]


def get_dataset(store, dataset_id):
    """THE read path: dataset digest, full contract re-validation and the original source blob digest."""
    ensure_schema(store)
    with store._db() as db:
        row = db.execute(f"SELECT * FROM {TABLE} WHERE id=?", (dataset_id,)).fetchone()
    if row is None:
        raise KeyError(f"{TABLE}: no record {dataset_id}")
    if _sha(row["dataset_json"].encode("utf-8")) != row["dataset_sha256"]:
        raise IOError("Saved dataset failed its integrity check")
    blob = store.blobs / row["source_sha256"]
    if not blob.is_file() or _sha(blob.read_bytes()) != row["source_sha256"]:
        raise IOError("The original input of this dataset is missing or corrupt")
    ds = check_dataset(json.loads(row["dataset_json"]))
    source = ds.get("workbook", {}).get("source")
    if source and (source["sha256"] != row["source_sha256"] or source["name"] != row["source_name"]):
        raise IOError("Saved workbook source does not match its dataset")
    return {**_meta(row), "dataset": ds}


def get_source(store, dataset_id):
    rec = get_dataset(store, dataset_id)
    return (store.blobs / rec["source_sha256"]).read_bytes(), rec


# ---------------------------------------------------------------- backup closure (called by backup_verify)
def verify_archived(db, blobs):
    """Archived catalog rows: dataset digest + contract, source blob present with its recorded size."""
    db.row_factory = None
    cols = [r[1] for r in db.execute(f"PRAGMA table_info({TABLE})")]
    count = 0
    for values in db.execute(f"SELECT * FROM {TABLE}"):
        row = dict(zip(cols, values))
        if row["format"] != FORMAT or row["input_kind"] not in KINDS:
            raise ValueError("Archived numeric dataset has an unknown format or input kind")
        if _sha(row["dataset_json"].encode("utf-8")) != row["dataset_sha256"]:
            raise ValueError("Archived numeric dataset failed its digest check")
        dataset = check_dataset(json.loads(row["dataset_json"]))
        src = dataset.get("workbook", {}).get("source")
        if src and (src["sha256"] != row["source_sha256"] or src["name"] != row["source_name"]):
            raise ValueError("Archived workbook source does not match the dataset")
        if row["source_sha256"] not in blobs or len(blobs[row["source_sha256"]]) != row["source_bytes"]:
            raise ValueError("Archived numeric dataset lost its original input")
        count += 1
    return count


# ---------------------------------------------------------------- WB-01: workbook file reading (no interpretation)
SHEET_SUFFIXES = (".csv", ".tsv", ".txt", ".xlsx", ".xls")
MAX_SHEET_COLUMNS = 256


def _cell_text(value) -> str:
    """Spreadsheet cell -> the text a researcher sees. Numbers keep full precision; nothing else is converted."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value.is_integer() and abs(value) < 1e15:
            return str(int(value))
        return repr(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _trim_grid(grid):
    grid = [list(r) for r in grid]
    while grid and not any(c.strip() for c in grid[-1]):
        grid.pop()
    width = max((max((i + 1 for i, c in enumerate(r) if c.strip()), default=0) for r in grid), default=0)
    if width > MAX_SHEET_COLUMNS:
        raise ValueError(f"The sheet has {width} columns; the workbook reads at most {MAX_SHEET_COLUMNS}")
    if len(grid) > MAX_ROWS + 20:
        raise ValueError(f"The sheet has more than {MAX_ROWS} rows")
    return [(r + [""] * width)[:width] for r in grid]


def _decode_text(data: bytes):
    """UTF-8 (with or without BOM) first; Excel's Windows CSV export (Windows-1252) is reported, never hidden."""
    from .text_encoding import decode_instrument_text
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return decode_instrument_text(data, "utf-16"), "UTF-16"
    try:
        return decode_instrument_text(data, "utf-8-sig"), "UTF-8"
    except ValueError:
        return decode_instrument_text(data, "windows-1252"), "Windows-1252 (the file is not UTF-8)"


_PLAIN_NUMBER = re.compile(r"[+-]?(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:[eE][+-]?\d+)?")


def _number_row(line, delimiter):
    fields = [f.strip() for f in line.split(delimiter)]
    return len(fields) > 1 and sum(bool(f) for f in fields) > 1 and all(not f or _PLAIN_NUMBER.fullmatch(f) for f in fields)


def _number_rows(lines, delimiter):
    """Three rows of whole numbers around a delimiter show that a comma beside it is a decimal mark."""
    return sum(_number_row(line, delimiter) for line in lines[:200]) >= 3


def read_sheet(filename: str, data: bytes, sheet: str | None = None) -> dict:
    """Read a CSV/TSV/TXT or XLSX/XLS file into a rectangular grid of cell text for the workbook.

    No header, unit, quantity or vendor format is recognised here: the researcher chooses which rows hold
    names and units in the workbook import step. Returns {sheets, sheet, cells, notes}."""
    import os
    if not isinstance(filename, str) or not filename:
        raise ValueError("A file name is required")
    if not isinstance(data, bytes) or not data:
        raise ValueError("The file is empty")
    if len(data) > MAX_SOURCE_BYTES:
        raise ValueError("The file is above the 10 MiB limit")
    suffix = os.path.splitext(filename)[1].lower()
    notes = []
    if suffix in (".csv", ".tsv", ".txt"):
        if sheet:
            raise ValueError("A text file has no sheets")
        text, encoding = _decode_text(data)
        if encoding != "UTF-8":
            notes.append(f"Read as {encoding}.")
        lines = _lines(text.lstrip("\ufeff"))
        head = "\n".join(lines[:20])
        delimiter = "\t" if suffix == ".tsv" or "\t" in head else ";" if head.count(";") > head.count(",") or _number_rows(lines, ";") else ","
        if delimiter == "," and _number_rows(lines, None):
            notes.append("Columns separated by spaces.")
            return {"sheets": [], "sheet": None, "notes": notes, "cells": _trim_grid(
                [line.split() if _number_row(line, None) else re.split(r"\s{2,}", line.strip()) for line in lines])}
        if delimiter != ",":
            notes.append("Columns separated by " + ("tabs." if delimiter == "\t" else "semicolons."))
        table = "\n".join(lines)
        try:
            # WB-IMPORT-01 preserves rectangular fields as text. The workbook
            # also accepts ragged instrument headers and permissive CSV quoting.
            grid = kpa_table_import.read_table(table, delimiter=delimiter, header_rows=0)["rows"]
        except (kpa_table_import.ValidationError, csv.Error):
            try:
                grid = list(csv.reader(io.StringIO(table), delimiter=delimiter))
            except csv.Error as exc:
                raise ValueError(f"The text file could not be read as a table: {exc}") from None
        return {"sheets": [], "sheet": None, "cells": _trim_grid(grid), "notes": notes}
    if suffix == ".xlsx":
        from openpyxl import load_workbook
        try:
            book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception:
            raise ValueError("This .xlsx file could not be opened. Re-save it from Excel as .xlsx or CSV.") from None
        try:
            names = [ws.title for ws in book.worksheets]
            if not names:
                raise ValueError("This workbook has no data sheets")
            chosen = sheet or names[0]
            if chosen not in names:
                raise ValueError(f"The workbook has no sheet named '{chosen}'")
            grid = []
            for row in book[chosen].iter_rows(values_only=True):
                if any(v is not None and str(v).strip() for v in row[MAX_SHEET_COLUMNS:]):
                    raise ValueError(f"The workbook reads at most {MAX_SHEET_COLUMNS} columns")
                grid.append([_cell_text(v) for v in row[:MAX_SHEET_COLUMNS]])
                if len(grid) > MAX_ROWS + 20:
                    break
        finally:
            book.close()
        return {"sheets": names, "sheet": chosen, "cells": _trim_grid(grid), "notes": notes}
    if suffix == ".xls":
        import xlrd
        try:
            book = xlrd.open_workbook(file_contents=data)
        except Exception:
            raise ValueError("This .xls file could not be opened. Re-save it from Excel as .xlsx or CSV.") from None
        names = book.sheet_names()
        chosen = sheet or names[0]
        if chosen not in names:
            raise ValueError(f"The workbook has no sheet named '{chosen}'")
        ws = book.sheet_by_name(chosen)
        grid = [[_cell_text(ws.cell_value(r, c)) for c in range(min(ws.ncols, MAX_SHEET_COLUMNS + 1))]
                for r in range(min(ws.nrows, MAX_ROWS + 21))]
        return {"sheets": names, "sheet": chosen, "cells": _trim_grid(grid), "notes": notes}
    raise ValueError("Open a CSV, TSV, TXT, XLSX or XLS file")
