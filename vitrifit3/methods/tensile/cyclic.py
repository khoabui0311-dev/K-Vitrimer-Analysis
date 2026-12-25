"""One cyclic tensile test: the loading cycles that the researcher confirms, and what each of them keeps and loses.

Every number comes from `vitrifit_dma.tensile_cyclic` and `tensile_compare`, the engines of 2.1. They work on the engineering
curve. Reversals are proposed on request; nothing is a cycle before the researcher uses the proposal or enters rows.
"""
from __future__ import annotations

from types import SimpleNamespace

from vitrifit3.common import Source, canonical, digest
from vitrifit_dma import tensile_compare, tensile_cyclic
from vitrifit_dma import tensile_mechanics as tm

from . import specimens as sp
from .specimens import Cyclic


def request(c: Cyclic) -> dict:
    s = c.specimen
    return {"pick": s.pick.model_dump(), "width_mm": s.width_mm, "thickness_mm": s.thickness_mm, "length_mm": s.length_mm,
            "excluded_rows": sorted(s.excluded_rows), "recipe": c.recipe, "measures": {"strain": "engineering", "stress": "engineering"}}


def included(a) -> list:
    """(specimen, record) of every cyclic test with a current result that enters figures and tables."""
    return [(c.specimen, a.cyclic_results[c.specimen.id]) for c in a.cyclic if c.specimen.included and c.specimen.id in a.cyclic_results
            and a.cyclic_results[c.specimen.id].get("request") == request(c)]


def _curves(trace, recipe):
    out = {"raw": {"strain": trace["engineering_strain"], "stress_pa": trace["engineering_stress_pa"]}, "corrected": None}
    if recipe.get("corrections"):
        fixed = tm.corrected_trace(trace, {"corrections": recipe["corrections"]})
        if fixed:
            out["corrected"] = {"strain": fixed["engineering_strain"], "stress_pa": fixed["engineering_stress_pa"]}
    return {"rows": [int(r) for r in trace["row_ids"]], "time_s": trace["time_s"], **out}


def _signature(record):
    return digest({k: v for k, v in record.items() if k != "result_digest"})


def analyze(source: Source, c: Cyclic) -> dict:
    if not c.specimen.confirmed:
        raise ValueError("Confirm the columns, units and size of this specimen first")
    req = request(c)
    trace = sp.build(source, req)
    found = tensile_cyclic.analyze(trace, c.recipe)
    record = {"request": req, "engine_version": tensile_cyclic.CYCLIC_VERSION, "data_sha256": trace["data_sha256"], "curve": _curves(trace, c.recipe),
              "analysis": found, "geometry": trace["geometry"], "stress_origin": trace["stress_origin"], "strain_origin": trace["strain_origin"]}
    return {**record, "result_digest": _signature(record)}


def propose(source: Source, c: Cyclic, min_amplitude: float) -> dict:
    """Where the strain turns, as cycles in file rows. A proposal only."""
    trace = sp.build(source, request(c))
    one = SimpleNamespace(get=lambda _: {"trace": trace})
    return tensile_cyclic.CyclicSet.propose(one, "specimen", min_amplitude)


def compare(a) -> dict:
    """One cycle of each specimen at the same conditions, with means per material. The rule of 2.1."""
    found, c = included(a), a.cycle_compare
    samples = {s.id: {"analysis": r["analysis"], "label": s.name, "material": s.material.strip() or None, "included": True,
                      "trace": {"source": {"original_sha256": s.pick.source}, "data_sha256": r["data_sha256"], "geometry": r["geometry"]}} for s, r in found}
    if not samples:
        return {"rows": [], "excluded": [], "means": []}
    order = list(samples)
    res = tensile_compare.compare_cyclic(SimpleNamespace(order=order, samples=samples, get=samples.__getitem__), cycle=c.cycle,
                                         target_peak_strain=c.target_peak_strain, peak_tolerance=c.peak_tolerance, averaging=True)
    names = {s.id: s.name for s, _ in found}
    keys = ("quantity", "unit", "valid", "reason", "mean", "sd", "n", "parameters", "warnings", "definition_id")
    return {"rows": [{**r, "name": r["label"], "label": r["symbol"]} for r in res["rows"]],
            "excluded": [{"name": x["label"], "reason": x["reason"]} for x in res["excluded"]],
            "means": [{"material": g["group"], "label": g["symbol"], "samples": [names[i] for i in g["used"]],
                       "skipped": [names[i] for i in g["skipped_invalid"] + g["not_compared"]],
                       "not_pooled": [{"name": names[x["specimen_id"]], "reason": x["reason"]} for x in g["not_pooled"]], **{k: g[k] for k in keys}} for g in res["groups"]],
            "version": res["version"]}


def check(a, sources: dict) -> bool:
    ids = [c.specimen.id for c in a.cyclic]
    if len(set(ids)) != len(ids) or set(a.cyclic_results) - set(ids):
        raise ValueError("The analysis file names a cyclic test twice or keeps a result without its specimen")
    for c in a.cyclic:
        s = c.specimen
        if s.pick.source not in sources:
            raise ValueError(f"The source file of {s.name or s.id} is missing")
        try:
            tensile_cyclic.validate_recipe(c.recipe)
        except ValueError as exc:
            raise ValueError(f"{s.name or s.id}: {exc}") from None
        record = a.cyclic_results.get(s.id)
        if record is None:
            continue
        try:
            req = record["request"]
            trace = sp.build(sources[req["pick"]["source"]], req)
            same = (record["result_digest"] == _signature(record) and record["data_sha256"] == trace["data_sha256"]
                    and canonical(record["curve"]) == canonical(_curves(trace, req["recipe"])))
        except (KeyError, TypeError, AttributeError, IndexError, ValueError):
            same = False
        if not same:
            raise ValueError(f"The saved result of {s.name or s.id} does not match its data. The analysis file is damaged or was edited.")
    return any(r["engine_version"] != tensile_cyclic.CYCLIC_VERSION for r in a.cyclic_results.values())


COLUMNS = {"status": "status", "start_row_id": "start_file_row", "peak_row_id": "peak_file_row", "end_row_id": "end_file_row", "peak_strain": "peak_strain",
           "peak_stress": "peak_stress_pa", "loading_work": "loading_work_j_m3", "unloading_work": "unloading_work_j_m3", "recovered_energy": "recovered_energy_j_m3",
           "net_work": "net_cycle_work_j_m3", "loss_ratio": "loss_ratio"}
SERIES = ("peak_stress_retention", "loading_work_retention", "softening", "matched_stress", "matched_softening", "matched_reason")
HEADER = ["material", "specimen", "cycle", *COLUMNS.values(), "residual_strain", "recoverable_fraction", "residual_reason", *SERIES, "curve", "warnings", "source_file",
          "source_sha256", "data_sha256", "engine"]


def table(a, source_names: dict) -> list[list]:
    out = []
    for s, r in included(a):
        an = r["analysis"]
        series = {c["cycle"]: c for c in (an["series"] or {}).get("cycles", [])}
        for c in an["cycles"] or []:
            rs, more = c["residual_strain"], series.get(c["cycle"], {})
            out.append([s.material, s.name, c["cycle"], *(c[k] for k in COLUMNS), rs.get("value"), rs.get("recoverable_fraction"), rs.get("reason"),
                        *(more.get(k) for k in SERIES), an["basis"], " | ".join(c["warnings"] + an["warnings"]), source_names.get(s.pick.source), s.pick.source,
                        r["data_sha256"], r["engine_version"]])
    return out
