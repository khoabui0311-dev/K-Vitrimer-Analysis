"""The DMA ramps of a 2.1 project (.vdma) as an analysis of version 3."""
from __future__ import annotations

from . import studio_file as sf
from .samples import Dma, Sample, analyze


def _sample(s, i, material):
    imp, units = s["import"], s["import"]["units"]
    m, recipe = imp["mapping"], s["recipe"]
    return Sample(
        id=f"s{i + 1}", name=s["label"], material=material, included=s["included"], confirmed=True, tan_source=imp["tan_delta_source"], recipe=recipe,
        pick={"source": s["trace"]["source"]["original_sha256"], **sf.rows_of(s), "temperature_column": m["temperature"],
              "temperature_unit": units.get("temperature", "°C"), "storage_column": m["storage"], "storage_unit": units.get("modulus"),
              "loss_column": m.get("loss"), "loss_unit": units.get("modulus") if "loss" in m else "", "tan_column": m.get("tan_delta"),
              "time_column": m.get("time"), "time_unit": units.get("time", "s") if "time" in m else ""})


def convert(data: bytes) -> dict:
    ws, notes = sf.load(data)
    material, sources, a = {}, {}, Dma()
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
    if not a.samples:
        return {"doc": None, "notes": notes}
    notes += sf.left_out(ws) + ["The look of the old figures is not taken over."]
    return {"doc": {"kind": "dma", "sources": sources, "analysis": a.model_dump(), "figure": {}}, "notes": notes}
