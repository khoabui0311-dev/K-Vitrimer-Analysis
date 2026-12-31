"""What every method shares: strict models, source files, cells as text, and digests."""
from __future__ import annotations

import base64
import binascii
import hashlib
import io
import math
import re
from functools import lru_cache
from itertools import islice
from zipfile import ZipFile

from pydantic import BaseModel, ConfigDict, Field, StrictStr

from vitrifit2 import numeric_dataset as nd

from .readers import reader_for

MAX_SHEETS = 100
MAX_SOURCE = 64 * 1024 * 1024
MAX_EXPANDED = 512 * 1024 * 1024
_COMMA = re.compile(r"[+-]?\d*,\d+(?:[eE][+-]?\d+)?")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Source(Strict):
    name: StrictStr = Field(min_length=1, max_length=255)
    base64: StrictStr

    def data(self) -> bytes:
        try:
            return base64.b64decode(self.base64, validate=True)
        except (binascii.Error, ValueError):
            raise ValueError(f"The contents of {self.name} are damaged") from None


def _whole(value):
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {k: _whole(v) for k, v in value.items()}
    return [_whole(v) for v in value] if isinstance(value, (list, tuple)) else value


def canonical(value) -> str:
    """Canonical JSON in which 120.0 and 120 are one number, because the interface writes 120.0 as 120."""
    return nd.canonical(_whole(value))


def digest(value) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def _excel(name, data):
    """Every sheet of a workbook that is opened once. The cells are the text that `numeric_dataset.read_sheet` gives."""
    old = name.lower().endswith(".xls")
    try:
        if old:
            import xlrd
            book = xlrd.open_workbook(file_contents=data, on_demand=True)
            names = book.sheet_names()
        else:
            from openpyxl import load_workbook
            with ZipFile(io.BytesIO(data)) as packed:
                if sum(e.file_size for e in packed.infolist()) > MAX_EXPANDED:
                    raise ValueError(f"{name} is too large when unpacked. Split it into several files.")
            book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            names = [ws.title for ws in book.worksheets]
    except ValueError:
        raise
    except Exception:
        raise ValueError(f"{name} could not be opened. Save it again from Excel as .xlsx or CSV.") from None
    out = []
    try:
        if len(names) > MAX_SHEETS:
            raise ValueError(f"{name} has {len(names)} sheets. Split it into files with up to {MAX_SHEETS} sheets.")
        for n in names:
            if old:
                ws = book.sheet_by_name(n)
                rows = ([nd._cell_text(v) for v in ws.row_values(r, 0, nd.MAX_SHEET_COLUMNS + 1)] for r in range(ws.nrows))
            else:
                rows = ([nd._cell_text(v) for v in row] for row in book[n].iter_rows(values_only=True))
            try:
                out.append({"sheet": n, "cells": nd._trim_grid(islice(rows, nd.MAX_ROWS + 21)), "notes": []})
            except ValueError as exc:
                raise ValueError(f"{name}, sheet {n}: {exc}") from None
            if old:
                book.unload_sheet(n)
    finally:
        book.release_resources() if old else book.close()
    return out


@lru_cache(maxsize=6)
def _sheets(name, data):
    reader = reader_for(name)
    if len(data) > MAX_SOURCE:
        raise ValueError(f"{name} is above the 64 MiB limit")
    if not data:
        raise ValueError(f"{name} is empty")
    if reader or name.lower().endswith((".xls", ".xlsx")):
        found = (reader or _excel)(name, data)
        if not found:
            raise ValueError(f"{name} holds no data")
        return found
    one = nd.read_sheet(name, data)
    return [{"sheet": None, "cells": one["cells"], "notes": one["notes"]}]


def sheet_cells(name, data, sheet) -> dict:
    """One sheet as {sheet, cells, notes}. Without a name it is the first. The cells are shared, so never change them."""
    found = next((s for s in _sheets(name, data) if sheet in (None, s["sheet"])), None)
    if found is None:
        raise ValueError(f"{name} has no part named '{sheet}'")
    return found


def read_file(source: Source) -> dict:
    """Every sheet as text cells. Nothing is interpreted here."""
    data = source.data()
    return {"name": source.name, "sha256": hashlib.sha256(data).hexdigest(), "sheets": _sheets(source.name, data)}


def source_of(sources: dict, sha256: str, name: str) -> Source:
    if sha256 not in sources:
        raise ValueError(f"The source file of {name} is missing")
    return sources[sha256]


UNCONFIRMED = "Columns and units are not confirmed yet."


def cell_value(text, decimal_comma):
    """A blank cell is None, a number is a float, and anything else stays the text it is."""
    text = text.strip()
    if not text:
        return None
    number = text.replace(",", ".") if decimal_comma and _COMMA.fullmatch(text) else text
    if nd._NUMBER.fullmatch(number) and math.isfinite(float(number)):
        return float(number)
    return text


def table(source: Source, sha256: str, sheet: str | None, first_row: int, last_row: int, decimal_comma: bool, columns: list[dict]) -> dict:
    """Columns of one sheet as a 2.1 workbook dataset, built from the file bytes on every use.

    Row 1 of the dataset is `first_row` of the file. Each column is {id, at (0-based column of the file), name, unit, quantity}.
    The first is x and the second is y in the display part, which only 2.1 uses.
    """
    data = source.data()
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError(f"{source.name} is not the file this data was read from")
    cells = sheet_cells(source.name, data, sheet)["cells"]
    width, at = len(cells[0]) if cells else 0, [c["at"] for c in columns]
    if max(at) >= width or min(at) < 0 or not 1 <= first_row <= last_row <= len(cells):
        raise ValueError(f"The chosen columns or rows are not in {source.name}")
    rows = [[cell_value(r[c], decimal_comma) for c in at] for r in cells[first_row - 1:last_row]]
    while rows and not any(v is not None for v in rows[-1]):  # a shorter curve beside a longer one
        rows.pop()
    if not rows:
        raise ValueError("These columns are empty")
    return nd.check_dataset({
        "format": nd.FORMAT,
        # 2.1 names only sources it can read itself. The id holds the SHA-256 in every case.
        "workbook": {"id": digest([sha256, sheet, first_row, len(rows), *at]),
                     **({} if reader_for(source.name) else {"source": {"name": source.name, "sheet": sheet, "sha256": sha256}})},
        "columns": [{k: c[k] for k in ("id", "name", "unit", "quantity")} for c in columns],
        "rows": rows, "display": {"x": columns[0]["id"], "y1": columns[1]["id"], "y2": None}})
