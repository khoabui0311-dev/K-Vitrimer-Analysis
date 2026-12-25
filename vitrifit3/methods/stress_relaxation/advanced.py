"""Master curve and relaxation spectrum of 2.1, calculated from the current fits of an analysis.

`vitrifit2.advanced_relaxation` reads saved fits from the 2.1 library. `_Fits` gives it the fits of the analysis file in the same
form, so nothing is calculated here. Row numbers are those of the source file.
"""
from __future__ import annotations

import json
from typing import Literal

import numpy as np
from pydantic import Field, StrictBool, StrictInt, StrictStr

from vitrifit2 import advanced_relaxation as ar
from vitrifit2.fit_reliability import engine_identity
from vitrifit3.common import Strict, canonical


class MasterSettings(Strict):
    series: StrictStr = ""
    reference: StrictStr = ""  # the curve that is not shifted; chosen by the researcher
    modulus: Literal["observed", "absolute"] = "observed"
    left_out: list[StrictStr] = Field(default_factory=list)


class SpectrumSettings(Strict):
    """One setting for all curves, so that their spectra can be compared."""
    modes: StrictInt = Field(default=50, ge=10, le=100)
    alpha: float = Field(default=.1, ge=1e-6, le=100)
    subtract_tail: StrictBool = False


class _Fits:
    """The three questions that the 2.1 functions ask their library."""

    def __init__(self, a, fits, source_names):
        self.runs = {c.id: (c, fits[c.id], source_names.get(c.pick.source, "")) for c in a.curves if c.id in fits}

    def get_analysis_context(self, key):
        c, f, file = self.runs[key]
        series, m = c.series.strip(), f["mapping"]
        return {"id": key, "curve_id": f["workbook_id"], "revision_id": f["fit_digest"], "sample_id": series, "sample_name": series,
                "project_name": "", "source_curve_id": c.name, "original_filename": file, "temperature_c": m["temperature_c"],
                "model": m["model"], "tau_definition": f["tau_definition"], "results": f["results"], "is_current": True,
                "config": {**f["config"], "component": m["component"], "plateau_mode": m["plateau_mode"],
                           "fixed_plateau_mpa": m["fixed_plateau_mpa"] if m["plateau_mode"] == "Fixed" else None}}

    def get_curve_revision(self, _, digest):
        c, f = next((c, f) for c, f, _ in self.runs.values() if f["fit_digest"] == digest)
        return {"mask": [True] * len(f["time_s"]), "time_s": f["time_s"], "modulus_mpa": f["modulus_mpa"],
                "raw_indices": [c.pick.first_row + i - 1 for i in f["mapping"]["source_rows"]]}

    def row_identity(self, _):
        return "file_row"


# ---------------------------------------------------------------- master curve
def master_request(a) -> dict:
    """Everything a master curve depends on. It is current while this is equal to its own request."""
    s, fits, inputs = a.master_settings, a.current(), []
    for c in a.curves:
        if c.series.strip() != s.series or c.id in s.left_out:
            continue
        if c.id not in fits:
            raise ValueError(f"{c.name or c.id} has no current fit. Fit it, or leave it out of the master curve.")
        inputs.append({"curve": c.id, "name": c.name, "fit_digest": fits[c.id]["fit_digest"]})
    known = {i["curve"] for i in inputs}
    return {"series": s.series, "reference": s.reference, "modulus": s.modulus, "inputs": inputs,
            "exploratory": sorted(set(a.kinetic_settings.exploratory) & known)}


def master(a, source_names: dict, reasons: dict) -> dict:
    req = master_request(a)
    ids = [i["curve"] for i in req["inputs"]]
    if len(ids) < 2:
        raise ValueError("A master curve needs at least two fitted curves")
    if req["reference"] not in ids:
        raise ValueError("Choose the reference curve")
    try:
        report = ar.build_tts(_Fits(a, a.current(), source_names), ids, req["reference"], req["modulus"], req["exploratory"])
    except ValueError as exc:
        text = str(exc).replace("TTS requires verified in-window tau for every source", "Some relaxation times cannot be used")
        for i in req["inputs"]:
            text = text.replace(f"{i['curve']}: ", f"{i['name']}: ")
        for code, words in reasons.items():
            text = text.replace(f": {code}", f": {words}")
        raise ValueError(text) from None
    # The sorted copy of all points can be made from the curves, so the file does not hold it twice.
    report = {k: v for k, v in report.items() if k not in ("master_time_s", "master_modulus")}
    return {"request": req, "report": json.loads(canonical(report)), "engine_identity": engine_identity()}


# ---------------------------------------------------------------- spectrum
def spectrum_request(a, key: str, fits=None) -> dict:
    fits = a.current() if fits is None else fits
    if key not in fits:
        raise ValueError("Fit this curve first. The spectrum uses the points inside its fit window.")
    return {"curve": key, "fit_digest": fits[key]["fit_digest"], **a.spectrum_settings.model_dump()}


def spectrum(a, key: str, source_names: dict) -> dict:
    req = spectrum_request(a, key)
    report = ar.build_spectrum(_Fits(a, a.current(), source_names), key, req["modes"], req["alpha"], req["subtract_tail"])
    return {"request": req, "report": json.loads(canonical(report)), "engine_identity": engine_identity()}


def current_spectra(a) -> dict:
    fits = a.current()
    return {k: s for k, s in a.spectra.items() if k in fits and s.get("request") == spectrum_request(a, k, fits)}


# ---------------------------------------------------------------- opening a file
def _close(x, y):
    return np.shape(x) == np.shape(y) and np.allclose(x, y, rtol=1e-9, atol=1e-12)


def _master_holds(a, record):
    req, report = record["request"], record["report"]
    sources, curves, s = report["sources"], report["curves"], report["settings"]
    ids = [i["curve"] for i in req["inputs"]]
    tau = {v["run_id"]: v["tau_s"] for v in sources}
    if not (ids == [v["run_id"] for v in sources] == [c["run_id"] for c in curves] and len(set(ids)) == len(ids)
            and [i["fit_digest"] for i in req["inputs"]] == [v["revision_id"] for v in sources]
            and s["reference_run_id"] == req["reference"] and s["normalization"] == req["modulus"] and s["reference_tau_s"] == tau[req["reference"]]):
        return False
    for c in curves:
        if not (_close(c["shift_factor"], tau[c["run_id"]] / tau[req["reference"]])
                and _close(c["log10_shift_factor"], np.log10(c["shift_factor"]))
                and _close(c["shifted_time_s"], np.asarray(c["time_s"], dtype=float) / c["shift_factor"])):
            return False
    for i, c in zip(req["inputs"], curves):
        f = a.fits.get(i["curve"])
        if f and f["fit_digest"] == i["fit_digest"]:
            scale = 1 if req["modulus"] == "absolute" else f["modulus_mpa"][0]
            if not (tau[i["curve"]] == f["results"]["tau_s"] and c["time_s"] == f["time_s"]
                    and _close(c["modulus"], np.asarray(f["modulus_mpa"], dtype=float) / scale)):
                return False
    return True


def _spectrum_holds(a, key, record):
    req, r = record["request"], record["report"]
    time, tau, weights = (np.asarray(r[k], dtype=float) for k in ("time_s", "tau_s", "modal_weights_mpa"))
    rebuilt = np.exp(-time[:, None] / tau[None, :]) @ weights + r["estimated_plateau_mpa"]
    if not (req["curve"] == key == r["sources"][0]["run_id"] and req["fit_digest"] == r["sources"][0]["revision_id"]
            and all(r["settings"][k] == req[k] for k in ("modes", "alpha", "subtract_tail")) and len(tau) == req["modes"]
            and _close(r["reconstructed_mpa"], rebuilt) and _close(r["residual_mpa"], np.asarray(r["observed_mpa"], dtype=float) - rebuilt)):
        return False
    f = a.fits.get(key)
    return not f or f["fit_digest"] != req["fit_digest"] or (r["time_s"] == f["time_s"] and r["observed_mpa"] == f["modulus_mpa"])


def check(a) -> list:
    """Refuses results that do not fit together or do not belong to their fits. Returns the engines that made them."""
    try:
        good = (a.master is None or _master_holds(a, a.master)) and all(_spectrum_holds(a, k, s) for k, s in a.spectra.items())
    except (KeyError, TypeError, AttributeError, ValueError, IndexError):
        good = False
    if not good:
        raise ValueError("The saved master curve or spectrum does not match its data. The analysis file is damaged or was edited.")
    return [r.get("engine_identity") for r in ([a.master] if a.master else []) + list(a.spectra.values())]
