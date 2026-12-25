"""The whole analysis, and the thermal stability series: how contraction changes with the time the specimen was kept hot.

The series is that of VitriFit 2.1 (`vitrifit2.actuation_stability`). Dwell times come from the protocol and are typed in.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, StrictBool, StrictInt, StrictStr

from vitrifit2 import actuation_stability as engine
from vitrifit3.common import Strict, canonical

from . import blocking, cycles
from .blocking import Blocking
from .cycles import Measurement

MAX_MEASUREMENTS = 40
ENTRY = ("position", "source_cycle_number", "hold_value", "cumulative_hold_value", "cumulative_hold_h", "included", "reason",
         "cold_reference_contraction_pct", "hot_reference_amplitude_pct", "retention_pct", "cold_start_length_change_pct",
         "cold_start", "hot_endpoint", "cold_end")


class Entry(Strict):
    measurement: StrictStr
    cycle: StrictInt = Field(ge=1)
    hold_value: float | None = None
    included: StrictBool = True
    reason: StrictStr = Field(default="", max_length=500)


class Settings(Strict):
    exposure_kind: Literal["incremental", "cumulative"] = "incremental"
    exposure_unit: Literal["s", "min", "h"] = "min"
    entries: list[Entry] = Field(default_factory=list, max_length=engine.MAX_ENTRIES)
    confirmed: StrictBool = False  # same specimen, order and dwell times of the protocol


class Actuation(Strict):
    measurements: list[Measurement] = Field(max_length=MAX_MEASUREMENTS)
    results: dict[StrictStr, dict[str, Any]] = Field(default_factory=dict)
    blocking: list[Blocking] = Field(default_factory=list, max_length=MAX_MEASUREMENTS)
    blocking_results: dict[StrictStr, dict[str, Any]] = Field(default_factory=dict)
    stability_settings: Settings = Settings()
    stability: dict[str, Any] | None = None

    def current(self) -> dict[str, dict]:
        """The results whose request is the one that the settings give now."""
        return {m.id: r for m in self.measurements
                if (r := self.results.get(m.id)) and canonical(r.get("request")) == canonical(cycles.request(m))}

    def current_blocking(self) -> dict[str, dict]:
        return {b.id: r for b in self.blocking
                if (r := self.blocking_results.get(b.id)) and canonical(r.get("request")) == canonical(blocking.request(b))}


def request(a: Actuation) -> dict | None:
    """Everything the series depends on, or None while something is missing."""
    s, results = a.stability_settings, a.current()
    if len(s.entries) < 2 or not s.confirmed or any(e.hold_value is None or e.measurement not in results for e in s.entries):
        return None
    specimens = {m.id: m.specimen.strip() for m in a.measurements}
    return {"exposure_kind": s.exposure_kind, "exposure_unit": s.exposure_unit, "entries": [
        {**e.model_dump(), "specimen": specimens[e.measurement], "digest": results[e.measurement]["digest"]} for e in s.entries]}


def _report(key, specimen, result):
    """A cycle result in the form that the 2.1 series reads."""
    p, req = result["points"], result["request"]
    sheet = {i: s["sheet"] for s in p["sheets"] for i in range(s["first_index"], s["last_index"] + 1)}
    rows = [{"source_row": r, **({"source_sheet": sheet[i]} if sheet else {})} for i, r in enumerate(p["rows"], 1)]
    loads = [c["load"] for c in req["cycles"] if c["load"]["mode"] != "none"]
    return engine.compact_report({
        "id": key, "name": key, "series_kind": "continuous_cycles", "snapshot_digest": result["digest"],
        "cycles": [{**c, "cumulative_hold_h": None} for c in result["cycles"]],
        "trace": {"points": rows, "mapping": cycles.mapping(cycles.Pick(**req["pick"])),
                  "source": {"sha256": req["pick"]["source"], "specimen_id": specimen,
                             "conditions": {"loads": [dict(x) for x in {tuple(sorted(d.items())) for d in loads}]} if loads else {}}}})


def _build(results, req):
    specimens = {e["measurement"]: e["specimen"] for e in req["entries"]}
    series = engine.stability_from_reports(
        lambda key: _report(key, specimens[key], results[key]), exposure_kind=req["exposure_kind"], exposure_unit=req["exposure_unit"],
        entries=[{"report_id": e["measurement"], "cycle_number": e["cycle"], "hold_value": e["hold_value"], "included": e["included"],
                  "reason": e["reason"]} for e in req["entries"]])
    return {"request": req, "engine": engine.FORMAT, "specimen": series["specimen_id"], "summary": series["summary"],
            "warnings": series["warnings"], "entries": [{"measurement": e["report_id"], **{k: e[k] for k in ENTRY}} for e in series["entries"]]}


def calculate(a: Actuation) -> dict:
    s = a.stability_settings
    if len(s.entries) < 2:
        raise ValueError("Add the reference cycle and at least one later cycle")
    if any(e.hold_value is None for e in s.entries):
        raise ValueError("Enter the dwell time of every cycle")
    if not s.confirmed:
        raise ValueError("Confirm the specimen, the order and the dwell times first")
    if any(not e.included and not e.reason.strip() for e in s.entries):
        raise ValueError("Write why a cycle is left out")
    req = request(a)
    if req is None:
        raise ValueError("A chosen cycle has no current result")
    return _build(a.current(), req)


def check(a: Actuation, sources: dict) -> bool:
    """Refuses an analysis whose parts do not belong together. True when another engine version made a result."""
    ids, forces = [m.id for m in a.measurements], [b.id for b in a.blocking]
    if len({*ids, *forces}) != len(ids) + len(forces):
        raise ValueError("The analysis file has two measurements with one name inside")
    if set(a.results) - set(ids) or set(a.blocking_results) - set(forces):
        raise ValueError("The analysis file has results without their measurement")
    if {m.pick.source for m in [*a.measurements, *a.blocking]} - set(sources):
        raise ValueError("The analysis file lacks a source file")
    other = False
    for records, check_one in ((a.results, cycles.check_result), (a.blocking_results, blocking.check_result)):
        for record in records.values():
            where = (record.get("request") or {}).get("pick", {}).get("source")
            if where not in sources:
                raise ValueError("The analysis file lacks a source file")
            other |= check_one(sources[where], record)
    s = a.stability
    if s and s.get("engine") != engine.FORMAT:
        return True
    if s:
        problem = ValueError("The saved stability series does not match its cycles. The analysis file is damaged or was edited.")
        try:
            entries = s["request"]["entries"]
            # A series made from cycles that were changed later is stale. It is kept, and there is nothing left to compare it with.
            if all(e["measurement"] in a.results and a.results[e["measurement"]]["digest"] == e["digest"] for e in entries) \
                    and canonical(_build(a.results, s["request"])) != canonical(s):
                raise problem
        except (KeyError, TypeError, AttributeError, IndexError, ValueError):
            raise problem from None
    return other
