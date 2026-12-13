"""CHP-ASSEMBLY-02 (M2): stress-relaxation fit through the shared numeric workspace.

The user maps two columns of a generic numeric dataset explicitly: elapsed time (unit exactly "s") and absolute
relaxation modulus (unit exactly "MPa"), states the test temperature in °C and the inclusive time window to fit.
Nothing is inferred from column names, converted, normalized at the source or fabricated.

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
import hashlib
import io
import json
import math

import numpy as np

from . import numeric_dataset as nd
from .science import fit_selected

ORIGIN = "vitrifit-numeric-dataset-v1"
# Existing single-mode models qualified with an analytic reference for M2. Dual_KWW / Two-Maxwell are not enabled.
MODELS = ("Single_KWW", "Maxwell")
PLATEAU_MODES = ("Zero",)
TIME_UNIT, MODULUS_UNIT = "s", "MPa"
MAPPING_KEYS = {"time", "modulus", "temperature_c", "start_s", "end_s", "model", "plateau_mode"}


def check_mapping(mapping, dataset):
    """Explicit scientific mapping, separate from the display mapping. Returns (mapping, t, g, mask)."""
    if not isinstance(mapping, dict) or set(mapping) != MAPPING_KEYS:
        raise ValueError("A relaxation mapping needs exactly: " + ", ".join(sorted(MAPPING_KEYS)))
    cols = {c["id"]: c for c in dataset["columns"]}
    time_id, mod_id = mapping["time"], mapping["modulus"]
    if time_id not in cols or mod_id not in cols:
        raise ValueError("The relaxation mapping names an unknown column")
    if time_id == mod_id:
        raise ValueError("Time and modulus must be different columns")
    if cols[time_id]["unit"] != TIME_UNIT:
        raise ValueError(f"The time column must be elapsed time in '{TIME_UNIT}' (column '{cols[time_id]['name']}' is "
                         f"'{cols[time_id]['unit']}'); no unit conversion is applied")
    if cols[mod_id]["unit"] != MODULUS_UNIT:
        raise ValueError(f"The modulus column must be absolute relaxation modulus in '{MODULUS_UNIT}' (column "
                         f"'{cols[mod_id]['name']}' is '{cols[mod_id]['unit']}'); no conversion or normalization is "
                         "applied")
    values = {}
    for key in ("temperature_c", "start_s", "end_s"):
        v = mapping[key]
        if type(v) not in (int, float) or not math.isfinite(v):
            raise ValueError(f"{key} must be a finite number")
        values[key] = float(v)
    if values["temperature_c"] <= -273.15:
        raise ValueError("Temperature (°C) must be above absolute zero")
    if values["start_s"] > values["end_s"]:
        raise ValueError("The fit window start must not be after its end")
    if mapping["model"] not in MODELS:
        raise ValueError("This model is not available here; available: " + ", ".join(MODELS))
    if mapping["plateau_mode"] not in PLATEAU_MODES:
        raise ValueError("Only plateau mode Zero is available here")
    ti, gi = list(cols).index(time_id), list(cols).index(mod_id)
    t = np.array([r[ti] for r in dataset["rows"]], dtype=float)
    g = np.array([r[gi] for r in dataset["rows"]], dtype=float)
    if np.any(t < 0):
        raise ValueError("The time column has negative values; it must be canonical elapsed seconds")
    # Same inclusive keep-window semantics as store.apply_region (row order is never changed).
    mask = (t >= values["start_s"]) & (t <= values["end_s"])
    if int(mask.sum()) < 2:
        raise ValueError("The fit window keeps fewer than two rows")
    clean = {"time": time_id, "modulus": mod_id, **values, "model": mapping["model"],
             "plateau_mode": mapping["plateau_mode"]}
    return clean, t, g, mask


def _fit(dataset, mapping):
    clean, t, g, mask = check_mapping(mapping, dataset)
    definition, result, config = fit_selected(t[mask], g[mask], clean["temperature_c"], clean["model"],
                                              clean["plateau_mode"], 0.0, "characteristic")
    return clean, t, g, mask, definition, result, config


def _summary(dataset, clean, mask, definition, result, config):
    return {"mapping": clean, "tau_definition": definition, "results": result, "config": config,
            "selection": {"rows": [int(i) + 1 for i in np.flatnonzero(mask)], "count": int(mask.sum()),
                          "start_s": clean["start_s"], "end_s": clean["end_s"]}}


def preview(dataset, mapping):
    """Quick Analysis: fit the checked dataset; nothing is written."""
    ds = nd.check_dataset(dataset)
    clean, t, g, mask, definition, result, config = _fit(ds, mapping)
    return {"saved": False, "time_s": t.tolist(), "modulus_mpa": g.tolist(), "mask": mask.tolist(),
            **_summary(ds, clean, mask, definition, result, config)}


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
            or run["model"] != m.get("model") or run["tau_definition"] != f"fit:{m.get('model')}:characteristic"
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


def save_fit(store, dataset_id, *, request_id, mapping):
    """Fit a saved dataset and store it through the existing relaxation persistence. Explicit, idempotent."""
    if not isinstance(request_id, str) or not nd._REQUEST.fullmatch(request_id):
        raise ValueError("A save request ID (8-64 characters [A-Za-z0-9_-]) is required")
    rec = nd.get_dataset(store, dataset_id)            # re-verifies dataset digest, contract and source blob
    clean, t, g, mask, definition, result, config = _fit(rec["dataset"], mapping)   # fails before any write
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
            "source_sha256": rec["source_sha256"], "source_kind": rec["input_kind"],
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
    if rec["dataset_sha256"] != meta["dataset_sha256"] or rec["source_sha256"] != exp["file_sha256"]:
        raise IOError("The saved fit no longer matches its pinned dataset")
    revision = store.get_curve_revision(run["curve_id"], run["revision_id"])
    mask = revision["mask"]
    return {"saved": True, "run_id": run_id, "curve_id": run["curve_id"], "experiment_id": curve["experiment_id"],
            "revision_id": run["revision_id"], "is_current": run["is_current"], "dataset_id": meta["dataset_id"],
            "dataset_sha256": meta["dataset_sha256"], "source_sha256": meta["source_sha256"],
            "time_s": revision["time_s"], "modulus_mpa": revision["modulus_mpa"], "mask": mask,
            "mapping": meta["mapping"], "tau_definition": run["tau_definition"], "results": run["results"],
            "config": run["config"],
            "selection": {"rows": [i + 1 for i, k in enumerate(mask) if k], "count": sum(mask),
                          "start_s": meta["mapping"]["start_s"], "end_s": meta["mapping"]["end_s"]}}


def list_fits(store, dataset_id):
    nd.get_dataset(store, dataset_id)
    out = []
    for meta, _, run_id, _ in _linked_runs(store, dataset_id):
        run = store.get_analysis(run_id)
        out.append({"run_id": run_id, "model": run["model"], "mapping": meta["mapping"],
                    "tau_s": run["results"]["tau_s"], "beta": run["results"]["beta"], "r2": run["results"]["r2"]})
    return out


def fit_csv(fit) -> str:
    """Pinned result as CSV: method/result header, then every source row with its selection and fitted value."""
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    r, m = fit["results"], fit["mapping"]
    w.writerow(["# VitriFit stress-relaxation fit", ORIGIN])
    for k, v in (("model", m["model"]), ("tau_definition", fit["tau_definition"]), ("plateau_mode", m["plateau_mode"]),
                 ("temperature_c", m["temperature_c"]), ("window_start_s", m["start_s"]), ("window_end_s", m["end_s"]),
                 ("tau_s", r["tau_s"]), ("beta", r["beta"]), ("r2", r["r2"]), ("aicc", r["aicc"]), ("bic", r["bic"]),
                 ("reference_modulus_mpa", r["reference_modulus_mpa"]), ("retained_points", r["retained_points"]),
                 ("parameters", " ".join(repr(p) for p in r["parameters"])),
                 ("engine", fit["config"]["scientific_engine"]), ("run_id", fit.get("run_id", "unsaved")),
                 ("revision_id", r.get("revision_id", "unsaved")), ("dataset_sha256", fit.get("dataset_sha256", "unsaved"))):
        w.writerow([f"# {k}", "" if v is None else v])
    fitted = dict(zip(r["fit_time_s"], r["fit_normalized_prediction"]))
    w.writerow(["row", "time_s", "modulus_mpa", "selected", "fit_modulus_mpa"])
    for i, (t, g, k) in enumerate(zip(fit["time_s"], fit["modulus_mpa"], fit["mask"]), start=1):
        p = fitted.get(t) if k else None
        w.writerow([i, repr(float(t)), repr(float(g)), int(bool(k)),
                    "" if p is None else repr(float(p) * r["reference_modulus_mpa"])])
    return out.getvalue()
