"""The DMA ramps of a 2.1 project (.vdma) as an analysis of version 3."""
from __future__ import annotations

from vitrifit_dma import protocols as P

from . import compare, holds
from . import studio_file as sf
from .samples import Cycles, Dma, Run, Sample, Transition, analyze


def _sample(s, i, material):
    imp, units = s["import"], s["import"]["units"]
    m, recipe = imp["mapping"], s["recipe"]
    return Sample(
        id=f"s{i + 1}", name=s["label"], material=material, included=s["included"], confirmed=True, tan_source=imp["tan_delta_source"], recipe=recipe,
        pick={"source": s["trace"]["source"]["original_sha256"], **sf.rows_of(s), "temperature_column": m["temperature"],
              "temperature_unit": units.get("temperature", "°C"), "storage_column": m["storage"], "storage_unit": units.get("modulus"),
              "loss_column": m.get("loss"), "loss_unit": units.get("modulus") if "loss" in m else "", "tan_column": m.get("tan_delta"),
              "time_column": m.get("time"), "time_unit": units.get("time", "s") if "time" in m else ""})


def _hold(d, i, name, recipe):
    imp, options = d["import"], {"import": d["import"], "trace": {"row_ids": d["data"]["row_ids"]}, "raw": d["raw"]}
    m, units = imp["mapping"], d["data"]["declared_units"]
    empty = {"signal": "", "method": "", "evaluation_times": []}
    return holds.Hold(
        id=f"h{i + 1}", name=name, confirmed=True, modulus_kind=imp["modulus_kind"], recipe={k: empty.get(k) if v is None else v for k, v in recipe.items()},
        pick={"source": d["data"]["source"]["original_sha256"], **sf.rows_of(options), "time_column": m["time"], "time_unit": units["time"],
              **{f"{role}_column": m.get(role) for role in ("temperature", "storage", "loss")}, **{f"{role}_unit": units.get(role, "") for role in ("temperature", "storage", "loss")},
              "tan_column": m.get("tan_delta")})


def _holds(ws, a, sources, notes):
    """Every hold with its saved settings. A table with a time column and no saved hold comes without settings."""
    ps, wanted = ws.protocols, []
    for did in ps.order:
        d, saved = ps.datasets[did], [x for x in (ps.analyses[i] for i in ps.analysis_order) if x["kind"] == "hold" and x["spec"].get("dataset_id") == did]
        if "time" in d["import"]["mapping"] and "frequency" not in d["import"]["mapping"]:
            wanted += [(d, x["name"] if len(saved) > 1 else d["data"]["label"], x["spec"]["recipe"]) for x in saved] or [(d, d["data"]["label"], {})]
    for i, (d, name, recipe) in enumerate(wanted[:60]):
        try:
            sha, source = sf.source_of({"filename": d["filename"], "raw": d["raw"], "trace": {"source": d["data"]["source"]}})
            h = _hold(d, i, name, recipe)
            new = holds.analyze(source, h)
            same = all(new["curve"][k] == v for k, v in d["data"]["columns"].items())
            if recipe:
                old = P.analyze_hold(d["data"], recipe)
                same = same and sf.by_file_row(new["rows"]) == sf.by_file_row([{**r, "dataset_id": "hold"} for r in P.hold_summary_rows(old) + P.hold_temperature_rows(old)])
        except (KeyError, TypeError, ValueError):
            same = False
        if not same:
            notes.append(f"The hold {name} was not taken over, because version 3 did not give the same numbers. It stays in the .vdma file.")
            continue
        sources[sha] = source.model_dump()
        a.holds.append(h)
        a.hold_results[h.id] = new


def _cycles(ws, a, ids, notes):
    """The first saved comparison of heating and cooling runs. Returns how many comparisons were taken over."""
    ps = ws.protocols
    saved = next((x for x in (ps.analyses[i] for i in ps.analysis_order) if x["kind"] == "cycles"), None)
    if saved is None:
        return 0
    spec, references = saved["spec"], list((saved["spec"].get("references") or {}).values())
    try:
        old = ps.view(ws, saved["id"])["result"]
        a.cycles = Cycles(
            reversal_threshold_c=spec["reversal_threshold_c"], temperatures_c=spec.get("common_temperatures_c") or [], method=spec.get("method") or "",
            max_step_c=spec.get("max_step_c"), transitions=[Transition(**{"label": t.get("label") or t["kind"], **t}) for t in spec.get("transitions") or []],
            runs=[Run(sample=ids[e["sample_id"]], segment=e["segment_index"], first_row=sf.file_row(e["row_id_start"]), last_row=sf.file_row(e["row_id_end"]), reference=k in references)
                  for k, e in enumerate(spec["entries"])])
        keys = ("quantity", "value", "unit", "difference", "valid", "cycle_label")
        same = [[r[k] for k in keys] for r in compare.cycles(a)["table"]] == [[r[k] for k in keys] for r in P.cycles_table(old)]
    except (KeyError, TypeError, ValueError):
        same = False
    if not same:
        a.cycles = Cycles()
        notes.append(f"The comparison {saved['name']} was not taken over, because version 3 did not give the same numbers. It stays in the .vdma file.")
    return int(same)


def convert(data: bytes) -> dict:
    ws, notes = sf.load(data)
    material, sources, a, ids = {}, {}, Dma(), {}
    for g in ws.groups:
        for sid in g["members"]:
            if sid in material:
                notes.append(f"{ws.samples[sid]['label']} is in two groups. It was put in {material[sid]}.")
            material.setdefault(sid, g["name"])
    for i, sid in enumerate(ws.order):
        old = ws.samples[sid]
        try:
            sha, source = sf.source_of(old)
            s = _sample(old, i, material.get(sid, ""))
            new = analyze(source, s)
            same = (all(new["curve"][k] == old["trace"][k] for k in ("temperature_c", "storage_pa", "loss_pa", "tan_delta"))
                    and all(sf.by_file_row(new[k]) == sf.by_file_row(old["analysis"][k]) for k in ("items", "errors", "segments", "heating_rate")))
        except (KeyError, ValueError):
            same = False
        if not same:
            notes.append(f"{old['label']} was not taken over, because version 3 did not give the same numbers. It stays in the .vdma file.")
            continue
        sources[sha] = source.model_dump()
        a.samples.append(s)
        a.results[s.id] = new
        ids[sid] = s.id
    _holds(ws, a, sources, notes)
    compared = _cycles(ws, a, ids, notes)
    if not a.samples and not a.holds:
        return {"doc": None, "notes": notes}
    notes += sf.left_out(ws, compared) + ["The look of the old figures is not taken over."]
    return {"doc": {"kind": "dma", "sources": sources, "analysis": a.model_dump(), "figure": {}}, "notes": notes}
