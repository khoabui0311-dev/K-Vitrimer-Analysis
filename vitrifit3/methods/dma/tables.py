"""DMA results as CSV. Values keep the units of the engine, and measured values keep the row number of their file."""
from __future__ import annotations

from vitrifit3.tables import csv_text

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
