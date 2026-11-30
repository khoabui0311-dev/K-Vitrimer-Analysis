"""Local, stateless FTIR preview and band analysis with raw-source binding."""
from __future__ import annotations

import hashlib
import json
from typing import Literal, Optional

from fastapi import APIRouter, File, Form, UploadFile
from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError

from .ftir_import_probe import MAX_RAW_BYTES, parse_ftir_text
from .ftir_band_analysis import analyze_probe_band
from .ftir_band_ratio import band_ratio

router = APIRouter(prefix="/api/ftir", tags=["FTIR experimental"])


class ColumnMap(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    column_count: StrictInt = Field(ge=2, le=64)
    axis: StrictInt = Field(ge=1, le=64)
    signal: StrictInt = Field(ge=1, le=64)


class Settings(BaseModel):
    """Six required CL-15 settings plus CL-35 layout opt-ins.

    The opt-ins default to the strict CL-15 behaviour. Only values that differ
    from those defaults enter the source token and the echoed settings, so a
    legacy six-key request yields the same token as before CL-35.
    """
    model_config = ConfigDict(extra="forbid", strict=True)
    encoding: Literal["utf-8", "utf-8-sig", "ascii"]
    delimiter: Literal[",", ";", "\t", "whitespace"]
    decimal_mark: Literal[".", ","]
    header_rows: StrictInt = Field(ge=0, le=1000)
    axis_unit: Literal["cm-1", "um"]
    signal_type: Literal["absorbance", "transmittance_fraction", "transmittance_percent"]
    trailing_delimiter: Literal["refuse", "ignore_one_empty"] = "refuse"
    footer_rows: StrictInt = Field(default=0, ge=0, le=1000)
    columns: Optional[ColumnMap] = None
    quote: Literal["none", "double"] = "none"

    def declared(self) -> dict:
        return self.model_dump(exclude_defaults=True)


class BandSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    source_token: str = Field(pattern=r"^[0-9a-f]{64}$")
    anchors: list[StrictInt] = Field(min_length=2, max_length=2)
    band: list[StrictInt] = Field(min_length=2, max_length=2)
    relative_tolerance: str = Field(min_length=1, max_length=64)


class BandRange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    anchors: list[StrictInt] = Field(min_length=2, max_length=2)
    band: list[StrictInt] = Field(min_length=2, max_length=2)


class RatioSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    source_token: str = Field(pattern=r"^[0-9a-f]{64}$")
    target: BandRange
    reference: BandRange
    relative_tolerance: str = Field(min_length=1, max_length=64)
    quantity: Literal["height", "area"]


def read_source(file, settings):
    try:
        cfg = Settings.model_validate_json(settings)
    except ValidationError:
        raise ValueError("Declare all FTIR import settings explicitly; invalid or extra settings") from None
    raw = file.file.read(MAX_RAW_BYTES + 1)
    probe = parse_ftir_text(raw, **cfg.model_dump())
    # Domain-separate and bind settings to the exact bytes used for preview.
    # Only declared (non-default) values: legacy six-key tokens are unchanged.
    encoded = json.dumps(cfg.declared(), sort_keys=True, separators=(",", ":")).encode()
    token = hashlib.sha256(b"ftir-workspace-v1\0" + bytes.fromhex(probe.raw_sha256) + encoded).hexdigest()
    evidence = {"schema": "ftir-workspace-v1", "source_token": token,
                "raw_sha256": probe.raw_sha256, "raw_byte_length": probe.raw_byte_length,
                "settings": cfg.declared(), "import_method": probe.method,
                "axis_orientation": probe.axis_orientation,
                "point_count": len(probe.points), "import_warnings": list(probe.warnings)}
    if probe.footer_lines:
        evidence["footer_lines"] = list(probe.footer_lines)
    return raw, probe, evidence


@router.post("/preview")
def preview(file: UploadFile = File(...), settings: str = Form(...)):
    raw, probe, evidence = read_source(file, settings)
    return {**evidence, "axis": [p.axis for p in probe.points],
            "signal": [p.signal for p in probe.points],
            "physical_lines": [p.line_number for p in probe.points]}


@router.post("/band")
def band(file: UploadFile = File(...), settings: str = Form(...), selection: str = Form(...)):
    try:
        chosen = BandSettings.model_validate_json(selection)
    except ValidationError:
        raise ValueError("Specify a bound preview token, integer row ranges and decimal-text tolerance") from None
    raw, probe, evidence = read_source(file, settings)
    if chosen.source_token != evidence["source_token"]:
        raise ValueError("Source/settings changed since preview; reload before analysis")
    result = analyze_probe_band(raw, probe, anchors=chosen.anchors, band=chosen.band,
                                relative_tolerance=chosen.relative_tolerance)
    return {**evidence, "selection": chosen.model_dump(), "result": result,
            "band_physical_lines": [p.line_number for p in probe.points[chosen.band[0]:chosen.band[1]+1]]}

@router.post("/ratio")
def ratio(file: UploadFile = File(...), settings: str = Form(...), selection: str = Form(...)):
    """Reparse the original bytes; ratios never use caller-supplied band results."""
    try:
        chosen = RatioSettings.model_validate_json(selection)
    except ValidationError:
        raise ValueError("Specify bound token, two band ranges, tolerance and quantity") from None
    _, probe, evidence = read_source(file, settings)
    if chosen.source_token != evidence["source_token"]:
        raise ValueError("Source/settings changed since preview; reload before analysis")
    result = band_ratio(
        [p.axis_decimal for p in probe.points], [p.signal_decimal for p in probe.points],
        target=chosen.target.model_dump(), reference=chosen.reference.model_dump(),
        signal_type=probe.settings["signal_type"], axis_unit=probe.settings["axis_unit"],
        relative_tolerance=chosen.relative_tolerance, quantity=chosen.quantity)
    lines = {}
    for name, spec in (("target", chosen.target), ("reference", chosen.reference)):
        lines[name] = {
            "peak": probe.points[result[name]["peak_row"]].line_number,
            "anchors": [probe.points[i].line_number for i in spec.anchors],
            "band": [probe.points[i].line_number for i in range(spec.band[0], spec.band[1] + 1)],
        }
    return {**evidence, "selection": chosen.model_dump(), "result": result, "physical_lines": lines}
