"""Protocol datasets and saved protocol analyses of the DMA Studio workspace, and their HTTP routes.

Saved analyses store the researcher's spec and a digest of every source they read. A source that is
removed or changed (new data, or a different recipe for a batch) makes the analysis *stale*: its numbers
are withheld until the researcher reviews and confirms the spec again. Projects (.vdma) keep the original
bytes; opening one re-imports and recomputes, nothing numerical is trusted from the file.
"""
from __future__ import annotations

import base64
import copy
import hashlib
import json
import re
from datetime import datetime, timezone

from . import dataio, engine, protocols as P

PROJECT_KEY_SCHEMA = "vitrifit-dma-protocols-project-1"
KINDS = ("hold", "cycles", "multifrequency", "batch")
TOLERANCE_KEY = "temperature_tolerance_c"     # in every hold batch saved since measured temperatures are compared
MAX_DATASETS = 40
MAX_ANALYSES = 200
UNREADABLE = (AttributeError, IndexError, KeyError, OverflowError, TypeError, ValueError)
_ID = re.compile(r"^[A-Za-z0-9_.\- ]{1,64}$")


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ProtocolSet:
    def __init__(self):
        self.datasets = {}
        self.order = []
        self.analyses = {}
        self.analysis_order = []
        self._next = 1
        self._withheld_cache = {}

    def empty(self):
        return not self.order and not self.analysis_order

    # ------------------------------------------------------------- datasets
    def _unique_id(self, wanted):
        base = (wanted or "Dataset").strip()[:48] or "Dataset"
        if not _ID.match(base):
            base = re.sub(r"[^A-Za-z0-9_.\- ]", "_", base) or "Dataset"
        did, k = base, 2
        while did in self.datasets:
            did, k = f"{base} ({k})", k + 1
        return did

    def add_dataset(self, raw, *, filename, label, mapping, units, options, modulus_kind, dataset_id=None,
                    synthetic=False):
        if len(self.datasets) >= MAX_DATASETS:
            raise P.ProtocolError(f"At most {MAX_DATASETS} protocol datasets per project")
        did = dataset_id if dataset_id and dataset_id not in self.datasets else self._unique_id(label or filename)
        data = P.import_dataset(raw, filename=filename, dataset_id=did, label=label or did, mapping=mapping,
                                units=units, options=options, modulus_kind=modulus_kind)
        self.datasets[did] = {"dataset_id": did, "raw": raw, "filename": filename, "data": data,
                              "import": {"mapping": {k: int(v) for k, v in mapping.items()},
                                         "units": dict(units or {}), "options": dict(options),
                                         "modulus_kind": modulus_kind}, "synthetic": bool(synthetic)}
        self.order.append(did)
        return self.datasets[did]

    def get_dataset(self, did):
        if did not in self.datasets:
            raise P.ProtocolError(f"Unknown protocol dataset {did!r}")
        return self.datasets[did]

    def remove_dataset(self, did):
        self.get_dataset(did)
        del self.datasets[did]
        self.order.remove(did)

    def dataset_view(self, did):
        d = self.get_dataset(did)["data"]
        return {**{k: d[k] for k in ("dataset_id", "label", "row_ids", "columns", "declared_units", "modulus_kind",
                                     "symbols", "missing", "data_sha256", "source")},
                "frequency_groups": P.frequency_groups(d)}

    # ------------------------------------------------------------- sources and staleness
    def _studio(self, ws):
        return {sid: ws.samples[sid]["trace"] for sid in ws.order}

    def _source_digests(self, ws, kind, spec):
        try:
            return self._read_digests(ws, kind, spec)
        except UNREADABLE as exc:
            raise P.ProtocolError(f"The settings are not readable ({type(exc).__name__})") from exc

    def _read_digests(self, ws, kind, spec):
        out = {}
        if kind == "hold":
            did = spec.get("dataset_id")
            out[f"dataset:{did}"] = self.datasets[did]["data"]["data_sha256"] if did in self.datasets else None
        elif kind == "cycles":
            for e in spec.get("entries") or []:
                sid = e.get("sample_id")
                out[f"sample:{sid}"] = ws.samples[sid]["trace"]["data_sha256"] if sid in ws.samples else None
        elif kind == "multifrequency":
            if spec.get("dataset_id"):
                did = spec["dataset_id"]
                out[f"dataset:{did}"] = self.datasets[did]["data"]["data_sha256"] if did in self.datasets else None
            for e in spec.get("studio_sources") or []:
                sid = e.get("sample_id")
                out[f"sample:{sid}"] = ws.samples[sid]["trace"]["data_sha256"] if sid in ws.samples else None
        elif kind == "batch":
            for sid in spec.get("sample_ids") or []:
                if spec.get("kind") == "ramp":
                    s = ws.samples.get(sid)
                    out[f"sample:{sid}"] = None if s is None else P.digest([s["trace"]["data_sha256"], s["recipe"]])
                else:
                    d = self.datasets.get(sid)
                    out[f"dataset:{sid}"] = None if d is None else d["data"]["data_sha256"]
        return out

    @staticmethod
    def outdated(a):
        """Reason a saved analysis was calculated with other rules than these, or None.

        Only analyses that read a hold or a value at a chosen temperature depend on the changed tool."""
        spec, old = a["spec"], a.get("protocol_version")
        if old == P.PROTOCOL_VERSION:
            return None
        if not (a["kind"] == "hold" or a["kind"] == "cycles" and spec.get("common_temperatures_c")
                or a["kind"] == "batch" and spec.get("kind") == "hold"):
            return None
        return (f"Outdated: calculated with {old or 'an unnamed version'} of the rules, now {P.PROTOCOL_VERSION}. Rows at the ends "
                "of a hold and values that are reached more than once can now be read differently; results withheld until "
                "you review and confirm the settings again")

    def staleness(self, ws, a):
        if not isinstance(a["spec"], dict) or not isinstance(a["sources"], dict):
            return None                               # reported by withheld() and view()
        try:
            now = self._source_digests(ws, a["kind"], a["spec"])
        except P.ProtocolError:
            return None
        changed = [k for k in a["sources"] if now.get(k) != a["sources"][k]]
        if not changed:
            return self.outdated(a)
        names = ", ".join(k.split(":", 1)[1] for k in changed[:4])
        gone = [k for k in changed if now.get(k) is None]
        what = "was removed" if gone and len(gone) == len(changed) else "changed since this analysis was saved"
        return f"Source {names} {what}; results withheld until you review and confirm the settings again"

    # ------------------------------------------------------------- compute
    def compute(self, ws, kind, spec):
        """Settings that cannot be read are refused like any other unusable choice. One damaged record must not keep
        the other analyses of the project from being shown."""
        try:
            if not isinstance(spec or {}, dict):
                raise P.ProtocolError("The settings are not readable")
            return self._compute(ws, kind, spec)
        except (P.ProtocolError, engine.DMAError):
            raise
        except UNREADABLE as exc:
            raise P.ProtocolError(f"The settings are not readable ({type(exc).__name__}: {str(exc)[:120]})") from exc

    def _compute(self, ws, kind, spec):
        spec = copy.deepcopy(spec or {})
        if kind == "hold":
            d = self.get_dataset(P._need(spec, "dataset_id", "the dataset"))["data"]
            res = P.analyze_hold(d, P._need(spec, "recipe", "the hold settings"))
            return res
        if kind == "cycles":
            return P.compare_cycles(self._studio(ws), spec)
        if kind == "multifrequency":
            studio = []
            for e in spec.get("studio_sources") or []:
                sid = P._need(e, "sample_id", "the studio sample")
                if sid not in ws.samples:
                    raise P.ProtocolError(f"Sample {sid!r} is not in the project")
                studio.append((sid, ws.samples[sid]["trace"], P._need(e, "frequency", f"the frequency of {sid}"),
                               P._need(e, "frequency_unit", f"the frequency unit of {sid}")))
            data = None
            if spec.get("dataset_id"):
                data = self.get_dataset(spec["dataset_id"])["data"]
            if data is None and not studio:
                raise P.ProtocolError("Choose a dataset with a frequency column or studio samples with declared "
                                      "frequencies")
            if data is not None and studio:
                raise P.ProtocolError("Use either one multifrequency dataset or studio samples, not both")
            kind_mod = data["modulus_kind"] if data is not None else "tensile"
            calc = {k: v for k, v in spec.items() if k not in ("dataset_id", "studio_sources")}
            res = P.analyze_multifrequency(P.frequency_sources(data, studio), calc, modulus_kind=kind_mod)
            res["spec"] = spec
            res["source"] = None if data is None else {"dataset_id": data["dataset_id"],
                                                       "data_sha256": data["data_sha256"],
                                                       "original_sha256": data["source"]["original_sha256"],
                                                       "filename": data["source"]["filename"]}
            if data is None:
                res["warnings"].append("Studio samples are imported as tensile/flexural E′; declared frequencies are "
                                       "the researcher's, not read from the files")
            return res
        if kind == "batch":
            return self.batch_preview(ws, spec)
        raise P.ProtocolError(f"Unknown protocol analysis kind {kind!r}")

    def recompute(self, ws, a):
        """Result of a saved analysis. A hold batch saved before measured temperatures were compared is refused when it
        pooled holds that do not match: its mean must not come back as a current result. The record is not changed."""
        res = self.compute(ws, a["kind"], a["spec"])
        if not isinstance(a["sources"], dict):
            raise P.ProtocolError("The record does not say which sources it was computed from")
        if a["kind"] == "batch" and a["spec"].get("kind") == "hold" and TOLERANCE_KEY not in a["spec"]:
            labels = P.temperature_only_withheld(res)
            if labels:
                why = next(s for s in res["summaries"] if s["label"] == labels[0])["temperature"]["reason"]
                raise P.ProtocolError(
                    "Saved before measured hold temperatures were compared, and it pooled holds that do not match. "
                    f"{why[0].upper() + why[1:]}. Review & confirm keeps the individual values and withholds these means; to pool with your "
                    "own tolerance, preview a new batch")
        return res

    def batch_preview(self, ws, spec):
        k = P._need(spec, "kind", "the batch kind (ramp or hold)")
        ids = P._need(spec, "sample_ids", "the samples")
        if k == "ramp":
            if spec.get(TOLERANCE_KEY) is not None:
                raise P.ProtocolError("The measured-temperature tolerance applies to hold batches only")
            samples = {sid: {"trace": s["trace"], "recipe": s["recipe"]} for sid, s in ws.samples.items()}
            return P.batch_preview_ramp(samples, P._need(spec, "recipe", "the recipe"), ids,
                                        expected_direction=spec.get("expected_direction"),
                                        overrides=spec.get("overrides"), excluded=spec.get("excluded"))
        if k == "hold":
            return P.batch_preview_hold({d: self.datasets[d]["data"] for d in self.order},
                                        P._need(spec, "recipe", "the hold settings"), ids,
                                        overrides=spec.get("overrides"), excluded=spec.get("excluded"),
                                        temperature_tolerance_c=spec.get(TOLERANCE_KEY))
        raise P.ProtocolError("Batch kind must be ramp or hold")

    def batch_apply(self, ws, spec, expected_preview_sha256, name):
        """Commit the previewed batch: only valid samples get the recipe; others are untouched."""
        preview = self.batch_preview(ws, spec)
        if not expected_preview_sha256 or preview["preview_sha256"] != expected_preview_sha256:
            raise P.ProtocolError("The preview is out of date (data, recipes or settings changed); preview again "
                                  "before applying")
        applied = []
        for r in preview["rows"]:
            if r["status"] != "valid":
                continue
            if spec["kind"] == "ramp":
                ws.set_recipe(r["sample_id"], r["recipe"])
            else:
                self.save(ws, "hold", {"dataset_id": r["sample_id"], "recipe": r["recipe"]},
                          f"{name or 'Batch'} · {r['sample_id']}")
            applied.append(r["sample_id"])
        record = self.save(ws, "batch", spec, name or "Batch")
        return {"applied": applied, "preview": preview, "analysis_id": record["id"]}

    # ------------------------------------------------------------- saved analyses
    def save(self, ws, kind, spec, name, analysis_id=None):
        if kind not in KINDS:
            raise P.ProtocolError(f"Unknown protocol analysis kind {kind!r}")
        if analysis_id is None and len(self.analyses) >= MAX_ANALYSES:
            raise P.ProtocolError(f"At most {MAX_ANALYSES} saved protocol analyses")
        if analysis_id is not None:
            # Replacing a saved analysis keeps its ID and place; it must exist and stay the same kind.
            if self.get(analysis_id)["kind"] != kind:
                raise P.ProtocolError(f"{analysis_id} is a {self.analyses[analysis_id]['kind']} analysis; it cannot be "
                                      f"replaced by a {kind} analysis")
        self.compute(ws, kind, spec)   # refuse a spec that cannot be computed
        gone = [k.split(":", 1)[1] for k, v in self._source_digests(ws, kind, spec).items() if v is None]
        if gone:                       # saved without its source, it would look current although the source is missing
            raise P.ProtocolError(f"Not in this project: {', '.join(gone[:4])}. Import it again, or choose the sources "
                                  "again without it")
        if kind == "batch" and spec.get("kind") == "hold":
            spec = {TOLERANCE_KEY: None, **spec}      # record that no tolerance was entered
        if analysis_id is None:
            analysis_id = f"P{self._next}"
            self._next += 1
            self.analysis_order.append(analysis_id)
        a = {"id": analysis_id, "kind": kind, "name": str(name or kind).strip()[:120] or kind,
             "spec": copy.deepcopy(spec), "sources": self._source_digests(ws, kind, spec), "saved_at": _now(),
             "protocol_version": P.PROTOCOL_VERSION}
        self.analyses[analysis_id] = a
        return a

    def get(self, aid):
        if aid not in self.analyses:
            raise P.ProtocolError(f"Unknown protocol analysis {aid!r}")
        return self.analyses[aid]

    def remove(self, aid):
        self.get(aid)
        del self.analyses[aid]
        self.analysis_order.remove(aid)

    def withheld(self, ws, a, revision=None):
        """Reason a saved analysis whose sources are unchanged still cannot be recomputed (e.g. a cycle selection
        saved without its rows), or None. Cached per analysis, settings and source revision."""
        if self.staleness(ws, a) is not None:
            return None
        key = (a["id"], json.dumps(a["spec"], sort_keys=True, default=str), revision or self.sources_revision(ws))
        if key not in self._withheld_cache:
            try:
                self.recompute(ws, a)
                self._withheld_cache[key] = None
            except (P.ProtocolError, engine.DMAError) as exc:
                self._withheld_cache[key] = str(exc)
            if len(self._withheld_cache) > 4 * MAX_ANALYSES:
                self._withheld_cache.pop(next(iter(self._withheld_cache)))
        return self._withheld_cache[key]

    def view(self, ws, aid):
        a = self.get(aid)
        stale = self.staleness(ws, a)
        out = {"analysis": a, "stale": stale is not None, "stale_reason": stale, "result": None, "error": None}
        if stale is None:
            try:
                out["result"] = self.recompute(ws, a)
            except (P.ProtocolError, engine.DMAError) as exc:
                out["error"] = str(exc)
        return out

    def export(self, ws, aid, fmt):
        v = self.view(ws, aid)
        a = v["analysis"]
        if v["stale"]:
            raise P.ProtocolError(v["stale_reason"])
        if v["error"]:
            raise P.ProtocolError(v["error"])
        res = v["result"]
        safe = re.sub(r"[^A-Za-z0-9_.-]", "_", a["name"])[:60] or a["id"]
        if fmt == "json":
            body = {"schema": "vitrifit-dma-protocol-export-1", "analysis": a, "result": res,
                    "definitions": P.DEFINITIONS, "exported_at": _now()}
            return json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf-8"), "application/json", \
                f"{safe}.json"
        note = [["# VitriFit DMA protocol analysis", a["kind"], a["name"], "saved", a["saved_at"]],
                ["# protocol", P.PROTOCOL_VERSION, "engine", engine.ENGINE_VERSION, "tool",
                 P.TOOL_PIN["tool_id"], P.TOOL_PIN["commit"]],
                ["# settings", json.dumps(a["spec"], ensure_ascii=False, sort_keys=True)],
                ["# sources", json.dumps(a["sources"], sort_keys=True)]]
        note += [["# warning", w] for w in res.get("warnings", [])]
        if res.get("limits"):
            note.append(["# limits", res["limits"]])
        if a["kind"] == "hold":
            note.append(["# source", res["original_sha256"], "data", res["data_sha256"]])
            rows = P.hold_summary_rows(res) + P.hold_temperature_rows(res)
            rows.append({})
            rows += [{"dataset_id": res["dataset_id"], **r} for r in res["series"]]
            text = P.table_csv(rows, note)
        elif a["kind"] == "cycles":
            text = P.table_csv(P.cycles_table(res), note)
        elif a["kind"] == "multifrequency":
            rows = P.multifrequency_table(res)
            arr = res.get("arrhenius")
            if arr:
                note.append(["# arrhenius", json.dumps({k: arr.get(k) for k in (
                    "valid", "reason", "model", "definition", "points", "value", "ea_se_j_mol", "ea_ci95_j_mol",
                    "ln_prefactor_hz", "r_squared", "degrees_of_freedom", "residual_ln_hz", "labels", "choices", "differing_choices",
                    "warnings")},
                    ensure_ascii=False)])
            text = P.table_csv(rows, note)
        else:
            text = P.table_csv([], note) + P.batch_csv(res)
        return text.encode("utf-8-sig"), "text/csv", f"{safe}.csv"

    def sources_revision(self, ws):
        """Digest of every input a protocol result can depend on: protocol datasets, studio traces and recipes.

        The Protocols tab compares it with the revision a draft preview was computed from, so an edit in the DMA ramp
        tab marks the draft out of date instead of leaving an old result on screen as if it were current."""
        return P.digest({"datasets": {did: self.datasets[did]["data"]["data_sha256"] for did in self.order},
                         "samples": {sid: [s["trace"]["data_sha256"], s.get("recipe")] for sid, s in ws.samples.items()}})

    def state(self, ws):
        rev = self.sources_revision(ws)
        return {"sources_revision": rev, "datasets": [{"dataset_id": did, "label": d["data"]["label"], "filename": d["filename"],
                              "n_rows": len(d["data"]["row_ids"]), "columns": list(d["data"]["columns"]),
                              "declared_units": d["data"]["declared_units"], "modulus_kind": d["data"]["modulus_kind"],
                              "symbols": d["data"]["symbols"], "missing": {k: len(v) for k, v in d["data"]["missing"].items()},
                              "data_sha256": d["data"]["data_sha256"],
                              "original_sha256": d["data"]["source"]["original_sha256"],
                              "frequency_groups": P.frequency_groups(d["data"]), "synthetic": d["synthetic"]}
                             for did, d in ((x, self.datasets[x]) for x in self.order)],
                "analyses": [{**{k: a[k] for k in ("id", "kind", "name", "saved_at")},
                              "stale_reason": self.staleness(ws, a), "withheld_reason": self.withheld(ws, a, rev)}
                             for a in (self.analyses[x] for x in self.analysis_order)],
                "choices": {"units": {k: list(v) for k, v in P.UNIT_CHOICES.items()},
                            "modulus_kinds": P.MODULUS_KINDS, "lookup_methods": list(P.LOOKUP_METHODS),
                            "tg_kinds": list(P.TG_KINDS), "arrhenius_models": P.ARRHENIUS_MODELS},
                "definitions": P.DEFINITIONS, "protocol_version": P.PROTOCOL_VERSION, "tool": P.TOOL_PIN,
                "limits": {"cycles": P.CYCLE_LIMITS, "multifrequency": P.MULTI_LIMITS,
                           "hold": P.proto.HOLD_LIMITS, "arrhenius": P.proto.ARRHENIUS_LIMITS}}

    # ------------------------------------------------------------- projects
    def to_project(self):
        return {"schema": PROJECT_KEY_SCHEMA, "protocol_version": P.PROTOCOL_VERSION,
                "datasets": [{"dataset_id": did, "label": d["data"]["label"], "synthetic": d["synthetic"],
                              "file": {"name": d["filename"], "sha256": hashlib.sha256(d["raw"]).hexdigest(),
                                       "data_base64": base64.b64encode(d["raw"]).decode("ascii")},
                              "import": d["import"], "data_sha256": d["data"]["data_sha256"]}
                             for did, d in ((x, self.datasets[x]) for x in self.order)],
                "analyses": [self.analyses[a] for a in self.analysis_order], "next": self._next}

    @classmethod
    def from_project(cls, obj):
        new, report = cls(), []
        if not obj:
            return new, report
        if obj.get("schema") != PROJECT_KEY_SCHEMA:
            raise P.ProtocolError("Unknown protocol section in this project")
        for item in obj.get("datasets", []):
            raw = base64.b64decode(item["file"]["data_base64"])
            if hashlib.sha256(raw).hexdigest() != item["file"]["sha256"]:
                raise P.ProtocolError(f"Stored file for {item['dataset_id']} fails its SHA-256 check")
            imp = item["import"]
            d = new.add_dataset(raw, filename=item["file"]["name"], label=item["label"], mapping=imp["mapping"],
                                units=imp["units"], options=imp["options"], modulus_kind=imp["modulus_kind"],
                                dataset_id=item["dataset_id"], synthetic=item.get("synthetic", False))
            report.append({"dataset_id": d["dataset_id"], "data_identical": d["data"]["data_sha256"] == item.get("data_sha256")})
        for a in obj.get("analyses", []):
            if a.get("kind") not in KINDS:
                raise P.ProtocolError(f"Unknown protocol analysis kind {a.get('kind')!r}")
            new.analyses[a["id"]] = {k: copy.deepcopy(a[k]) for k in ("id", "kind", "name", "spec", "sources", "saved_at")}
            # Before each analysis named its rules, the project did.
            new.analyses[a["id"]]["protocol_version"] = str(a.get("protocol_version") or obj.get("protocol_version") or "")
            if isinstance(a["spec"], dict) and new.outdated(new.analyses[a["id"]]):
                report.append({"analysis_id": a["id"], "data_identical": True, "outdated": f"{a['name']} ({a['id']})"})
            new.analysis_order.append(a["id"])
        new._next = int(obj.get("next") or len(new.analysis_order) + 1)
        return new, report

    # ------------------------------------------------------------- demo
    def load_demo(self, ws):
        """Synthetic hold, multifrequency ramp and a heat–cool–heat studio sample (generated, not measured)."""
        from . import synthetic
        hold = P.synthetic_hold_csv(drift_c_per_s=1e-4, missing_rows=(7,)).encode("utf-8")
        p = dataio.preview(hold, "Hold 150C.csv")
        self.add_dataset(hold, filename="Hold 150C.csv", label="Hold 150 °C",
                         mapping={"time": 0, "temperature": 1, "storage": 2, "loss": 3, "tan_delta": 4},
                         units={"time": "s", "temperature": "°C", "storage": "MPa", "loss": "kPa"},
                         options={"encoding": p["encoding"], **{k: p["suggested"][k] for k in
                                  ("delimiter", "decimal", "skip_lines", "header_rows")}},
                         modulus_kind="tensile", synthetic=True)
        multi, _ = P.synthetic_multifrequency_csv((0.1, 1.0, 10.0))
        raw = multi.encode("utf-8")
        p = dataio.preview(raw, "Multifrequency.csv")
        self.add_dataset(raw, filename="Multifrequency.csv", label="Multifrequency ramp",
                         mapping={"time": 0, "temperature": 1, "frequency": 2, "amplitude": 3, "storage": 4,
                                  "loss": 5, "tan_delta": 6},
                         units={"time": "min", "temperature": "°C", "frequency": "Hz", "amplitude": "%",
                                "storage": "MPa", "loss": "MPa"},
                         options={"encoding": p["encoding"], **{k: p["suggested"][k] for k in
                                  ("delimiter", "decimal", "skip_lines", "header_rows")}},
                         modulus_kind="tensile", synthetic=True)
        hch = synthetic.heat_cool_heat(t_start=30, t_end=180, step=1.0, tm=95, er=8.0, peaks=((105.0, 0.9, 9.0),),
                                       base=0.015)
        text = synthetic.to_csv(hch, preamble=["# Synthetic heat-cool-heat DMA cycles generated by VitriFit DMA "
                                               "(not measured)"]).encode("utf-8")
        p = dataio.preview(text, "Cycles.csv")
        if "Cycles" not in ws.samples:
            ws.add_sample(text, filename="Cycles.csv", label="Cycles",
                          mapping={k: v["index"] for k, v in p["suggested_mapping"].items()},
                          units={"temperature": "°C", "modulus": "MPa", "time": "min"},
                          options={"encoding": p["encoding"], **{k: p["suggested"][k] for k in
                                   ("delimiter", "decimal", "skip_lines", "header_rows")}}, synthetic_data=True)


# ----------------------------------------------------------------- routes

def route(ws, method, parts, body):
    """Return ('json', obj) or ('download', bytes, mime, filename). parts follow 'protocols/'."""
    ps = ws.protocols
    if method == "GET":
        if parts == ["state"]:
            return ("json", ps.state(ws))
        if len(parts) == 2 and parts[0] == "dataset":
            return ("json", ps.dataset_view(parts[1]))
        if len(parts) == 2 and parts[0] == "analysis":
            return ("json", ps.view(ws, parts[1]))
        if len(parts) == 3 and parts[0] == "analysis" and parts[2] in ("csv", "json"):
            return ("download", *ps.export(ws, parts[1], parts[2]))
        raise KeyError("Not found")
    if method == "DELETE":
        if len(parts) == 2 and parts[0] == "dataset":
            ps.remove_dataset(parts[1])
        elif len(parts) == 2 and parts[0] == "analysis":
            ps.remove(parts[1])
        else:
            raise KeyError("Not found")
        return ("json", ps.state(ws))
    if parts == ["import"]:
        raw = base64.b64decode(body["data_base64"])
        d = ps.add_dataset(raw, filename=body.get("filename", "data"), label=body.get("label", ""),
                           mapping=body.get("mapping") or {}, units=body.get("units") or {},
                           options=body.get("options") or {}, modulus_kind=body.get("modulus_kind"))
        return ("json", {"dataset_id": d["dataset_id"], "state": ps.state(ws)})
    if parts == ["demo"]:
        ps.load_demo(ws)
        return ("json", ps.state(ws))
    if parts == ["segments"]:
        sid = body.get("sample_id")
        if sid not in ws.samples:
            raise P.ProtocolError(f"Unknown sample {sid!r}")
        return ("json", {"sample_id": sid, "segments": P.cycle_segments(ws.samples[sid]["trace"],
                                                                         body.get("reversal_threshold_c"))})
    if len(parts) == 2 and parts[1] == "preview" and parts[0] in KINDS:
        # The response says which sources it was computed from, so the client can tell later edits apart.
        return ("json", {**ps.compute(ws, parts[0], body.get("spec")), "sources_revision": ps.sources_revision(ws)})
    if parts == ["batch", "apply"]:
        return ("json", {**ps.batch_apply(ws, body.get("spec") or {}, body.get("expected_preview_sha256"),
                                          body.get("name")), "state": ps.state(ws)})
    if parts == ["analysis"]:
        a = ps.save(ws, body.get("kind"), body.get("spec"), body.get("name"), body.get("analysis_id"))
        return ("json", {"analysis": a, "state": ps.state(ws)})
    if len(parts) == 3 and parts[0] == "analysis" and parts[2] == "figure":
        from . import protocol_figure
        return ("json", protocol_figure.build(ps, ws, parts[1], body.get("quantity"), body.get("saved_at")))
    if len(parts) == 3 and parts[0] == "analysis" and parts[2] == "confirm":
        a = ps.get(parts[1])
        ps.save(ws, a["kind"], a["spec"], a["name"], a["id"])
        return ("json", {"view": ps.view(ws, a["id"]), "state": ps.state(ws)})
    raise KeyError("Not found")
