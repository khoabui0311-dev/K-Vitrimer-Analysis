"""Files that hold spectra. Everything the shared reader takes, and what only the FTIR viewer of 2.1 took: the suffixes of
instrument exports, long spectra, and the session files that the viewer saved (one source with one sheet per spectrum).
"""
from __future__ import annotations

import base64
import binascii
import csv
import hashlib
import json
import re
from functools import lru_cache
from io import BytesIO
from pathlib import PurePath
from types import SimpleNamespace

from vitrifit2 import numeric_dataset as nd
from vitrifit2.ftir_import_probe import MAX_DATA_ROWS, MAX_RAW_BYTES
from vitrifit2.ftir_workspace import read_source
from vitrifit3 import common

TEXT = (".csv", ".txt", ".tsv", ".dpt", ".dat", ".prn", ".asc")
SESSION, MAX_SESSION, MAX_SPECTRA = "vitrifit-ftir-session-v1", 45 * 1024 * 1024, 8
_HEAD = 20_000  # lines that decide how the columns are separated
_SIGNALS = {"absorbance": ("Absorbance", "AU"), "transmittance_percent": ("Transmittance", "%"), "transmittance_fraction": ("Transmittance", "fraction")}
_AXES = {"cm-1": ("Wavenumber", "cm⁻¹"), "um": ("Wavelength", "µm")}


def _text_sheet(name: str, data: bytes) -> dict:
    """The rules of the 2.1 reader, without its limits of 10 MiB and 100,000 rows."""
    if len(data) > MAX_RAW_BYTES:
        raise ValueError(f"The file is above the {MAX_RAW_BYTES // 2**20} MiB limit")
    suffix = ".tsv" if name.lower().endswith(".tsv") else ".txt"
    text, _ = nd._decode_text(data)
    lines = nd._lines(text.lstrip("\ufeff"))
    if any(re.match(r"\s*##(XYDATA|XYPOINTS|PEAK TABLE)\s*=", line, re.I) for line in lines[:1000]):
        raise ValueError("This is a JCAMP-DX file, which can hold packed values. Export the spectrum as a plain table of points.")
    if len(data) <= nd.MAX_SOURCE_BYTES and len(lines) <= nd.MAX_ROWS:
        return nd.read_sheet("spectrum" + suffix, data)
    if len(lines) > MAX_DATA_ROWS + 1000:
        raise ValueError(f"The file has more than {MAX_DATA_ROWS:,} rows")
    head = nd.read_sheet("spectrum" + suffix, "\n".join(lines[:_HEAD]).encode())
    notes = " ".join(head["notes"])
    if "spaces" in notes:
        rest = [line.split() for line in lines[_HEAD:]]
    else:
        rest = [next(csv.reader([line], delimiter="\t" if "tabs" in notes else ";" if "semicolons" in notes else ","), []) for line in lines[_HEAD:]]
    # The reader drops empty rows at the end of what it was given. Here they lie in the middle, and rows keep their file number.
    cells = head["cells"] + [[]] * (min(_HEAD, len(lines)) - len(head["cells"])) + rest
    while cells and not any(c.strip() for c in cells[-1]):
        cells.pop()
    width = max(map(len, cells), default=0)
    if width > nd.MAX_SHEET_COLUMNS:
        raise ValueError(f"The file has {width} columns. The limit is {nd.MAX_SHEET_COLUMNS}.")
    return {**head, "cells": [r + [""] * (width - len(r)) for r in cells]}


def _session(data: bytes) -> list[dict]:
    """The spectra of a session file, each parsed with the settings stored beside it and checked against both digests."""
    damaged = ValueError("This FTIR session file is damaged or was edited. Use another copy.")
    if len(data) > MAX_SESSION:
        raise ValueError("The FTIR session file is above the 45 MiB limit")
    try:
        top = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        top = None
    if not isinstance(top, dict) or top.get("schema") != SESSION:
        raise ValueError("This JSON file is not an FTIR session of VitriFit 2")
    traces, out, names = top.get("traces"), [], set()
    if not isinstance(traces, list) or not 1 <= len(traces) <= MAX_SPECTRA:
        raise damaged
    for t in traces:
        try:
            raw, settings = base64.b64decode(t["raw_base64"], validate=True), {**t["settings"], "header_rows": int(t["settings"]["header_rows"])}
            _, probe, evidence = read_source(SimpleNamespace(file=BytesIO(raw)), json.dumps(settings))
            if evidence["raw_sha256"] != t["raw_sha256"] or evidence["source_token"] != t["source_token"]:
                raise damaged
            label = t["label"].strip()[:100] or "Spectrum"
        except (KeyError, TypeError, AttributeError, binascii.Error, ValueError):
            raise damaged from None
        name, n = label, 1
        while name in names:
            n += 1
            name = f"{label} ({n})"
        names.add(name)
        axis, signal = _AXES[settings["axis_unit"]], _SIGNALS[settings["signal_type"]]
        out.append({"sheet": name, "notes": [], "cells": [[axis[0], signal[0]], [axis[1], signal[1]], *([p.axis_decimal, p.signal_decimal] for p in probe.points)]})
    return out


@lru_cache(maxsize=32)
def sheets(name: str, data: bytes) -> list[dict]:
    """Every sheet as {sheet, cells, notes}. Cells are text; nothing is interpreted here."""
    suffix = PurePath(name).suffix.lower()
    if not data:
        raise ValueError("The file is empty")
    if suffix == ".json":
        return _session(data)
    if suffix in TEXT:
        return [{k: v for k, v in _text_sheet(name, data).items() if k != "sheets"}]
    return common.read_file(common.Source(name=name, base64=base64.b64encode(data).decode()))["sheets"]


def read_file(source: common.Source) -> dict:
    data = source.data()
    return {"name": source.name, "sha256": hashlib.sha256(data).hexdigest(), "sheets": sheets(source.name, data)}


def cells(source: common.Source, sha256: str, sheet: str | None) -> list[list[str]]:
    data = source.data()
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError(f"{source.name} is not the file this data was read from")
    found = next((s["cells"] for s in sheets(source.name, data) if s["sheet"] == sheet), None)
    if found is None:
        raise ValueError(f"{source.name} has no sheet named '{sheet}'")
    return found
