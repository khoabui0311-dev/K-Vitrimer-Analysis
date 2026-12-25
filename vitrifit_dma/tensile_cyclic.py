"""Cyclic tensile tests in the Tensile Studio: import, proposed and confirmed cycles, per-cycle metrics, export.

Import reuses the monotonic tensile import (same column roles, explicit units and geometry, raw bytes kept).
The cycle work basis is always the engineering curve. Cycles are only what the user confirmed; proposals
from MECH-TENSILE-01 are shown, never applied by themselves. Optional zero/compliance corrections use
tensile_mechanics.corrected_trace (toe compensation is not offered for cycles).
"""
from __future__ import annotations

import base64
import copy
import csv
import hashlib
import io
import math
import re

import numpy as np

from . import dataio, engine, tensile_mechanics as tm
from .engine import DMAError, digest
from .vendor import kpa_tensile_mech as mech

CYCLIC_VERSION = "vitrifit-tensile-cyclic-2"     # 2: declared tolerances read as decimals (Library #69)
MAX_CYCLIC = 30
STRESS_UNITS = tm.STRESS_UNITS


class CyclicError(ValueError):
    pass


def default_recipe():
    return {"cycles": None, "reference_stress": None, "closure_strain_tolerance": 0.0,
            "closure_stress_tolerance": None, "matched_strain": None, "peak_strain_tolerance": 0.0,
            "corrections": None}


def _num(v, name, nonneg=False):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise CyclicError(f"{name} must be a finite number")
    if nonneg and v < 0:
        raise CyclicError(f"{name} must not be negative")
    return float(v)


def _stress(spec, name):
    if spec is None:
        return None
    if not isinstance(spec, dict) or set(spec) != {"value", "unit"} or spec["unit"] not in STRESS_UNITS:
        raise CyclicError(f"{name}: give a value and a unit (Pa, kPa or MPa)")
    return _num(spec["value"], name) * STRESS_UNITS[spec["unit"]]


def validate_recipe(recipe):
    r = {**default_recipe(), **copy.deepcopy(recipe or {})}
    if set(r) - set(default_recipe()):
        raise CyclicError("Unknown cyclic recipe keys: " + ", ".join(sorted(set(r) - set(default_recipe()))))
    if r["cycles"] is not None:
        if not isinstance(r["cycles"], list):
            raise CyclicError("Cycles must be a list of {start_row, peak_row, end_row}")
        for c in r["cycles"]:
            if not isinstance(c, dict) or set(c) != {"start_row", "peak_row", "end_row"}:
                raise CyclicError("Each cycle needs start_row, peak_row and end_row (end_row may be empty)")
    _stress(r["reference_stress"], "Reference stress")
    _num(r["closure_strain_tolerance"], "Closure strain tolerance", True)
    if r["closure_stress_tolerance"] is not None:
        if _stress(r["closure_stress_tolerance"], "Closure stress tolerance") < 0:
            raise CyclicError("Closure stress tolerance must not be negative")
    if r["matched_strain"] is not None:
        _num(r["matched_strain"], "Matched strain")
    _num(r["peak_strain_tolerance"], "Peak strain tolerance", True)
    if r["corrections"] is not None:
        c = r["corrections"]
        if not isinstance(c, dict) or c.get("toe"):
            raise CyclicError("Cycles accept compliance and zero corrections only (no toe compensation)")
        tm.validate({"corrections": c})
    return r


def _outdated(recipe, saved_with):
    """The one thing a corrected rule can change here: a difference of exactly the declared tolerance. Zero stays equal."""
    if saved_with in (None, CYCLIC_VERSION) or not recipe["cycles"] or not (
            recipe["closure_strain_tolerance"] or recipe["peak_strain_tolerance"] or _stress(recipe["closure_stress_tolerance"], "tol")):
        return []
    return [f"Outdated setting: saved with {saved_with}. {CYCLIC_VERSION} reads the declared tolerances exactly, so a loop or a "
            "peak that lies exactly on a tolerance can now count as closed or equal. Check it, then confirm the cycles again"]


def analyze(trace, recipe, saved_with=None):
    """Per-cycle metrics on the engineering curve (corrected if declared). saved_with: version of stored settings."""
    r = validate_recipe(recipe)
    out = {"version": CYCLIC_VERSION, "engine": mech.ENGINE, "recipe": r, "data_sha256": trace["data_sha256"],
           "basis": "raw", "history": [], "cycles": None, "series": None, "errors": [], "warnings": [],
           "outdated": _outdated(r, saved_with)}
    base = trace
    if r["corrections"]:
        try:
            ct = tm.corrected_trace(trace, {"corrections": r["corrections"]})
        except (DMAError, mech.MechError) as exc:
            raise CyclicError(f"Corrections: {exc}") from exc
        if ct is not None:
            base, out["basis"], out["history"] = ct, "corrected", ct["corrections"]
            out["corrected_data_sha256"] = ct["data_sha256"]
    rows = base["row_ids"]
    e, s = base["engineering_strain"], base["engineering_stress_pa"]
    out["inputs_sha256"] = digest(tm.canonical({"data": trace["data_sha256"], "recipe": r}))
    if not r["cycles"]:
        out["errors"].append("No cycles confirmed yet: propose reversals and confirm the cycles")
        return out
    pos = {rid: i for i, rid in enumerate(rows)}
    idx = []
    for k, c in enumerate(r["cycles"]):
        try:
            idx.append({"start": pos[str(c["start_row"])], "peak": pos[str(c["peak_row"])],
                        "end": None if c["end_row"] in (None, "") else pos[str(c["end_row"])]})
        except KeyError as exc:
            raise CyclicError(f"Cycle {k + 1}: row {exc.args[0]} is not in this test") from exc
    try:
        a = mech.analyze_cycles(e, s, idx, time_s=base["time_s"],
                                reference_stress=_stress(r["reference_stress"], "Reference stress"),
                                closure_strain_tolerance=r["closure_strain_tolerance"],
                                closure_stress_tolerance=_stress(r["closure_stress_tolerance"], "tol") or 0.0)
        series = mech.compare_cycles(e, s, a, matched_strain=r["matched_strain"],
                                     peak_strain_tolerance=r["peak_strain_tolerance"])
    except mech.MechError as exc:
        raise CyclicError(str(exc)) from exc
    for c in a["cycles"]:
        for k in ("start_row", "peak_row", "end_row"):
            c[k + "_id"] = None if c[k] is None else rows[c[k]]
        rs = c["residual_strain"]
        for k in ("row_before", "row_after"):
            if rs.get(k) is not None:
                rs[k + "_id"] = rows[rs[k]]
    for g in a["rests"]:
        g["first_row_id"], g["last_row_id"] = rows[g["first_row"]], rows[g["last_row"]]
    out["cycles"], out["rests"], out["drift"] = a["cycles"], a["rests"], a["drift"]
    out["warnings"] = out["outdated"] + a["warnings"] + series["warnings"]
    out["series"] = series
    return out


class CyclicSet:
    def __init__(self):
        self.samples, self.order = {}, []

    def get(self, sid):
        if sid not in self.samples:
            raise CyclicError(f"Unknown cyclic specimen {sid!r}")
        return self.samples[sid]

    def _id(self, wanted):
        base = re.sub(r"[^A-Za-z0-9_.\- ]", "_", (wanted or "Cyclic").strip()[:48]) or "Cyclic"
        base = "Cyclic" if set(base) <= {"."} else base      # "." and ".." are not usable in an address
        sid, k = base, 2
        while sid in self.samples:
            sid, k = f"{base} ({k})", k + 1
        return sid

    def add_sample(self, raw, *, filename, label, mapping, units, options, geometry, sources=None, recipe=None,
                   sample_id=None, synthetic_data=False, included=True, material=None, saved_with=None):
        if len(self.samples) >= MAX_CYCLIC:
            raise CyclicError(f"At most {MAX_CYCLIC} cyclic specimens per project")
        sid = sample_id if sample_id and sample_id not in self.samples else self._id(label or filename)
        try:
            trace = dataio.import_tensile(raw, filename=filename, sample_id=sid, label=label or sid, mapping=mapping,
                                          units=units, options=options, geometry=geometry, sources=sources,
                                          measures={"strain": "engineering", "stress": "engineering"})
        except DMAError as exc:
            raise CyclicError(str(exc)) from exc
        s = {"sample_id": sid, "label": trace["label"], "raw": raw, "filename": filename, "trace": trace,
             "import": {"mapping": dict(mapping), "units": dict(units), "options": dict(options),
                        "geometry": dict(geometry or {}), "sources": dict(sources or {})},
             "recipe": default_recipe(), "analysis": None, "synthetic": bool(synthetic_data),
             "included": bool(included), "material": (str(material).strip()[:60] or None) if material else None}
        self.samples[sid] = s
        self.order.append(sid)
        try:
            self.set_recipe(sid, recipe or default_recipe(), saved_with)
        except CyclicError:
            self.remove(sid)
            raise
        return s

    def remove(self, sid):
        self.get(sid)
        del self.samples[sid]
        self.order.remove(sid)

    def update_meta(self, sid, *, label=None, included=None, material=None):
        s = self.get(sid)
        if label is not None and str(label).strip():
            s["label"] = s["trace"]["label"] = str(label).strip()[:80]
        if included is not None:
            s["included"] = bool(included)
        if material is not None:
            s["material"] = str(material).strip()[:60] or None

    def set_recipe(self, sid, recipe, saved_with=None):
        s = self.get(sid)
        s["analysis"] = analyze(s["trace"], recipe, saved_with)
        s["saved_with"] = saved_with or CYCLIC_VERSION
        s["recipe"] = s["analysis"]["recipe"]
        return s["analysis"]

    def propose(self, sid, min_amplitude):
        s = self.get(sid)
        tr = s["trace"]
        try:
            p = mech.propose_reversals(tr["engineering_strain"], min_amplitude=_num(min_amplitude, "Minimum amplitude", True))
        except mech.MechError as exc:
            raise CyclicError(str(exc)) from exc
        rows = tr["row_ids"]
        return {"proposal_only": True, "min_amplitude": p["min_amplitude"], "notes": p["notes"],
                "reversals": [{**x, "row_id": rows[x["row"]]} for x in p["reversals"]],
                "holds": [{"first_row_id": rows[h["first_row"]], "last_row_id": rows[h["last_row"]]} for h in p["holds"]],
                "cycles": [{"start_row": rows[c["start"]], "peak_row": rows[c["peak"]],
                            "end_row": None if c["end"] is None else rows[c["end"]],
                            "end_is_last_row": bool(c.get("end_is_last_row"))} for c in p["cycles"]]}

    # ------------------------------------------------------------- exports
    def curve_csv(self, sid):
        s = self.get(sid)
        an, tr = s["analysis"], s["trace"]
        cyc = {}
        for c in an.get("cycles") or []:
            end = c["end_row"] if c["end_row"] is not None else c["peak_row"]
            for i in range(c["start_row"], end + 1):
                cyc.setdefault(i, (c["cycle"], "loading" if i <= c["peak_row"] else "unloading"))
        corrected = None
        if an["basis"] == "corrected":
            corrected = tm.corrected_trace(tr, {"corrections": an["recipe"]["corrections"]})
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["# specimen", sid, "source_sha256", tr["source"].get("original_sha256"), "data_sha256",
                    tr["data_sha256"], "basis", an["basis"], "engine", CYCLIC_VERSION])
        w.writerow(["row_id", "time_s", "engineering_strain", "engineering_stress_pa", "corrected_strain",
                    "corrected_stress_pa", "cycle", "branch"])
        for i, rid in enumerate(tr["row_ids"]):
            c = cyc.get(i, ("", "outside confirmed cycles"))
            w.writerow([rid, "" if tr["time_s"] is None else repr(tr["time_s"][i]), repr(tr["engineering_strain"][i]),
                        repr(tr["engineering_stress_pa"][i]),
                        "" if corrected is None else repr(corrected["engineering_strain"][i]),
                        "" if corrected is None else repr(corrected["engineering_stress_pa"][i]), c[0], c[1]])
        return buf.getvalue()

    def cycles_csv(self):
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["specimen_id", "label", "material", "included", "cycle", "status", "start_row", "peak_row",
                    "end_row", "peak_strain", "peak_stress_pa", "loading_work_j_m3", "unloading_work_j_m3",
                    "recovered_energy_j_m3", "net_cycle_work_j_m3", "net_work_is_enclosed_area", "loss_ratio",
                    "closure_delta_strain", "closure_delta_stress_pa", "reference_stress_pa", "residual_strain",
                    "recoverable_fraction", "residual_reason", "peak_stress_retention", "loading_work_retention",
                    "softening", "matched_strain", "matched_stress_pa", "matched_softening", "matched_reason",
                    "basis", "corrections", "source_sha256", "data_sha256", "inputs_sha256", "geometry", "warnings",
                    "definition_id", "engine"])
        for sid in self.order:
            s = self.samples[sid]
            an, tr = s["analysis"], s["trace"]
            series = {c["cycle"]: c for c in (an["series"] or {}).get("cycles", [])}
            for c in an["cycles"] or []:
                rs, sr, cl = c["residual_strain"], series.get(c["cycle"], {}), c.get("closure") or {}
                f = lambda v: "" if v is None else repr(v)
                w.writerow([sid, s["label"], s.get("material") or "", s["included"], c["cycle"], c["status"],
                            c["start_row_id"], c["peak_row_id"], c["end_row_id"] or "", f(c["peak_strain"]),
                            f(c["peak_stress"]), f(c["loading_work"]), f(c["unloading_work"]),
                            f(c["recovered_energy"]), f(c["net_work"]), cl.get("net_work_is_enclosed_area", ""),
                            f(c["loss_ratio"]), f(cl.get("delta_strain")), f(cl.get("delta_stress")),
                            f(an["recipe"]["reference_stress"] and _stress(an["recipe"]["reference_stress"], "r")),
                            f(rs.get("value")), f(rs.get("recoverable_fraction")), rs.get("reason") or "",
                            f(sr.get("peak_stress_retention")), f(sr.get("loading_work_retention")),
                            f(sr.get("softening")), f(an["recipe"]["matched_strain"]), f(sr.get("matched_stress")),
                            f(sr.get("matched_softening")), sr.get("matched_reason") or "", an["basis"],
                            " | ".join(h["kind"] for h in an["history"]), tr["source"].get("original_sha256"),
                            tr["data_sha256"], an["inputs_sha256"], repr(tr["geometry"]),
                            " | ".join(c["warnings"] + an["warnings"]), c["definition_id"], CYCLIC_VERSION])
        return buf.getvalue()

    # ------------------------------------------------------------- project
    def to_project(self):
        return {"engine_version": CYCLIC_VERSION, "samples": [
            {"sample_id": sid, "label": s["label"], "included": s["included"], "material": s.get("material"),
             "file": {"name": s["filename"], "sha256": hashlib.sha256(s["raw"]).hexdigest(),
                      "data_base64": base64.b64encode(s["raw"]).decode("ascii")},
             "import": s["import"], "recipe": s["recipe"], "data_sha256": s["trace"]["data_sha256"],
             "inputs_sha256": s["analysis"]["inputs_sha256"], "synthetic": s["synthetic"],
             **({"engine_version": s["saved_with"]} if s["analysis"]["outdated"] else {})}
            for sid, s in ((sid, self.samples[sid]) for sid in self.order)]}

    @classmethod
    def from_project(cls, obj):
        new, report = cls(), []
        for item in (obj or {}).get("samples", []):
            raw = base64.b64decode(item["file"]["data_base64"])
            if hashlib.sha256(raw).hexdigest() != item["file"]["sha256"]:
                raise CyclicError(f"Stored file for {item['sample_id']} fails its SHA-256 check")
            imp = item["import"]
            s = new.add_sample(raw, filename=item["file"]["name"], label=item["label"], mapping=imp["mapping"],
                               units=imp["units"], options=imp["options"], geometry=imp.get("geometry"),
                               sources=imp.get("sources"), recipe=item["recipe"], sample_id=item["sample_id"],
                               synthetic_data=item.get("synthetic", False), included=item.get("included", True),
                               material=item.get("material"),
                               saved_with=str(item.get("engine_version") or obj.get("engine_version") or "an unnamed version"))
            report.append({"sample_id": s["sample_id"], "kind": "tensile_cyclic",
                           "data_identical": s["trace"]["data_sha256"] == item.get("data_sha256"),
                           "results_identical": s["analysis"]["inputs_sha256"] == item.get("inputs_sha256") and not s["analysis"]["outdated"],
                           **({"outdated": f"{s['label']}: cycles compared with a tolerance"} if s["analysis"]["outdated"] else {})})
        return new, report

    # ------------------------------------------------------------- views
    def state(self):
        return {"samples": [{"sample_id": sid, "label": s["label"], "filename": s["filename"],
                             "included": s["included"], "material": s.get("material"),
                             "n_rows": len(s["trace"]["row_ids"]), "recipe": s["recipe"], "analysis": s["analysis"],
                             "geometry": s["trace"]["geometry"], "source": s["trace"]["source"],
                             "has_time": s["trace"]["time_s"] is not None, "synthetic": s["synthetic"],
                             "data_sha256": s["trace"]["data_sha256"], "strain_origin": s["trace"]["strain_origin"],
                             "stress_origin": s["trace"]["stress_origin"],
                             "calculation": s["trace"]["calculation"]}
                            for sid, s in ((sid, self.samples[sid]) for sid in self.order)],
                "definitions": {k: v for k, v in mech.DEFINITIONS.items() if k.startswith("mech_cycle")
                                or k.startswith("mech_residual") or k.startswith("mech_correction")
                                or k == "mech_signed_work_trapezoid_v1"},
                "version": CYCLIC_VERSION}

    def trace_view(self, sid):
        tr = self.get(sid)["trace"]
        return {"sample_id": sid, "row_ids": tr["row_ids"], "strain": tr["engineering_strain"],
                "stress_pa": tr["engineering_stress_pa"], "time_s": tr["time_s"]}

    # ------------------------------------------------------------- demo
    def load_demo(self):
        """Two synthetic elastomer-like specimens: 3 cycles to increasing strain with softening and set. Generated,
        not measured."""
        for k, (e_mpa, peaks, soft) in enumerate([(2.0, [0.5, 0.5, 1.0], 0.15), (2.4, [0.5, 0.5, 1.0], 0.2)]):
            text = synthetic_cyclic_csv(e_mpa=e_mpa, peaks=peaks, softening=soft, seed=k + 1)
            raw = text.encode("utf-8")
            p = dataio.preview(raw, "cyclic.csv")
            sm = p["suggested_tensile_mapping"]
            s = self.add_sample(raw, filename=f"Cyclic-{k + 1}.csv", label=f"Cyclic-{k + 1}",
                                mapping={r: v["index"] for r, v in sm.items()},
                                units={r: v["unit"] for r, v in sm.items()},
                                options={"encoding": p["encoding"], **{x: p["suggested"][x] for x in
                                         ("delimiter", "decimal", "skip_lines", "header_rows")}},
                                geometry={"width_mm": 4.0, "thickness_mm": 1.0, "gauge_length_mm": 20.0},
                                sources={"stress": "force", "strain": "displacement"}, synthetic_data=True,
                                material="Elastomer demo")
            prop = self.propose(s["sample_id"], 0.01)
            self.set_recipe(s["sample_id"], {"cycles": [{x: c[x] for x in ("start_row", "peak_row", "end_row")}
                                                        for c in prop["cycles"]],
                                             "reference_stress": {"value": 0.0, "unit": "MPa"},
                                             "matched_strain": 0.4, "peak_strain_tolerance": 0.001})


def synthetic_cyclic_csv(*, e_mpa=2.0, peaks=(0.5, 0.5, 1.0), softening=0.15, set_fraction=0.08, n=60, seed=1,
                         rest_s=5.0, width_mm=4.0, thickness_mm=1.0, gauge_mm=20.0):
    """Synthetic loading/unloading cycles (force N, displacement mm, time s) with stress softening and residual
    set; a short hold at zero load between cycles. Generated for demos and tests, not measured."""
    t, d, f = [], [], []
    clock, start, area = 0.0, 0.0, width_mm * thickness_mm
    for k, ep in enumerate(peaks):
        stiff = e_mpa * (1 - softening) ** k
        up = np.linspace(start, ep, n)
        res = start + set_fraction * (ep - start)
        down = np.linspace(ep, res, n)[1:]
        s_up = stiff * (up - start) * (1 + 0.3 * (up - start))
        s_dn = s_up[-1] * ((down - res) / (ep - res)) ** 2
        for ee, ss in zip(np.r_[up if k == 0 else up[1:], down], np.r_[s_up if k == 0 else s_up[1:], s_dn]):
            clock += 0.5
            t.append(clock), d.append(ee * gauge_mm), f.append(ss * area)
        clock += rest_s
        t.append(clock), d.append(res * gauge_mm), f.append(0.0)
        start = res
    lines = ["# Synthetic cyclic tensile test generated by VitriFit (not measured)",
             "Time (s),Displacement (mm),Force (N)"]
    lines += [f"{a:.4f},{b:.6f},{c:.6f}" for a, b, c in zip(t, d, f)]
    return "\n".join(lines) + "\n"
