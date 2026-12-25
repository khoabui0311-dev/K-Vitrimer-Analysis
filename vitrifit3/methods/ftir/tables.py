"""Band results and spectra as CSV."""
from __future__ import annotations

from vitrifit3.tables import csv_text

from . import bands
from .bands import Ftir


def bands_csv(a: Ftir, source_names: dict) -> str:
    """One row per number. Changes are against the spectrum named in the column beside them."""
    header = ["spectrum", "source_file", "sheet", "source_sha256", "band", "band_name", "quantity", "value", "unit", "limit_1_cm-1", "limit_2_cm-1",
              "baseline_1_cm-1", "baseline_2_cm-1", "compared_with", "change", "percent_change", "conversion", "warnings", "engine", "result_digest"]
    base, change, rows = a.base(), bands.changes(a), []
    for s in a.spectra:
        r = a.result(s)
        if not r:
            continue
        done, c = r["construction"], change.get(s.id)
        c = c if isinstance(c, dict) else None
        metrics = {m["name"]: m for m in r["metrics"]}
        name = [f"B{i}" + (" (ref)" if done["reference"] == i - 1 else "") for i in range(1, len(done["bands"]) + 1)]

        def add(i, quantity, metric, diff):
            b, m = done["bands"][i], metrics[metric]
            ends = [e["float"] for k in ("band", "anchors") for e in b["limits_cm_inv"][k]]
            rows.append([s.name, source_names.get(s.pick.source), s.pick.sheet, s.pick.source, f"B{i + 1}", a.settings.bands[i].name, quantity, m["value"], m["unit"],
                         *ends, base.name if diff else None, diff and diff["change"], diff and diff.get("percent"), r["conditions"]["conversion"],
                         "; ".join(r["warnings"]), r["engine"]["tool"] + " " + r["engine"]["band"], r["digest"]])

        for i in range(len(done["bands"])):
            for quantity, key in (("position", "position_cm_inv"), ("height", "height"), ("area", "area")):
                add(i, quantity, f"{name[i]} {quantity}", c and c["bands"][i][key])
        for k, q in enumerate(done["ratios"]):
            add(q["target"], f"{q['quantity']} ratio to B{q['reference'] + 1}", f"{name[q['target']]} / B{q['reference'] + 1} {q['quantity']}", c and c["ratios"][k])
    if not rows:
        raise ValueError("There is no current band result to export")
    return csv_text(header, rows)


def spectra_csv(a: Ftir, source_names: dict) -> str:
    """Every point of every spectrum on screen, without any vertical shift."""
    rows = [[s.name, source_names.get(s.pick.source), s.pick.first_row + i, x, t["x_unit"], y, t["unit"], t["title"], t["request"]["convert"] and "converted" or "as recorded"]
            for s in a.spectra if (t := a.trace(s)) for i, (x, y) in enumerate(zip(t["x"], t["y"]))]
    if not rows:
        raise ValueError("There is no spectrum to export. Confirm the data first.")
    return csv_text(["spectrum", "source_file", "file_row", "position", "position_unit", "signal", "signal_unit", "quantity", "form"], rows)
