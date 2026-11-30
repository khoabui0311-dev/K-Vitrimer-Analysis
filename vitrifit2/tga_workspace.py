"""Stateless local TGA workspace: explicit import + raw-bound exact analysis."""
import hashlib
import json
import math
from typing import Annotated, Literal, Union

from fastapi import APIRouter, File, Form, UploadFile, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt, TypeAdapter, ValidationError

from .tga_onset_core import (_Refusal, _mass, _temperatures_c, exact_number,
                             tga_dtg_three_point, tga_onset_two_window, to_jsonable)
from .tga_mass_loss_steps import tga_mass_loss_steps

router = APIRouter(prefix="/api/tga", tags=["TGA experimental"])
MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 20_000


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    encoding: Literal["utf-8", "utf-8-sig", "ascii"]
    delimiter: Literal[",", ";", "\t"]
    decimal_mark: Literal[".", ","]
    header_rows: StrictInt = Field(ge=0, le=1000)
    temperature_unit: Literal["C", "K"]
    mass_unit: Literal["mg", "percent"]
    reference_mass_mg: str = Field(min_length=1, max_length=64)
    gas_mode: Literal["constant", "column"]
    gas: str = Field(max_length=80)


Rows = Annotated[list[StrictInt], Field(min_length=2, max_length=2)]


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    source_token: str = Field(pattern=r"^[0-9a-f]{64}$")


class Steps(Selection):
    method: Literal["steps"]
    windows: list[Rows] = Field(min_length=1, max_length=50)


class DTG(Selection):
    method: Literal["dtg"]
    window: Rows
    relative_tolerance: str = Field(min_length=1, max_length=64)


class Onset(Selection):
    method: Literal["onset"]
    baseline: Rows
    loss: Rows
    bounds_policy: Literal["after_baseline_end_to_loss_end", "legacy_baseline_start_to_loss_end"]


selection_adapter = TypeAdapter(Annotated[Union[Steps, DTG, Onset], Field(discriminator="method")])


def exact_display(q):
    try:
        v = float(q)
    except OverflowError:
        raise ValueError("Observation is out of finite plotting range") from None
    if not math.isfinite(v) or (q and v == 0):
        raise ValueError("Observation is out of finite plotting range")
    return v


def read_source(file, settings):
    try:
        cfg = Settings.model_validate_json(settings)
    except ValidationError:
        raise ValueError("Declare all TGA settings explicitly; invalid or extra settings") from None
    if cfg.delimiter == cfg.decimal_mark:
        raise ValueError("Decimal mark and delimiter must differ")
    if (cfg.gas_mode == "constant" and not cfg.gas.strip()) or (cfg.gas_mode == "column" and cfg.gas):
        raise ValueError("Declare a constant gas or a gas column, not both")
    raw = file.file.read(MAX_BYTES+1)
    if not raw or len(raw)>MAX_BYTES:
        raise ValueError("TGA input must contain 1 byte to 2 MiB")
    try:
        text = raw.decode(cfg.encoding)
    except UnicodeError:
        raise ValueError("Cannot decode under the declared encoding") from None
    rows = text.splitlines()
    if len(rows)<=cfg.header_rows:
        raise ValueError("No data after header")
    if len(rows)-cfg.header_rows > MAX_ROWS:
        raise ValueError("Too many TGA data rows (max 20000)")
    t, m, gas, lines = [], [], [], []
    try:
        ref = exact_number(cfg.reference_mass_mg,"reference mass (mg)")
        if ref<=0:
            raise ValueError("Reference mass must be positive")
        exact_display(ref)
        for number,line in enumerate(rows[cfg.header_rows:],cfg.header_rows+1):
            cells = [c.strip() for c in line.split(cfg.delimiter)]
            if len(cells)!=(3 if cfg.gas_mode=="column" else 2):
                raise ValueError(f"Line {number}: expected temperature, mass and optional declared gas column")
            nums = cells[:2]
            if cfg.decimal_mark==",":
                if any("." in c for c in nums):
                    raise ValueError(f"Line {number}: wrong decimal mark")
                nums = [c.replace(",",".") for c in nums]
            t.append(exact_number(nums[0],f"line {number} temperature"))
            m.append(exact_number(nums[1],f"line {number} mass"))
            g = cells[2] if cfg.gas_mode=="column" else cfg.gas.strip()
            if not g or len(g)>80 or any(ord(c)<32 for c in g):
                raise ValueError(f"Line {number}: missing or invalid gas")
            gas.append(g);lines.append(number)
        if len(t)<2:
            raise ValueError("At least two observations required")
        tc,_=_temperatures_c(t,cfg.temperature_unit)
        y,_=_mass(m,cfg.mass_unit,ref if cfg.mass_unit=="percent" else None)
        xplot=[exact_display(v) for v in tc]
        yplot=[exact_display(v) for v in y]
    except _Refusal as exc:
        raise HTTPException(422,detail={"code":exc.code,"reason":exc.reason,**to_jsonable(exc.detail)}) from None
    digest=hashlib.sha256(raw).hexdigest()
    canonical=json.dumps(cfg.model_dump(),sort_keys=True,separators=(",",":")).encode()
    token=hashlib.sha256(b"tga-workspace-v1\0"+bytes.fromhex(digest)+canonical).hexdigest()
    evidence=dict(schema="tga-workspace-v1",source_token=token,raw_sha256=digest,
                  raw_byte_length=len(raw),settings=cfg.model_dump(),point_count=len(t))
    return cfg,t,m,gas,lines,evidence,xplot,yplot


@router.post("/preview")
def preview(file: UploadFile=File(...),settings:str=Form(...)):
    cfg,t,m,gas,lines,evidence,xplot,yplot=read_source(file,settings)
    return {**evidence,"temperature_c":xplot,"mass":yplot,"gas":gas,"physical_lines":lines}


@router.post("/analyze")
def analyze(file: UploadFile=File(...),settings:str=Form(...),selection:str=Form(...)):
    try:
        sel=selection_adapter.validate_json(selection)
    except ValidationError:
        raise ValueError("Invalid bound TGA method or row selections") from None
    cfg,t,m,gas,lines,evidence,_,_=read_source(file,settings)
    if sel.source_token!=evidence["source_token"]:
        raise ValueError("Source or settings changed since preview; reload")
    common=dict(temperature_unit=cfg.temperature_unit,mass_unit=cfg.mass_unit)
    percent_ref=cfg.reference_mass_mg if cfg.mass_unit=="percent" else None
    if isinstance(sel,Steps):
        result=tga_mass_loss_steps(t,m,gas,windows=sel.windows,reference_mass_mg=cfg.reference_mass_mg,**common)
        picks=sel.windows
    elif isinstance(sel,DTG):
        result=tga_dtg_three_point(t,m,gas,window_rows=sel.window,tie_relative_tolerance=sel.relative_tolerance,percent_reference_mg=percent_ref,**common)
        picks=[sel.window]
    else:
        result=tga_onset_two_window(t,m,gas,baseline_rows=sel.baseline,loss_rows=sel.loss,onset_bounds=sel.bounds_policy,percent_reference_mg=percent_ref,**common)
        picks=[sel.baseline,sel.loss]
    if not result["valid"]:
        raise HTTPException(422,detail=to_jsonable(result))
    return {**evidence,"selection":sel.model_dump(),"selected_physical_line_bounds":[[lines[a],lines[b]] for a,b in picks],
            "result":to_jsonable(result)}
