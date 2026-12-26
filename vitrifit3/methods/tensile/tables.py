"""Tensile results as CSV. Values keep the units of the engine, and measured values keep the row number of their file."""
from __future__ import annotations

from vitrifit3.tables import csv_text

from . import cyclic
from .specimens import Tensile, basis_of, rows_of, summary


def _text(parameters):
    return "; ".join(f"{k}: {v}" for k, v in parameters.items())


def _included(a):
    found = [(s, r, basis_of(a, r)) for s, r in a.included() if basis_of(a, r)]
    if not found:
        raise ValueError(f"There is no current {'corrected ' if a.basis == 'corrected' else ''}result to export")
    return found


def results_csv(a: Tensile, source_names: dict) -> str:
    rows = [[s.material, s.name, r["label"], r["quantity"], r["value"], r["unit"], r["valid"], r["reason"], " | ".join(r["warnings"]), _text(r["parameters"]),
             a.basis, a.measures.stress, a.measures.strain, f["stress_origin"], f["strain_origin"], s.width_mm, s.thickness_mm, s.length_mm,
             s.break_row, r["definition_id"], source_names.get(s.pick.source), s.pick.sheet, s.pick.source, part["data_sha256"],
             " ".join(map(str, s.excluded_rows)), f["engine_version"]]
            for s, f, part in _included(a) for r in rows_of(a, s, f)]
    return csv_text(["material", "specimen", "label", "quantity", "value", "unit", "valid", "reason", "warnings", "settings", "curve", "stress_measure",
                     "strain_measure", "stress_origin", "strain_origin", "width_mm", "thickness_mm", "length_mm", "break_file_row", "definition_id",
                     "source_file", "sheet", "source_sha256", "data_sha256", "excluded_file_rows", "engine"], rows)


def means_csv(a: Tensile, source_names: dict) -> str:
    rows = [[m["material"], m["label"], m["quantity"], m["mean"], m["sd"], m["n"], m["unit"], " | ".join(m["samples"]), " | ".join(m["skipped"]),
             m["parameters"], " | ".join(f"{x['name']} ({x['reason']})" for x in m["not_pooled"]), " | ".join(m["warnings"]), m["reason"], a.basis,
             m["definition_id"]] for m in summary(a)]
    if not rows:
        raise ValueError("Name the material of the specimens and analyse them first")
    return csv_text(["material", "label", "quantity", "mean", "sd", "n", "unit", "specimens", "skipped", "settings", "other_settings", "warnings",
                     "reason", "curve", "definition_id"], rows)


def curves_csv(a: Tensile, source_names: dict) -> str:
    return csv_text(["material", "specimen", "curve", "file_row", "strain", "stress_pa"],
                    [[s.material, s.name, a.basis, *point] for s, _, part in _included(a)
                     for point in zip(part["curve"]["rows"], part["curve"]["strain"], part["curve"]["stress_pa"])])


def cycles_csv(a: Tensile, source_names: dict) -> str:
    rows = cyclic.table(a, source_names)
    if not rows:
        raise ValueError("Confirm the cycles of at least one specimen first")
    return csv_text(cyclic.HEADER, rows)


def cycle_means_csv(a: Tensile, source_names: dict) -> str:
    found, c = cyclic.compare(a), a.cycle_compare
    if not found["rows"]:
        raise ValueError("No specimen has this cycle")
    rows = [["specimen", r["name"], r["label"], r["quantity"], r["value"], None, None, r["unit"], None, _text(r["parameters"]), r["reason"], " | ".join(r["warnings"])] for r in found["rows"]]
    rows += [["mean", m["material"], m["label"], m["quantity"], m["mean"], m["sd"], m["n"], m["unit"], " | ".join(m["samples"]), m["parameters"], m["reason"],
              " | ".join(m["warnings"])] for m in found["means"]]
    rows += [["not compared", x["name"], None, None, None, None, None, None, None, None, x["reason"], None] for x in found["excluded"]]
    return csv_text(["row", "name", "label", "quantity", "value", "sd", "n", "unit", "specimens", "settings", "reason", "warnings", "cycle", "target_peak_strain", "peak_tolerance",
                     "engine"], [[*r, c.cycle, c.target_peak_strain, c.peak_tolerance, found["version"]] for r in rows])
