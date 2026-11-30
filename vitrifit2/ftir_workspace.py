"""Local, stateless FTIR preview and band analysis with raw-source binding."""
from __future__ import annotations

import hashlib
import json
from typing import Literal

from fastapi import APIRouter, File, Form, UploadFile
from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError

from .ftir_import_probe import MAX_RAW_BYTES, parse_ftir_text
from .ftir_band_analysis import analyze_probe_band

router = APIRouter(prefix="/api/ftir", tags=["FTIR experimental"])


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    encoding: Literal["utf-8", "utf-8-sig", "ascii"]
    delimiter: Literal[",", ";", "\t"]
    decimal_mark: Literal[".", ","]
    header_rows: StrictInt = Field(ge=0, le=1000)
    axis_unit: Literal["cm-1", "um"]
    signal_type: Literal["absorbance", "transmittance_fraction", "transmittance_percent"]


class BandSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    source_token: str = Field(pattern=r"^[0-9a-f]{64}$")
    anchors: list[StrictInt] = Field(min_length=2, max_length=2)
    band: list[StrictInt] = Field(min_length=2, max_length=2)
    relative_tolerance: str = Field(min_length=1, max_length=64)


def read_source(file, settings):
    try:
        cfg = Settings.model_validate_json(settings)
    except ValidationError:
        raise ValueError("Declare all FTIR import settings explicitly; invalid or extra settings") from None
    raw = file.file.read(MAX_RAW_BYTES + 1)
    probe = parse_ftir_text(raw, **cfg.model_dump())
    # Domain-separate and bind settings to the exact bytes used for preview.
    encoded = json.dumps(cfg.model_dump(), sort_keys=True, separators=(",", ":")).encode()
    token = hashlib.sha256(b"ftir-workspace-v1\0" + bytes.fromhex(probe.raw_sha256) + encoded).hexdigest()
    evidence = {"schema": "ftir-workspace-v1", "source_token": token,
                "raw_sha256": probe.raw_sha256, "raw_byte_length": probe.raw_byte_length,
                "settings": cfg.model_dump(), "import_method": probe.method,
                "axis_orientation": probe.axis_orientation,
                "point_count": len(probe.points), "import_warnings": list(probe.warnings)}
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
