"""Stateless local TGA workspace: explicit import + raw-bound exact analysis."""
import base64
import binascii
import hashlib
import hmac
import json
import math
from typing import Annotated, Literal, Union

from fastapi import APIRouter, File, Form, UploadFile, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt, TypeAdapter, ValidationError

from .tga_onset_core import (_Refusal, _mass, _temperatures_c, exact_number,
                             tga_dtg_three_point, tga_onset_two_window, to_jsonable,
                             TWO_WINDOW_BOUNDS, DEFAULT_POLICY_FOR_NEW_ANALYSES as DEFAULT_TWO_WINDOW_POLICY)
from .tga_mass_loss_steps import tga_mass_loss_steps
from .tga_maxdtg_onset import (tga_onset_at_max_dtg, ONSET_BOUNDS,
                               DEFAULT_POLICY_FOR_NEW_ANALYSES as DEFAULT_MAX_DTG_POLICY)

router = APIRouter(prefix="/api/tga", tags=["TGA experimental"])
MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 20_000
SESSION_SCHEMA = "vitrifit-tga-session-v2"
MAX_SESSION_BYTES = 3 * 1024 * 1024


class ColumnMapping(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    column_count: StrictInt = Field(ge=2, le=100)
    temperature: StrictInt = Field(ge=1, le=100)
    mass: StrictInt = Field(ge=1, le=100)
    gas: StrictInt | None = Field(default=None, ge=1, le=100)


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    encoding: Literal["utf-8", "utf-8-sig", "ascii", "windows-1252"]
    delimiter: Literal[",", ";", "\t"]
    decimal_mark: Literal[".", ","]
    header_rows: StrictInt = Field(ge=0, le=1000)
    temperature_unit: Literal["C", "K"]
    mass_unit: Literal["mg", "percent"]
    reference_mass_mg: str = Field(min_length=1, max_length=64)
    gas_mode: Literal["constant", "column"]
    gas: str = Field(max_length=80)
    columns: ColumnMapping | None = None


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


class MaxDTGOnset(Selection):
    method: Literal["max_dtg_onset"]
    baseline: Rows
    dtg_window: Rows
    relative_tolerance: str = Field(min_length=1, max_length=64)
    bounds_policy: Literal["after_baseline_end_before_peak", "baseline_start_before_peak"]


AnalysisSelection = Annotated[Union[Steps, DTG, Onset, MaxDTGOnset], Field(discriminator="method")]
selection_adapter = TypeAdapter(AnalysisSelection)


class SessionSource(BaseModel):
    """Portable source and recipe; no stored calculated result is trusted."""
    model_config = ConfigDict(extra="forbid", strict=True)
    raw_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    raw_base64: str = Field(min_length=4, max_length=((MAX_BYTES + 2) // 3) * 4)
    settings: Settings
    selection: AnalysisSelection
    definition_id: str = Field(min_length=1, max_length=128)
    algorithm_version: str = Field(min_length=1, max_length=128)


class LegacyPortableSession(SessionSource):
    schema_id: Literal["vitrifit-tga-session-v1"] = Field(alias="schema")


class PortableSession(SessionSource):
    schema_id: Literal["vitrifit-tga-session-v2"] = Field(alias="schema")
    input_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    result_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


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
    return parse_source(file.file.read(MAX_BYTES+1), cfg)


def parse_source(raw, cfg):
    if cfg.delimiter == cfg.decimal_mark:
        raise ValueError("Decimal mark and delimiter must differ")
    if (cfg.gas_mode == "constant" and not cfg.gas.strip()) or (cfg.gas_mode == "column" and cfg.gas):
        raise ValueError("Declare a constant gas or a gas column, not both")
    columns = cfg.columns or ColumnMapping(column_count=3 if cfg.gas_mode=="column" else 2,
                                            temperature=1, mass=2, gas=3 if cfg.gas_mode=="column" else None)
    if (columns.gas is not None) != (cfg.gas_mode=="column"):
        raise ValueError("Gas column must be mapped exactly when gas source is a column")
    indices = [columns.temperature, columns.mass] + ([columns.gas] if columns.gas is not None else [])
    if len(set(indices))!=len(indices) or max(indices)>columns.column_count:
        raise ValueError("Mapped columns must be distinct and within declared column count")
    if not raw or len(raw)>MAX_BYTES:
        raise ValueError("TGA input must contain 1 byte to 2 MiB")
    # Do not let a single-byte decoder reinterpret UTF-16 or a declared UTF-8 BOM.
    # No encoding is inferred or silently substituted; its exact label is in the token.
    if b"\x00" in raw or raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise ValueError("UTF-16/NUL bytes are not supported for TGA text")
    if cfg.encoding == "windows-1252" and raw.startswith(b"\xef\xbb\xbf"):
        raise ValueError("UTF-8 BOM found; choose UTF-8 with BOM")
    try:
        text = raw.decode(cfg.encoding, errors="strict")
    except UnicodeError:
        raise ValueError("Cannot decode under the declared encoding") from None
    rows = text.splitlines()
    # Ignore only trailing blank physical lines; interior blanks are not observations.
    while len(rows)>cfg.header_rows and not rows[-1].strip() and cfg.delimiter not in rows[-1]:
        rows.pop()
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
            if not line.strip() or len(cells)!=columns.column_count:
                raise ValueError(f"Line {number}: expected {columns.column_count} declared columns, not a blank or ragged row")
            nums = [cells[columns.temperature-1], cells[columns.mass-1]]
            if cfg.decimal_mark==",":
                if any("." in c for c in nums):
                    raise ValueError(f"Line {number}: wrong decimal mark")
                nums = [c.replace(",",".") for c in nums]
            t.append(exact_number(nums[0],f"line {number} temperature"))
            m.append(exact_number(nums[1],f"line {number} mass"))
            g = cells[columns.gas-1] if columns.gas is not None else cfg.gas.strip()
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
    token=hashlib.sha256(b"tga-workspace-v2\0"+bytes.fromhex(digest)+canonical).hexdigest()
    evidence=dict(schema="tga-workspace-v2",source_token=token,raw_sha256=digest,
                  raw_byte_length=len(raw),settings=cfg.model_dump(),point_count=len(t))
    return cfg,t,m,gas,lines,evidence,xplot,yplot,raw


def onset_policy_choices():
    """Recommendations for new UI analyses, never implicit API selection."""
    return {
        method: {
            "default": default,
            "options": [
                {"id": policy, "label": labels[policy], "rule": rules[policy], "legacy": policy != default}
                for policy in (default, *[key for key in rules if key != default])
            ],
        }
        for method, default, rules, labels in (
            ("onset", DEFAULT_TWO_WINDOW_POLICY, TWO_WINDOW_BOUNDS, {
                "after_baseline_end_to_loss_end": "Conservative (default): after baseline end to loss end",
                "legacy_baseline_start_to_loss_end": "Legacy: baseline start to loss end",
            }),
            ("max_dtg_onset", DEFAULT_MAX_DTG_POLICY, ONSET_BOUNDS, {
                "after_baseline_end_before_peak": "Conservative (default): after baseline end, before peak",
                "baseline_start_before_peak": "Legacy: baseline start to before peak",
            }),
        )
    }


@router.post("/preview")
def preview(file: UploadFile=File(...),settings:str=Form(...)):
    cfg,t,m,gas,lines,evidence,xplot,yplot,_=read_source(file,settings)
    return {**evidence,"temperature_c":xplot,"mass":yplot,"gas":gas,"physical_lines":lines,"onset_policies":onset_policy_choices()}


def parse_selection(selection):
    try:
        return selection_adapter.validate_json(selection)
    except ValidationError:
        raise ValueError("Invalid bound TGA method or row selections") from None


@router.post("/analyze")
def analyze(file: UploadFile=File(...),settings:str=Form(...),selection:str=Form(...)):
    sel = parse_selection(selection)
    return analyze_source(read_source(file, settings), sel)


def analyze_source(source, sel):
    cfg,t,m,gas,lines,evidence,_,_,_=source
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
    elif isinstance(sel,MaxDTGOnset):
        result=tga_onset_at_max_dtg(t,m,gas,baseline_rows=sel.baseline,dtg_window_rows=sel.dtg_window,
            tie_relative_tolerance=sel.relative_tolerance,onset_bounds=sel.bounds_policy,
            percent_reference_mg=percent_ref,**common)
        picks=[sel.baseline,sel.dtg_window]
    else:
        result=tga_onset_two_window(t,m,gas,baseline_rows=sel.baseline,loss_rows=sel.loss,onset_bounds=sel.bounds_policy,percent_reference_mg=percent_ref,**common)
        picks=[sel.baseline,sel.loss]
    if not result["valid"]:
        raise HTTPException(422,detail=to_jsonable(result))
    tc,_=_temperatures_c(t,cfg.temperature_unit)
    plot, plot_warnings = analysis_plot(result,tc,m)
    return {**evidence,"plot":plot,"plot_warnings":plot_warnings,"selection":sel.model_dump(),"selected_physical_line_bounds":[[lines[a],lines[b]] for a,b in picks],
            "result":to_jsonable(result)}


@router.post("/session/export")
def export_session(file: UploadFile=File(...), settings: str=Form(...), selection: str=Form(...)):
    """Export a successfully reproducible analysis, without saving it to the library."""
    sel = parse_selection(selection)
    source = read_source(file, settings)
    result = analyze_source(source, sel)
    return session_bundle(source[-1], result)


def canonical_session_digest(domain, value):
    """Versioned canonical JSON; exact rational strings never become plot floats.

    An unsigned checksum detects accidental edits/drift, not deliberate re-hashing.
    Keep this encoding stable for session v2, including ASCII escapes and key order.
    """
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=True, allow_nan=False).encode("ascii")
    return hashlib.sha256(domain.encode("ascii") + b"\0" + canonical).hexdigest()


def session_input_digest(document):
    return canonical_session_digest("vitrifit-tga-session-v2:input", {
        key: document[key] for key in (
            "schema", "raw_sha256", "settings", "selection", "definition_id", "algorithm_version")
    })


def session_bundle(raw, analysis):
    bundle = {
        "schema": SESSION_SCHEMA,
        "raw_sha256": analysis["raw_sha256"],
        "raw_base64": base64.b64encode(raw).decode("ascii"),
        "settings": analysis["settings"],
        "selection": analysis["selection"],
        "definition_id": analysis["result"]["definition_id"],
        "algorithm_version": analysis["result"]["algorithm_version"],
    }
    bundle["input_sha256"] = session_input_digest(bundle)
    bundle["result_sha256"] = canonical_session_digest("vitrifit-tga-session-v2:result", analysis["result"])
    return bundle


def unique_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate session JSON key")
        result[key] = value
    return result


def read_session(file):
    payload = file.file.read(MAX_SESSION_BYTES + 1)
    if not payload or len(payload) > MAX_SESSION_BYTES:
        raise ValueError("TGA session must contain 1 byte to 3 MiB")
    try:
        document = json.loads(payload.decode("utf-8"), object_pairs_hook=unique_json_object)
        model = (LegacyPortableSession if isinstance(document, dict) and
                 document.get("schema") == "vitrifit-tga-session-v1" else PortableSession)
        return model.model_validate(document)
    except (ValueError, RecursionError):
        raise ValueError("Invalid or unsupported TGA session structure") from None

def session_raw(session):
    try:
        raw = base64.b64decode(session.raw_base64, validate=True)
    except (ValueError, binascii.Error):
        raise ValueError("Invalid TGA session source encoding") from None
    if not raw or len(raw)>MAX_BYTES or base64.b64encode(raw).decode("ascii") != session.raw_base64:
        raise ValueError("Invalid TGA session source encoding or size")
    if hashlib.sha256(raw).hexdigest() != session.raw_sha256:
        raise ValueError("TGA session source digest mismatch")
    return raw


@router.post("/session/restore")
def restore_session(file: UploadFile=File(...)):
    """Verify recorded inputs and exact results against a fresh computation."""
    session = read_session(file)
    if isinstance(session, LegacyPortableSession):
        raise HTTPException(422, detail={
            "code": "legacy_session_requires_reanalysis",
            "reason": "This older TGA session has no result integrity digest. Its original result cannot be verified. "
                      "Review its source/settings and explicitly reanalyze via /api/tga/session/reanalyze-legacy "
                      "with confirmation=reanalyze-with-current-algorithm.",
        })
    raw = session_raw(session)
    if not hmac.compare_digest(session.input_sha256, session_input_digest(session.model_dump(by_alias=True))):
        raise ValueError("TGA session input integrity mismatch; settings or selection changed; explicit reanalysis required")
    # The independent source token also binds the canonical import settings.
    # analyze_source validates the selection with the same science as live analysis.
    replay = analyze_source(parse_source(raw, session.settings), session.selection)
    if (replay["result"]["definition_id"] != session.definition_id or
            replay["result"]["algorithm_version"] != session.algorithm_version):
        raise ValueError("TGA session analysis definition or algorithm version differs; explicit reanalysis required")
    if not hmac.compare_digest(session.result_sha256, canonical_session_digest(
            "vitrifit-tga-session-v2:result", replay["result"])):
        raise ValueError("TGA session exact-result integrity mismatch; explicit reanalysis required")
    return replay


@router.post("/session/reanalyze-legacy")
def reanalyze_legacy_session(file: UploadFile=File(...),
                            confirmation: Literal["reanalyze-with-current-algorithm"]=Form(...)):
    """Explicit recovery of an undigested recipe, never a verified historical replay."""
    session = read_session(file)
    if not isinstance(session, LegacyPortableSession):
        raise ValueError("Only undigested v1 sessions use legacy reanalysis; use session/restore for v2")
    raw = session_raw(session)
    analysis = analyze_source(parse_source(raw, session.settings), session.selection)
    return {
        "replay_verified": False,
        "warning": "Reanalyzed with the current algorithm. The older session's original result cannot be verified.",
        "previous_definition_id": session.definition_id,
        "previous_algorithm_version": session.algorithm_version,
        "analysis": analysis,
        "session": session_bundle(raw, analysis),
    }


def analysis_plot(result, tc, mass):
    """Optional finite plotting projections; exact result remains authoritative."""
    traces, warnings = [], []
    def add(name, axis, xs, ys, mode="lines", rows=None):
        try:
            x, y = [exact_display(v) for v in xs], [exact_display(v) for v in ys]
            if any(a==b and u!=v for a,b,u,v in zip(x,x[1:],xs,xs[1:])):
                raise ValueError("distinct coordinates round to same float")
            traces.append(dict(name=name,axis=axis,x=x,y=y,mode=mode,rows=rows))
        except ValueError:
            warnings.append(f"{name}: cannot display within finite plotting precision; exact result retained")
    if "derivatives" in result:
        rows=[i for i,_ in result["derivatives"]]
        add("DTG (unsmoothed)","dtg",[tc[i] for i in rows],[v for _,v in result["derivatives"]],rows=rows)
        peak=result["peak_row"]
        value=result.get("dtg_min",result.get("dtg_at_peak"))
        add("DTG minimum","dtg",[tc[peak]],[value],"markers",[peak])
        add("Observed peak point","mass",[tc[peak]],[mass[peak]],"markers",[peak])
    if "onset_temperature_c" in result:
        onset=result["onset_temperature_c"]
        base=result["baseline_fit"]
        a,b=result["baseline_rows"]
        base_x=[min(tc[a],onset),max(tc[b],onset)]
        add("Baseline fit / extrapolation","mass",base_x,[base["slope"]*v+base["intercept"] for v in base_x])
        if "loss_fit" in result:
            loss=result["loss_fit"]
            c,d=result["loss_rows"]
            loss_x=[min(tc[c],onset),max(tc[d],onset)]
            add("Mass-loss fit / extrapolation","mass",loss_x,[loss["slope"]*v+loss["intercept"] for v in loss_x])
        else:
            xs=[onset,result["peak_temperature_c"]]
            add("Tangent at observed DTG minimum","mass",xs,[result["dtg_at_peak"]*v+result["tangent_intercept"] for v in xs])
        add("Extrapolated onset","mass",[onset],[base["slope"]*onset+base["intercept"]],"markers")
    return traces,warnings
