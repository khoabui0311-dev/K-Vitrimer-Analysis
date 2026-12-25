"""One spectrum = two columns of one source file, built from the file bytes on every use.

The trace of a spectrum is what every chart and figure draws. It is the recorded signal, or the signal converted between
transmittance and absorbance when the researcher asks for that. The conversion is the one of 2.1.
"""
from __future__ import annotations

import math
from typing import Literal

from pydantic import Field, StrictBool, StrictInt, StrictStr

from vitrifit2 import numeric_dataset as nd
from vitrifit2 import numeric_ftir as nf
from vitrifit3.common import Source, Strict, cell_value, digest

from . import reading

# What the researcher declares about the signal column: (2.1 quantity, unit). Nothing is guessed from the values.
SIGNALS = {"absorbance": ("Absorbance", "AU"), "transmittance_percent": ("Transmittance", "%"),
           "transmittance_fraction": ("Transmittance", "fraction"), "arbitrary": ("Arbitrary intensity", "a.u.")}
WAVELENGTH = "µm"  # can be shown, but the band method takes wavenumbers only and nothing is converted


class Pick(Strict):
    source: StrictStr = Field(pattern="^[0-9a-f]{64}$")
    sheet: StrictStr | None = None
    first_row: StrictInt = Field(ge=1)
    last_row: StrictInt = Field(ge=1)
    x_column: StrictInt = Field(ge=0, le=16383)
    y_column: StrictInt = Field(ge=0, le=16383)
    x_unit: Literal["cm⁻¹", "m⁻¹", "µm", ""] = ""
    signal: Literal["absorbance", "transmittance_percent", "transmittance_fraction", "arbitrary", ""] = ""
    decimal_comma: StrictBool = False


class Spectrum(Strict):
    id: StrictStr = Field(pattern="^[A-Za-z0-9_-]{1,64}$")
    name: StrictStr = Field(max_length=200)
    pick: Pick
    evidence: StrictStr = Field(default="", max_length=2000)  # what the file states about this spectrum, for display
    doubts: list[StrictStr] = Field(default_factory=list, max_length=20)
    confirmed: StrictBool = False


def rows(source: Source, pick: Pick) -> list[list]:
    """[position, signal] of each file row from `first_row` on. Blank is None, and text stays the text it is."""
    if pick.x_column == pick.y_column:
        raise ValueError("Position and signal must be different columns")
    if not pick.x_unit or not pick.signal:
        raise ValueError("Choose the unit of the position and what the signal is")
    cells = reading.cells(source, pick.source, pick.sheet)
    if not cells or max(pick.x_column, pick.y_column) >= len(cells[0]) or not pick.first_row <= pick.last_row <= len(cells):
        raise ValueError(f"The chosen columns or rows are not in {source.name}")
    out = [[cell_value(r[c], pick.decimal_comma) for c in (pick.x_column, pick.y_column)] for r in cells[pick.first_row - 1:pick.last_row]]
    while out and out[-1] == [None, None]:  # a shorter spectrum beside a longer one
        out.pop()
    if not out:
        raise ValueError("These columns are empty")
    return out


def dataset(pick: Pick, part: list[list]) -> dict:
    """Rows as a 2.1 workbook dataset."""
    quantity, unit = SIGNALS[pick.signal]
    return {"format": nd.FORMAT, "workbook": {"id": digest([pick.source, pick.sheet, pick.first_row, pick.x_column, pick.y_column, len(part)])},
            "columns": [{"id": "x", "name": "Position", "unit": pick.x_unit, "quantity": "Wavenumber"},
                        {"id": "y", "name": "Signal", "unit": unit, "quantity": quantity}],
            "rows": part, "display": {"x": "x", "y1": "y", "y2": None}}


COLUMNS = {"wave": "x", "signal": "y"}


def conversion(pick: Pick, wanted: str) -> str:
    """A conversion applies only to spectra recorded in the other form. Arbitrary intensity is never converted."""
    recorded = "transmittance_percent" if pick.signal == "transmittance_fraction" else pick.signal
    return wanted if wanted and recorded not in ("arbitrary", wanted) else ""


def request(pick: Pick, wanted: str) -> dict:
    return {"pick": pick.model_dump(), "convert": conversion(pick, wanted)}


def trace(source: Source, pick: Pick, wanted: str) -> dict:
    """The spectrum as 2.1 draws it. A row without a number is a gap, and the row numbers are those of the file."""
    req = request(pick, wanted)
    data, x = rows(source, pick), None
    if pick.x_unit == WAVELENGTH:  # 2.1 knows no wavelength in a workbook. The numbers are shown as they are in the file.
        x = [v if isinstance(v, float) else None for v, _ in data]
        data = [[None if v is None else 1., y] for v, (_, y) in zip(x, data)]
        pick = pick.model_copy(update={"x_unit": "cm⁻¹"})
    parts = [nf.trace(dataset(pick, data[i:i + nd.MAX_ROWS]), COLUMNS, req["convert"] or None) for i in range(0, len(data), nd.MAX_ROWS)]
    out = {"x": x or [v for p in parts for v in p["x"]], "y": [v for p in parts for v in p["y"]]}
    if sum(a is not None and b is not None for a, b in zip(out["x"], out["y"])) < 2:
        raise ValueError("Fewer than two rows of these columns hold numbers")
    return {"request": req, **out, "signal": parts[0]["signal"], "title": parts[0]["title"], "unit": parts[0]["unit"],
            "x_unit": WAVELENGTH if x else "cm⁻¹", "missing": sum(p["missing"] for p in parts)}


def check_trace(source: Source, record: dict) -> None:
    """A stored trace must still be the data of its file. The logarithm may differ in the last digit between computers."""
    problem = ValueError(f"A saved spectrum does not match its data in {source.name}. The analysis file is damaged or was edited.")
    try:
        req = record["request"]
        new = trace(source, Pick(**req["pick"]), req["convert"])
        near = (lambda a, b: a == b or None not in (a, b) and math.isclose(a, b, rel_tol=1e-12)) if req["convert"] else (lambda a, b: a == b)
        same = (set(record) == set(new) and all(record[k] == new[k] for k in new if k != "y") and len(record["y"]) == len(new["y"])
                and all(map(near, record["y"], new["y"])))
    except (KeyError, TypeError, AttributeError, ValueError):
        raise problem from None
    if not same:
        raise problem
