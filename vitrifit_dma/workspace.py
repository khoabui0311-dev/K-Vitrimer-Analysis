"""In-memory DMA workspace and `.vdma` project files.

A project stores the original file bytes, the confirmed import options, each sample's
recipe, replicate groups and the figure format. Opening a project re-imports from the
stored bytes and recomputes every analysis; nothing numerical is trusted from the file.
"""
from __future__ import annotations

import base64
import copy
import csv
import hashlib
import io
import json
import re
import uuid
from datetime import datetime, timezone

from . import __version__, dataio, engine, figures, synthetic, tensile_mechanics
from .tensile_workspace import TensileSet
from .protocol_workspace import ProtocolSet

PROJECT_SCHEMA = "vitrifit-dma-project-1"
# Written when a project holds parts that VitriFit 2.0 would drop without a word on its next save. Versions that do not
# know this name refuse the file and leave it as it is. A project without such parts keeps the name of 2.0.
PROJECT_SCHEMA_21 = "vitrifit-dma-project-2"
FORMAT_SCHEMA = "vitrifit-dma-format-1"
MAX_SAMPLES = 60
_ID = re.compile(r"^[A-Za-z0-9_.\- ]{1,64}$")


class WorkspaceError(ValueError):
    pass


class Workspace:
    def __init__(self):
        self.reset()

    def reset(self):
        self.token = uuid.uuid4().hex  # names this open project. A page that shows another one is refused
        self.name = "Untitled DMA project"
        self.library_entry = None  # the saved version in the research library that this project came from
        self.samples = {}  # sample_id -> dict
        self.order = []
        self.groups = []
        self.averaging = False
        self.figure_format = copy.deepcopy(figures.DEFAULT_FORMAT)
        self.figure_samples = None  # None = all included samples
        self.synthetic = False
        self.tensile = TensileSet()
        self.protocols = ProtocolSet()

    # ------------------------------------------------------------- samples
    def _unique_id(self, wanted):
        base = (wanted or "Sample").strip()[:48] or "Sample"
        if not _ID.match(base):
            base = re.sub(r"[^A-Za-z0-9_.\- ]", "_", base) or "Sample"
        sid, k = base, 2
        while sid in self.samples:
            sid, k = f"{base} ({k})", k + 1
        return sid

    def add_sample(self, raw, *, filename, label, mapping, units, options, tan_delta_source="computed",
                   recipe=None, sample_id=None, visible=True, included=True, synthetic_data=False):
        if len(self.samples) >= MAX_SAMPLES:
            raise WorkspaceError(f"At most {MAX_SAMPLES} samples per project")
        sid = sample_id if sample_id and sample_id not in self.samples else self._unique_id(label or filename)
        trace = dataio.import_trace(raw, filename=filename, sample_id=sid, label=label or sid, mapping=mapping,
                                    units=units, options=options, tan_delta_source=tan_delta_source)
        s = {"sample_id": sid, "label": trace["label"], "raw": raw, "filename": filename,
             "import": {"mapping": dict(mapping), "units": dict(units), "options": dict(options),
                        "tan_delta_source": tan_delta_source},
             "trace": trace, "recipe": engine.default_recipe(), "analysis": None,
             "visible": bool(visible), "included": bool(included), "synthetic": bool(synthetic_data)}
        self.samples[sid] = s
        self.order.append(sid)
        self.set_recipe(sid, recipe or engine.default_recipe())
        return s

    def get(self, sid):
        if sid not in self.samples:
            raise WorkspaceError(f"Unknown sample {sid!r}")
        return self.samples[sid]

    def remove(self, sid):
        self.get(sid)
        del self.samples[sid]
        self.order.remove(sid)
        for g in self.groups:
            g["members"] = [m for m in g["members"] if m != sid]
        if self.figure_samples:
            self.figure_samples = [x for x in self.figure_samples if x != sid]

    def update_meta(self, sid, *, label=None, visible=None, included=None):
        s = self.get(sid)
        if label is not None:
            label = str(label).strip()[:80]
            if not label:
                raise WorkspaceError("Label cannot be empty")
            s["label"] = s["trace"]["label"] = label
            if s["analysis"]:
                s["analysis"]["label"] = label
        if visible is not None:
            s["visible"] = bool(visible)
        if included is not None:
            s["included"] = bool(included)

    def set_recipe(self, sid, recipe):
        s = self.get(sid)
        full = {**engine.default_recipe(), **copy.deepcopy(recipe or {})}
        unknown = set(full) - set(engine.default_recipe())
        if unknown:
            raise WorkspaceError("Unknown recipe keys: " + ", ".join(sorted(unknown)))
        try:
            analysis = engine.analyze(s["trace"], full)
        except engine.DMAError as exc:
            raise WorkspaceError(str(exc)) from exc
        s["recipe"], s["analysis"] = full, analysis
        return analysis

    def segments(self, sid, threshold=None):
        s = self.get(sid)
        thr = threshold or s["recipe"]["reversal_threshold_c"]
        return engine.propose_segments(s["trace"]["temperature_c"], reversal_threshold_c=thr)

    def candidates(self, sid):
        s = self.get(sid)
        seg = s["analysis"]["segment"]
        return engine.tan_delta_peak_candidates(s["trace"], seg)

    # ------------------------------------------------------------- groups / summary
    def set_groups(self, enabled, groups):
        clean = []
        for g in groups or []:
            name = str(g.get("name", "")).strip()[:60]
            members = [m for m in g.get("members", []) if m in self.samples]
            if not name:
                raise WorkspaceError("Each group needs a name")
            if len(set(members)) != len(members):
                raise WorkspaceError("A sample appears twice in a group")
            clean.append({"name": name, "members": members})
        self.averaging = bool(enabled)
        self.groups = clean

    def results_rows(self):
        rows = []
        for sid in self.order:
            s = self.samples[sid]
            if s["analysis"]:
                rows.extend(engine.summary_rows(s["analysis"]))
        return rows

    def active_groups(self):
        return [{**g, "members": [m for m in g["members"] if self.samples[m]["included"]]}
                for g in self.groups]

    def group_summaries(self):
        """Mean ± SD per result label, over group members; only when averaging is enabled."""
        if not self.averaging:
            return []
        out = []
        for g in self.groups:
            per_label = {}
            for sid in g["members"]:
                if not self.samples[sid]["included"]:
                    continue
                for r in engine.summary_rows(self.samples[sid]["analysis"]):
                    per_label.setdefault((r["label"], r["unit"]), []).append((sid, r))
            for (label, unit), vals in per_label.items():
                summ = engine.replicate_summary(vals)
                out.append({"group": g["name"], "label": label, "unit": unit, **{k: summ.get(k) for k in
                            ("valid", "reason", "mean", "sd", "n", "samples", "skipped", "definition_id")}})
        return out

    def results_csv(self):
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["sample_id", "label", "quantity", "value", "unit", "valid", "reason", "definition_id",
                    "input_sha256", "data_sha256", "included", "engine_version"])
        for r in self.results_rows():
            sample = self.samples[r["sample_id"]]
            trace = sample["trace"]
            w.writerow([r["sample_id"], r["label"], r["quantity"], "" if r["value"] is None else repr(r["value"]),
                        r["unit"], r["valid"], r["reason"] or "", r["definition_id"],
                        trace["source"].get("original_sha256"), trace["data_sha256"],
                        sample["included"], engine.ENGINE_VERSION])
        groups = self.group_summaries()
        if groups:
            w.writerow([])
            w.writerow(["group", "label", "mean", "sd", "n", "unit", "samples", "skipped", "definition_id"])
            for g in groups:
                w.writerow([g["group"], g["label"], "" if g["mean"] is None else repr(g["mean"]),
                            "" if g["sd"] is None else repr(g["sd"]), g["n"], g["unit"],
                            " | ".join(g["samples"] or []), " | ".join(g["skipped"] or []), g["definition_id"]])
        return buf.getvalue()

    def analysis_json(self):
        return {"schema": "vitrifit-dma-results-1", "app_version": __version__,
                "engine_version": engine.ENGINE_VERSION, "project": self.name,
                "samples": [{k: v for k, v in self.samples[sid]["analysis"].items() if k != "segments"}
                            | {"source": self.samples[sid]["trace"]["source"], "included": self.samples[sid]["included"]} for sid in self.order],
                "groups": self.group_summaries() if self.averaging else [],
                "definitions": engine.DEFINITIONS,
                "tensile": self.tensile.analysis_json() if self.tensile.order else None}

    # ------------------------------------------------------------- figures
    def figure_inputs(self, sample_ids=None):
        ids = sample_ids if sample_ids is not None else (self.figure_samples or
                                                         [s for s in self.order if self.samples[s]["included"]])
        out = []
        for sid in ids:
            s = self.get(sid)
            if not s["included"]:
                continue
            out.append({"sample_id": sid, "label": s["label"], "trace": s["trace"], "analysis": s["analysis"]})
        groups = self.active_groups() if self.averaging else None
        return out, groups

    def set_figure_format(self, fmt, sample_ids=None):
        f = figures.validate_format(fmt)
        if sample_ids is not None:
            for sid in sample_ids:
                self.get(sid)
            self.figure_samples = list(sample_ids)
        self.figure_format = f
        return f

    def format_file(self, kind="dma"):
        fmt = self.tensile.figure_format if kind == "tensile" else self.figure_format
        return {"schema": FORMAT_SCHEMA, "app_version": __version__, "format": fmt}

    @staticmethod
    def read_format_file(obj):
        if not isinstance(obj, dict) or obj.get("schema") != FORMAT_SCHEMA:
            raise WorkspaceError("Not a VitriFit DMA figure format file")
        fmt = dict(obj["format"])
        # Colours are tied to sample IDs of the original project; keep only display settings.
        fmt["colors"] = {}
        return figures.validate_format(fmt)

    # ------------------------------------------------------------- projects
    def parts_21(self):
        """What the project holds that VitriFit 2.0 does not know, for the user to read."""
        t, plain = self.tensile, tensile_mechanics.default_mechanics()
        corrected = sum(1 for s in t.samples.values() if s.get("mechanics") not in (None, plain))
        found = [(len(self.protocols.order), "protocol dataset(s)"), (len(self.protocols.analysis_order), "protocol analysis record(s)"),
                 (corrected, "tensile specimen(s) with further methods or corrections"), (len(t.cyclic.order), "cyclic test(s)")]
        return [f"{n} {what}" for n, what in found if n]

    def compatible_copy(self):
        """A separate file for VitriFit 2.0, without the parts that 2.0 does not know. It names what is left out. The open
        project is not changed, and this is only made when the user asks for it."""
        out, left_out = self.to_project(), self.parts_21()
        out.pop("protocols", None)
        out["tensile"].pop("cyclic", None)
        for s in out["tensile"]["samples"]:
            s.pop("mechanics", None)
            s.pop("mechanics_version", None)
        return {**out, "schema": PROJECT_SCHEMA, "name": f"{self.name} (copy for 2.0)"[:120], "compatible_copy": {"left_out": left_out}}

    def to_project(self):
        out = {
            "schema": PROJECT_SCHEMA_21 if self.parts_21() else PROJECT_SCHEMA, "app_version": __version__, "engine_version": engine.ENGINE_VERSION,
            "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "name": self.name,
            "synthetic": self.synthetic,
            "samples": [{"sample_id": sid, "label": s["label"], "visible": s["visible"], "included": s["included"],
                         "file": {"name": s["filename"], "sha256": hashlib.sha256(s["raw"]).hexdigest(),
                                  "data_base64": base64.b64encode(s["raw"]).decode("ascii")},
                         "import": s["import"], "recipe": s["recipe"], "data_sha256": s["trace"]["data_sha256"],
                         "synthetic": s["synthetic"]}
                        for sid, s in ((sid, self.samples[sid]) for sid in self.order)],
            "groups": self.groups, "averaging": self.averaging,
            "figure": {"format": self.figure_format, "samples": self.figure_samples},
            "tensile": self.tensile.to_project(),
        }
        if not self.protocols.empty():  # older projects and ordinary DMA projects keep their exact layout
            out["protocols"] = self.protocols.to_project()
        return out

    def load_project(self, obj):
        if not isinstance(obj, dict) or obj.get("schema") not in (PROJECT_SCHEMA, PROJECT_SCHEMA_21):
            if isinstance(obj, dict) and str(obj.get("schema")).startswith("vitrifit-dma-project-"):
                raise WorkspaceError("This project was saved by a newer version of VitriFit. Open it there; the file was not changed")
            raise WorkspaceError("Not a VitriFit DMA project (.vdma)")
        new = Workspace()
        new.name = str(obj.get("name") or "DMA project")[:120]
        new.synthetic = bool(obj.get("synthetic"))
        report = []
        for item in obj.get("samples", []):
            raw = base64.b64decode(item["file"]["data_base64"])
            if hashlib.sha256(raw).hexdigest() != item["file"]["sha256"]:
                raise WorkspaceError(f"Stored file for {item['sample_id']} fails its SHA-256 check")
            imp = item["import"]
            s = new.add_sample(raw, filename=item["file"]["name"], label=item["label"], mapping=imp["mapping"],
                               units=imp["units"], options=imp["options"],
                               tan_delta_source=imp.get("tan_delta_source", "computed"), recipe=item["recipe"],
                               sample_id=item["sample_id"], visible=item.get("visible", True),
                               included=item.get("included", True), synthetic_data=item.get("synthetic", False))
            same = s["trace"]["data_sha256"] == item.get("data_sha256")
            report.append({"sample_id": s["sample_id"], "data_identical": same})
        new.set_groups(obj.get("averaging", False), obj.get("groups", []))
        fig = obj.get("figure") or {}
        new.figure_format = figures.validate_format(fig.get("format"))
        saved = fig.get("samples")  # None: all included samples. An empty list was chosen and stays empty.
        new.figure_samples = saved if saved in (None, []) else [x for x in saved if x in new.samples] or None
        new.tensile, tensile_report = TensileSet.from_project(obj.get("tensile"))
        report.extend(tensile_report)
        new.protocols, protocol_report = ProtocolSet.from_project(obj.get("protocols"))
        report.extend(protocol_report)
        self.__dict__.update(new.__dict__)
        return report

    # ------------------------------------------------------------- demo
    def load_demo(self):
        """DMA: three replicate films and one two-peak film; tensile: matching specimens (generated, not measured)."""
        self.reset()
        self.name = "Synthetic DMA demo"
        self.synthetic = True
        specs = [("Film A-1", 105.0, 8.0, ((105.0, 0.95, 9.0),), 1),
                 ("Film A-2", 107.0, 8.6, ((107.0, 0.92, 9.5),), 2),
                 ("Film A-3", 104.0, 7.7, ((104.0, 0.98, 8.8),), 3),
                 ("Blend B", 112.0, 11.0, ((62.0, 0.12, 8.0), (112.0, 0.85, 10.0)), 4)]
        for label, ta, er, peaks, seed in specs:
            d = synthetic.ramp(tm=ta - 10, er=er, peaks=peaks, base=0.015, noise=0.002, seed=seed)
            text = synthetic.to_csv(d, preamble=["# Synthetic DMA ramp generated by VitriFit DMA (not measured)"])
            raw = text.encode("utf-8")
            p = dataio.preview(raw, f"{label}.csv")
            mapping = {k: v["index"] for k, v in p["suggested_mapping"].items()}
            s = self.add_sample(raw, filename=f"{label}.csv", label=label, mapping=mapping,
                                units={"temperature": "°C", "modulus": "MPa", "time": "min"},
                                options={"encoding": p["encoding"], **{k: p["suggested"][k] for k in
                                         ("delimiter", "decimal", "skip_lines", "header_rows")}},
                                synthetic_data=True)
            recipe = {"peaks": [{"label": f"Tα{i + 1}" if len(peaks) > 1 else "Tα", "t_low": t - 25, "t_high": t + 25}
                                for i, (t, _, _) in enumerate(peaks)],
                      "onset": {"glassy": [40, 70], "transition": [ta - 12, ta - 4]},
                      "glassy_modulus": {"mode": "point", "temperature_c": 30},
                      "rubbery_modulus": {"mode": "window", "t_low": 160, "t_high": 190},
                      "density_g_cm3": 1.2}
            if len(peaks) > 1:
                recipe["peaks"][0].update(t_low=45, t_high=80)
            self.set_recipe(s["sample_id"], recipe)
        self.set_groups(False, [{"name": "Film A", "members": ["Film A-1", "Film A-2", "Film A-3"]}])
        self.figure_format = figures.validate_format({"template": "F2", "height_mm": 95})
        self.tensile.load_demo()

    # ------------------------------------------------------------- views
    def state(self):
        out = []
        for sid in self.order:
            s = self.samples[sid]
            an = s["analysis"]
            out.append({"sample_id": sid, "label": s["label"], "filename": s["filename"], "visible": s["visible"],
                        "included": s["included"], "n_rows": len(s["trace"]["row_ids"]), "recipe": s["recipe"],
                        "segments": an["segments"], "segment": an["segment"], "items": an["items"],
                        "errors": an["errors"], "warnings": an["warnings"], "heating_rate": an["heating_rate"],
                        "rows": engine.summary_rows(an), "source": s["trace"]["source"],
                        "declared_units": s["trace"]["declared_units"], "loss_origin": s["trace"]["loss_origin"],
                        "tan_delta_source": s["trace"]["tan_delta_source"],
                        "data_sha256": s["trace"]["data_sha256"], "synthetic": s["synthetic"]})
        return {"name": self.name, "project_token": self.token, "app_version": __version__, "engine_version": engine.ENGINE_VERSION,
                "synthetic": self.synthetic, "samples": out, "groups": self.groups, "averaging": self.averaging,
                "group_summaries": self.group_summaries(), "figure_format": self.figure_format,
                "figure_samples": self.figure_samples, "templates": figures.TEMPLATES,
                "width_presets": figures.WIDTH_PRESETS, "definitions": engine.DEFINITIONS,
                "palette": figures.PALETTE, "tensile": self.tensile.state(),
                "tensile_templates": figures.TENSILE_TEMPLATES}

    def trace_view(self, sid):
        s = self.get(sid)
        tr = s["trace"]
        return {"sample_id": sid, "row_ids": tr["row_ids"], "temperature_c": tr["temperature_c"],
                "storage_pa": tr["storage_pa"], "loss_pa": tr["loss_pa"], "tan_delta": tr["tan_delta"],
                "time_s": tr["time_s"], "candidates": self.candidates(sid)}


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False)
