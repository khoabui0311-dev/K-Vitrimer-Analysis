"""Tensile samples of a project: import, recipes, groups, results, figure inputs and project storage.

Kept apart from the DMA samples: a project can hold both, each with its own groups,
averaging switch and figure format.
"""
from __future__ import annotations

import base64
import copy
import csv
import hashlib
import io
import re

from . import dataio, engine, figures, synthetic, tensile
from . import tensile_compare, tensile_mechanics, tensile_cyclic  # Tensile Studio extension (CP1–CP4)

MAX_SAMPLES = 60
_ID = re.compile(r"^[A-Za-z0-9_.\- ]{1,64}$")


class TensileError(ValueError):
    pass


class TensileSet:
    def __init__(self):
        self.samples = {}
        self.order = []
        self.groups = []
        self.averaging = False
        self.figure_format = figures.validate_format(None, kind="tensile")
        self.figure_samples = None
        # How strain and stress are calculated, the same for every specimen so materials compare like with like.
        self.measures = {"strain": "engineering", "stress": "engineering"}
        self.cyclic = tensile_cyclic.CyclicSet()  # extension: cyclic specimens, kept apart from monotonic ones

    # ------------------------------------------------------------- samples
    def _unique_id(self, wanted):
        base = (wanted or "Specimen").strip()[:48] or "Specimen"
        if not _ID.match(base):
            base = re.sub(r"[^A-Za-z0-9_.\- ]", "_", base) or "Specimen"
        sid, k = base, 2
        while sid in self.samples:
            sid, k = f"{base} ({k})", k + 1
        return sid

    def add_sample(self, raw, *, filename, label, mapping, units, options, geometry, sources=None, material=None,
                   recipe=None, sample_id=None, visible=True, included=True, synthetic_data=False, mechanics=None,
                   mechanics_version=None):
        if len(self.samples) >= MAX_SAMPLES:
            raise TensileError(f"At most {MAX_SAMPLES} tensile specimens per project")
        sid = sample_id if sample_id and sample_id not in self.samples else self._unique_id(label or filename)
        trace = dataio.import_tensile(raw, filename=filename, sample_id=sid, label=label or sid, mapping=mapping,
                                      units=units, options=options, geometry=geometry, sources=sources,
                                      measures=self.measures)
        s = {"sample_id": sid, "label": trace["label"], "raw": raw, "filename": filename,
             "import": {"mapping": dict(mapping), "units": dict(units), "options": dict(options),
                        "geometry": dict(geometry or {}), "sources": dict(sources or {})},
             "trace": trace, "recipe": tensile.default_recipe(), "analysis": None,
             "visible": bool(visible), "included": bool(included), "synthetic": bool(synthetic_data),
             "mechanics": tensile_mechanics.default_mechanics(), "mechanics_version": tensile_mechanics.MECHANICS_VERSION}
        self.samples[sid] = s
        self.order.append(sid)
        try:
            self.set_recipe(sid, recipe or tensile.default_recipe())
            if mechanics:  # stored settings: an outdated choice makes one result unavailable, never the project
                try:
                    s["mechanics"] = tensile_mechanics.opened(mechanics)
                    s["mechanics_version"] = str(mechanics_version or tensile_mechanics.EARLIER_VERSION)
                except engine.DMAError as exc:
                    raise TensileError(str(exc)) from exc
        except TensileError:
            self.remove(sid)
            raise
        if material:
            self.add_to_material(sid, material)
        return s

    def add_to_material(self, sid, material):
        name = str(material).strip()[:60]
        if not name:
            return
        for g in self.groups:
            g["members"] = [m for m in g["members"] if m != sid]
            if g.get("representative") == sid:  # the app proposes again from the remaining specimens
                g["representative"] = None
        g = next((g for g in self.groups if g["name"] == name), None)
        if g is None:
            g = {"name": name, "members": [], "representative": None}
            self.groups.append(g)
        g["members"].append(sid)

    def get(self, sid):
        if sid not in self.samples:
            raise TensileError(f"Unknown tensile specimen {sid!r}")
        return self.samples[sid]

    def remove(self, sid):
        self.get(sid)
        del self.samples[sid]
        self.order.remove(sid)
        for g in self.groups:
            g["members"] = [m for m in g["members"] if m != sid]
            if g.get("representative") == sid:  # the app proposes again from the remaining specimens
                g["representative"] = None
        if self.figure_samples:
            self.figure_samples = [x for x in self.figure_samples if x != sid]

    def update_meta(self, sid, *, label=None, visible=None, included=None):
        s = self.get(sid)
        if label is not None:
            label = str(label).strip()[:80]
            if not label:
                raise TensileError("Label cannot be empty")
            s["label"] = s["trace"]["label"] = s["analysis"]["label"] = label
        if visible is not None:
            s["visible"] = bool(visible)
        if included is not None:
            s["included"] = bool(included)
            if not s["included"]:
                for g in self.groups:
                    if g.get("representative") == sid:
                        g["representative"] = None

    def _reimport(self, sid, geometry, sources, measures):
        s = self.get(sid)
        imp = s["import"]
        try:
            trace = dataio.import_tensile(s["raw"], filename=s["filename"], sample_id=sid, label=s["label"],
                                          mapping=imp["mapping"], units=imp["units"], options=imp["options"],
                                          geometry=geometry, sources=sources, measures=measures)
            return trace, tensile.analyze(trace, s["recipe"])
        except engine.DMAError as exc:
            raise TensileError(f"{s['label']}: {exc}") from exc

    def set_import(self, sid, *, geometry=None, sources=None):
        """Re-import from the stored bytes with new dimensions and/or stress/strain sources; the recipe is kept."""
        s = self.get(sid)
        imp = s["import"]
        geometry = dict(imp["geometry"] if geometry is None else geometry)
        sources = dict(imp.get("sources") or {} if sources is None else sources)
        trace, analysis = self._reimport(sid, geometry, sources, self.measures)
        s["trace"], s["analysis"], imp["geometry"], imp["sources"] = trace, analysis, geometry, sources

    def set_geometry(self, sid, geometry):
        self.set_import(sid, geometry=geometry)

    def set_measures(self, measures):
        """Engineering or true strain/stress for every specimen; all or nothing."""
        m = {"strain": measures.get("strain", "engineering"), "stress": measures.get("stress", "engineering")}
        if set(m.values()) - set(tensile.MEASURES):
            raise TensileError("Strain and stress must be 'engineering' or 'true'")
        new = {sid: self._reimport(sid, self.samples[sid]["import"]["geometry"],
                                   self.samples[sid]["import"].get("sources"), m) for sid in self.order}
        for sid, (trace, analysis) in new.items():
            self.samples[sid]["trace"], self.samples[sid]["analysis"] = trace, analysis
        self.measures = m

    def set_recipe(self, sid, recipe):
        s = self.get(sid)
        try:
            analysis = tensile.analyze(s["trace"], copy.deepcopy(recipe))
        except engine.DMAError as exc:
            raise TensileError(str(exc)) from exc
        s["recipe"], s["analysis"] = analysis["recipe"], analysis
        return analysis

    # ------------------------------------------------------------- extension: methods and corrections
    def set_mechanics(self, sid, mechanics):
        """Corrections and additional methods for one specimen. The accepted monotonic analysis is unchanged."""
        s = self.get(sid)
        try:
            m = tensile_mechanics.with_selection(s["trace"], s["recipe"], mechanics, s.get("mechanics"))
            result = tensile_mechanics.analyze(s["trace"], s["recipe"], m, strict=True)
        except engine.DMAError as exc:
            raise TensileError(str(exc)) from exc
        s["mechanics"], s["mechanics_version"] = m, tensile_mechanics.MECHANICS_VERSION
        return result

    def mechanics_view(self, sid):
        s = self.get(sid)
        out = tensile_mechanics.analyze(s["trace"], s["recipe"], s.get("mechanics"), saved_with=s["mechanics_version"])
        out["corrected_curve"] = None
        if out["corrected"]:
            ct = tensile_mechanics.basis_trace(s["trace"], s["recipe"], s["mechanics"], "corrected")
            out["corrected_curve"] = {"row_ids": ct["row_ids"], "strain": ct["strain"], "stress_pa": ct["stress_pa"]}
        return out

    # ------------------------------------------------------------- groups / results
    def set_groups(self, enabled, groups):
        clean = []
        for g in groups or []:
            name = str(g.get("name", "")).strip()[:60]
            members = [m for m in g.get("members", []) if m in self.samples]
            if not name:
                raise TensileError("Each group needs a name")
            if len(set(members)) != len(members):
                raise TensileError("A specimen appears twice in a group")
            if any(name == c["name"] for c in clean):
                raise TensileError(f"Two materials are called {name!r}")
            rep = g.get("representative")
            clean.append({"name": name, "members": members, "representative": rep if rep in members and self.samples[rep]["included"] else None})
        self.averaging = bool(enabled)
        self.groups = clean

    def representatives(self):
        """Per material: the proposed representative specimen, the user's choice and the one used."""
        out = []
        for g in self.groups:
            prop = tensile.representative_proposal([(m, self.samples[m]["analysis"]) for m in g["members"] if self.samples[m]["included"]])
            chosen = g.get("representative")
            used = chosen if chosen and self.samples[chosen]["included"] else prop["proposed"]
            out.append({"material": g["name"], "proposal": prop, "chosen": g.get("representative"), "used": used,
                        "used_label": self.samples[used]["label"] if used else None})
        return out

    def results_rows(self):
        return [r for sid in self.order for r in tensile.summary_rows(self.samples[sid]["analysis"])]

    def active_groups(self):
        return [{**g, "members": [m for m in g["members"] if self.samples[m]["included"]]}
                for g in self.groups]

    def group_summaries(self):
        if not self.averaging:
            return []
        out = []
        for g in self.groups:
            per = {}
            for sid in g["members"]:
                if not self.samples[sid]["included"]:
                    continue
                for r in tensile.summary_rows(self.samples[sid]["analysis"]):
                    per.setdefault((r["label"], r["unit"], r["quantity"]), []).append((sid, r))
            for (label, unit, quantity), vals in per.items():
                summ = engine.replicate_summary(vals)
                out.append({"group": g["name"], "label": label, "unit": unit, "quantity": quantity,
                            **{k: summ.get(k) for k in ("valid", "reason", "mean", "sd", "n", "samples", "skipped",
                                                        "definition_id")}})
        return out

    def results_csv(self):
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["specimen_id", "label", "quantity", "value", "unit", "valid", "reason", "definition_id",
                    "input_sha256", "data_sha256", "stress_measure", "strain_measure", "included", "engine_version"])
        for r in self.results_rows():
            specimen = self.samples[r["sample_id"]]
            trace = specimen["trace"]
            w.writerow([r["sample_id"], r["label"], r["quantity"], "" if r["value"] is None else repr(r["value"]),
                        r["unit"], r["valid"], r["reason"] or "", r["definition_id"],
                        trace["source"].get("original_sha256"), trace["data_sha256"],
                        trace["calculation"]["stress_measure"], trace["calculation"]["strain_measure"],
                        specimen["included"], tensile.TENSILE_ENGINE_VERSION])
        groups = self.group_summaries()
        if groups:
            w.writerow([])
            w.writerow(["group", "label", "mean", "sd", "n", "unit", "specimens", "skipped", "definition_id"])
            for g in groups:
                w.writerow([g["group"], g["label"], "" if g["mean"] is None else repr(g["mean"]),
                            "" if g["sd"] is None else repr(g["sd"]), g["n"], g["unit"],
                            " | ".join(g["samples"] or []), " | ".join(g["skipped"] or []), g["definition_id"]])
        return buf.getvalue()

    def analysis_json(self):
        return {"engine_version": tensile.TENSILE_ENGINE_VERSION,
                "specimens": [self.samples[sid]["analysis"] | {"source": self.samples[sid]["trace"]["source"],
                                                               "geometry": self.samples[sid]["trace"]["geometry"],
                                                               "included": self.samples[sid]["included"]}
                              for sid in self.order],
                "groups": self.group_summaries(), "definitions": tensile.DEFINITIONS, "measures": self.measures}

    # ------------------------------------------------------------- figures
    def _fig_sample(self, sid, label=None):
        s = self.get(sid)
        return {"sample_id": sid, "label": label or s["label"], "trace": s["trace"], "analysis": s["analysis"]}

    def figure_inputs(self):
        t = self.figure_format["template"]
        if t == "T3":  # one representative curve per material, labelled with the material name
            reps = [r for r in self.representatives() if r["used"]]
            if not reps:
                raise figures.FigureError("Define materials (Materials…) and confirm E windows and break points first")
            return [{**self._fig_sample(r["used"], r["material"]), "color_key": r["material"]} for r in reps], None
        if t == "T4":  # material comparison bars: mean ± SD needs the averaging switch (owner decision)
            if not self.averaging or not self.groups:
                raise figures.FigureError("Turn on “Calculate mean ± SD” and define materials to draw the bar chart")
            groups = self.active_groups()
            ids = [m for g in groups for m in g["members"]]
            return [self._fig_sample(sid) for sid in ids], groups
        ids = self.figure_samples or [s for s in self.order if self.samples[s]["included"]]
        return [self._fig_sample(sid) for sid in ids if self.samples[sid]["included"]], (self.active_groups() if self.averaging else None)

    def set_figure_format(self, fmt, sample_ids=None):
        f = figures.validate_format(fmt, kind="tensile")
        if sample_ids is not None:
            for sid in sample_ids:
                self.get(sid)
            self.figure_samples = list(sample_ids)
        self.figure_format = f
        return f

    # ------------------------------------------------------------- project
    def to_project(self):
        """The extension's keys are written only when they hold something, so projects without it keep the 2.0 layout."""
        plain = tensile_mechanics.default_mechanics()
        return {"engine_version": tensile.TENSILE_ENGINE_VERSION, "samples": [{"sample_id": sid, "label": s["label"], "visible": s["visible"], "included": s["included"],
                             "file": {"name": s["filename"], "sha256": hashlib.sha256(s["raw"]).hexdigest(),
                                      "data_base64": base64.b64encode(s["raw"]).decode("ascii")},
                             "import": s["import"], "recipe": s["recipe"], "data_sha256": s["trace"]["data_sha256"],
                             "synthetic": s["synthetic"],
                             **({"mechanics": s["mechanics"], "mechanics_version": s["mechanics_version"]} if s.get("mechanics") not in (None, plain) else {})}
                            for sid, s in ((sid, self.samples[sid]) for sid in self.order)],
                **({"cyclic": self.cyclic.to_project()} if self.cyclic.order else {}),
                "groups": self.groups, "averaging": self.averaging, "measures": self.measures,
                "figure": {"format": self.figure_format, "samples": self.figure_samples}}

    @classmethod
    def from_project(cls, obj):
        new, report = cls(), []
        new.measures = dict((obj or {}).get("measures") or new.measures)
        for item in (obj or {}).get("samples", []):
            raw = base64.b64decode(item["file"]["data_base64"])
            if hashlib.sha256(raw).hexdigest() != item["file"]["sha256"]:
                raise TensileError(f"Stored file for {item['sample_id']} fails its SHA-256 check")
            imp = item["import"]
            s = new.add_sample(raw, filename=item["file"]["name"], label=item["label"], mapping=imp["mapping"],
                               units=imp["units"], options=imp["options"], geometry=imp.get("geometry"),
                               sources=imp.get("sources"), recipe=item["recipe"], sample_id=item["sample_id"], visible=item.get("visible", True),
                               included=item.get("included", True), synthetic_data=item.get("synthetic", False),
                               mechanics=item.get("mechanics"), mechanics_version=item.get("mechanics_version"))
            old = tensile_mechanics.analyze(s["trace"], s["recipe"], s["mechanics"], saved_with=s["mechanics_version"])["outdated"]
            report.append({"sample_id": s["sample_id"], "kind": "tensile",
                           "data_identical": s["trace"]["data_sha256"] == item.get("data_sha256"),
                           **({"outdated": f"{s['label']}: {', '.join(old)}"} if old else {})})
        new.set_groups((obj or {}).get("averaging", False), (obj or {}).get("groups", []))
        new.cyclic, cyc_report = tensile_cyclic.CyclicSet.from_project((obj or {}).get("cyclic"))
        report.extend(cyc_report)
        fig = (obj or {}).get("figure") or {}
        new.figure_format = figures.validate_format(fig.get("format"), kind="tensile")
        saved = fig.get("samples")  # None: all included samples. An empty list was chosen and stays empty.
        new.figure_samples = saved if saved in (None, []) else [x for x in saved if x in new.samples] or None
        return new, report

    # ------------------------------------------------------------- demo
    def load_demo(self):
        """Two materials × three specimens, exported with all UTM columns; widths and thicknesses as if measured.
        Generated, not measured."""
        specs = [("Film A", [dict(e_mpa=48, yield_mpa=4.0, hardening_mpa=3.0, strain_break=1.42),
                             dict(e_mpa=52, yield_mpa=4.2, hardening_mpa=3.1, strain_break=1.55),
                             dict(e_mpa=50, yield_mpa=4.1, hardening_mpa=2.9, strain_break=1.36)]),
                 ("Blend B", [dict(e_mpa=175, yield_mpa=8.8, hardening_mpa=1.5, strain_break=0.60),
                              dict(e_mpa=185, yield_mpa=9.1, hardening_mpa=1.6, strain_break=0.66),
                              dict(e_mpa=180, yield_mpa=9.0, hardening_mpa=1.4, strain_break=0.55)])]
        dims = [(5.02, 0.51), (4.97, 0.49), (5.05, 0.50)]
        seed = 0
        for material, curves in specs:
            for k, kw in enumerate(curves):
                seed += 1
                w, t = dims[k]
                label = f"{material}-{k + 1}"
                d = synthetic.tensile(**kw, noise=0.01, seed=seed)
                text = synthetic.tensile_to_csv(d, columns="full", width_mm=w, thickness_mm=t, gauge_mm=20.0,
                                                preamble=["# Synthetic tensile test generated by VitriFit DMA "
                                                          "(not measured)"])
                raw = text.encode("utf-8")
                p = dataio.preview(raw, f"{label}.csv")
                sm = p["suggested_tensile_mapping"]
                s = self.add_sample(raw, filename=f"{label} tensile.csv", label=label,
                                    mapping={k2: v["index"] for k2, v in sm.items()},
                                    units={k2: v["unit"] for k2, v in sm.items()},
                                    options={"encoding": p["encoding"], **{k2: p["suggested"][k2] for k2 in
                                             ("delimiter", "decimal", "skip_lines", "header_rows")}},
                                    geometry={"width_mm": w, "thickness_mm": t, "gauge_length_mm": 20.0},
                                    sources={"stress": "force", "strain": "length"}, material=material,
                                    synthetic_data=True)
                self.set_recipe(s["sample_id"], {"modulus": {"strain_low": 0.005, "strain_high": 0.02},
                                                 "break_row_id": s["trace"]["row_ids"][d["break_index"]]})
        self.averaging = False

    # ------------------------------------------------------------- views
    def state(self):
        out = []
        for sid in self.order:
            s = self.samples[sid]
            an, tr = s["analysis"], s["trace"]
            out.append({"sample_id": sid, "label": s["label"], "filename": s["filename"], "visible": s["visible"],
                        "included": s["included"], "n_rows": len(tr["row_ids"]), "recipe": s["recipe"],
                        "items": an["items"], "errors": an["errors"], "warnings": an["warnings"],
                        "rows": tensile.summary_rows(an), "source": tr["source"], "geometry": tr["geometry"],
                        "declared_units": tr["declared_units"], "stress_origin": tr["stress_origin"],
                        "strain_origin": tr["strain_origin"], "data_sha256": tr["data_sha256"],
                        "calculation": tr["calculation"], "sources": s["import"].get("sources") or {},
                        "mapped": sorted(s["import"]["mapping"]),
                        "synthetic": s["synthetic"], "mechanics": s.get("mechanics"),
                        "mechanics_result": tensile_mechanics.analyze(tr, s["recipe"], s.get("mechanics"), saved_with=s["mechanics_version"])})
        hashes = {s["sample_id"]: s["mechanics_result"]["inputs_sha256"] for s in out}
        return {"samples": out, "groups": self.groups,
                "comparison_inputs": {"monotonic": tensile_compare.monotonic_inputs(self, hashes),
                                      "cyclic": tensile_compare.cyclic_inputs(self.cyclic)}, "averaging": self.averaging,
                "group_summaries": self.group_summaries(), "figure_format": self.figure_format,
                "figure_samples": self.figure_samples, "definitions": tensile.DEFINITIONS,
                "measures": self.measures, "representatives": self.representatives(),
                "engine_version": tensile.TENSILE_ENGINE_VERSION,
                "cyclic": self.cyclic.state(), "mechanics_definitions": tensile_mechanics.DEFINITIONS}

    def trace_view(self, sid):
        tr = self.get(sid)["trace"]
        return {"sample_id": sid, "row_ids": tr["row_ids"], "stress_pa": tr["stress_pa"], "strain": tr["strain"],
                "time_s": tr["time_s"]}
