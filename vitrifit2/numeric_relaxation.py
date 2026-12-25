"""CHP-ASSEMBLY-02 (M2): stress-relaxation fit through the shared numeric workspace.

Explicitly selected observations are converted to seconds, absolute MPa and °C for the existing engine.
The source dataset, original file, selected workbook rows and conversion factors stay pinned to the run.

* Quick (unsaved): the checked dataset is re-validated and fitted by the existing engine (science.fit_selected:
  CurveAnalyzer.fit_retained via SelectionProcessor). Nothing is written.
* Save: only from a SAVED numeric dataset. The mapped rows become one canonical relaxation curve through the
  existing store.import_experiment (original input bytes = the dataset's own source blob, unchanged), the window is
  recorded with the existing store.apply_region, and the result is stored with the existing store.save_analysis,
  pinned to that processing revision. The experiment metadata pins the dataset ID, dataset SHA-256, source SHA-256,
  the column mapping and the method settings. No new table, schema or archive format.
"""
from __future__ import annotations

import csv
from decimal import Decimal
import hashlib
import io
import json
import math

import numpy as np

from vitrifit_dma.vendor.kpa_table_import import snapshot
from . import numeric_dataset as nd
from can_relax.core.models import PRONY
from .comparison import _absolute_fit
from .science import fit_selected
from .qualification import NOT_FLAGGED
from can_relax.core.kinetic_inputs import unqualified_reason

ORIGIN = "vitrifit-numeric-dataset-v1"
# Keep the original M2 / WB-02 mapping contract. SR-01 requires an explicit workbook component.
MODELS = ("Single_KWW", "Maxwell")
WORKBOOK_MODELS = (*MODELS, "Dual_KWW", PRONY)
TIME_UNIT, MODULUS_UNIT = "s", "MPa"
MAPPING_KEYS = {"time", "modulus", "temperature_c", "start_s", "end_s", "model", "plateau_mode"}


def _workbook_pairs(dataset, first, last, excluded, time, modulus, ti, gi):
    """Project two explicitly declared columns into WB-IMPORT-01 in source order.

    This transient view has no effect on stored bytes, cell text or request
    hashes. Text and blanks have no numeric value. convert_value still rejects
    a missing selected time or an in-window missing modulus at its original row.
    """
    rows = dataset["rows"][first-1:last]
    def column(rule, index):
        return dict(id=rule["id"], label=rule["name"], quantity=rule["quantity"], unit=rule["from"],
                    values=[r[index] if type(r[index]) in (int, float) else None for r in rows])

    # The workbook accepts Unicode keys. KPA snapshot IDs are ASCII only.
    identity = dataset.get("workbook", {}).get("id", "numeric-v1")
    book = snapshot(hashlib.sha256(identity.encode()).hexdigest(), 0,
                    [str(i) for i in range(first, last+1)],
                    [column(time, ti), column(modulus, gi)], [str(i) for i in excluded])
    masked = set(book["excluded"])
    t, g = book["columns"]
    for row_id, x, y in zip(book["row_ids"], t["values"], g["values"]):
        if row_id not in masked:
            yield int(row_id), x, y


def check_mapping(mapping, dataset):
    """Select workbook rows in source order. The existing engine receives seconds, MPa and °C."""
    if not isinstance(mapping, dict) or set(mapping) - MAPPING_KEYS - {
            "temperature", "temperature_unit", "first_row", "last_row", "excluded_rows", "component", "fixed_plateau_mpa"
    } or not MAPPING_KEYS - {"temperature_c"} <= mapping.keys():
        raise ValueError("Invalid relaxation mapping")
    columns = {c["id"]: c for c in dataset["columns"]}
    time_id, mod_id = mapping["time"], mapping["modulus"]
    if time_id not in columns or mod_id not in columns:
        raise ValueError("The relaxation mapping names an unknown column")
    if time_id == mod_id:
        raise ValueError("Time and modulus must be different columns")
    legacy = "workbook" not in dataset and set(mapping) == MAPPING_KEYS
    time = nd.scientific_column(columns[time_id], "Time", legacy=legacy)
    modulus = nd.scientific_column(columns[mod_id], "Relaxation modulus", legacy=legacy)
    if "temperature_c" in mapping:
        if "temperature" in mapping or "temperature_unit" in mapping:
            raise ValueError("Conflicting temperature declarations. Supply one temperature and unit.")
        temp, unit = mapping["temperature_c"], "°C"
    else:
        temp, unit = mapping.get("temperature"), mapping.get("temperature_unit")
        if temp is None or unit is None:
            raise ValueError("Supply the experimental temperature and its unit (°C or K)")
    temperature = {"value": temp, **nd.conversion("Temperature", unit)}
    temp_c = nd.convert_value(temp, temperature, "Temperature")
    if temperature["from"] == "K":
        # Replicates are grouped by exact temperature. Subtract in decimal so 393.25 K is 120.1 °C, not 120.10000000000002.
        temp_c = float(Decimal(repr(temp)) - Decimal("273.15"))
    if temp_c <= -273.15:
        raise ValueError("Temperature (°C) must be above absolute zero")
    start, end = mapping["start_s"], mapping["end_s"]
    if any(type(x) not in (int, float) or not math.isfinite(x) for x in (start, end)):
        raise ValueError("The time interval needs two finite limits in seconds")
    if start > end:
        raise ValueError("The fit window start must not be after its end")
    series = "workbook" in dataset and "component" in mapping
    if not series and {"component", "fixed_plateau_mpa", "excluded_rows"}.intersection(mapping):
        raise ValueError("These options require a workbook and an explicit time component")
    if mapping["model"] not in (WORKBOOK_MODELS if series else MODELS):
        raise ValueError("This model is not available here; available: " + ", ".join(MODELS))
    if not series and mapping["plateau_mode"] != "Zero":
        raise ValueError("Only plateau mode Zero is available here")

    rows = dataset["rows"]
    first, last = mapping.get("first_row", 1), mapping.get("last_row", len(rows))
    if type(first) is not int or type(last) is not int or not 1 <= first <= last <= len(rows):
        raise ValueError(f"Choose an inclusive row range between 1 and {len(rows)}")
    excluded = mapping.get("excluded_rows", [])
    if (not isinstance(excluded, list) or any(type(i) is not int or not first <= i <= last for i in excluded)
            or len(excluded) != len(set(excluded))):
        raise ValueError("Excluded rows must be unique workbook row numbers within the selected row bounds")
    excluded = set(excluded)
    ti, gi = list(columns).index(time_id), list(columns).index(mod_id)
    clean = {"time": time_id, "modulus": mod_id, "temperature_c": temp_c, "start_s": float(start),
             "end_s": float(end), "model": mapping["model"], "plateau_mode": mapping["plateau_mode"]}
    if series:
        fixed = mapping.get("fixed_plateau_mpa")
        if mapping["plateau_mode"] == "Fixed":
            if type(fixed) not in (int, float) or not math.isfinite(fixed) or fixed < 0:
                raise ValueError("Enter a nonnegative fixed plateau in MPa")
        elif fixed is not None:
            raise ValueError("A plateau value is only valid for a fixed plateau")
        clean.update(component=mapping["component"], excluded_rows=sorted(excluded),
                     fixed_plateau_mpa=float(fixed or 0))
    # Preserve the old full-curve + region representation and request hashes for strict v1 inputs.
    if legacy and time["from"] == TIME_UNIT and modulus["from"] == MODULUS_UNIT:
        t = np.array([r[ti] for r in rows], dtype=float)
        g = np.array([r[gi] for r in rows], dtype=float)
        if np.any(t < 0):
            raise ValueError("The time column has negative values; it must be canonical elapsed seconds")
        mask = (t >= start) & (t <= end)
    else:
        # The store requires finite pairs. Project only the explicit selection, retaining original
        # row IDs and the entire immutable dataset. A missing time cannot be classified as outside.
        selected, times, moduli = [], [], []
        source_start, source_end = start / time["factor"], end / time["factor"]
        for i, x, y in _workbook_pairs(dataset, first, last, excluded, time, modulus, ti, gi):
            seconds = nd.convert_value(x, time, f"Row {i}, time")
            # Exact bounds in source units remain inclusive despite a round-trip such as
            # (31 / 60) * 60 == 31.000000000000004. Never widen the interval by a tolerance.
            if seconds < start and x == source_start:
                seconds = float(start)
            if seconds > end and x == source_end:
                seconds = float(end)
            if start <= seconds <= end:
                mpa = nd.convert_value(y, modulus, f"Row {i}, relaxation modulus")
                selected.append(i)
                times.append(seconds)
                moduli.append(mpa)
        t, g = np.asarray(times), np.asarray(moduli)
        mask = np.ones(len(selected), dtype=bool)
        clean.update(first_row=first, last_row=last, source_rows=selected,
                     conversions={"time": time, "modulus": modulus, "temperature": temperature})
    if int(mask.sum()) < 2:
        raise ValueError("The fit window keeps fewer than two rows")
    return clean, t, g, mask


def _selection(mapping, mask):
    rows = mapping.get("source_rows") or [int(i) + 1 for i in np.flatnonzero(mask)]
    return {"rows": rows, "count": len(rows), "start_s": mapping["start_s"], "end_s": mapping["end_s"]}


def _fit(dataset, mapping):
    clean, t, g, mask = check_mapping(mapping, dataset)
    definition, result, config = fit_selected(t[mask], g[mask], clean["temperature_c"], clean["model"],
                                              clean["plateau_mode"], clean.get("fixed_plateau_mpa", 0.0),
                                              clean.get("component", "characteristic"),
                                              raw_indices=[i-1 for i in _selection(clean, mask)["rows"]])
    return clean, t, g, mask, definition, result, config


def _summary(dataset, clean, mask, definition, result, config):
    return {"mapping": clean, "tau_definition": definition, "results": result, "config": config,
            "selection": _selection(clean, mask)}


def _fit_digest(mapping, results):
    return hashlib.sha256(nd.canonical([mapping, results]).encode()).hexdigest()


def with_grid(fit):
    """Match measured rows to actual evaluations using the comparison engine's pinned evidence."""
    retained = [(t, g) for t, g, keep in zip(fit["time_s"], fit["modulus_mpa"], fit["mask"]) if keep]
    absolute, status, indices = _absolute_fit(fit, retained)
    rows = fit["selection"]["rows"]
    fit["grid"] = {"status": status, "rows": [rows[i] for i in indices], "absolute_mpa": absolute}
    return fit


def preview(dataset, mapping):
    """Quick Analysis: fit the checked dataset; nothing is written."""
    ds = nd.check_dataset(dataset)
    clean, t, g, mask, definition, result, config = _fit(ds, mapping)
    out = with_grid({"saved": False, "time_s": t.tolist(), "modulus_mpa": g.tolist(), "mask": mask.tolist(),
            **_summary(ds, clean, mask, definition, result, config)})
    if "component" in clean:
        out["workbook_id"] = ds["workbook"]["id"]
        out["fit_digest"] = _fit_digest(clean, result)
        out["csv"] = fit_csv(out)
    return out


def _payload(dataset_id, rec, clean):
    return hashlib.sha256(nd.canonical({"dataset_id": dataset_id, "dataset_sha256": rec["dataset_sha256"],
                                        "mapping": clean}).encode()).hexdigest()


def _native(store, run_id, meta, experiment_id):
    """True only for THE run written by save_fit for this experiment (CHP-ASSEMBLY-02-R).

    Identity comes from what save_fit persisted, never from a coincident model or window: the run config carries the
    input origin, dataset ID/SHA-256 and the payload hash also pinned in the experiment metadata; the run is fitted on
    the one region revision whose parent is the import revision and whose keep window is the saved mapping. A later
    analysis on the same curve (e.g. a full-profile region + refit) has none of these and is not linked here.
    """
    run = store.get_analysis(run_id)
    cfg, m = run["config"], meta.get("mapping") or {}
    if (cfg.get("input") != ORIGIN or cfg.get("dataset_id") != meta.get("dataset_id")
            or cfg.get("dataset_sha256") != meta.get("dataset_sha256")
            or cfg.get("payload_sha256") != meta.get("payload_sha256") or not meta.get("payload_sha256")
            or run["model"] != m.get("model") or run["tau_definition"] != f"fit:{m.get('model')}:{m.get('component', 'characteristic')}"
            or cfg.get("component") != m.get("component", "characteristic")
            or cfg.get("fixed_plateau_mpa") != m.get("fixed_plateau_mpa", 0.0)
            or cfg.get("plateau_mode") != m.get("plateau_mode")
            or run["results"].get("revision_id") != run["revision_id"]):
        return False
    with store._db() as db:
        curves = db.execute("SELECT id FROM curves WHERE experiment_id=?", (experiment_id,)).fetchall()
        rev = db.execute("SELECT * FROM processing_revisions WHERE id=?", (run["revision_id"],)).fetchone()
        parent = rev and db.execute("SELECT * FROM processing_revisions WHERE id=?",
                                    (rev["parent_revision_id"],)).fetchone()
    if len(curves) != 1 or curves[0]["id"] != run["curve_id"] or rev is None or parent is None:
        return False
    op = json.loads(rev["operation_json"])
    return (parent["parent_revision_id"] is None and json.loads(parent["operation_json"]).get("type") == "import"
            and op.get("type") == "region" and op.get("mode") == "keep"
            and op.get("start_s") == m.get("start_s") and op.get("end_s") == m.get("end_s"))


def _linked_runs(store, dataset_id):
    """(experiment metadata, curve_id, run_id, experiment_id) for the native saved fit of each linked experiment."""
    out = []
    with store._db() as db:
        rows = db.execute("""SELECT e.id AS experiment_id, e.metadata_json, c.id AS curve_id, a.id AS run_id
                             FROM experiments e JOIN curves c ON c.experiment_id=e.id
                             JOIN analysis_runs a ON a.curve_id=c.id ORDER BY a.created_at, a.id""").fetchall()
    seen = set()
    for row in rows:
        meta = json.loads(row["metadata_json"])
        if (meta.get("origin") == ORIGIN and meta.get("dataset_id") == dataset_id and row["experiment_id"] not in seen
                and _native(store, row["run_id"], meta, row["experiment_id"])):
            seen.add(row["experiment_id"])                 # save_fit writes exactly one run per experiment
            out.append((meta, row["curve_id"], row["run_id"], row["experiment_id"]))
    return out


def save_fit(store, dataset_id, *, request_id, mapping, fit_digest=None):
    """Fit a saved dataset and store it through the existing relaxation persistence. Explicit, idempotent."""
    if not isinstance(request_id, str) or not nd._REQUEST.fullmatch(request_id):
        raise ValueError("A save request ID (8-64 characters [A-Za-z0-9_-]) is required")
    rec = nd.get_dataset(store, dataset_id)            # re-verifies dataset digest, contract and source blob
    clean, t, g, mask, definition, result, config = _fit(rec["dataset"], mapping)   # fails before any write
    if fit_digest is not None and fit_digest != _fit_digest(clean, result):
        raise ValueError("Saved inputs or fit differ from the displayed result. Review and fit again.")
    payload = _payload(dataset_id, rec, clean)
    with store._db() as db:
        prior = db.execute("""SELECT e.id, e.metadata_json FROM import_requests r JOIN experiments e
                              ON e.id=r.experiment_id WHERE r.id=?""", (request_id,)).fetchone()
    if prior is not None:
        meta = json.loads(prior["metadata_json"])
        if meta.get("origin") != ORIGIN or meta.get("payload_sha256") != payload:
            raise nd.KeyConflict("This request ID was already used for a different save")
        runs = [r for m, _, r, e in _linked_runs(store, dataset_id) if e == prior["id"]]
        if not runs:
            raise ValueError("An earlier save with this request ID did not complete; use a new request")
        return get_fit(store, runs[0])
    cols = {c["id"]: c for c in rec["dataset"]["columns"]}
    meta = {"origin": ORIGIN, "dataset_id": dataset_id, "dataset_sha256": rec["dataset_sha256"],
            "source_sha256": rec["source_sha256"],
            "source_kind": "workbook" if "workbook" in rec["dataset"] else rec["input_kind"],
            "mapping": clean, "columns": {"time": cols[clean["time"]], "modulus": cols[clean["modulus"]]},
            "payload_sha256": payload, "dataset_title": rec["title"]}
    name = rec["source_name"] or f"numeric_{dataset_id[:8]}.{'json' if rec['input_kind'] == 'manual' else 'txt'}"
    raw = (store.blobs / rec["source_sha256"]).read_bytes()
    imported = store.import_experiment(
        rec["sample_id"], name, raw,
        [{"source_curve_id": f"numeric:{dataset_id}:{clean['time']}:{clean['modulus']}",
          "temperature_c": clean["temperature_c"], "time_s": t.tolist(), "modulus_mpa": g.tolist()}],
        meta, request_id=request_id)
    curve_id = imported["curve_ids"][0]
    revision_id = store.apply_region(curve_id, "keep", clean["start_s"], clean["end_s"])
    if store.get_curve(curve_id)["mask"] != mask.tolist():
        raise IOError("Stored selection does not match the fitted selection")
    result["revision_id"] = revision_id
    config = {**config, "input": ORIGIN, "dataset_id": dataset_id, "dataset_sha256": rec["dataset_sha256"],
              "payload_sha256": payload}
    run_id = store.save_analysis(curve_id, clean["model"], definition, config, result, revision_id=revision_id)
    return get_fit(store, run_id)


def get_fit(store, run_id):
    """Reopen a saved fit: pinned run, its exact processing revision and the still-verified source dataset."""
    run = store.get_analysis(run_id)
    curve = store.get_curve(run["curve_id"])
    with store._db() as db:
        exp = store._require(db, "experiments", curve["experiment_id"])
    meta = json.loads(exp["metadata_json"])
    if meta.get("origin") != ORIGIN or not any(
            r == run_id for _, _, r, _ in _linked_runs(store, meta.get("dataset_id"))):
        raise KeyError(f"analysis_runs: {run_id} is not a saved numeric-dataset relaxation fit")
    rec = nd.get_dataset(store, meta["dataset_id"])
    if (rec["dataset_sha256"] != meta["dataset_sha256"] or rec["source_sha256"] != exp["file_sha256"]
            or rec["source_sha256"] != meta["source_sha256"]
            or _payload(rec["id"], rec, meta["mapping"]) != meta["payload_sha256"]):
        raise IOError("The saved fit no longer matches its pinned dataset")
    revision = store.get_curve_revision(run["curve_id"], run["revision_id"])
    mask = revision["mask"]
    return with_grid({"saved": True, "run_id": run_id, "sample_id": rec["sample_id"],
            "workbook_id": rec["dataset"].get("workbook", {}).get("id", rec["id"]), "title": rec["title"], "curve_id": run["curve_id"], "experiment_id": curve["experiment_id"],
            "revision_id": run["revision_id"], "is_current": run["is_current"], "dataset_id": meta["dataset_id"],
            "dataset_sha256": meta["dataset_sha256"], "source_sha256": meta["source_sha256"],
            "time_s": revision["time_s"], "modulus_mpa": revision["modulus_mpa"], "mask": mask,
            "mapping": meta["mapping"], "tau_definition": run["tau_definition"], "results": run["results"],
            "config": run["config"],
            "selection": _selection(meta["mapping"], mask)})


def list_fits(store, dataset_id):
    nd.get_dataset(store, dataset_id)
    out = []
    for meta, _, run_id, _ in _linked_runs(store, dataset_id):
        run = store.get_analysis(run_id)
        out.append({"run_id": run_id, "model": run["model"], "mapping": meta["mapping"],
                    "tau_s": run["results"]["tau_s"], "beta": run["results"]["beta"], "r2": run["results"]["r2"]})
    return out


def fit_csv(fit) -> str:
    """Pinned result as CSV: method/result header, then curve points with their workbook row IDs."""
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    r, m = fit["results"], fit["mapping"]
    w.writerow(["# VitriFit stress-relaxation fit", ORIGIN])
    for k, v in (("model", m["model"]), ("tau_definition", fit["tau_definition"]), ("plateau_mode", m["plateau_mode"]),
                 ("temperature_c", m["temperature_c"]), ("window_start_s", m["start_s"]), ("window_end_s", m["end_s"]),
                 ("tau_s", r["tau_s"]), ("beta", r["beta"]), ("r2", r["r2"]), ("aicc", r["aicc"]), ("bic", r["bic"]),
                 ("qualification", unqualified_reason({"model": m["model"], "results": r}) or NOT_FLAGGED),
                 ("reference_modulus_mpa", r["reference_modulus_mpa"]), ("retained_points", r["retained_points"]),
                 ("parameters", " ".join(repr(p) for p in r["parameters"])),
                 ("engine", fit["config"]["scientific_engine"]), ("run_id", fit.get("run_id", "unsaved")),
                 ("revision_id", r.get("revision_id", "unsaved")), ("dataset_sha256", fit.get("dataset_sha256", "unsaved"))):
        w.writerow([f"# {k}", "" if v is None else v])
    for role, rule in m.get("conversions", {}).items():
        w.writerow([f"# {role}", rule.get("id", rule.get("value")), rule["quantity"], rule["from"], rule["to"],
                    rule["factor"], rule["offset"]])
    if "source_rows" in m:
        w.writerow(["# dataset_id", fit.get("dataset_id", "unsaved")])
        w.writerow(["# source_sha256", fit.get("source_sha256", "unsaved")])
        w.writerow(["# workbook_row_bounds", m["first_row"], m["last_row"]])
    if "component" in m:
        evidence = r["reliability"]
        w.writerow(["# excluded_workbook_rows", *m["excluded_rows"]])
        w.writerow(["# evaluated_points", len(r["fit_time_s"])])
        w.writerow(["# plateau_mpa", evidence["plateau_mpa"]])
        w.writerow(["# observed_1e", r["raw_1e"]["status"], r["raw_1e"]["tau_s"]])
        for name, value in zip(evidence["covariance_parameter_names"], r["parameters"]):
            w.writerow(["# " + name, value])
    grid = fit["grid"]
    if grid["status"] != "available":
        raise ValueError("Cannot match the fit to measured rows: " + grid["status"])
    fitted = dict(zip(grid["rows"], grid["absolute_mpa"]))
    w.writerow(["row", "time_s", "modulus_mpa", "selected", "fit_modulus_mpa"])
    for i, (t, g, k) in enumerate(zip(fit["time_s"], fit["modulus_mpa"], fit["mask"]), start=1):
        row = m["source_rows"][i-1] if "source_rows" in m else i
        w.writerow([row, repr(float(t)), repr(float(g)), int(bool(k)), fitted.get(row, "") if k else ""])
    return out.getvalue()
