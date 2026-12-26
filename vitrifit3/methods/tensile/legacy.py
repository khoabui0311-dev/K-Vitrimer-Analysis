"""The tensile tests of a 2.1 project (.vdma) as an analysis of version 3."""
from __future__ import annotations

from vitrifit3.methods.dma import studio_file as sf
from vitrifit_dma import tensile_mechanics as tm

from . import cyclic
from .specimens import Cyclic, Specimen, Tensile, analyze


def _specimen(s, i, material):
    imp, calc, recipe = s["import"], s["trace"]["calculation"], s["recipe"]
    stress, strain, units, geometry = calc["stress_source"], calc["strain_source"], s["trace"]["declared_units"], s["trace"]["geometry"]
    break_row = recipe["break_row_id"]
    return Specimen(
        id=f"s{i + 1}", name=s["label"], material=material, included=s["included"], confirmed=True,
        width_mm=geometry["width_mm"], thickness_mm=geometry["thickness_mm"], length_mm=geometry["gauge_length_mm"],
        modulus=recipe["modulus"], break_row=None if break_row in (None, "") else sf.file_row(break_row), mechanics=_file_rows(s["mechanics"]),
        pick={"source": s["trace"]["source"]["original_sha256"], **sf.rows_of(s), "stress_from": stress, "stress_column": imp["mapping"][stress],
              "stress_unit": units[stress], "strain_from": strain, "strain_column": imp["mapping"][strain], "strain_unit": units[strain]})


def _file_rows(value):
    """Settings that name a measured row, in the row numbers of the file."""
    if isinstance(value, dict):
        return {k: str(sf.file_row(v)) if k == "row_id" and v is not None else _file_rows(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_file_rows(v) for v in value]
    return str(sf.file_row(value)) if isinstance(value, str) and sf.ROW.fullmatch(value) else value


def _cyclic(ws, a, sources, notes):
    cs = ws.tensile.cyclic
    for i, sid in enumerate(cs.order):
        old = cs.samples[sid]
        try:
            sha, source = sf.source_of(old)
            m, units = old["import"]["mapping"], old["trace"]["declared_units"]
            base = {**old, "recipe": {"modulus": None, "break_row_id": None}, "mechanics": tm.default_mechanics()}
            s = _specimen(base, i, old.get("material") or "")
            pick = s.pick.model_copy(update={"time_column": m.get("time"), "time_unit": units["time"] if "time" in m else ""})
            recipe = _file_rows(old["recipe"])
            recipe["cycles"] = recipe["cycles"] and [{k: v if v is None else str(sf.file_row(v)) for k, v in c.items()} for c in recipe["cycles"]]
            test = Cyclic(specimen=s.model_copy(update={"id": f"c{i + 1}", "pick": pick}), recipe=recipe)
            new = cyclic.analyze(source, test)
            same = (new["curve"]["raw"]["strain"] == old["trace"]["engineering_strain"] and new["curve"]["raw"]["stress_pa"] == old["trace"]["engineering_stress_pa"]
                    and all(sf.by_file_row(new["analysis"][k]) == sf.by_file_row(old["analysis"][k]) for k in ("cycles", "series", "basis")))
        except (KeyError, TypeError, ValueError):
            same = False
        if not same:
            notes.append(f"{old['label']} was not taken over, because version 3 did not give the same numbers. It stays in the .vdma file.")
            continue
        sources[sha] = source.model_dump()
        a.cyclic.append(test)
        a.cyclic_results[test.specimen.id] = new


def convert(data: bytes) -> dict:
    ws, notes = sf.load(data)
    ts = ws.tensile
    material, sources = {sid: g["name"] for g in ts.groups for sid in g["members"]}, {}
    a = Tensile(measures=ts.measures)
    ids = {}
    for i, sid in enumerate(ts.order):
        old = ts.samples[sid]
        try:
            sha, source = sf.source_of(old)
            s = _specimen(old, i, material.get(sid, ""))
            new = analyze(source, s, a.measures)
            more = tm.analyze(old["trace"], old["recipe"], old["mechanics"])
            pairs = [(new["raw"]["curve"][k], old["trace"][k]) for k in ("strain", "stress_pa")]
            pairs += [(new["raw"]["items"], old["analysis"]["items"]), (new["raw"]["methods"], more["raw"]["methods"])]
            if more["corrected"] or new["corrected"]:
                curve = tm.basis_trace(old["trace"], old["recipe"], old["mechanics"], "corrected")
                pairs += [(new["corrected"]["curve"][k], curve[k]) for k in ("strain", "stress_pa")]
                pairs += [(new["corrected"]["items"], more["corrected"]["analysis"]["items"]), (new["corrected"]["methods"], more["corrected"]["methods"])]
            same = all(sf.by_file_row(x) == sf.by_file_row(y) for x, y in pairs)
        except (KeyError, TypeError, ValueError):
            same = False
        if not same:
            notes.append(f"{old['label']} was not taken over, because version 3 did not give the same numbers. It stays in the .vdma file.")
            continue
        sources[sha] = source.model_dump()
        ids[sid] = s.id
        a.specimens.append(s)
        a.results[s.id] = new
    a.representatives = {g["name"]: ids[g["representative"]] for g in ts.groups if g.get("representative") in ids}
    _cyclic(ws, a, sources, notes)
    if not a.specimens and not a.cyclic:
        return {"doc": None, "notes": notes}
    notes += ["The look of the old figures is not taken over."]
    return {"doc": {"kind": "tensile", "sources": sources, "analysis": a.model_dump(), "figure": {}}, "notes": notes}
