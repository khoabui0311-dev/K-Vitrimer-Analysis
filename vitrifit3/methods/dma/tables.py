"""DMA results as CSV. Values keep the units of the engine, and measured values keep the row number of their file."""
from __future__ import annotations

from vitrifit3.tables import csv_text

from . import compare, holds
from .samples import Dma, rows_of, summary


def _included(a):
    found = a.included()
    if not found:
        raise ValueError("There is no current result to export")
    return found


def results_csv(a: Dma, source_names: dict) -> str:
    rows = [[s.material, s.name, r["label"], r["quantity"], r["value"], r["unit"], r["valid"], r["reason"], r["definition_id"], f["segment"]["direction"],
             source_names.get(s.pick.source), s.pick.sheet, s.pick.source, f["data_sha256"], " ".join(map(str, s.excluded_rows)), f["engine_version"]]
            for s, f in _included(a) for r in rows_of(s, f)]
    if not rows:
        raise ValueError("Choose what to measure first")
    return csv_text(["material", "sample", "label", "quantity", "value", "unit", "valid", "reason", "definition_id", "segment", "source_file",
                     "sheet", "source_sha256", "data_sha256", "excluded_file_rows", "engine"], rows)


def means_csv(a: Dma, source_names: dict) -> str:
    rows = [[m["material"], m["label"], m["quantity"], m["mean"], m["sd"], m["n"], m["unit"], " | ".join(m["samples"]), " | ".join(m["skipped"]),
             m["reason"], m["definition_id"]] for m in summary(a)]
    if not rows:
        raise ValueError("Name the material of the samples and measure them first")
    return csv_text(["material", "label", "quantity", "mean", "sd", "n", "unit", "samples", "skipped", "reason", "definition_id"], rows)


def curves_csv(a: Dma, source_names: dict) -> str:
    rows = []
    for s, f in _included(a):
        c, seg = f["curve"], f["segment"]
        rows += [[s.material, s.name, c["rows"][i], c["temperature_c"][i], c["storage_pa"][i], c["loss_pa"][i], c["tan_delta"][i]]
                 for i in range(seg["row_start"], seg["row_end"] + 1)]
    return csv_text(["material", "sample", "file_row", "temperature_c", "storage_pa", "loss_pa", "tan_delta"], rows)


def holds_csv(a: Dma, source_names: dict) -> str:
    rows = holds.rows_csv(a)
    if not rows:
        raise ValueError("There is no current hold result to export")
    return csv_text(["material", "sample", "label", "quantity", "value", "unit", "valid", "reason", "time_s", "source_file_rows", "definition_id", "source_file",
                     "source_sha256", "data_sha256", "excluded_file_rows", "warnings", "engine"], [[*r[:11], source_names.get(r[11]), *r[11:]] for r in rows])


def hold_means_csv(a: Dma, source_names: dict) -> str:
    rows = [[m["material"], m["label"], m["mean"], m["sd"], m["n"], m["unit"], " | ".join(m["samples"]), " | ".join(m["skipped"]), a.hold_tolerance_c, m["reason"],
             m["definition_id"]] for m in holds.summary(a)]
    if not rows:
        raise ValueError("Name the material of the holds and analyse them first")
    return csv_text(["material", "label", "mean", "sd", "n", "unit", "samples", "skipped", "temperature_tolerance_c", "reason", "definition_id"], rows)


def cycles_csv(a: Dma, source_names: dict) -> str:
    found = compare.cycles(a)
    if not found["table"]:
        raise ValueError(found["reason"] or "Choose the runs to compare first")
    keys = ["sample", "cycle_label", "direction", "quantity", "value", "unit", "difference", "valid", "reason", "source_rows", "row_id_start", "row_id_end",
            "reversal_threshold_c", "method", "max_step_c", "reference_entry", "definition_id", "original_sha256", "data_sha256"]
    return csv_text([*keys, "engine"], [[*(r.get(k) for k in keys), found["result"]["protocol_version"]] for r in found["table"]])


def frequencies_csv(a: Dma, source_names: dict) -> str:
    found, names, rows = compare.frequencies(a), {s.id: s.name for s in a.samples}, []
    for f in found["fits"]:
        fit = f["fit"]
        ci = fit.get("ea_ci95_j_mol") or [None, None]
        rows += [[p["material"], names[p["id"]], a.frequency_fit.definition, p["frequency_hz"], p["value"], p["valid"], p["reason"], p["used"], None, None, None, None, None, None,
                  None, None] for p in found["points"] if p["material"] == f["material"]]
        rows.append([f["material"], "Arrhenius fit", a.frequency_fit.definition, None, None, fit["valid"], fit["reason"], None, fit["value"], *ci, fit.get("ln_prefactor_hz"),
                     fit.get("r_squared"), fit.get("n"), " | ".join(f["warnings"]), found["engine_version"]])
    if not rows:
        raise ValueError("Enter the frequency of the samples first")
    return csv_text(["material", "sample", "definition", "frequency_hz", "temperature_c", "valid", "reason", "in_fit", "ea_j_mol", "ea_ci95_low_j_mol",
                     "ea_ci95_high_j_mol", "ln_prefactor_hz", "r_squared", "n", "warnings", "engine"], rows)
