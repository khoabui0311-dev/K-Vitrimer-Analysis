"""Bands of the spectra by the 2.1 method: a straight baseline through two observed points, the highest corrected value, a
trapezoid area, ratios to a reference band, and changes against one of the spectra. All of it is calculated in vitrifit2.
"""
from __future__ import annotations

import math
import re
from fractions import Fraction
from typing import Literal

from pydantic import Field, StrictInt, StrictStr

from vitrifit2 import numeric_dataset as nd
from vitrifit2 import numeric_ftir as nf
from vitrifit2.vendor import kpa_ftir as core
from vitrifit3.common import Source, Strict, digest

from . import spectra
from .spectra import Pick, Spectrum

MAX_SPECTRA = 60
ENGINE = {"tool": "FTIR-CORE-01", "band": core.BAND_VERSION, "arbitrary": core.ARBITRARY_VERSION, "ratio": core.RATIO_VERSION}
Limit = StrictStr  # wavenumber as decimal text, as in 2.1: the engine is exact and takes no binary number


class Band(Strict):
    name: StrictStr = Field(default="", max_length=40)
    anchors: list[Limit] = Field(min_length=2, max_length=2)
    band: list[Limit] = Field(min_length=2, max_length=2)


class Settings(Strict):
    """One set of bands for all spectra."""
    convert: Literal["", "absorbance", "transmittance_percent"] = ""
    bands: list[Band] = Field(default_factory=list, max_length=12)
    range: list[Limit] = Field(default_factory=lambda: ["", ""], min_length=2, max_length=2)
    polarity: Literal["", "peak", "dip"] = ""
    reference: StrictInt | None = Field(default=None, ge=1, le=12)
    tolerance: StrictStr = "1e-9"
    compare_to: StrictStr | None = None  # spectrum id; None is the first one


class Ftir(Strict):
    spectra: list[Spectrum] = Field(max_length=MAX_SPECTRA)
    settings: Settings
    traces: dict[StrictStr, dict]
    results: dict[StrictStr, dict]

    def trace(self, s: Spectrum) -> dict | None:
        t = self.traces.get(s.id)
        return t if t and s.confirmed and t["request"] == spectra.request(s.pick, self.settings.convert) else None

    def result(self, s: Spectrum) -> dict | None:
        r = self.results.get(s.id)
        return r if r and s.confirmed and r["request"] == request(s.pick, self.settings) else None

    def base(self) -> Spectrum | None:
        """The spectrum that the others are compared with."""
        return next((s for s in self.spectra if s.id == self.settings.compare_to), self.spectra[0] if self.spectra else None)


def request(pick: Pick, s: Settings) -> dict:
    """Everything a result depends on. The names of the bands are not part of it."""
    return {**spectra.request(pick, s.convert), "bands": [{"anchors": b.anchors, "band": b.band} for b in s.bands],
            "range": s.range if all(v.strip() for v in s.range) else None, "polarity": s.polarity if pick.signal == "arbitrary" else "",
            "reference": s.reference, "tolerance": s.tolerance}


def _config(req: dict) -> dict:
    """The request in the words of the 2.1 engine."""
    bands = req["bands"]
    if not bands:
        raise ValueError("Add a band first")
    for i, b in enumerate(bands, 1):
        if not all(v.strip() for v in b["anchors"] + b["band"]):
            raise ValueError(f"Band {i} needs two limits and two baseline points")
    return {"method": "spectrum", "columns": spectra.COLUMNS, "bands": bands, "tolerance": req["tolerance"],
            **{k: req[k] for k in ("convert", "range", "polarity", "reference") if req[k]}}


def measure(source: Source, s: Spectrum, settings: Settings) -> dict:
    """The 2.1 result with the request it answers. Rows are counted in the file."""
    if not s.confirmed:
        raise ValueError("Confirm the columns and units of this spectrum first")
    if s.pick.x_unit == spectra.WAVELENGTH:
        raise ValueError("This spectrum is in µm. Bands need wavenumbers (cm⁻¹), and VitriFit does not convert between them.")
    req, before = request(s.pick, settings), s.pick.first_row - 1
    config, data = _config(req), spectra.rows(source, s.pick)
    if len(data) > nd.MAX_ROWS:
        # The engine takes 100,000 rows. Its own selection of the spectrum range comes first, so the same rows are measured.
        if not req["range"]:
            raise ValueError(f"This spectrum has {len(data):,} points. Set a spectrum range that holds up to {nd.MAX_ROWS:,}.")
        a, b = core.ftir_select_rows([str(v) if isinstance(v, float) else "" for v, _ in data], *req["range"], min_points=3)["rows"]
        data, before = data[a:b + 1], before + a
        config.pop("range")
        if len(data) > nd.MAX_ROWS:
            raise ValueError(f"The spectrum range holds {len(data):,} points. Narrow it to {nd.MAX_ROWS:,} or fewer.")
    try:
        out = nf.analyze(spectra.dataset(s.pick, data), config)
    except ValueError as exc:
        raise ValueError(re.sub(r"\b(at (?:workbook )?row) (\d+)", lambda m: f"at file row {int(m[2]) + before}", str(exc))) from None
    result = {"request": req, "first_row": before + out["rows"][0], "points": len(out["rows"]), "signal": out["series"][0]["name"],
              "series": [{**line, "rows": [r + before for r in line["rows"]]} for line in out["series"][1:]],
              **{k: out[k] for k in ("metrics", "warnings", "definition", "conditions", "construction")}, "engine": ENGINE}
    return {**result, "digest": digest(result)}


def changes(a: Ftir) -> dict[str, dict | str]:
    """For each other spectrum with a current result: its changes against the base, or why there are none."""
    base, out = a.base(), {}
    first = base and a.result(base)
    for s in a.spectra:
        r = a.result(s)
        if first and r and s.id != base.id:
            try:
                out[s.id] = nf.compare(first["construction"], [r["construction"]])["changes"][0]
            except ValueError as exc:
                out[s.id] = str(exc)
    return out


def _same(a, b, scale=0.):
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9 * abs(scale))


def check_result(record: dict, trace: dict) -> bool:
    """True if a stored result belongs to its spectrum. Positions, limits, heights, ratios and shown numbers must agree; no band is measured again."""
    try:
        done, req, first = record["construction"], record["request"], record["first_row"] - record["request"]["pick"]["first_row"]
        x, y = (trace[k][first:first + record["points"]] for k in ("x", "y"))
        if (digest({k: v for k, v in record.items() if k != "digest"}) != record["digest"] or first < 0 or len(x) != record["points"]
                or len(done["bands"]) != len(req["bands"]) or done["signal_type"] != trace["signal"]):
            return False
        shown = {m["name"]: m["value"] for m in record["metrics"]}
        exact = [{k: Fraction(b[k]["exact"]) for k in ("peak_wavenumber_cm_inv", "peak_height", "signed_area", "baseline_at_peak")} for b in done["bands"]]
        for i, (b, e) in enumerate(zip(done["bands"], exact), 1):
            p, (lo, hi), sign = b["peak_row"], b["anchors"], 1 if b["feature"] == "peak" else -1
            base = y[lo] + (y[hi] - y[lo]) * (x[p] - x[lo]) / (x[hi] - x[lo])
            name = f"B{i}" + (" (ref)" if req["reference"] == i else "")
            ends = [(j, c) for k in ("anchors", "band") for j, c in zip(b[k], b["limits_cm_inv"][k])]
            if not (_same(float(e["peak_wavenumber_cm_inv"]), x[p]) and _same(float(e["peak_height"]), sign * (y[p] - base), max(abs(y[p]), abs(base)))
                    and _same(float(e["baseline_at_peak"]), base, y[p]) and all(_same(c["float"], x[j]) for j, c in ends)
                    and [shown[f"{name} {k}"] for k in ("position", "height", "area")]
                    == [float(e[k]) for k in ("peak_wavenumber_cm_inv", "peak_height", "signed_area")]):
                return False
        return all(Fraction(r["ratio"]["exact"]) == exact[r["target"]][k] / exact[r["reference"]][k]
                   for r in done["ratios"] for k in [core.QUANTITIES[r["quantity"]]])
    except (KeyError, TypeError, AttributeError, IndexError, ValueError, ArithmeticError):
        return False


def check(a: Ftir, sources: dict) -> bool:
    """Refuses results that do not belong to their data. True if another version of the band tool made them."""
    ids = {s.id: s for s in a.spectra}
    if len(ids) != len(a.spectra) or (set(a.traces) | set(a.results)) - set(ids):
        raise ValueError("The analysis file names a spectrum twice or keeps a result without its spectrum")
    for s in a.spectra:
        source = sources.get(s.pick.source)
        if source is None:
            raise ValueError(f"The source file of {s.name or s.id} is missing")
        if s.confirmed:
            spectra.rows(source, s.pick)
        own, result = a.traces.get(s.id), a.results.get(s.id)
        if own is not None:
            spectra.check_trace(source, own)
        if result is not None:
            try:
                req = result["request"]
                used = own if own and own["request"] == {k: req[k] for k in ("pick", "convert")} else spectra.trace(source, Pick(**req["pick"]), req["convert"])
                fits = check_result(result, used)
            except (KeyError, TypeError, AttributeError, ValueError):
                fits = False
            if not fits:
                raise ValueError(f"A saved band result does not match its data in {source.name}. The analysis file is damaged or was edited.")
    return any(r.get("engine") != ENGINE for r in a.results.values())
