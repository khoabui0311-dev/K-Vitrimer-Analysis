"""Opens a project of the DMA & Tensile Studio in 2.1 (.vdma) as VitriFit 3 analyses.

2.1 itself reads the file and calculates it again, as it always does on opening. Each sample is then built from its stored
source bytes in the way of version 3. It is taken over only if every curve value and every result is the same as in 2.1.
"""
from __future__ import annotations

import base64
import json
import re

from vitrifit2.numeric_dataset import SHEET_SUFFIXES
from vitrifit3.common import Source, canonical
from vitrifit_dma import dataio
from vitrifit_dma.workspace import Workspace

MAX_BYTES = 200 * 1024 * 1024
ROW = re.compile(r"(?:line|sheet-row)-(\d+)")


def load(data: bytes) -> tuple[Workspace, list[str]]:
    """(the opened 2.1 project, notes for the researcher)."""
    if len(data) > MAX_BYTES:
        raise ValueError("This file is above the 200 MB limit")
    try:
        project = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise ValueError("This is not a DMA & Tensile Studio project (.vdma)") from None
    ws = Workspace()
    try:
        report = ws.load_project(project)
    except (KeyError, TypeError, AttributeError, IndexError):
        raise ValueError("This .vdma file is damaged") from None
    notes = [f"{r.get('sample_id') or r.get('dataset_id')}: its data are read differently than when the file was saved. Check them."
             for r in report if not r["data_identical"]]
    notes += [f"Saved with an earlier version of the calculation rules: {r['outdated']}. The values were calculated again." for r in report if r.get("outdated")]
    return ws, notes


def left_out(ws: Workspace, compared: int = 0) -> list[str]:
    """What stays in the .vdma file only. `compared` comparisons of runs were taken over. The holds are always tried."""
    kinds = [a["kind"] for a in ws.protocols.analyses.values()]
    parts = [(kinds.count("cycles") - compared, "comparison(s) of heating and cooling runs"), (kinds.count("multifrequency"), "multifrequency analysis record(s)"),
             (kinds.count("batch"), "batch record(s)")]
    found = [f"{n} {what}" for n, what in parts if n]
    return [f"Not taken over: {', '.join(found)}. They stay in the .vdma file. You can set them again in this version."] if found else []


def source_of(s: dict) -> tuple[str, Source]:
    name = re.sub(r"[/\\\x00-\x1f]", "_", s["filename"])[-240:] or "data"
    if not name.lower().endswith(SHEET_SUFFIXES):  # version 3 tells the format by the ending
        name += ".xlsx" if dataio.is_xlsx(s["raw"]) else ".txt"
    return s["trace"]["source"]["original_sha256"], Source(name=name, base64=base64.b64encode(s["raw"]).decode())


def rows_of(s: dict) -> dict:
    """The part of a pick that says which sheet and rows were read."""
    options, rows = s["import"]["options"], [file_row(r) for r in s["trace"]["row_ids"]]
    sheet = None
    if dataio.is_xlsx(s["raw"]):
        sheet = options.get("sheet") or dataio.preview(s["raw"])["sheet"]
    return {"sheet": sheet, "first_row": rows[0], "last_row": rows[-1], "decimal_comma": options.get("decimal") == ","}


def file_row(row_id) -> int:
    return int(re.search(r"(\d+)$", str(row_id))[1])


def by_file_row(value):
    """2.1 names a row "line-12" or "sheet-row-12", version 3 names it "12"."""
    return re.sub(r"\b(?:line|sheet-row)-(\d+)", r"\1", canonical(value))
