"""Explicit, specimen-linked thermal length-cycle analysis; no inferred strain zeros."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
from contextlib import contextmanager
from pathlib import Path
from zipfile import ZipFile

from .persistence import _id, _json, _now
from .sample_profile import ensure_sample_profile_schema, attach_measurement_file, get_measurement_file

FORMAT = "vitrifit2-lce-actuation-v1"
MAX_BYTES = 64 * 1024**2
MAX_WORKBOOK_ROWS = 300_000
MAX_WORKBOOK_SHEETS = 100
MAX_ROWS = 50_000
MAX_COLUMNS = 100
MAX_CYCLES = 500
LIMITATIONS = [
    "Selected measured endpoints, not automatic extrema or transition temperatures. Confirm cold/hot states, direction, load and gauge marks.",
    "Cold-reference contraction = 100 × (L_cold_start − L_hot)/L_cold_start; hot-reference amplitude uses L_hot instead. Negative values mean heating extension. Neither is clamped.",
    "Cold-end drift = 100 × (L_cold_end − L_cold_start)/L_cold_start. Cycle retention uses cold-reference contraction relative to the first included positive contraction; cycles are not independent specimens.",
    "Thermal-stability exposure is the operator-recorded cumulative dwell before each cycle (not elapsed acquisition time or ramp duration). Do not combine it with continuous-cycle counts.",
    "Length must be absolute specimen gauge length, not displacement from an arbitrary zero. No inferred zero, smoothing, interpolation, work density, equilibrium or chemical degradation claim.",
]


def _digest(obj):
    return hashlib.sha256(_json(obj).encode()).hexdigest()


def _integer(value):
    return type(value) is int


def _finite(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def _kind(filename):
    suffix = Path(filename).suffix.lower()
    if suffix not in (".csv", ".tsv", ".xls", ".xlsx"):
        raise ValueError("Select a CSV, TSV, genuine .xls or .xlsx file")
    return suffix


@contextmanager
def _open_workbook(raw, kind):
    if kind == ".xls":
        import xlrd
        book = xlrd.open_workbook(file_contents=raw, on_demand=True)
        try:
            yield book, book.sheet_names()
        finally:
            book.release_resources()
    elif kind == ".xlsx":
        from openpyxl import load_workbook
        with ZipFile(io.BytesIO(raw)) as z:
            if sum(e.file_size for e in z.infolist()) > 150 * 1024**2:
                raise ValueError("Expanded workbook exceeds 150 MiB")
        book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        try:
            yield book, book.sheetnames
        finally:
            book.close()
    else:
        raise ValueError("Multiple sheet ranges require a workbook")


def _sheet_names(raw, kind):
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError("File must be nonempty and at most 64 MiB")
    if kind in (".xls", ".xlsx"):
        with _open_workbook(raw, kind) as (_, sheets):
            if not 1 <= len(sheets) <= MAX_WORKBOOK_SHEETS:
                raise ValueError("Workbook must have 1–100 sheets")
            return sheets
    raw.decode("utf-8-sig")  # explicitly UTF-8; no silent encoding guesses
    return []


def _excel_table(book, kind, sheet):
    """One sheet at a time; never combine or sort physical source rows here."""
    if kind == ".xls":
        import xlrd
        ws = book.sheet_by_name(sheet)
        try:
            if ws.nrows > MAX_ROWS or ws.ncols > MAX_COLUMNS:
                raise ValueError("Workbook sheet exceeds row or column limit")
            for i in range(ws.nrows):
                values = [c.value if c.ctype in (xlrd.XL_CELL_NUMBER, xlrd.XL_CELL_TEXT)
                          else None if c.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK)
                          else f"<unsupported Excel cell type {c.ctype}>" for c in ws.row(i)]
                yield i+1, values
        finally:
            book.unload_sheet(sheet)
    else:
        ws = book[sheet]
        if (ws.max_row or 0) > MAX_ROWS or (ws.max_column or 0) > MAX_COLUMNS:
            raise ValueError("Workbook sheet exceeds row or column limit")
        # Read actual cells rather than relying on the sometimes incorrect
        # declared dimension in a producer's workbook.
        ws.reset_dimensions()
        for i, values in enumerate(ws.iter_rows(values_only=True), 1):
            if i > MAX_ROWS or len(values) > MAX_COLUMNS:
                raise ValueError("Workbook sheet exceeds row or column limit")
            yield i, list(values)


def _sheets(raw, kind):
    try:
        return _sheet_names(raw, kind)
    except (ValueError, UnicodeError):
        raise
    except Exception as exc:
        raise ValueError("Cannot read workbook; verify its true format and integrity") from exc


def _table(raw, kind, sheet, delimiter):
    sheets = _sheets(raw, kind)
    if delimiter not in (",", ";", "\t"):
        raise ValueError("Choose comma, semicolon or tab separator")
    if sheets and sheet not in sheets:
        raise ValueError("Choose an exact workbook sheet")
    if not sheets and sheet is not None:
        raise ValueError("Text files do not have sheets")
    rows = []
    def add(number, values):
        if number > MAX_ROWS or len(values) > MAX_COLUMNS:
            raise ValueError(f"Source exceeds {MAX_ROWS} rows or {MAX_COLUMNS} columns")
        rows.append((number, list(values)))
    try:
        if kind in (".xls", ".xlsx"):
            with _open_workbook(raw, kind) as (book, _):
                for n, values in _excel_table(book, kind, sheet):
                    add(n, values)
        else:
            reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), delimiter=delimiter, strict=True)
            while True:
                line = reader.line_num+1
                try:
                    values = next(reader)
                except StopIteration:
                    break
                if reader.line_num > MAX_ROWS:
                    raise ValueError("Text file exceeds physical line limit")
                add(line, values)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Cannot read selected table; inspect sheet or separator") from exc
    return rows


def list_actuation_measurements(store):
    ensure_sample_profile_schema(store)
    with store._db() as db:
        rows = db.execute("""
            SELECT m.id AS measurement_id,m.conditions_json,
                   s.label AS specimen_label,sa.name AS sample_name,p.name AS project_name
              FROM v2_measurements m JOIN v2_specimens s ON s.id=m.specimen_id
              JOIN samples sa ON sa.id=s.sample_id JOIN projects p ON p.id=sa.project_id
             WHERE m.technique='DMA' AND m.method='other'
             ORDER BY p.name,sa.name,s.label,m.id
        """).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["conditions"] = json.loads(item.pop("conditions_json"))
            item["files"] = [dict(f) for f in db.execute(
                "SELECT id AS file_id,filename,sha256 FROM v2_measurement_files WHERE measurement_id=? ORDER BY created_at,id",
                (item["measurement_id"],)) if Path(f["filename"]).suffix.lower() in (".csv",".tsv",".xls",".xlsx")]
            result.append(item)
        return result


def attach_actuation_source(store, measurement_id, filename, raw):
    kind = _kind(filename)
    _sheets(raw, kind)
    ensure_sample_profile_schema(store)
    with store._db() as db:
        m = store._require(db, "v2_measurements", measurement_id)
        if (m["technique"], m["method"]) != ("DMA", "other"):
            raise ValueError("Use a DMA / other measurement for thermal actuation")
    file_id = attach_measurement_file(store, measurement_id, filename, raw, {"purpose":"lce_thermal_actuation"})
    return {"file_id": file_id}


def _source(store, file_id):
    ensure_sample_profile_schema(store)
    with store._db() as db:
        row = db.execute("""
            SELECT f.id AS file_id,f.filename,f.sha256,f.byte_count,f.metadata_json,
                   m.id AS measurement_id,m.technique,m.method,m.conditions_json,
                   s.id AS specimen_id,s.label AS specimen_label,s.metadata_json AS specimen_metadata_json,
                   sa.id AS sample_id,sa.name AS sample_name,p.id AS project_id,p.name AS project_name
              FROM v2_measurement_files f JOIN v2_measurements m ON m.id=f.measurement_id
              JOIN v2_specimens s ON s.id=m.specimen_id JOIN samples sa ON sa.id=s.sample_id
              JOIN projects p ON p.id=sa.project_id WHERE f.id=?
        """, (file_id,)).fetchone()
    if row is None:
        raise KeyError("Measurement file not found")
    source = dict(row)
    if (source["technique"], source["method"]) != ("DMA", "other"):
        raise ValueError("Use a DMA / other measurement for thermal actuation")
    source["conditions"] = json.loads(source.pop("conditions_json"))
    source["file_metadata"] = json.loads(source.pop("metadata_json"))
    source["specimen_metadata"] = json.loads(source.pop("specimen_metadata_json"))
    raw = get_measurement_file(store, file_id)
    if hashlib.sha256(raw).hexdigest() != source["sha256"] or len(raw) != source["byte_count"]:
        raise IOError("Source changed during read")
    return source, raw, _kind(source["filename"])


def inspect_actuation_source(store, file_id, sheet=None, delimiter=",", from_row=1):
    source, raw, kind = _source(store, file_id)
    sheets = _sheets(raw, kind)
    if sheets and sheet is None:
        sheet = sheets[0]
    if not _integer(from_row) or not 1 <= from_row <= MAX_ROWS:
        raise ValueError("Preview start row must be 1–50000")
    table = _table(raw, kind, sheet, delimiter)
    # Display stringified cells only; unsupported dates/booleans never become numbers.
    return {"source":source,"sheets":sheets,"sheet":sheet,"last_row":table[-1][0] if table else 0,
            "rows":[{"row":n,"cells":["" if v is None else str(v)[:200] for v in r]}
                    for n,r in table if n >= from_row][:12]}


def actuation_workbook_layout(store, file_id):
    """Sheet order, actual row count and preview of leading rows for mapping review."""
    source, raw, kind = _source(store, file_id)
    _sheets(raw, kind)
    if kind not in (".xls", ".xlsx"):
        raise ValueError("Workbook layout is only available for Excel sources")
    layout = []
    try:
        with _open_workbook(raw, kind) as (book, sheets):
            for sheet in sheets:
                count = 0
                leading = []
                # Count real rows; cap per sheet in _excel_table.
                for n, values in _excel_table(book, kind, sheet):
                    count = n
                    if n <= 4:
                        leading.append(["" if v is None else str(v)[:100] for v in values])
                layout.append({"sheet":sheet,"last_row":count,"leading_rows":leading})
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Cannot inspect workbook layout") from exc
    return {"source":source,"sheets":layout}


def _number(cell, row, decimal):
    if isinstance(cell, str):
        cell = cell.strip()
        if decimal == ",":
            if "." in cell:
                raise ValueError(f"Row {row}: decimal comma selected; no thousands separators")
            cell = cell.replace(",", ".")
        try:
            cell = float(cell)
        except ValueError as exc:
            raise ValueError(f"Row {row}: mapped cells must contain numeric measurements") from exc
    if not _finite(cell):
        raise ValueError(f"Row {row}: mapped cells must contain finite numeric measurements")
    return float(cell)


def _check_mapping(*, sheet, delimiter, decimal, first_row, last_row, time_column, temperature_column, length_column,
                   time_unit, temperature_unit, length_unit):
    if decimal not in (".", ",") or delimiter not in (",",";","\t"):
        raise ValueError("Select decimal point or comma and a supported delimiter")
    if not _integer(first_row) or not _integer(last_row) or not 1 <= first_row <= last_row <= MAX_ROWS:
        raise ValueError("Select inclusive first/last source rows")
    cols = [time_column, temperature_column, length_column]
    if any(not _integer(c) or not 1 <= c <= MAX_COLUMNS for c in cols) or len(set(cols)) != 3:
        raise ValueError("Map three distinct source columns (1-based)")
    if time_unit not in ("s","min","h") or temperature_unit not in ("C","K") or length_unit not in ("mm","cm","um"):
        raise ValueError("Select explicit time, temperature and absolute length units")


def check_sheet_sequence(names, sheets):
    """`names` must follow each other in the workbook, whose sheets are `sheets` in their original order."""
    indices=[sheets.index(n) for n in names]
    if any(b!=a+1 for a,b in zip(indices,indices[1:])):
        raise ValueError("Select a contiguous sequence of sheets in original workbook order")


def trace_from_tables(source, mapping, tables):
    """The normalized trace of rows that are already read; needs no library.

    `tables` yields (sheet name or None, first row, last row, [(row number, cells), ...]) in acquisition order. A mapping with
    `sheet_ranges` joins several sheets into one trace.
    """
    multi = "sheet_ranges" in mapping
    _check_mapping(**{k:v for k,v in mapping.items() if k != "sheet_ranges"})
    decimal = mapping["decimal"]
    cols = [mapping[k] for k in ("time_column","temperature_column","length_column")]
    time_unit, temperature_unit, length_unit = (mapping[k] for k in ("time_unit","temperature_unit","length_unit"))
    points = []
    skipped = []
    skipped_locations = []
    segments = []
    def consume(table, name, first, last):
        first_found = last_found = False
        begin = len(points)+1
        for n,r in table:
            if n < first or n > last:
                continue
            first_found |= n == first
            last_found |= n == last
            location = f"{name}, row {n}" if name is not None else n
            if all(v is None or (isinstance(v,str) and not v.strip()) for v in r):
                if not multi:
                    skipped.append(n)
                else:
                    skipped_locations.append({"sheet":name,"row":n})
                continue
            if len(r) < max(cols):
                raise ValueError(f"Row {location}: mapped column missing")
            t,T,L = (_number(r[c-1],location,decimal) for c in cols)
            t *= {"s":1,"min":60,"h":3600}[time_unit]
            T -= 273.15 if temperature_unit=="K" else 0
            L *= {"mm":1,"cm":10,"um":.001}[length_unit]
            if not (0 <= t <= 1e15 and -273.15 < T <= 2000 and 1e-9 <= L <= 1e6):
                raise ValueError(f"Row {location}: nonphysical or unsupported time/temperature/absolute length")
            if points and t <= points[-1]["time_s"]:
                raise ValueError(f"Row {location}: time must be strictly increasing across all selected rows; choose global time, no sorting or reset repair")
            point={"index":len(points)+1,"source_row":n,"time_s":t,"temperature_c":T,"length_mm":L}
            if multi:
                point["source_sheet"]=name
            points.append(point)
        if not first_found or not last_found:
            raise ValueError(f"Selected row range is outside recorded source rows: {name or 'text file'}")
        if multi:
            if len(points)<begin:
                raise ValueError(f"No nonblank observations in {name}")
            segments.append({"sheet":name,"first_index":begin,"last_index":len(points),"first_row":first,"last_row":last})
    for name, first, last, rows in tables:
        consume(rows, name, first, last)
    if len(points) < 3:
        raise ValueError("At least three complete observations required")
    trace={"source":source,"mapping":mapping,"points":points,"skipped_blank_rows":skipped}
    if multi:
        trace.update(sheet_segments=segments,skipped_blank_locations=skipped_locations)
    trace["trace_digest"]=_digest(trace)
    return trace


def actuation_trace(store, file_id, *, sheet, delimiter, decimal, first_row, last_row,
                    time_column, temperature_column, length_column, time_unit, temperature_unit, length_unit,
                    sheet_ranges=None):
    source, raw, kind = _source(store, file_id)
    mapping = {"sheet":sheet,"delimiter":delimiter,"decimal":decimal,"first_row":first_row,"last_row":last_row,
               "time_column":time_column,"temperature_column":temperature_column,"length_column":length_column,
               "time_unit":time_unit,"temperature_unit":temperature_unit,"length_unit":length_unit}
    _check_mapping(**mapping)
    if sheet_ranges is None:
        trace = trace_from_tables(source, mapping, [(None,first_row,last_row,_table(raw, kind, sheet, delimiter))])
    else:
        if sheet is not None or kind not in (".xls",".xlsx"):
            raise ValueError("Multi-sheet mode requires an Excel workbook and no single sheet selection")
        if len(raw)>MAX_BYTES:
            raise ValueError("Workbook exceeds 64 MiB")
        if not isinstance(sheet_ranges,list) or not 2<=len(sheet_ranges)<=MAX_WORKBOOK_SHEETS:
            raise ValueError("Select 2–100 named sheet ranges")
        normalized=[]
        for r in sheet_ranges:
            if not isinstance(r,dict) or set(r)!={"sheet","first_row","last_row"}:
                raise ValueError("Each range requires sheet and inclusive first/last row")
            n,a,b=r["sheet"],r["first_row"],r["last_row"]
            if not isinstance(n,str) or not _integer(a) or not _integer(b) or not 1<=a<=b<=MAX_ROWS:
                raise ValueError("Invalid sheet range")
            normalized.append({"sheet":n,"first_row":a,"last_row":b})
        if (first_row,last_row)!=(normalized[0]["first_row"],normalized[0]["last_row"]):
            raise ValueError("Top-level row range must match the first selected sheet range")
        if sum(r["last_row"]-r["first_row"]+1 for r in normalized)>MAX_WORKBOOK_ROWS:
            raise ValueError("Selected workbook ranges exceed 300,000 rows; divide into separate protocol series")
        try:
            with _open_workbook(raw,kind) as (book,sheets):
                if not 1<=len(sheets)<=MAX_WORKBOOK_SHEETS:
                    raise ValueError("Workbook must have 1–100 sheets")
                names=[r["sheet"] for r in normalized]
                if any(n not in sheets for n in names) or len(set(names))!=len(names):
                    raise ValueError("Select unique, existing sheet names")
                check_sheet_sequence(names,sheets)
                trace=trace_from_tables(source,{**mapping,"sheet_ranges":normalized},
                    ((r["sheet"],r["first_row"],r["last_row"],_excel_table(book,kind,r["sheet"])) for r in normalized))
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("Cannot read selected workbook ranges") from exc
    return trace


def propose_sheet_pairs(trace, first_cycle_number=1):
    """Operator-selected adjacent heating/cooling sheet pairs, never inferred from labels."""
    segments=trace.get("sheet_segments",[])
    if not _integer(first_cycle_number) or not 1<=first_cycle_number<=999_900:
        raise ValueError("Enter the original first cycle number")
    if len(segments)<2 or len(segments)%2:
        raise ValueError("Sheet-pair proposals require an even number of selected sheets")
    cycles=[]
    points=trace["points"]
    for i in range(0,len(segments),2):
        a,b=segments[i:i+2]
        start,hot,end=a["first_index"],a["last_index"],b["last_index"]
        if not start<hot<end:
            raise ValueError("Each proposed heating sheet needs at least two observations")
        if not (points[start-1]["temperature_c"] < points[hot-1]["temperature_c"] and
                points[end-1]["temperature_c"] < points[hot-1]["temperature_c"]):
            raise ValueError(f"Pair {a['sheet']} / {b['sheet']} has incompatible endpoint temperatures; define endpoints manually")
        cycles.append({"number":first_cycle_number+i//2,"start":start,"hot":hot,"end":end,
                       "included":True,"reason":"","cumulative_hold_h":None})
    return {"cycles":cycles,"note":"Each adjacent pair: first and last observation of heating sheet; final observation of cooling sheet. Review endpoints/actual temperatures; no extrema or dwell inference."}


def propose_cycles(points, cold_threshold_c, hot_threshold_c):
    if not (_finite(cold_threshold_c) and _finite(hot_threshold_c) and cold_threshold_c < hot_threshold_c):
        raise ValueError("Choose increasing cold/hot thresholds")
    # Last observed cold point before hot threshold, last hot point before
    # return to cold, first cold return. Unfinished final excursion is not a cycle.
    start = hot = None
    result = []
    for p in points:
        i,T = p["index"],p["temperature_c"]
        if T <= cold_threshold_c:
            if start is not None and hot is not None:
                result.append({"number":len(result)+1,"start":start,"hot":hot,"end":i,
                               "included":True,"reason":"","cumulative_hold_h":None})
                if len(result)>MAX_CYCLES:
                    raise ValueError("More than 500 cycle candidates; narrow the mapped rows")
            start,hot=i,None
        elif T >= hot_threshold_c and start is not None:
            hot=i
    return {"cycles":result,"unfinished_excursion":hot is not None,
            "note":"Threshold proposals only: last cold, last hot, first cold return. Inspect/edit endpoints before confirmation."}


def build_actuation_report(store, file_id, mapping, expected_trace_digest, series_kind, cycles):
    trace=actuation_trace(store,file_id,**mapping)
    if trace["trace_digest"] != expected_trace_digest:
        raise ValueError("Source or mapping changed since trace review")
    return report_from_trace(trace, series_kind, cycles)


def report_from_trace(trace, series_kind, cycles):
    """The cycle report of a trace; needs no library."""
    if series_kind not in ("continuous_cycles","thermal_stability"):
        raise ValueError("Choose a separate continuous-cycle or thermal-stability series")
    if not isinstance(cycles,list) or not 1 <= len(cycles) <= MAX_CYCLES:
        raise ValueError("Define 1–500 cycles")
    points=trace["points"]
    rows=[]
    warnings=[]
    last_end=last_number=0
    last_hold=-1.0
    for c in cycles:
        try:
            number,start,hot,end = (c[k] for k in ("number","start","hot","end"))
            included,reason,hold = (c[k] for k in ("included","reason","cumulative_hold_h"))
        except (KeyError,TypeError) as exc:
            raise ValueError("Each cycle requires number, three endpoints, inclusion, reason and hold field") from exc
        if not all(_integer(v) for v in (number,start,hot,end)) or not (last_number < number <= 1_000_000 and
                   max(1,last_end) <= start < hot < end <= len(points)):
            raise ValueError("Cycle numbers and measured endpoints must increase, without overlap (shared cold boundary allowed)")
        if type(included) is not bool or not isinstance(reason,str) or len(reason)>500 or (not included and not reason.strip()):
            raise ValueError("Excluded cycles require a reason; inclusion must be explicit")
        if series_kind=="thermal_stability":
            if not _finite(hold) or not 0 <= hold <= 1e9 or hold <= last_hold:
                raise ValueError("Stability cycles need increasing nonnegative operator-recorded cumulative hold hours")
            last_hold=hold
        elif hold is not None:
            raise ValueError("Continuous cycling must not contain thermal-stability dwell hours")
        a,b,d=(points[i-1] for i in (start,hot,end))
        L,H,E=(p["length_mm"] for p in (a,b,d))
        Ta,Tb,Td=(p["temperature_c"] for p in (a,b,d))
        if not Ta < Tb or not Td < Tb:
            raise ValueError(f"Cycle {number}: hot endpoint must be warmer than both cold endpoints")
        if abs(Ta-Td)>2:
            warnings.append(f"Cycle {number}: cold endpoint temperatures differ by >2 °C; drift may include temperature effects (review heuristic).")
        if Tb < max(p["temperature_c"] for p in points[start-1:end])-2:
            warnings.append(f"Cycle {number}: selected hot endpoint is >2 °C below cycle maximum; confirm protocol endpoint.")
        if rows and start>last_end+1:
            warnings.append(f"Cycle {number}: unassigned observations between cycles; no automatic dwell calculation.")
        rows.append({"number":number,"start":start,"hot":hot,"end":end,"included":included,"reason":reason.strip(),
                     "cumulative_hold_h":hold,"cold_start":a,"hot_endpoint":b,"cold_end":d,
                     "cold_reference_contraction_pct":100*(L-H)/L,
                     "hot_reference_amplitude_pct":100*(L-H)/H,
                     "cold_end_drift_pct":100*(E-L)/L,
                     "duration_s":d["time_s"]-a["time_s"]})
        last_number,last_end=number,end
    selected=[r for r in rows if r["included"]]
    if not selected:
        raise ValueError("Include at least one cycle")
    baseline=selected[0]["cold_reference_contraction_pct"]
    if baseline <= 0:
        warnings.append("First included cycle is non-contracting; contraction retention is undefined.")
    for r in rows:
        r["retention_pct"] = 100*r["cold_reference_contraction_pct"]/baseline if r["included"] and baseline>0 else None
    vals=[r["cold_reference_contraction_pct"] for r in selected]
    report={"format":FORMAT,"trace":trace,"series_kind":series_kind,"cycles":rows,
            "summary":{"included_count":len(selected),"excluded_count":len(rows)-len(selected),
                       "first_included_cycle":selected[0]["number"],"mean_cold_reference_contraction_pct":sum(vals)/len(vals),
                       "min_cold_reference_contraction_pct":min(vals),"max_cold_reference_contraction_pct":max(vals)},
            "warnings":warnings,"limitations":LIMITATIONS}
    report["preview_digest"]=_digest(report)
    return report


def _ensure_schema(store):
    ensure_sample_profile_schema(store)
    with store._db() as db:
        db.executescript("""
          CREATE TABLE IF NOT EXISTS v2_actuation_reports(
            id TEXT PRIMARY KEY,name TEXT NOT NULL,created_at TEXT NOT NULL,
            file_id TEXT NOT NULL REFERENCES v2_measurement_files(id),snapshot_json TEXT NOT NULL
          );
          CREATE TRIGGER IF NOT EXISTS v2_actuation_no_update BEFORE UPDATE ON v2_actuation_reports
          BEGIN SELECT RAISE(ABORT,'Actuation reports are immutable'); END;
          CREATE TRIGGER IF NOT EXISTS v2_actuation_no_delete BEFORE DELETE ON v2_actuation_reports
          BEGIN SELECT RAISE(ABORT,'Actuation reports are immutable'); END;
        """)


def save_actuation_report(store, name, expected_preview_digest, confirmed, warnings_acknowledged, **settings):
    if not isinstance(name,str) or not 1 <= len(name.strip()) <= 200 or confirmed is not True:
        raise ValueError("Name and explicit endpoint/absolute-gauge/protocol confirmation required")
    report=build_actuation_report(store,**settings)
    if report["preview_digest"] != expected_preview_digest:
        raise ValueError("Cycle settings changed since preview; inspect again")
    if report["warnings"] and warnings_acknowledged is not True:
        raise ValueError("Read and acknowledge the displayed warnings")
    report.update(id=_id(),name=name.strip(),created_at=_now(),confirmation={
        "absolute_gauge_length_endpoints_and_protocol_confirmed":True,"warnings_acknowledged":warnings_acknowledged is True})
    report["snapshot_digest"]=_digest(report)
    _ensure_schema(store)
    with store._db() as db:
        db.execute("INSERT INTO v2_actuation_reports VALUES (?,?,?,?,?)",
                   (report["id"],report["name"],report["created_at"],settings["file_id"],_json(report)))
    return report


def list_actuation_reports(store):
    _ensure_schema(store)
    with store._db() as db:
        return [dict(r) for r in db.execute("SELECT id,name,created_at,file_id FROM v2_actuation_reports ORDER BY created_at DESC,id")]


def get_actuation_report(store, report_id):
    _ensure_schema(store)
    with store._db() as db:
        record=store._require(db,"v2_actuation_reports",report_id)
    try:
        report=json.loads(record["snapshot_json"])
        digest=report.pop("snapshot_digest")
        if _digest(report)!=digest or any(record[k]!=report[k] for k in ("id","name","created_at")):
            raise IOError("Actuation snapshot integrity check failed")
        report["snapshot_digest"]=digest
        source=report["trace"]["source"]
        if record["file_id"]!=source["file_id"]:
            raise IOError("Actuation source binding failed")
        raw=get_measurement_file(store,source["file_id"])
        if hashlib.sha256(raw).hexdigest()!=source["sha256"] or len(raw)!=source["byte_count"]:
            raise IOError("Actuation source integrity check failed")
    except (KeyError,ValueError,TypeError) as exc:
        raise IOError("Saved actuation report is missing or malformed") from exc
    return report


def actuation_csv(report, *, points=False):
    """Cycle-level report or full normalized trace; original file retained separately."""
    buf=io.StringIO(newline="")
    writer=csv.writer(buf)
    trace=report["trace"]
    source=trace["source"]
    metadata=("report_id","report_name","sample","specimen","file_id","source_sha256","filename","series_kind",
              "mapping_json","conditions_json","preview_digest")
    prefix=(report["id"],report["name"],source["sample_name"],source["specimen_label"],source["file_id"],
            source["sha256"],source["filename"],report["series_kind"],_json(trace["mapping"]),_json(source["conditions"]),report["preview_digest"])
    def safe(v):
        return "'"+v if isinstance(v,str) and v and (v.lstrip().startswith(("=","+","-","@")) or v[0] in "\t\r\n") else v
    if points:
        multi="sheet_segments" in trace
        keys=("index",*(("source_sheet",) if multi else ()),"source_row","time_s","temperature_c","length_mm")
        # Large multisheet traces must not repeat a lengthy range list (or
        # conditions JSON) hundreds of thousands of times. The frozen full
        # JSON and cycle CSV retain that exact metadata, keyed by digest.
        if multi:
            metadata=metadata[:8]+("preview_digest",)
            prefix=prefix[:8]+(report["preview_digest"],)
        writer.writerow((*metadata,*keys))
        for p in trace["points"]:
            writer.writerow([safe(v) for v in (*prefix,*(p[k] for k in keys))])
    else:
        keys=("number","included","reason","cumulative_hold_h","start","hot","end","cold_reference_contraction_pct",
              "hot_reference_amplitude_pct","cold_end_drift_pct","retention_pct","duration_s")
        endpoints=("cold_start","hot_endpoint","cold_end")
        measures=(*(("source_sheet",) if "sheet_segments" in trace else ()),"source_row","time_s","temperature_c","length_mm")
        writer.writerow((*metadata,*keys,*(f"{e}_{m}" for e in endpoints for m in measures)))
        for c in report["cycles"]:
            writer.writerow([safe(v) for v in (*prefix,*(c[k] for k in keys),*(c[e][m] for e in endpoints for m in measures))])
    return buf.getvalue().encode()
