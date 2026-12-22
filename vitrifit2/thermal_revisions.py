"""Persist workbook analyses as immutable thermal workspace revisions."""
from __future__ import annotations

from uuid import uuid4

from . import numeric_dataset as nd, numeric_thermal as nt
from .persistence import _json, _now
from .thermal_workflow import _ensure_workspace_schema, get_thermal_workspace_analysis


def save(store, dataset_id, specimen_id, config, expected_digest):
    rec = nd.get_dataset(store, dataset_id)
    result = nt.analyze(rec["dataset"], config)
    if result["digest"] != expected_digest:
        raise ValueError("The plotted dataset or settings changed. Analyze again before saving.")
    tech = result["technique"]
    method = {"DSC": "calorimetry", "FTIR": "spectrum"}.get(tech, "temperature_ramp")
    pin = {k:rec[k] for k in ("dataset_sha256", "source_sha256", "sample_id", "title")}
    pin.update(dataset_id=dataset_id, specimen_id=specimen_id, analysis_method=result["method"])
    _ensure_workspace_schema(store)
    stamp, aid = _now(), uuid4().hex
    with store._db() as db:
        db.execute("BEGIN IMMEDIATE")
        specimen = store._require(db, "v2_specimens", specimen_id)
        if specimen["sample_id"] != rec["sample_id"]:
            raise ValueError("Choose a specimen of the dataset's saved sample")
        # A workbook revision references the same verified source bytes as its
        # dataset. Use one measurement/file per dataset, specimen and technique.
        prior = db.execute("""
            SELECT a.measurement_id, a.file_id FROM v2_thermal_workspace_analyses a
            JOIN v2_measurements m ON m.id=a.measurement_id
            WHERE m.specimen_id=? AND m.technique=? AND a.algorithm_version=?
              AND json_extract(a.config_json,'$.dataset_id')=? ORDER BY a.rowid DESC LIMIT 1
        """, (specimen_id,tech,nt.VERSION,dataset_id)).fetchone()
        if prior:
            mid, fid = prior["measurement_id"], prior["file_id"]
        else:
            mid, fid = uuid4().hex, uuid4().hex
            db.execute("INSERT INTO v2_measurements VALUES (?,?,?,?,?,?)",
                       (mid, specimen_id, tech, method, _json({"workbook_dataset":dataset_id}), stamp))
            db.execute("INSERT INTO v2_measurement_files VALUES (?,?,?,?,?,?,?)",
                       (fid, mid, rec["source_name"] or "workbook.json", rec["source_sha256"],
                        rec["source_bytes"], _json({"dataset_id":dataset_id}), stamp))
        # A plateau is a separate result, not a revision of a tan delta peak. In DSC and TGA a result from
        # another pass (second heating, for example) is also separate, so the parent must share rows.
        parent = db.execute("""
            SELECT id FROM v2_thermal_workspace_analyses
            WHERE measurement_id=? AND algorithm_version=? AND json_extract(config_json,'$.analysis_method')=?
              AND (? IN ('DMA','FTIR') OR (json_extract(results_json,'$.config.first')<=? AND json_extract(results_json,'$.config.last')>=?))
            ORDER BY rowid DESC LIMIT 1
        """, (mid,nt.VERSION,result["method"],tech,config.get("last"),config.get("first"))).fetchone()
        label = f"{tech} · {result.get('label') or result['metrics'][0]['name']} · {rec['title']}"[:120]
        db.execute("INSERT INTO v2_thermal_workspace_analyses VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (aid, mid, fid, parent["id"] if parent else None, method, nt.VERSION, label,
                    _json(pin), _json(result), stamp))
    return reopen(store, aid)


def reopen(store, aid):
    record = get_thermal_workspace_analysis(store, aid)
    if record["algorithm_version"] != nt.VERSION:
        raise ValueError("Select a saved workbook thermal revision")
    pin, data = record["config"], record["results"]
    rec = nd.get_dataset(store, pin["dataset_id"])
    if (any(pin[k] != rec[k] for k in ("dataset_sha256","source_sha256","sample_id"))
            or record["source_sha256"] != rec["source_sha256"]
            or pin["analysis_method"] != data["method"] or data["algorithm"] != nt.VERSION
            or data["dataset_sha256"] != rec["dataset_sha256"]
            or data["digest"] != nt.digest({k:v for k,v in data.items() if k != "digest"})):
        raise ValueError("Thermal revision does not match the saved workbook or report")
    return {**pin, **data, "analysis_id":aid, "parent_id":record["parent_id"], "created_at":record["created_at"]}


def history(store, sample_id):
    _ensure_workspace_schema(store)
    with store._db() as db:
        return [dict(row) for row in db.execute("""
            SELECT a.id,a.measurement_id,m.technique,a.label,a.created_at,s.label AS specimen FROM v2_thermal_workspace_analyses a
            JOIN v2_measurements m ON m.id=a.measurement_id JOIN v2_specimens s ON s.id=m.specimen_id
            WHERE s.sample_id=? AND a.algorithm_version=? ORDER BY a.rowid DESC
        """, (sample_id,nt.VERSION))]


def verify_curve(store, trace, technique, cache):
    pin = trace["pin"]
    key = pin.get("analysis_id")
    if not key:
        if pin.get("dataset_id"):
            rec = nd.get_dataset(store, pin["dataset_id"])
            if pin.get("dataset_sha256") != rec["dataset_sha256"]:
                raise ValueError("Workbook identity mismatch")
        return
    if key not in cache:
        cache[key] = reopen(store,key)
    saved = cache[key]
    index = pin.get("series_index")
    vectors = {"series","rows"}
    if technique in ("TGA", "FTIR") and "construction" not in pin:
        # Exact construction details live in the immutable, digest-checked revision.
        vectors.add("construction")
    if (technique != saved["technique"] or type(index) is not int or not 0 <= index < len(saved["series"])
            or any(v != pin.get(k) for k,v in saved.items() if k not in vectors)):
        raise ValueError("Figure does not match the thermal analysis revision")
    series = saved["series"][index]
    if (any(series[k] != trace[k] for k in ("role","x","y","rows"))
            or trace["xUnit"] != saved.get("x_unit", "°C") or trace["yUnit"] != series["unit"]):
        raise ValueError("Figure coordinates differ from the saved thermal result")
