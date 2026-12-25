"""The analysis file: one JSON file that holds everything needed to continue, on any computer.

It keeps the source files byte for byte with their SHA-256, what the researcher confirmed about each curve, the
settings, the results with the engine that calculated them, and the figure settings. Opening it checks the results against the
sources and calculates nothing. The digests find damage and careless edits. They are no signature.

`kind` names the technique. Another technique adds its own kind and its own `analysis` object beside `CHECKS`; the frame
(sources, figure settings, digest) stays the same.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import Field, StrictStr, ValidationError

from can_relax.core.kinetic_inputs import LEGACY_MODES_UNVERIFIED, MODES_UNRESOLVED, TAU_OUTSIDE_WINDOW
from vitrifit2.arrhenius_policy import LEGACY_POLICY, MEAN_POLICY
from vitrifit2.comparison import compare_records
from vitrifit2.fit_reliability import engine_identity
from vitrifit2.kinetic_plot_export import report_csv
from vitrifit2.numeric_kinetics import _quick_record

from . import __version__
from .curves import Curve, Method, Source, Strict, canonical, check_fit, dataset, digest, request

FORMAT, SCHEMA, SUFFIX = "vitrifit-analysis", 1, ".vitrifit"
MAX_BYTES = 200 * 1024 * 1024
MAX_CURVES = 80
# The reason codes of the engine in words. The file and the CSV keep the codes.
REASONS = {
    TAU_OUTSIDE_WINDOW: "τ is longer or shorter than the times inside the fit window, so it was not measured directly.",
    MODES_UNRESOLVED: "The two modes could not be told apart in this curve.",
    LEGACY_MODES_UNVERIFIED: "This fit was saved without the check that tells the two modes apart.",
}


class KineticSettings(Strict):
    model: Literal["Arrhenius", "VFT"] = "Arrhenius"
    policy: Literal[MEAN_POLICY, LEGACY_POLICY] = MEAN_POLICY
    exploratory: list[StrictStr] = Field(default_factory=list)  # curves with an unresolved two-mode time that the researcher includes


class Relaxation(Strict):
    """A stress-relaxation analysis. Several series (materials) can lie side by side."""
    curves: list[Curve] = Field(default_factory=list, max_length=MAX_CURVES)
    method: Method = Field(default_factory=Method)
    fits: dict[StrictStr, dict[str, Any]] = Field(default_factory=dict)
    kinetic_settings: KineticSettings = Field(default_factory=KineticSettings)
    kinetics: dict[str, Any] | None = None

    def current(self) -> dict:
        """Fits that still answer the settings on screen, by curve."""
        return {c.id: self.fits[c.id] for c in self.curves
                if c.id in self.fits and self.fits[c.id].get("request") == request(c, self.method)}


# ---------------------------------------------------------------- kinetics
def kinetic_request(a: Relaxation) -> dict:
    """Everything a regression depends on. It is current while this is equal to its own request."""
    fits, inputs = a.current(), []
    for c in a.curves:
        if not c.in_kinetics:
            continue
        if c.id not in fits:
            raise ValueError(f"{c.name or c.id} has no current fit. Fit it, or leave it out of the kinetics.")
        inputs.append({"curve": c.id, "series": c.series.strip(), "name": c.name, "fit_digest": fits[c.id]["fit_digest"]})
    known = {i["curve"] for i in inputs}
    return {"model": a.kinetic_settings.model, "policy": a.kinetic_settings.policy,
            "exploratory": sorted(set(a.kinetic_settings.exploratory) & known), "inputs": inputs}


def _record(item, fit, source_name):
    m, r = fit["mapping"], fit["results"]
    base = _quick_record({"workbook_id": item["curve"], "title": source_name, "model": m["model"], "component": m["component"],
                          "plateau_mode": m["plateau_mode"], "temperature_c": m["temperature_c"],
                          **{k: r.get(k) for k in ("tau_s", "r2", "flags", "flag_codes", "mode_resolution")}})
    # The dataset is the identity of a measurement, so one curve with two windows cannot count twice.
    return {**base, "curve_id": fit["workbook_id"], "source_curve_id": item["name"], "revision_id": item["fit_digest"],
            "sample_id": item["series"], "sample_name": item["series"], "project_name": "",
            "fixed_plateau_mpa": m["fixed_plateau_mpa"] if m["plateau_mode"] == "Fixed" else None}


def kinetics(a: Relaxation, source_names: dict) -> dict:
    """The 2.1 regression, one per series in one report. The solvers and eligibility rules are those of 2.1."""
    req, fits = kinetic_request(a), a.current()
    if any(not i["series"] for i in req["inputs"]):
        raise ValueError("Name the series of every curve")
    picks = {c.id: c.pick.source for c in a.curves}
    records = [_record(i, fits[i["curve"]], source_names.get(picks[i["curve"]], "")) for i in req["inputs"]]
    if len(records) < 2:
        raise ValueError("Kinetics needs at least two fitted temperatures")
    if len({r["curve_id"] for r in records}) != len(records):
        raise ValueError("The same measurement is in this analysis twice. Leave one out of the kinetics.")
    fixed = {fits[i["curve"]]["mapping"]["fixed_plateau_mpa"] for i in req["inputs"]}
    if len({r["plateau_mode"] for r in records}) != 1 or len(fixed) != 1:
        raise ValueError("Use one plateau setting for all curves")
    report = compare_records(records, "kinetics", kinetic_model=req["model"], arrhenius_policy=req["policy"],
                             exploratory=req["exploratory"])
    return {"request": req, "records": records, "report": json.loads(canonical(report)), "engine_identity": engine_identity()}


def check_kinetics(record: dict) -> None:
    try:
        records, by_id = record["records"], {}
        for r in records:
            by_id[r["id"]] = r
        same = ([i["curve"] for i in record["request"]["inputs"]] == [r["id"] for r in records]
                and all(i["fit_digest"] == r["revision_id"] and i["series"] == r["sample_id"]
                        for i, r in zip(record["request"]["inputs"], records))
                and record["report"]["kinetic_model"] == record["request"]["model"]
                and all(o["tau_s"] == by_id[o["run_id"]]["results"]["tau_s"]
                        and o["temperature_c"] == by_id[o["run_id"]]["temperature_c"]
                        and s["sample_id"] == by_id[o["run_id"]]["sample_id"]
                        for s in record["report"]["samples"] for o in s["observations"]))
        report_csv({"id": "", "name": "", "run_ids": [r["id"] for r in records]}, record["report"], by_id)
    except (KeyError, TypeError, AttributeError, ValueError):
        same = False
    if not same:
        raise ValueError("The saved kinetics do not match their relaxation times. The analysis file is damaged or was edited.")


def kinetics_csv(record: dict, name: str) -> str:
    session = {"id": "", "name": name, "run_ids": [r["id"] for r in record["records"]]}
    return report_csv(session, record["report"], {r["id"]: r for r in record["records"]})


# ---------------------------------------------------------------- file
def _check_relaxation(body, sources):
    a = Relaxation(**body)
    ids = [c.id for c in a.curves]
    if len(set(ids)) != len(ids) or set(a.fits) - set(ids):
        raise ValueError("The analysis file names a curve twice or keeps a fit without its curve")
    for c in a.curves:
        if c.pick.source not in sources:
            raise ValueError(f"The source file of {c.name or c.id} is missing")
        dataset(sources[c.pick.source], c.pick)
        if c.id in a.fits:
            check_fit(sources.get(a.fits[c.id].get("request", {}).get("pick", {}).get("source"), sources[c.pick.source]), a.fits[c.id])
    if a.kinetics is not None:
        check_kinetics(a.kinetics)
        for r in a.kinetics["records"]:
            fit = a.fits.get(r["id"])
            if fit and fit["fit_digest"] == r["revision_id"] and (fit["results"]["tau_s"] != r["results"]["tau_s"]
                                                                  or fit["mapping"]["temperature_c"] != r["temperature_c"]):
                raise ValueError("The saved kinetics do not match their fits. The analysis file is damaged or was edited.")
    engines = [f["config"].get("engine_identity") for f in a.fits.values()] + ([a.kinetics.get("engine_identity")] if a.kinetics else [])
    return a, any(e != engine_identity() for e in engines)


CHECKS = {"stress_relaxation": _check_relaxation}


def _digest(doc):
    return digest({k: v for k, v in doc.items() if k != "digest"})


def _check(doc):
    if doc.get("kind") not in CHECKS:
        raise ValueError(f"This analysis is of a kind this version cannot open ({str(doc.get('kind'))[:40]}). Use a newer VitriFit.")
    if set(doc) - {"format", "schema", "kind", "app", "saved_at", "sources", "analysis", "figure", "digest"}:
        raise ValueError("The analysis file has unknown parts")
    try:
        sources = {sha: Source(**s) for sha, s in doc["sources"].items()}
        for sha, s in sources.items():
            if hashlib.sha256(s.data()).hexdigest() != sha:
                raise ValueError(f"The stored copy of {s.name} is damaged")
        if not isinstance(doc.get("figure", {}), dict):
            raise ValueError("The figure settings are damaged")
        return CHECKS[doc["kind"]](doc["analysis"], sources)
    except ValidationError as exc:
        where = " / ".join(map(str, exc.errors()[0]["loc"]))
        raise ValueError(f"The analysis file is damaged ({where})") from None
    except (KeyError, TypeError, AttributeError):
        raise ValueError("The analysis file is damaged") from None


def save(doc: dict) -> bytes:
    """Checked file contents. What cannot be opened again is not written."""
    out = {"format": FORMAT, "schema": SCHEMA, "kind": doc.get("kind"), "app": {"name": "VitriFit", "version": __version__},
           "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "sources": doc.get("sources"), "analysis": doc.get("analysis"), "figure": doc.get("figure", {})}
    _check(out)
    out["digest"] = _digest(out)
    data = json.dumps(out, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    if len(data) > MAX_BYTES:
        raise ValueError("This analysis is above the 200 MB limit. Split it into two.")
    return data


def _refuse(value):
    raise ValueError(f"{value} is not a number")


def open_file(data: bytes) -> dict:
    """The saved analysis with notes. Numbers are shown as saved; nothing is fitted again."""
    if len(data) > MAX_BYTES:
        raise ValueError("This file is above the 200 MB limit")
    try:
        doc = json.loads(data.decode("utf-8"), parse_constant=_refuse)
    except (UnicodeDecodeError, ValueError, RecursionError):
        doc = None
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise ValueError(f"This is not a VitriFit analysis file ({SUFFIX})")
    if type(doc.get("schema")) is not int or doc["schema"] > SCHEMA:
        raise ValueError("This analysis was saved by a newer version of VitriFit. Open it with that version.")
    if doc.get("digest") != _digest(doc):
        raise ValueError("This analysis file is damaged or was edited outside VitriFit. Use another copy.")
    _, other_engine = _check(doc)
    notes = ["These results were calculated by another version of the fit engine. They are shown as saved. "
             "Fit again to use the current version."] if other_engine else []
    return {**{k: doc[k] for k in ("kind", "sources", "analysis", "figure", "saved_at", "app")}, "notes": notes}

