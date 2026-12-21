"""Import DMA exports (CSV/TXT/XLSX) through the Library WB-IMPORT-01 tool.

Guesses (encoding, delimiter, decimal separator, where data starts, which column is
what) are *suggestions* shown to the user; the import itself only uses the options
the user confirmed. The SHA-256 of the original file bytes is recorded.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re

from .engine import DMAError, build_trace
from .vendor.kpa_table_import import csv_snapshot, xlsx_snapshot

ENCODINGS = ("utf-8", "utf-8-sig", "utf-16", "cp1252")
DELIMITERS = {",": "comma", ";": "semicolon", "\t": "tab"}
ROLES = ("temperature", "storage", "loss", "tan_delta", "time")
ROLE_QUANTITY = {"temperature": "temperature", "storage": "storage modulus", "loss": "loss modulus",
                 "tan_delta": "loss factor", "time": "time"}
PREVIEW_LINES = 60
_NUM = re.compile(r"^\s*[+-−]?(\d+([.,]\d*)?|[.,]\d+)([eE][+-]?\d+)?\s*$")


def is_xlsx(raw: bytes) -> bool:
    return raw[:2] == b"PK"


def guess_encoding(raw: bytes) -> str:
    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "utf-16"
    try:
        raw.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        return "cp1252"


def _decode(raw, encoding):
    if encoding not in ENCODINGS:
        raise DMAError("Encoding must be one of " + ", ".join(ENCODINGS))
    try:
        return raw.decode(encoding).lstrip("\ufeff")
    except UnicodeDecodeError as exc:
        raise DMAError(f"File is not valid {encoding}: {exc}") from exc


def _guess_layout(lines):
    best = (",", 0)
    tail = [ln for ln in lines[-20:] if ln.strip()]
    for d in DELIMITERS:
        rows = [next(csv.reader([ln], delimiter=d)) for ln in tail]
        counts = [len(r) for r in rows]
        # A delimiter qualifies only if the data lines split into equal, all-numeric fields
        # (a decimal comma must not be taken for a field separator).
        numeric = all(_NUM.match(c) for r in rows for c in r if c.strip())
        if counts and min(counts) > 1 and min(counts) == max(counts) and numeric and counts[0] > best[1]:
            best = (d, counts[0])
    delim = best[0]
    numeric_start = None
    for i, ln in enumerate(lines):
        cells = next(csv.reader([ln], delimiter=delim)) if ln.strip() else []
        if len(cells) == best[1] and cells and all(_NUM.match(c) for c in cells if c.strip()) and any(
                c.strip() for c in cells):
            numeric_start = i
            break
    sample = " ".join(lines[numeric_start:numeric_start + 20]) if numeric_start is not None else ""
    if delim == ",":
        decimal = "."
    else:
        decimal = "," if re.search(r"\d,\d", sample) and not re.search(r"\d\.\d", sample) else "."
    header_rows = 0
    skip = 0
    if numeric_start is not None:
        header_rows = 1 if numeric_start >= 1 else 0
        # Two header lines are common (name line + unit line).
        if numeric_start >= 2:
            prev = next(csv.reader([lines[numeric_start - 1]], delimiter=delim))
            prev2 = next(csv.reader([lines[numeric_start - 2]], delimiter=delim))
            if len(prev) == len(prev2) == best[1]:
                header_rows = 2
        skip = max(numeric_start - header_rows, 0)
    return {"delimiter": delim, "decimal": decimal, "skip_lines": skip, "header_rows": header_rows,
            "columns": best[1]}


def _headers(lines, delim, skip, header_rows, ncols):
    rows = [next(csv.reader([ln], delimiter=delim)) for ln in lines[skip:skip + header_rows]]
    return [" ".join(r[i].strip() for r in rows if i < len(r) and r[i].strip()) or f"Column {i + 1}"
            for i in range(ncols)]


def guess_mapping(headers):
    """Suggest a role and unit per column from header text. Suggestion only."""
    out = {}
    for i, h in enumerate(headers):
        s = h.lower().replace("’", "'").replace("′", "'").replace("″", "''")
        role = None
        if "tan" in s:
            role = "tan_delta"
        elif "temp" in s or re.search(r"\bt\s*\(", s) or "°c" in s:
            role = "temperature"
        elif "time" in s or re.search(r"\(min\)|\(s\)", s):
            role = "time"
        elif "loss" in s or "e''" in s or "e\"" in s:
            role = "loss"
        elif "storage" in s or re.search(r"\be'", s):
            role = "storage"
        if role and role not in out:
            unit = None
            for u in ("GPa", "MPa", "kPa", "Pa"):
                if re.search(r"\b" + u.lower() + r"\b", s):
                    unit = u
                    break
            if role == "temperature":
                unit = "K" if re.search(r"\(k\)|\bkelvin\b", s) else "°C"
            if role == "time":
                unit = "min" if "min" in s else ("h" if re.search(r"\(h\)", s) else "s")
            out[role] = {"index": i, "unit": unit}
    return out


TENSILE_ROLES = ("stress", "strain", "force", "displacement", "length", "time")
TENSILE_QUANTITY = {"stress": "stress", "strain": "strain", "force": "force", "displacement": "displacement",
                    "length": "length", "time": "time"}


def guess_tensile_mapping(headers):
    """Suggest tensile column roles and units from header text. Suggestion only."""
    out = {}
    for i, h in enumerate(headers):
        s = h.lower()
        role = unit = None
        if "stress" in s or "σ" in s or "spannung" in s:
            role = "stress"
            unit = next((u for u in ("GPa", "MPa", "kPa", "Pa") if re.search(r"\b" + u.lower() + r"\b", s)), None)
            if unit is None and "n/mm" in s:
                unit = "MPa"
        elif ("strain" in s or "ε" in s or "dehnung" in s or "elongation" in s) and not re.search(r"\((mm|µm|um|m)\)", s):
            role = "strain"
            unit = "%" if "%" in s else ("mm/mm" if "mm/mm" in s else None)
        elif "force" in s or "load" in s or "kraft" in s:
            role = "force"
            unit = "kN" if "kn" in s else ("mN" if "mn" in s else "N")
        elif any(w in s for w in ("displacement", "extension", "elongation", "position", "deformation", "weg")):
            role = "displacement"
            unit = "µm" if ("µm" in s or "um)" in s) else "mm"
        elif "length" in s or "länge" in s:
            role = "length"
            unit = "µm" if ("µm" in s or "um)" in s) else ("m" if "(m)" in s else "mm")
        elif "time" in s or re.search(r"\(s\)|\(min\)", s):
            role = "time"
            unit = "min" if "min" in s else ("h" if re.search(r"\(h\)", s) else "s")
        if role and role not in out:
            out[role] = {"index": i, "unit": unit}
    return out


def preview(raw: bytes, filename: str = "", *, encoding=None, sheet=None):
    """First lines and suggested options. Nothing is imported."""
    sha = hashlib.sha256(raw).hexdigest()
    if is_xlsx(raw):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=False)
        try:
            names = wb.sheetnames
            ws = wb[sheet or names[0]]
            rows = []
            for r in ws.iter_rows(min_row=1, max_row=PREVIEW_LINES, values_only=True):
                rows.append(["" if v is None else str(v) for v in r])
            max_row, max_col = ws.max_row, ws.max_column
        finally:
            wb.close()
        start = next((i for i, r in enumerate(rows)
                      if r and all(_NUM.match(c) for c in r if c) and any(rows[i])), None)
        header_rows = 1 if start else 0
        if start and start >= 2 and all(rows[start - 2]) and len(rows[start - 2]) == len(rows[start - 1]):
            header_rows = 2
        skip = max((start or 0) - header_rows, 0)
        headers = [" ".join(str(rows[skip + k][i]).strip() for k in range(header_rows)
                            if i < len(rows[skip + k]) and str(rows[skip + k][i]).strip()) or f"Column {i + 1}"
                   for i in range(max_col)]
        return {"kind": "xlsx", "filename": filename, "sha256": sha, "sheets": names, "sheet": sheet or names[0],
                "rows": rows, "suggested": {"skip_lines": skip, "header_rows": header_rows, "decimal": ".",
                                            "max_row": max_row, "max_col": max_col},
                "headers": headers, "suggested_mapping": guess_mapping(headers),
                "suggested_tensile_mapping": guess_tensile_mapping(headers)}
    enc = encoding or guess_encoding(raw)
    text = _decode(raw, enc)
    lines = text.splitlines()
    layout = _guess_layout(lines[:400])
    headers = _headers(lines, layout["delimiter"], layout["skip_lines"], layout["header_rows"], layout["columns"])
    return {"kind": "text", "filename": filename, "sha256": sha, "encoding": enc,
            "lines": lines[:PREVIEW_LINES], "line_count": len(lines), "suggested": layout,
            "headers": headers, "suggested_mapping": guess_mapping(headers),
                "suggested_tensile_mapping": guess_tensile_mapping(headers)}


# Only explicit declarations are authoritative; don't infer units from quantity labels.
_DECLARED_UNITS = {
    "Pa": "Pa", "kPa": "kPa", "MPa": "MPa", "GPa": "GPa", "mPa": "mPa",
    "N/mm²": "MPa", "N/mm2": "MPa", "N": "N", "kN": "kN", "mN": "mN",
    "mm": "mm", "m": "m", "µm": "µm", "μm": "µm", "um": "µm",
    "%": "%", "pct": "%", "mm/mm": "1", "fraction": "1", "-": "1", "1": "1",
    "s": "s", "min": "min", "h": "h", "°C": "°C", "C": "°C", "K": "K",
}


def _verify_declared_units(headers, spec):
    tokens = sorted(_DECLARED_UNITS, key=len, reverse=True)
    suffix = "|".join(re.escape(t) for t in tokens)
    for col in spec:
        header = headers[col["index"]].strip()
        explicit = re.findall(r"[(\[]\s*([^()\[\]]+)\s*[)\]]", header)
        # A separate units header becomes a space-separated suffix in the importer.
        match = re.search(r"(?:_|\s)("+suffix+r")$", header)
        if match:
            explicit.append(match.group(1))
        if header in _DECLARED_UNITS:
            explicit.append(header)
        found = {_DECLARED_UNITS[t.strip()] for t in explicit if t.strip() in _DECLARED_UNITS}
        chosen = _DECLARED_UNITS.get(col["unit"], col["unit"])
        if found and found != {chosen}:
            raise DMAError(f"Column {header!r} declares {', '.join(sorted(found))}; chosen unit is {chosen}")


def _snapshot(raw, sample_id, spec, options):
    """Read the mapped columns with the Library importer; returns ({id: values}, row_ids, record)."""
    skip = int(options.get("skip_lines", 0))
    header_rows = int(options.get("header_rows", 1))
    # The Library importer accepts [A-Za-z0-9_.-] dataset IDs; the display name is kept separately.
    dataset_id = re.sub(r"[^A-Za-z0-9_.-]", "_", sample_id)[:120] or "sample"
    try:
        if is_xlsx(raw):
            from openpyxl import load_workbook
            wb = load_workbook(io.BytesIO(raw), read_only=True)
            try:
                sheet = options.get("sheet") or wb.sheetnames[0]
                ws = wb[sheet]
                max_row, max_col = ws.max_row, ws.max_column
            finally:
                wb.close()
            last = int(options.get("last_row") or max_row)
            book, record = xlsx_snapshot(raw, dataset_id, sheet=sheet, bounds=(skip + 1, last, 1, max_col),
                                         header_rows=header_rows, decimal=".", mapping=spec)
            row_ids = [r.replace("row-", "sheet-row-") for r in book["row_ids"]]
        else:
            enc = options["encoding"]
            lines = _decode(raw, enc).splitlines()
            body = lines[skip:]
            while body and not body[-1].strip():
                body.pop()
            if any(len(row) == 0 for row in csv.reader(body, delimiter=options["delimiter"])):
                raise DMAError("Blank records within the selected data block; confirm the correct import bounds")
            reader = csv.reader(body, delimiter=options["delimiter"])
            for i, _ in enumerate(reader, 1):
                if reader.line_num != i:
                    raise DMAError("Multiline CSV records cannot be assigned physical line IDs")
            sliced = ("\n".join(body) + "\n").encode("utf-8")
            book, record = csv_snapshot(sliced, dataset_id, encoding="utf-8", delimiter=options["delimiter"],
                                        header_rows=header_rows, decimal=options["decimal"], mapping=spec)
            # record-N counts logical records of the sliced text; map back to original file lines.
            row_ids = [f"line-{int(r.split('-')[1]) + skip}" for r in book["row_ids"]]
    except ValueError as exc:
        raise DMAError(f"Import refused: {exc}") from exc
    _verify_declared_units(record["headers"], spec)
    return {c["id"]: c["values"] for c in book["columns"]}, row_ids, record


def import_trace(raw: bytes, *, filename, sample_id, label, mapping, units, options, tan_delta_source="computed"):
    """Import one DMA ramp using only confirmed options.

    mapping: {role: column_index}; units: {'temperature': '°C'|'K', 'modulus': 'MPa', 'time': 's'}
    options (text): encoding, delimiter, decimal, skip_lines, header_rows
    options (xlsx): sheet, skip_lines, header_rows, last_row (optional)
    """
    if not isinstance(mapping, dict) or not {"temperature", "storage"} <= set(mapping):
        raise DMAError("Map at least the temperature and E′ columns")
    if not ({"loss", "tan_delta"} & set(mapping)):
        raise DMAError("Map an E″ or a tan δ column")
    if set(mapping) - set(ROLES):
        raise DMAError("Unknown column role")
    idx = list(mapping.values())
    if len(set(idx)) != len(idx):
        raise DMAError("Each column can have only one role")
    unit_of = {"temperature": units.get("temperature", "°C"), "storage": units.get("modulus"),
               "loss": units.get("modulus"), "tan_delta": "1", "time": units.get("time", "s")}
    spec = [{"index": int(mapping[r]), "id": r, "label": r, "quantity": ROLE_QUANTITY[r], "unit": str(unit_of[r])}
            for r in ROLES if r in mapping]
    cols, row_ids, record = _snapshot(raw, sample_id, spec, options)
    original_sha = hashlib.sha256(raw).hexdigest()
    source = {"filename": filename, "original_sha256": original_sha, "options": dict(options),
              "mapping": {k: int(v) for k, v in mapping.items()}, "units": dict(units),
              "import_record_sha256": record["import_sha256"], "library_tool": "WB-IMPORT-01"}
    return build_trace(sample_id=sample_id, label=label, row_ids=row_ids, temperature=cols["temperature"],
                       storage=cols["storage"], loss=cols.get("loss"), tan_delta=cols.get("tan_delta"),
                       time=cols.get("time"), temperature_unit=unit_of["temperature"],
                       modulus_unit=units.get("modulus"), time_unit=unit_of["time"],
                       tan_delta_source=tan_delta_source, source=source)


def import_tensile(raw: bytes, *, filename, sample_id, label, mapping, units, options, geometry, sources=None,
                   measures=None):
    """Import one tensile test using only confirmed options.

    mapping: {role: column_index} with roles stress, strain, force, displacement, length, time (map all you have).
    units: {'stress': 'MPa', 'strain': '%', 'force': 'N', 'displacement': 'mm', 'length': 'mm', 'time': 's'}
    geometry: {'width_mm', 'thickness_mm', 'gauge_length_mm'} as measured for this specimen.
    sources: {'stress': 'force'|'stress', 'strain': 'length'|'displacement'|'strain'} (None: stress and strain
             columns when mapped). measures: {'strain': 'engineering'|'true', 'stress': 'engineering'|'true'}.
    """
    from . import tensile
    if not isinstance(mapping, dict) or set(mapping) - set(TENSILE_ROLES):
        raise DMAError("Unknown column role")
    if not ({"stress", "force"} & set(mapping)) or not ({"strain", "displacement", "length"} & set(mapping)):
        raise DMAError("Map a stress or force column and a strain, length or displacement column")
    sources, measures = dict(sources or {}), dict(measures or {})
    idx = list(mapping.values())
    if len(set(idx)) != len(idx):
        raise DMAError("Each column can have only one role")
    unit_of = {"stress": units.get("stress", "MPa"), "strain": units.get("strain", "%"),
               "force": units.get("force", "N"), "displacement": units.get("displacement", "mm"),
               "length": units.get("length", "mm"), "time": units.get("time", "s")}
    spec = [{"index": int(mapping[r]), "id": r, "label": r, "quantity": TENSILE_QUANTITY[r],
             "unit": "1" if unit_of[r] == "mm/mm" else str(unit_of[r])} for r in TENSILE_ROLES if r in mapping]
    cols, row_ids, record = _snapshot(raw, sample_id, spec, options)
    source = {"filename": filename, "original_sha256": hashlib.sha256(raw).hexdigest(), "options": dict(options),
              "mapping": {k: int(v) for k, v in mapping.items()}, "units": dict(units), "geometry": dict(geometry or {}),
              "sources": sources, "import_record_sha256": record["import_sha256"], "library_tool": "WB-IMPORT-01"}
    return tensile.build_trace(sample_id=sample_id, label=label, row_ids=row_ids, stress=cols.get("stress"),
                               strain=cols.get("strain"), force=cols.get("force"),
                               displacement=cols.get("displacement"), length=cols.get("length"), time=cols.get("time"),
                               stress_unit=unit_of["stress"], strain_unit=unit_of["strain"],
                               force_unit=unit_of["force"], displacement_unit=unit_of["displacement"],
                               length_unit=unit_of["length"], time_unit=unit_of["time"], geometry=geometry,
                               stress_source=sources.get("stress"), strain_source=sources.get("strain"),
                               strain_measure=measures.get("strain", "engineering"),
                               stress_measure=measures.get("stress", "engineering"), source=source)
