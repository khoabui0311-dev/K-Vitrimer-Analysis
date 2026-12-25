"""Persistent, local-first foundation for VitriFit 2.0.

No UI dependency. Original upload bytes and raw curve observations are immutable.
Editing creates an inclusion mask/revision; scientific results pin that revision.
This is a standalone prototype store, not a replacement for v1 analysis code.
"""
from __future__ import annotations

from contextlib import closing, contextmanager
from io import BytesIO
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import sqlite3
from typing import Any
from uuid import uuid4

from . import figure_library
from .arrhenius_policy import policy_settings


class NotesConflict(ValueError):
    """The sample notes were saved by another editor."""


def _id() -> str:
    return uuid4().hex


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json(value: Any) -> str:
    return json.dumps(value, allow_nan=False, separators=(",", ":"), sort_keys=True)


class VitriFitStore:
    """Single-user SQLite + content-addressed raw-file store.

    Each method uses a short transaction, so browser reloads and process restarts
    do not discard the active edit revision or undo/redo stack.
    """

    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.blobs = self.root / "raw_blobs"
        self.blobs.mkdir(exist_ok=True)
        self.db_path = self.root / "vitrifit.sqlite3"
        self._init_schema()

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.db_path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def _init_schema(self):
        with self._db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS samples (
                id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
                name TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS experiments (
                id TEXT PRIMARY KEY, sample_id TEXT NOT NULL REFERENCES samples(id),
                original_filename TEXT NOT NULL, file_sha256 TEXT NOT NULL,
                metadata_json TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sample_notes (
                sample_id TEXT PRIMARY KEY REFERENCES samples(id),
                text TEXT NOT NULL, revision INTEGER NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS import_requests (
                id TEXT PRIMARY KEY, experiment_id TEXT NOT NULL REFERENCES experiments(id)
            );
            CREATE TABLE IF NOT EXISTS curves (
                id TEXT PRIMARY KEY, experiment_id TEXT NOT NULL REFERENCES experiments(id),
                source_curve_id TEXT NOT NULL, temperature_c REAL NOT NULL,
                raw_json TEXT NOT NULL, active_revision_id TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS processing_revisions (
                id TEXT PRIMARY KEY, curve_id TEXT NOT NULL REFERENCES curves(id),
                parent_revision_id TEXT REFERENCES processing_revisions(id),
                mask_json TEXT NOT NULL, operation_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS edit_state (
                curve_id TEXT PRIMARY KEY REFERENCES curves(id),
                redo_json TEXT NOT NULL DEFAULT '[]'
            );
            CREATE TABLE IF NOT EXISTS analysis_runs (
                id TEXT PRIMARY KEY, curve_id TEXT NOT NULL REFERENCES curves(id),
                revision_id TEXT NOT NULL REFERENCES processing_revisions(id),
                model TEXT NOT NULL, tau_definition TEXT NOT NULL,
                config_json TEXT NOT NULL, results_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS fit_reliability_reviews (
                id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES analysis_runs(id),
                revision_id TEXT NOT NULL REFERENCES processing_revisions(id),
                report_json TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_fit_reviews_run ON fit_reliability_reviews(run_id);
            CREATE TABLE IF NOT EXISTS advanced_relaxation (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL,
                report_json TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS advanced_relaxation_sources (
                session_id TEXT NOT NULL REFERENCES advanced_relaxation(id),
                run_id TEXT NOT NULL REFERENCES analysis_runs(id),
                PRIMARY KEY(session_id, run_id)
            );
            CREATE TABLE IF NOT EXISTS comparison_sessions (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, mode TEXT NOT NULL,
                run_ids_json TEXT NOT NULL, settings_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS figure_presets (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, settings_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS figure_layout_templates (
                id TEXT PRIMARY KEY,name TEXT NOT NULL,design_json TEXT NOT NULL,created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS figure_compositions (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, design_json TEXT NOT NULL,
                provenance_json TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS figure_composition_runs (
                figure_id TEXT NOT NULL REFERENCES figure_compositions(id),
                run_id TEXT NOT NULL REFERENCES analysis_runs(id),
                PRIMARY KEY(figure_id, run_id)
            );
            CREATE TABLE IF NOT EXISTS figure_composition_sessions (
                figure_id TEXT NOT NULL REFERENCES figure_compositions(id),
                session_id TEXT NOT NULL REFERENCES advanced_relaxation(id),
                PRIMARY KEY(figure_id, session_id)
            );
            CREATE TABLE IF NOT EXISTS figure_composition_measurements (
                figure_id TEXT NOT NULL REFERENCES figure_compositions(id),
                analysis_id TEXT NOT NULL REFERENCES v2_measurement_analyses(id),
                PRIMARY KEY(figure_id, analysis_id)
            );
            CREATE TABLE IF NOT EXISTS saved_figures (
                id TEXT PRIMARY KEY, name TEXT NOT NULL,
                run_ids_json TEXT NOT NULL, preset_id TEXT REFERENCES figure_presets(id),
                overrides_json TEXT NOT NULL, composition_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_curves_experiment ON curves(experiment_id);
            CREATE INDEX IF NOT EXISTS idx_runs_curve ON analysis_runs(curve_id);
            """ + figure_library.SCHEMA)

    @staticmethod
    def _require(db, table: str, key: str):
        # table is always a code-controlled literal, not user input
        row = db.execute(f"SELECT * FROM {table} WHERE id = ?", (key,)).fetchone()
        if row is None:
            raise KeyError(f"{table}: no record {key}")
        return row

    def create_project(self, name: str) -> str:
        if not name.strip():
            raise ValueError("Project name is required")
        key = _id()
        with self._db() as db:
            db.execute("INSERT INTO projects VALUES (?, ?, ?)", (key, name.strip(), _now()))
        return key

    def create_sample(self, project_id: str, name: str) -> str:
        if not name.strip():
            raise ValueError("Sample name is required")
        key = _id()
        with self._db() as db:
            self._require(db, "projects", project_id)
            db.execute("INSERT INTO samples VALUES (?, ?, ?, ?)", (key, project_id, name.strip(), _now()))
        return key

    def get_sample_notes(self, sample_id: str) -> dict:
        with self._db() as db:
            self._require(db, "samples", sample_id)
            row = db.execute(
                "SELECT text, revision, updated_at FROM sample_notes WHERE sample_id=?",
                (sample_id,),
            ).fetchone()
            return dict(row) if row else {"text": "", "revision": 0, "updated_at": None}

    def save_sample_notes(self, sample_id: str, text: str, revision: int) -> dict:
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            self._require(db, "samples", sample_id)
            row = db.execute(
                "SELECT revision FROM sample_notes WHERE sample_id=?", (sample_id,),
            ).fetchone()
            if (row["revision"] if row else 0) != revision:
                raise NotesConflict("Notes changed in another session.")
            record = {"text": text, "revision": revision + 1, "updated_at": _now()}
            db.execute(
                """INSERT INTO sample_notes VALUES (?, ?, ?, ?)
                   ON CONFLICT(sample_id) DO UPDATE SET
                   text=excluded.text, revision=excluded.revision, updated_at=excluded.updated_at""",
                (sample_id, record["text"], record["revision"], record["updated_at"]),
            )
            return record

    @staticmethod
    def _validate_curve(curve: dict) -> tuple[str, float, list, list]:
        source = str(curve["source_curve_id"])
        temp = float(curve["temperature_c"])
        times = [float(v) for v in curve["time_s"]]
        modulus = [float(v) for v in curve["modulus_mpa"]]
        if not source or not math.isfinite(temp) or temp <= -273.15:
            raise ValueError("Curve identifier and physical temperature are required")
        if len(times) < 2 or len(times) != len(modulus):
            raise ValueError("Curve needs at least two paired observations")
        if (any(not math.isfinite(v) or v < 0 for v in times)
                or any(not math.isfinite(v) for v in modulus)):
            raise ValueError("Raw observations must be finite; time must be nonnegative")
        # Never reorder or discard raw points: each mask index refers to an original row.
        return source, temp, times, modulus

    def import_experiment(self, sample_id: str, filename: str, raw_bytes: bytes,
                          curves: list[dict], metadata: dict | None = None,
                          *, request_id: str | None = None) -> dict:
        """Store an original file and its parsed, row-aligned curves.

        Parsing/units conversion belongs to an instrument adapter (v1 parser
        can be bridged later). This method stores the canonical output in s/MPa.
        """
        if not filename.strip() or not raw_bytes or not curves:
            raise ValueError("Filename, original bytes, and curves are required")
        if not isinstance(raw_bytes, bytes):
            raise TypeError("raw_bytes must be bytes")
        validated = [self._validate_curve(c) for c in curves]
        digest = hashlib.sha256(raw_bytes).hexdigest()
        target = self.blobs / digest
        if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() != digest:
            raise IOError("Existing content-addressed raw blob is corrupt")
        if not target.exists():
            temp_file = self.blobs / f".{digest}.{_id()}.tmp"
            try:
                temp_file.write_bytes(raw_bytes)
                temp_file.replace(target)
            finally:
                temp_file.unlink(missing_ok=True)
        experiment_id = _id()
        curve_ids = []
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            self._require(db, "samples", sample_id)
            if request_id:
                previous = db.execute(
                    """SELECT e.* FROM import_requests r JOIN experiments e ON e.id=r.experiment_id
                       WHERE r.id=?""",
                    (request_id,),
                ).fetchone()
                if previous:
                    if (previous["sample_id"], previous["original_filename"], previous["file_sha256"]) != (
                        sample_id, filename, digest
                    ):
                        raise ValueError("Import request already used for a different file or sample")
                    if (json.loads(previous["metadata_json"]).get("declared_time_unit")
                            != (metadata or {}).get("declared_time_unit")):
                        raise ValueError("Import request already used with a different time unit")
                    curve_ids = [row["id"] for row in db.execute(
                        "SELECT id FROM curves WHERE experiment_id=? ORDER BY created_at, id",
                        (previous["id"],),
                    )]
                    return {"experiment_id": previous["id"], "curve_ids": curve_ids, "file_sha256": digest}
            db.execute("INSERT INTO experiments VALUES (?,?,?,?,?,?)",
                       (experiment_id, sample_id, filename, digest, _json(metadata or {}), _now()))
            for source, temperature, times, modulus in validated:
                curve_id = _id()
                revision_id = _id()
                raw = {"time_s": times, "modulus_mpa": modulus}
                db.execute("INSERT INTO curves VALUES (?,?,?,?,?,?,?)",
                           (curve_id, experiment_id, source, temperature, _json(raw), revision_id, _now()))
                db.execute("INSERT INTO processing_revisions VALUES (?,?,?,?,?,?)",
                           (revision_id, curve_id, None, _json([True] * len(times)),
                            _json({"type": "import", "time_origin": "instrument_unmodified"}), _now()))
                db.execute("INSERT INTO edit_state VALUES (?, '[]')", (curve_id,))
                curve_ids.append(curve_id)
            if request_id:
                db.execute("INSERT INTO import_requests VALUES (?, ?)", (request_id, experiment_id))
        return {"experiment_id": experiment_id, "curve_ids": curve_ids, "file_sha256": digest}

    def get_original_file(self, experiment_id: str) -> bytes:
        with self._db() as db:
            experiment = self._require(db, "experiments", experiment_id)
        content = (self.blobs / experiment["file_sha256"]).read_bytes()
        if hashlib.sha256(content).hexdigest() != experiment["file_sha256"]:
            raise IOError("Original file integrity check failed")
        return content

    def _original_rows(self, db, curve):
        """Recover row positions from the immutable mapping, including older workbooks."""
        if not curve["source_curve_id"].startswith("numeric:"):
            return {}
        experiment = self._require(db, "experiments", curve["experiment_id"])
        metadata = json.loads(experiment["metadata_json"])
        if metadata.get("origin") != "vitrifit-numeric-dataset-v1":
            return {}
        rows = metadata["mapping"].get("source_rows")
        if rows is None:
            return {}  # full curve with a separate processing mask
        if any(type(r) is not int or r < 1 for r in rows):
            raise ValueError("Invalid source row identities")
        return {"raw_indices": [r - 1 for r in rows]}

    def row_identity(self, curve_id: str) -> str:
        """State what a zero-based row index of this curve refers to; never infer a lost mapping."""
        with self._db() as db:
            curve = self._require(db, "curves", curve_id)
            if not curve["source_curve_id"].startswith("numeric:"):
                return "imported_curve_position"
            experiment = self._require(db, "experiments", curve["experiment_id"])
            metadata = json.loads(experiment["metadata_json"])
            # Without source_rows these curves store every dataset row, so position is the row.
            return ("workbook_row" if metadata.get("origin") == "vitrifit-numeric-dataset-v1"
                    else "unverified_position")

    def get_curve(self, curve_id: str) -> dict:
        with self._db() as db:
            curve = self._require(db, "curves", curve_id)
            revision = self._require(db, "processing_revisions", curve["active_revision_id"])
            state = db.execute("SELECT redo_json FROM edit_state WHERE curve_id=?", (curve_id,)).fetchone()
            raw = json.loads(curve["raw_json"])
            mask = json.loads(revision["mask_json"])
            return {"curve_id": curve_id, "experiment_id": curve["experiment_id"],
                    "source_curve_id": curve["source_curve_id"],
                    "temperature_c": curve["temperature_c"], **raw, **self._original_rows(db, curve),
                    "mask": mask, "active_revision_id": revision["id"],
                    "can_undo": revision["parent_revision_id"] is not None,
                    "can_redo": bool(json.loads(state["redo_json"]))}

    def get_curve_revision(self, curve_id: str, revision_id: str) -> dict:
        """Read an immutable processing snapshot without changing the current edit.

        A saved manuscript figure can therefore reproduce the exact points used
        for a historical analysis even when the live curve has been retrimmed.
        """
        with self._db() as db:
            curve = self._require(db, "curves", curve_id)
            revision = self._require(db, "processing_revisions", revision_id)
            if revision["curve_id"] != curve_id:
                raise ValueError("Processing revision does not belong to the requested curve")
            raw = json.loads(curve["raw_json"])
            mask = json.loads(revision["mask_json"])
            if len(mask) != len(raw["time_s"]) or not all(isinstance(x, bool) for x in mask):
                raise ValueError("The saved processing mask is invalid")
            return {
                "curve_id": curve_id,
                "experiment_id": curve["experiment_id"],
                "source_curve_id": curve["source_curve_id"],
                "temperature_c": curve["temperature_c"],
                "revision_id": revision_id,
                "time_s": raw["time_s"],
                "modulus_mpa": raw["modulus_mpa"],
                "mask": mask,
                **self._original_rows(db, curve),
                "operation": json.loads(revision["operation_json"]),
            }

    def _set_head(self, db, curve_id: str, revision_id: str, redo: list[str]):
        db.execute("UPDATE curves SET active_revision_id=? WHERE id=?", (revision_id, curve_id))
        db.execute("UPDATE edit_state SET redo_json=? WHERE curve_id=?", (_json(redo), curve_id))

    def apply_region(self, curve_id: str, mode: str, start_s: float, end_s: float) -> str:
        """Apply an inclusive time interval to ONE curve, never alter raw data."""
        if mode not in ("keep", "exclude"):
            raise ValueError("mode must be 'keep' or 'exclude'")
        if not all(math.isfinite(float(v)) for v in (start_s, end_s)) or start_s > end_s:
            raise ValueError("Invalid time selection")
        with self._db() as db:
            curve = self._require(db, "curves", curve_id)
            parent_id = curve["active_revision_id"]
            parent = self._require(db, "processing_revisions", parent_id)
            raw = json.loads(curve["raw_json"])
            prev = json.loads(parent["mask_json"])
            inside = [start_s <= t <= end_s for t in raw["time_s"]]
            mask = [old and (hit if mode == "keep" else not hit)
                    for old, hit in zip(prev, inside)]
            if sum(mask) < 2:
                raise ValueError("Selection leaves fewer than two included points")
            revision_id = _id()
            db.execute("INSERT INTO processing_revisions VALUES (?,?,?,?,?,?)",
                       (revision_id, curve_id, parent_id, _json(mask),
                        _json({"type": "region", "mode": mode, "start_s": start_s,
                               "end_s": end_s, "time_origin": "instrument_unmodified"}), _now()))
            self._set_head(db, curve_id, revision_id, [])
        return revision_id

    def undo(self, curve_id: str) -> str:
        with self._db() as db:
            curve = self._require(db, "curves", curve_id)
            head = self._require(db, "processing_revisions", curve["active_revision_id"])
            parent = head["parent_revision_id"]
            if parent is None:
                raise ValueError("No trim operation to undo")
            state = db.execute("SELECT redo_json FROM edit_state WHERE curve_id=?", (curve_id,)).fetchone()
            redo = json.loads(state["redo_json"])
            redo.append(head["id"])
            self._set_head(db, curve_id, parent, redo)
            return parent

    def redo(self, curve_id: str) -> str:
        with self._db() as db:
            curve = self._require(db, "curves", curve_id)
            state = db.execute("SELECT redo_json FROM edit_state WHERE curve_id=?", (curve_id,)).fetchone()
            redo = json.loads(state["redo_json"])
            if not redo:
                raise ValueError("No trim operation to redo")
            target = redo.pop()
            revision = self._require(db, "processing_revisions", target)
            if revision["curve_id"] != curve_id or revision["parent_revision_id"] != curve["active_revision_id"]:
                raise ValueError("Undo history was branched or corrupted")
            self._set_head(db, curve_id, target, redo)
            return target

    def save_analysis(self, curve_id: str, model: str, tau_definition: str,
                      config: dict, results: dict, *, revision_id: str | None = None) -> str:
        """Pin results to the processing revision used for fitting."""
        if not model.strip() or not tau_definition.strip():
            raise ValueError("Model and relaxation time definition are required")
        key = _id()
        with self._db() as db:
            curve = self._require(db, "curves", curve_id)
            revision_id = revision_id or curve["active_revision_id"]
            revision = self._require(db, "processing_revisions", revision_id)
            if revision["curve_id"] != curve_id:
                raise ValueError("Processing revision belongs to a different curve")
            db.execute("INSERT INTO analysis_runs VALUES (?,?,?,?,?,?,?,?)",
                       (key, curve_id, revision_id, model, tau_definition,
                        _json(config), _json(results), _now()))
        return key

    def get_analysis(self, run_id: str) -> dict:
        with self._db() as db:
            run = self._require(db, "analysis_runs", run_id)
            curve = self._require(db, "curves", run["curve_id"])
            return {"id": run_id, "curve_id": run["curve_id"],
                    "revision_id": run["revision_id"],
                    "is_current": run["revision_id"] == curve["active_revision_id"],
                    "model": run["model"], "tau_definition": run["tau_definition"],
                    "config": json.loads(run["config_json"]),
                    "results": json.loads(run["results_json"])}

    def save_fit_reliability_review(self, run_id: str, report: dict) -> dict:
        """Append evidence, never modify the original analysis or revision."""
        key, timestamp = _id(), _now()
        with self._db() as db:
            run = self._require(db, "analysis_runs", run_id)
            if report.get("run_id") != run_id or report.get("revision_id") != run["revision_id"]:
                raise ValueError("Review must reference the original analysis revision")
            db.execute("INSERT INTO fit_reliability_reviews VALUES (?,?,?,?,?)",
                       (key, run_id, run["revision_id"], _json(report), timestamp))
        return {"id": key, "created_at": timestamp, **report}

    def list_fit_reliability_reviews(self, run_id: str) -> list[dict]:
        with self._db() as db:
            self._require(db, "analysis_runs", run_id)
            return [{"id": row["id"], "created_at": row["created_at"], **json.loads(row["report_json"])}
                    for row in db.execute(
                        "SELECT * FROM fit_reliability_reviews WHERE run_id=? ORDER BY created_at DESC, id DESC",
                        (run_id,))]

    def get_analysis_context(self, run_id: str) -> dict:
        """Load a single source analysis with specimen identity."""
        run = self.get_analysis(run_id)
        with self._db() as db:
            row = db.execute("""SELECT s.id AS sample_id, s.name AS sample_name,
                                p.name AS project_name, c.temperature_c,
                                c.source_curve_id, e.original_filename
                         FROM analysis_runs a
                         JOIN curves c ON c.id=a.curve_id
                         JOIN experiments e ON e.id=c.experiment_id
                         JOIN samples s ON s.id=e.sample_id
                         JOIN projects p ON p.id=s.project_id
                         WHERE a.id=?""", (run_id,)).fetchone()
        return {**run, **dict(row)}

    def save_advanced_relaxation(self, name: str, kind: str, report: dict) -> dict:
        """Append frozen results and foreign-key source references."""
        if not name.strip() or kind not in ("tts", "spectrum"):
            raise ValueError("Choose a name and supported analysis kind")
        key, timestamp = _id(), _now()
        with self._db() as db:
            db.execute("INSERT INTO advanced_relaxation VALUES (?,?,?,?,?)",
                       (key, name.strip(), kind, _json(report), timestamp))
            for source in report["sources"]:
                run = self._require(db, "analysis_runs", source["run_id"])
                if (run["revision_id"] != source["revision_id"]
                        or run["curve_id"] != source["curve_id"]):
                    raise ValueError("Analysis source does not match its pinned revision")
                db.execute("INSERT INTO advanced_relaxation_sources VALUES (?,?)",
                           (key, run["id"]))
        return self.get_advanced_relaxation(key)

    def get_advanced_relaxation(self, session_id: str) -> dict:
        with self._db() as db:
            row = self._require(db, "advanced_relaxation", session_id)
            stale = [r["run_id"] for r in db.execute("""
                SELECT src.run_id FROM advanced_relaxation_sources src
                JOIN analysis_runs a ON a.id=src.run_id
                JOIN curves c ON c.id=a.curve_id
                WHERE src.session_id=? AND a.revision_id!=c.active_revision_id
                ORDER BY src.run_id""", (session_id,))]
            return {"id": row["id"], "name": row["name"], "kind": row["kind"],
                    "created_at": row["created_at"], "stale_run_ids": stale,
                    "report": json.loads(row["report_json"])}

    def list_advanced_relaxation(self) -> list[dict]:
        with self._db() as db:
            return [dict(row) for row in db.execute(
                "SELECT id,name,kind,created_at FROM advanced_relaxation ORDER BY created_at DESC,id DESC")]

    def save_comparison(self, name: str, mode: str, run_ids: list[str],
                        settings: dict | None = None) -> str:
        if mode not in ("curves", "kinetics", "fixed_temperature") or len(set(run_ids)) < 2:
            raise ValueError("Select a comparison mode and at least two distinct analysis runs")
        if mode == "kinetics":
            settings = policy_settings(settings)
            if "project_report" not in settings and "workbook_report" not in settings:
                # The original selection API also stores non-regressable runs for
                # observed crossings. Keep those usable and record why there is no line.
                from .comparison import compare_runs
                try:
                    settings["project_report"] = compare_runs(
                        self, run_ids, "kinetics", kinetic_model=settings.get("kinetic_model", "Arrhenius"),
                        windows=settings.get("windows"), arrhenius_policy=settings.get("arrhenius_policy"),
                        exploratory=settings.get("exploratory_run_ids") or ())
                except ValueError as exc:
                    settings["selection_only_reason"] = str(exc)
        key = _id()
        with self._db() as db:
            for run_id in run_ids:
                self._require(db, "analysis_runs", run_id)
            db.execute("INSERT INTO comparison_sessions VALUES (?,?,?,?,?,?)",
                       (key, name, mode, _json(run_ids),
                        _json(settings or {}), _now()))
        return key

    def get_comparison(self, comparison_id: str) -> dict:
        with self._db() as db:
            row = self._require(db, "comparison_sessions", comparison_id)
            return {"id": comparison_id, "name": row["name"], "mode": row["mode"],
                    "run_ids": json.loads(row["run_ids_json"]),
                    "settings": (policy_settings(json.loads(row["settings_json"]), historical=True)
                                 if row["mode"] == "kinetics" else json.loads(row["settings_json"]))}

    def save_figure_preset(self, name: str, settings: dict) -> str:
        """Preserve existing v1 publication widget/state keys without rewriting."""
        if not name.strip():
            raise ValueError("Preset name is required")
        key = _id()
        with self._db() as db:
            db.execute("INSERT INTO figure_presets VALUES (?,?,?,?)",
                       (key, name.strip(), _json(settings), _now()))
        return key

    def get_figure_preset(self, preset_id: str) -> dict:
        with self._db() as db:
            row = self._require(db, "figure_presets", preset_id)
            name = figure_library.labels(db, "styles").get(preset_id, {}).get("name")
            return {"id": preset_id, "name": name or row["name"],
                    "settings": json.loads(row["settings_json"])}

    def save_figure(self, name: str, run_ids: list[str], preset_id: str | None,
                    composition: dict, overrides: dict | None = None) -> str:
        if not name.strip() or not run_ids:
            raise ValueError("Figure name and referenced analyses are required")
        if composition.get("plot_type") == "kinetics":
            from .kinetic_provenance import publication_report
            from .publication_export import _get_pinned_runs
            composition = policy_settings(composition)
            composition["kinetic_report"] = publication_report(self, _get_pinned_runs(self, run_ids), composition)
            composition.pop("source_figure_id", None)
        elif composition.get("plot_type") == "eyring":
            composition = {"exploratory_run_ids": [], **composition}
        key = _id()
        with self._db() as db:
            for run_id in run_ids:
                self._require(db, "analysis_runs", run_id)
            if preset_id is not None:
                self._require(db, "figure_presets", preset_id)
            db.execute("INSERT INTO saved_figures VALUES (?,?,?,?,?,?,?)",
                       (key, name, _json(run_ids), preset_id, _json(overrides or {}),
                        _json(policy_settings(composition) if composition.get("plot_type") == "kinetics" else composition), _now()))
        return key

    def get_figure(self, figure_id: str) -> dict:
        with self._db() as db:
            row = self._require(db, "saved_figures", figure_id)
            composition = json.loads(row["composition_json"])
            if composition.get("plot_type") == "kinetics":
                composition = policy_settings(composition, historical=True)
            return {"id": figure_id, "name": row["name"],
                    "run_ids": json.loads(row["run_ids_json"]),
                    "preset_id": row["preset_id"],
                    "overrides": json.loads(row["overrides_json"]),
                    "composition": composition}

    def save_figure_template(self, name: str, design: dict) -> dict:
        """Save a reusable source-free layout; validate again at persistence boundary."""
        from .figure_composer import normalize_design
        if not isinstance(name,str) or not name.strip() or len(name)>200:
            raise ValueError("Choose a template name up to 200 characters")
        clean = normalize_design(design, template=True)
        key,timestamp = _id(),_now()
        with self._db() as db:
            db.execute("INSERT INTO figure_layout_templates VALUES (?,?,?,?)",
                       (key,name.strip(),_json(clean),timestamp))
        return self.get_figure_template(key)

    def get_figure_template(self, key: str) -> dict:
        with self._db() as db:
            row = self._require(db,"figure_layout_templates",key)
            name = figure_library.labels(db, "templates").get(key, {}).get("name")
            return {"id":key,"name":name or row["name"],"created_at":row["created_at"],
                    "design":json.loads(row["design_json"])}

    def list_figure_templates(self) -> list[dict]:
        with self._db() as db:
            return figure_library.shown(db, "templates", [dict(row) for row in db.execute(
                "SELECT id,name,created_at FROM figure_layout_templates ORDER BY created_at DESC,id DESC")])

    def save_figure_composition(self, name: str, design: dict, provenance: dict, *, base_id: str | None = None,
                                name_typed: bool = True) -> dict:
        """Freeze a validated composition and retain foreign-key provenance.

        With base_id it becomes the next version of that figure. Earlier versions stay as they are.
        """
        if not name.strip():
            raise ValueError("Figure project name is required")
        from .material_publication import WORKSPACE_SOURCE_PREFIX
        from .thermal_workflow import _ensure_workspace_schema
        refs = sorted(set(provenance.get("measurement_analysis_ids", [])))
        if any(ref.startswith(WORKSPACE_SOURCE_PREFIX) for ref in refs):
            _ensure_workspace_schema(self)
        key, timestamp = _id(), _now()
        with self._db() as db:
            db.execute("INSERT INTO figure_compositions VALUES (?,?,?,?,?)",
                       (key, name.strip(), _json(design), _json(provenance), timestamp))
            for run_id in sorted(set(provenance["run_ids"])):
                db.execute("INSERT INTO figure_composition_runs VALUES (?,?)", (key, run_id))
            for session_id in sorted(set(provenance["session_ids"])):
                db.execute("INSERT INTO figure_composition_sessions VALUES (?,?)", (key, session_id))
            for analysis_id in refs:
                if analysis_id.startswith(WORKSPACE_SOURCE_PREFIX):
                    db.execute("INSERT INTO figure_composition_thermal_windows VALUES (?,?)",
                               (key, analysis_id[len(WORKSPACE_SOURCE_PREFIX):]))
                else:
                    db.execute("INSERT INTO figure_composition_measurements VALUES (?,?)", (key, analysis_id))
            if base_id is not None:
                figure_library.add_version(db, self, key, base_id, name, name_typed)
        return self.get_figure_composition(key)

    def get_figure_composition(self, key: str) -> dict:
        with self._db() as db:
            row = self._require(db, "figure_compositions", key)
            stale = [r["run_id"] for r in db.execute("""
                SELECT src.run_id FROM figure_composition_runs src
                JOIN analysis_runs a ON a.id=src.run_id
                JOIN curves c ON c.id=a.curve_id
                WHERE src.figure_id=? AND a.revision_id!=c.active_revision_id
                ORDER BY src.run_id""", (key,))]
            return {"id": key, **figure_library.describe(db, key, row["name"]), "created_at": row["created_at"],
                    "design": json.loads(row["design_json"]),
                    "provenance": json.loads(row["provenance_json"]),
                    "stale_run_ids": stale}

    def list_figure_compositions(self) -> list[dict]:
        with self._db() as db:
            return figure_library.projects(db)

    # Read-only library queries for the browser UI.
    def list_projects(self) -> list[dict]:
        with self._db() as db:
            return [dict(row) for row in db.execute(
                "SELECT * FROM projects ORDER BY created_at, id")]

    def list_samples(self, project_id: str) -> list[dict]:
        with self._db() as db:
            self._require(db, "projects", project_id)
            return [dict(row) for row in db.execute(
                "SELECT * FROM samples WHERE project_id=? ORDER BY created_at, id", (project_id,))]

    def list_experiments(self, sample_id: str) -> list[dict]:
        with self._db() as db:
            self._require(db, "samples", sample_id)
            rows = db.execute("SELECT * FROM experiments WHERE sample_id=? ORDER BY created_at, id",
                              (sample_id,)).fetchall()
            return [{**dict(row), "metadata": json.loads(row["metadata_json"])}
                    for row in rows]

    def list_curves(self, experiment_id: str) -> list[dict]:
        with self._db() as db:
            self._require(db, "experiments", experiment_id)
            rows = db.execute("""SELECT id, source_curve_id, temperature_c, active_revision_id
                                 FROM curves WHERE experiment_id=? ORDER BY created_at, id""",
                              (experiment_id,)).fetchall()
            return [dict(row) for row in rows]

    def list_analysis_runs(self, project_id: str | None = None) -> list[dict]:
        with self._db() as db:
            sql = """SELECT a.*, c.temperature_c, c.active_revision_id, c.source_curve_id,
                            s.name AS sample_name, s.id AS sample_id,
                            e.original_filename,
                            p.name AS project_name, p.id AS project_id
                     FROM analysis_runs a
                     JOIN curves c ON c.id=a.curve_id
                     JOIN experiments e ON e.id=c.experiment_id
                     JOIN samples s ON s.id=e.sample_id
                     JOIN projects p ON p.id=s.project_id"""
            params: tuple = ()
            if project_id is not None:
                self._require(db, "projects", project_id)
                sql += " WHERE p.id=?"
                params = (project_id,)
            sql += " ORDER BY a.created_at, a.id"
            rows = db.execute(sql, params).fetchall()
            return [
                {"id": row["id"], "curve_id": row["curve_id"], "revision_id": row["revision_id"],
                 "temperature_c": row["temperature_c"],
                 "source_curve_id": row["source_curve_id"],
                 "original_filename": row["original_filename"],
                 "sample_name": row["sample_name"], "sample_id": row["sample_id"],
                 "project_name": row["project_name"], "project_id": row["project_id"],
                 "model": row["model"], "tau_definition": row["tau_definition"],
                 "results": json.loads(row["results_json"]),
                 "is_current": row["revision_id"] == row["active_revision_id"]}
                for row in rows]

    def list_comparisons(self) -> list[dict]:
        with self._db() as db:
            return [{"id": row["id"], "name": row["name"], "mode": row["mode"]}
                    for row in db.execute(
                        "SELECT id, name, mode FROM comparison_sessions ORDER BY created_at, id")]

    def list_figure_presets(self) -> list[dict]:
        with self._db() as db:
            return [self.get_figure_preset(row["id"]) for row in figure_library.shown(db, "styles", [dict(r) for r in db.execute(
                "SELECT id, name FROM figure_presets ORDER BY created_at, id")])]

    def list_saved_figures(self) -> list[dict]:
        with self._db() as db:
            return [{"id": row["id"], "name": row["name"], "preset_id": row["preset_id"]}
                    for row in db.execute(
                        "SELECT id, name, preset_id FROM saved_figures ORDER BY created_at, id")]

    def export_backup_bytes(self) -> bytes:
        """Export a consistent SQLite snapshot plus referenced original uploads.

        Snapshot is safe while the local app remains open. Backups should be
        stored off-computer as the local database has no cloud replication.
        """
        from . import studio_library
        with tempfile.TemporaryDirectory(prefix="vitrifit2-backup-") as temp:
            snapshot = Path(temp) / "vitrifit.sqlite3"
            source = sqlite3.connect(self.db_path)
            destination = sqlite3.connect(snapshot)
            try:
                source.backup(destination)
            finally:
                destination.close()
                source.close()
            with closing(sqlite3.connect(snapshot)) as db:
                # Backups must include BOTH legacy relaxation uploads and
                # specimen-centric DMA/DSC/Tensile/Rheology attachments.
                hashes = {row[0] for row in db.execute(
                    "SELECT DISTINCT file_sha256 FROM experiments")}
                tables = {row[0] for row in db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}
                if "v2_measurement_files" in tables:
                    hashes.update(row[0] for row in db.execute(
                        "SELECT DISTINCT sha256 FROM v2_measurement_files"))
                # CHP-ASSEMBLY-01: saved numeric datasets keep their original input as a raw blob.
                # An archive that carries them is identified as v3 so that a v1/v2-only reader
                # refuses it instead of restoring a library with silently missing datasets.
                generic = "v2_generic_datasets" in tables and db.execute(
                    "SELECT COUNT(*) FROM v2_generic_datasets").fetchone()[0] > 0
                if generic:
                    hashes.update(row[0] for row in db.execute(
                        "SELECT DISTINCT source_sha256 FROM v2_generic_datasets"))
                # Same rule for DMA & Tensile Studio projects: an archive that carries them is v4.
                studio = studio_library.archived_hashes(db)
                hashes = sorted(hashes | studio)
            buffer = BytesIO()
            with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
                archive.write(snapshot, "vitrifit.sqlite3")
                for digest in hashes:
                    raw = (self.blobs / digest).read_bytes()
                    if hashlib.sha256(raw).hexdigest() != digest:
                        raise IOError(f"Corrupt or missing raw upload {digest}")
                    archive.writestr("raw_blobs/" + digest, raw)
                archive.writestr("manifest.json", _json({
                    "format": "vitrifit2-backup-v4" if studio else "vitrifit2-backup-v3" if generic else "vitrifit2-backup-v2",
                    "created_at": _now(),
                    "original_file_hashes": hashes, "database": "vitrifit.sqlite3",
                    "restore": "Stop the app, then extract this archive into the configured VITRIFIT2_DATA_DIR."
                }))
            return buffer.getvalue()
