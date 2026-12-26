"""Independent thermal exposure series from pinned, reviewed actuation cycles.

Different acquisitions are not stitched into a fabricated timeline. Exposure
is an operator-recorded protocol variable; repeated cycles are not replicates.
"""
from __future__ import annotations

import csv
import io
import json
import math

from .actuation import get_actuation_report, list_actuation_reports, _digest
from .persistence import _id, _json, _now

FORMAT="vitrifit2-actuation-stability-series-v1"
MAX_ENTRIES=100
UNITS={"s":1/3600,"min":1/60,"h":1}
LIMITATIONS=[
    "A series is one physical specimen and one explicitly selected zero-exposure reference cycle. Separate specimens are not pooled.",
    "Exposure is protocol-recorded hot dwell, not instrument elapsed time or ramp duration. Incremental values accumulate even at excluded entries; cumulative values are used as supplied.",
    "The original cycle number, source report, measured endpoints, inclusion status and source-reported dwell are preserved. Retention uses the reviewed cold-reference contraction of the chosen baseline, not an assumed initial length.",
    "Cold-start length change is relative to the baseline cold-start gauge length; different cold temperatures, load, direction or gauge marks can confound it. Reported values are descriptive, not proof of degradation, equilibrium or independent replicate statistics.",
    "No merging of raw timestamps, interpolation, lifetime fitting or automatic assignment of hold duration. Review source conditions and actual temperature history.",
]


def _finite(value):
    try:
        return type(value) in (int,float) and math.isfinite(value)
    except OverflowError:
        return False


def stability_source(store,report_id):
    r=get_actuation_report(store,report_id)
    return {"report_id":r["id"],"name":r["name"],"series_kind":r["series_kind"],
            "snapshot_digest":r["snapshot_digest"],"source":r["trace"]["source"],
            "cycles":[{k:c[k] for k in ("number","included","reason","cumulative_hold_h",
                                      "cold_reference_contraction_pct","hot_reference_amplitude_pct",
                                      "cold_start","hot_endpoint","cold_end")} for c in r["cycles"]]}


def _cycle_ranges(report,cycle):
    # Match raw coordinates, not normalized indices which differ between
    # mappings/revisions. The raw SHA identifies byte-identical attachments.
    ranges={}
    trace=report["trace"]
    for p in trace["points"][cycle["start"]-1:cycle["end"]]:
        sheet=p.get("source_sheet",trace["mapping"].get("sheet"))
        row=p["source_row"]
        if sheet in ranges:
            ranges[sheet][1]=row
        else:
            ranges[sheet]=[row,row]
    return ranges


def _project_report(store, report_id):
    """Keep only compact cycle evidence, not potentially huge traces in cache."""
    return compact_report(get_actuation_report(store,report_id))


def compact_report(r):
    return {"id":r["id"],"name":r["name"],"series_kind":r["series_kind"],
            "snapshot_digest":r["snapshot_digest"],"source":r["trace"]["source"],
            "mapping":r["trace"]["mapping"],
            "cycles":[{**c,"raw_ranges":_cycle_ranges(r,c)} for c in r["cycles"]]}



def _validate_workbook_order(order_edges, selected_sheet_sets):
    """Reject reversals only where a reviewed global-time mapping proves order.

    A single-sheet mapping establishes no relationship to other sheets; sheet
    labels and independent acquisitions are not timestamps. Adjacent sheets
    from the same pinned multi-sheet mapping establish order, including when
    overlapping mappings jointly cover a longer sequence of one raw workbook.
    """
    for sha, selections in selected_sheet_sets.items():
        edges = order_edges.get(sha, {})
        if not edges:
            continue
        # The source parser already verifies original workbook order and
        # strictly increasing global time over every multi-sheet selection.
        successors = {}
        for sheet in edges:
            reachable = set()
            stack = list(edges[sheet])
            while stack:
                nxt = stack.pop()
                if nxt not in reachable:
                    reachable.add(nxt)
                    stack.extend(edges.get(nxt, ()))
            successors[sheet] = reachable
        seen = set()
        for sheets in selections:
            if any(seen.intersection(successors.get(sheet, ())) for sheet in sheets):
                raise ValueError("Same-workbook cycles are not in acquisition order")
            seen.update(sheets)


def build_stability_series(store, *, entries, exposure_kind, exposure_unit):
    return stability_from_reports(lambda rid: _project_report(store,rid), entries=entries,
                                  exposure_kind=exposure_kind, exposure_unit=exposure_unit)


def stability_from_reports(load, *, entries, exposure_kind, exposure_unit):
    """The series from reports that `load(report_id)` returns as compact_report; needs no library."""
    if exposure_kind not in ("incremental","cumulative") or exposure_unit not in UNITS:
        raise ValueError("Choose incremental or cumulative exposure and explicit s, min or h units")
    if not isinstance(entries,list) or not 2<=len(entries)<=MAX_ENTRIES:
        raise ValueError("Select 2–100 ordered cycle entries including a zero-exposure reference")

    cache={}
    seen_cycles=set()
    used_ranges={}
    order_edges={}
    selected_sheet_sets={}
    result=[]
    warnings=[]
    specimen_id=None
    prior_value=0.0
    baseline=None
    for i,e in enumerate(entries):
        try:
            rid,number,value,included,reason=(e[k] for k in ("report_id","cycle_number","hold_value","included","reason"))
        except (KeyError,TypeError) as exc:
            raise ValueError("Each entry requires report ID, original cycle number, exposure, inclusion and reason") from exc
        if not isinstance(rid,str) or type(number) is not int or number<1 or (rid,number) in seen_cycles:
            raise ValueError("Choose each existing report cycle at most once")
        seen_cycles.add((rid,number))
        if not _finite(value) or value<0 or value*UNITS[exposure_unit]>1e9:
            raise ValueError("Exposure must be finite, nonnegative and at most 1e9 hours")
        if type(included) is not bool or not isinstance(reason,str) or len(reason)>500 or (not included and not reason.strip()):
            raise ValueError("Excluded entries need an explicit reason")
        if i==0:
            if value!=0 or not included:
                raise ValueError("First entry must be the included zero-exposure baseline")
            cumulative=0.0
        else:
            if value<=0:
                raise ValueError("Every non-baseline exposure must be positive")
            cumulative=math.fsum((prior_value,float(value))) if exposure_kind=="incremental" else float(value)
            if not math.isfinite(cumulative) or cumulative<=prior_value or cumulative*UNITS[exposure_unit]>1e9:
                raise ValueError("Cumulative exposure must be strictly increasing and at most 1e9 hours")
        prior_value=cumulative
        if rid not in cache:
            cache[rid]=load(rid)
        report=cache[rid]
        source=report["source"]
        if specimen_id is None:
            specimen_id=source["specimen_id"]
        elif source["specimen_id"]!=specimen_id:
            raise ValueError("A thermal stability series must use the same physical specimen")
        cycle=next((c for c in report["cycles"] if c["number"]==number),None)
        if cycle is None:
            raise ValueError("Selected original cycle number is not in the saved report")
        if included and not cycle["included"]:
            raise ValueError("A cycle excluded in its source report cannot be re-included here")
        # Prevent reusing the same observation block via a different revision
        # or duplicate raw attachment. One shared boundary is allowed only
        # if it is the prior interval's last and the new interval's first.
        ranges=cycle["raw_ranges"]
        sha=source["sha256"]
        # Use only sheet sequence evidence that was explicitly mapped and
        # validated in the pinned source report; do not infer from tab names.
        if report["mapping"].get("sheet_ranges"):
            edges=order_edges.setdefault(sha,{})
            sheets=[r["sheet"] for r in report["mapping"]["sheet_ranges"]]
            for first,second in zip(sheets,sheets[1:]):
                edges.setdefault(first,set()).add(second)
        selected_sheet_sets.setdefault(sha,[]).append(set(ranges))
        for sheet,(start,end) in ranges.items():
            key=(source["sha256"],sheet)
            previous=used_ranges.setdefault(key,[])
            for a,b in previous:
                if start<b and a<end or (start==end and a<=start<=b) or (a==b and start<=a<=end):
                    raise ValueError("Selected cycles overlap raw source rows (including across reports); choose distinct measurements")
                if start==b and end>start:
                    continue
                if end==a:
                    raise ValueError("Same-sheet cycles are not in acquisition order")
                if end<a:
                    raise ValueError("Same-sheet cycles are not in acquisition order")
            previous.append((start,end))
        row={
            "position":i+1,"report_id":rid,"report_name":report["name"],"report_snapshot_digest":report["snapshot_digest"],
            "source_series_kind":report["series_kind"],"source":source,"source_mapping":report["mapping"],"source_cycle_number":number,
            "source_included":cycle["included"],"source_exclusion_reason":cycle["reason"],
            "source_cumulative_hold_h":cycle["cumulative_hold_h"],
            "hold_value":float(value),"cumulative_hold_value":cumulative,
            "cumulative_hold_h":cumulative*UNITS[exposure_unit],"included":included,"reason":reason.strip(),
            "cold_start":cycle["cold_start"],"hot_endpoint":cycle["hot_endpoint"],"cold_end":cycle["cold_end"],
            "cold_reference_contraction_pct":cycle["cold_reference_contraction_pct"],
            "hot_reference_amplitude_pct":cycle["hot_reference_amplitude_pct"],
            "cold_end_drift_pct":cycle["cold_end_drift_pct"],
            "raw_ranges":[{"sheet":sheet,"first_row":bounds[0],"last_row":bounds[1]} for sheet,bounds in ranges.items()],
        }
        if baseline is None:
            baseline=row
            if baseline["cold_reference_contraction_pct"]<=0:
                warnings.append("The selected baseline is non-contracting; contraction retention is undefined.")
        else:
            label=f"Entry {i+1}, source cycle {number}"
            if any(abs(row[k]["temperature_c"]-baseline[k]["temperature_c"])>2
                   for k in ("cold_start","hot_endpoint","cold_end")):
                warnings.append(label+": endpoint temperature differs from the baseline by >2 °C (review heuristic).")
            if source["conditions"]!=baseline["source"]["conditions"]:
                warnings.append(label+": recorded measurement conditions differ from baseline; verify load, direction and gauge marks.")
        existing=cycle["cumulative_hold_h"]
        if existing is not None and not math.isclose(existing,row["cumulative_hold_h"],rel_tol=1e-9,abs_tol=1e-8):
            warnings.append(f"Entry {i+1}: entered cumulative exposure differs from source report's recorded hold; verify intended reference/protocol.")
        base_contraction=baseline["cold_reference_contraction_pct"]
        row["retention_pct"]=100*row["cold_reference_contraction_pct"]/base_contraction if included and base_contraction>0 else None
        base_length=baseline["cold_start"]["length_mm"]
        row["cold_start_length_change_pct"]=100*(row["cold_start"]["length_mm"]-base_length)/base_length
        if row["retention_pct"] is not None and not math.isfinite(row["retention_pct"]):
            raise ValueError("Contraction retention exceeds numerical range")
        result.append(row)
    _validate_workbook_order(order_edges,selected_sheet_sets)
    selected=[r for r in result if r["included"]]
    if len(selected)<2:
        raise ValueError("Include the baseline and at least one post-exposure cycle")
    if not baseline["source"]["conditions"]:
        warnings.append("Baseline measurement conditions are not recorded; confirm actual load, gauge and protocol.")
    snapshot={"format":FORMAT,"specimen_id":specimen_id,"exposure_kind":exposure_kind,
              "exposure_unit":exposure_unit,"entries":result,
              "summary":{"included_count":len(selected),"excluded_count":len(result)-len(selected),
                         "source_report_count":len(cache),"baseline_report_id":baseline["report_id"],
                         "baseline_cycle_number":baseline["source_cycle_number"],
                         "last_included_exposure_h":selected[-1]["cumulative_hold_h"],
                         "last_included_retention_pct":selected[-1]["retention_pct"]},
              "warnings":warnings,"limitations":LIMITATIONS}
    snapshot["preview_digest"]=_digest(snapshot)
    return snapshot


def _ensure_schema(store):
    list_actuation_reports(store)
    with store._db() as db:
        db.executescript("""
          CREATE TABLE IF NOT EXISTS v2_actuation_stability_series (
           id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL,
           specimen_id TEXT NOT NULL REFERENCES v2_specimens(id), snapshot_json TEXT NOT NULL
          );
          CREATE TRIGGER IF NOT EXISTS v2_actuation_stability_no_update BEFORE UPDATE ON v2_actuation_stability_series
          BEGIN SELECT RAISE(ABORT,'Stability series are immutable'); END;
          CREATE TRIGGER IF NOT EXISTS v2_actuation_stability_no_delete BEFORE DELETE ON v2_actuation_stability_series
          BEGIN SELECT RAISE(ABORT,'Stability series are immutable'); END;
        """)


def save_stability_series(store,*,name,expected_preview_digest,confirmed,warnings_acknowledged,**draft):
    if not isinstance(name,str) or not 1<=len(name.strip())<=200 or confirmed is not True:
        raise ValueError("Enter series name and confirm actual dwell, specimen, protocol and baseline")
    result=build_stability_series(store,**draft)
    if result["preview_digest"]!=expected_preview_digest:
        raise ValueError("Series settings or source changed since preview")
    if result["warnings"] and warnings_acknowledged is not True:
        raise ValueError("Acknowledge all displayed warnings")
    result.update(id=_id(),name=name.strip(),created_at=_now(),confirmation={
        "specimen_baseline_gauge_and_protocol_dwell_confirmed":True,"warnings_acknowledged":warnings_acknowledged is True})
    result["snapshot_digest"]=_digest(result)
    _ensure_schema(store)
    with store._db() as db:
        db.execute("INSERT INTO v2_actuation_stability_series VALUES (?,?,?,?,?)",
                   (result["id"],result["name"],result["created_at"],result["specimen_id"],_json(result)))
    return result


def list_stability_series(store):
    _ensure_schema(store)
    with store._db() as db:
        return [dict(r) for r in db.execute("SELECT id,name,created_at,specimen_id FROM v2_actuation_stability_series ORDER BY created_at DESC,id")]


def get_stability_series(store,series_id):
    _ensure_schema(store)
    with store._db() as db:
        row=store._require(db,"v2_actuation_stability_series",series_id)
    try:
        result=json.loads(row["snapshot_json"])
        digest=result.pop("snapshot_digest")
        if _digest(result)!=digest or any(row[k]!=result[k] for k in ("id","name","created_at","specimen_id")):
            raise IOError("Stability series snapshot integrity check failed")
        result["snapshot_digest"]=digest
        cache={}
        for e in result["entries"]:
            rid=e["report_id"]
            if rid not in cache:
                cache[rid]=get_actuation_report(store,rid)["snapshot_digest"]
            if cache[rid]!=e["report_snapshot_digest"]:
                raise IOError("Stability series pinned source report integrity check failed")
    except (KeyError,ValueError,TypeError) as exc:
        raise IOError("Saved stability series is missing or malformed") from exc
    return result


def stability_series_csv(result):
    buffer=io.StringIO(newline="")
    writer=csv.writer(buffer)
    columns=("position","report_id","report_name","report_snapshot_digest","source_series_kind","source_cycle_number",
             "source_included","source_exclusion_reason","source_cumulative_hold_h","hold_value","cumulative_hold_value",
             "cumulative_hold_h","included","reason","cold_reference_contraction_pct","hot_reference_amplitude_pct",
             "cold_end_drift_pct","retention_pct","cold_start_length_change_pct")
    ep=("cold_start","hot_endpoint","cold_end")
    keys=("source_row","time_s","temperature_c","length_mm")
    writer.writerow(("series_id","series_name","preview_digest","exposure_kind","exposure_unit","source_file_id",
                     "source_sha256","source_filename","sample","specimen","conditions_json",*columns,
                     *(f"{p}_{k}" for p in ep for k in ("source_sheet",*keys)),"raw_ranges_json"))
    def safe(v):
        return "'"+v if isinstance(v,str) and v and (v.lstrip().startswith(("=","+","-","@")) or v[0] in "\t\r\n") else v
    for r in result["entries"]:
        s=r["source"]
        vals=[result["id"],result["name"],result["preview_digest"],result["exposure_kind"],result["exposure_unit"],
              s["file_id"],s["sha256"],s["filename"],s["sample_name"],s["specimen_label"],_json(s["conditions"]),
              *(r[k] for k in columns),
              *(v for p in ep for v in [r[p].get("source_sheet",r["source_mapping"].get("sheet")),*(r[p][k] for k in keys)]),
              _json(r["raw_ranges"])]
        writer.writerow([safe(v) for v in vals])
    return buffer.getvalue().encode()
