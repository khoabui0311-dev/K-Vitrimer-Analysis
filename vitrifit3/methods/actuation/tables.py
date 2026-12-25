"""Results as CSV. Every row names its measurement, and measured points keep the sheet and row number of their file."""
from __future__ import annotations

from vitrifit2.actuation_comparison import contraction_pct
from vitrifit3.tables import csv_text

from .stability import Actuation, request

ENDS = ("cold_start", "hot_endpoint", "cold_end")
VALUES = ("cold_reference_contraction_pct", "hot_reference_amplitude_pct", "cold_end_drift_pct", "retention_pct", "duration_s")
WORK = ("force_n", "cold_area_mm2", "stress_mpa", "heating_work_mj", "cooling_work_mj", "net_work_mj", "heating_density_kj_m3",
        "cooling_density_kj_m3", "net_density_kj_m3")


def _current(a):
    results = a.current()
    found = [(m, results[m.id]) for m in a.measurements if m.id in results]
    if not found:
        raise ValueError("There is no current result to export")
    return found


def _place(m, point):
    return point.get("source_sheet", m.pick.sheets[0].sheet if len(m.pick.sheets) == 1 else None), point["source_row"]


def cycles_csv(a: Actuation, source_names: dict) -> str:
    rows = [[m.specimen, m.name, source_names.get(m.pick.source), m.pick.source, c["number"], c["included"], c["reason"],
             *(v for e in ENDS for v in (*_place(m, c[e]), c[e]["time_s"], c[e]["temperature_c"], c[e]["length_mm"])),
             *(c[k] for k in VALUES), *(c["work"][k] for k in WORK), r["engine"], r["digest"]]
            for m, r in _current(a) for c in r["cycles"]]
    return csv_text(["specimen", "measurement", "source_file", "source_sha256", "cycle", "in_use", "reason",
                     *(f"{e}_{k}" for e in ENDS for k in ("sheet", "file_row", "time_s", "temperature_c", "length_mm")),
                     *VALUES, *WORK, "engine", "result_digest"], rows)


def curves_csv(a: Actuation, source_names: dict) -> str:
    """Every measured point of the cycles in use. The hot end is listed once, as the last heating point."""
    rows = []
    for m, r in _current(a):
        p = r["points"]
        for c in r["cycles"]:
            if not c["included"]:
                continue
            for i in range(c["start"], c["end"] + 1):
                sheet = next((s["sheet"] for s in p["sheets"] if s["first_index"] <= i <= s["last_index"]), m.pick.sheets[0].sheet)
                rows.append([m.specimen, m.name, c["number"], "heating" if i <= c["hot"] else "cooling", sheet, p["rows"][i - 1], p["time_s"][i - 1],
                             p["temperature_c"][i - 1], p["length_mm"][i - 1], contraction_pct(c["cold_start"]["length_mm"], p["length_mm"][i - 1])])
    return csv_text(["specimen", "measurement", "cycle", "part", "sheet", "file_row", "time_s", "temperature_c", "length_mm", "contraction_pct"], rows)


def stability_csv(a: Actuation, source_names: dict) -> str:
    s = a.stability
    if not s or s["request"] != request(a):
        raise ValueError("Calculate the thermal stability first")
    keys = ("cumulative_hold_h", "included", "reason", "cold_reference_contraction_pct", "hot_reference_amplitude_pct", "retention_pct",
            "cold_start_length_change_pct")
    names = {m.id: m for m in a.measurements}
    return csv_text(["position", "specimen", "measurement", "source_file", "cycle", f"dwell_{s['request']['exposure_kind']}_{s['request']['exposure_unit']}",
                     *keys, "engine"],
                    [[e["position"], s["specimen"], names[e["measurement"]].name, source_names.get(names[e["measurement"]].pick.source),
                      e["source_cycle_number"], e["hold_value"], *(e[k] for k in keys), s["engine"]] for e in s["entries"]])


def blocking_csv(a: Actuation, source_names: dict) -> str:
    results = a.current_blocking()
    rows = [[b.specimen, b.name, source_names.get(b.pick.source), b.pick.sheet, b.pick.source, b.width_mm, b.thickness_mm, r["area_mm2"],
             *(r[e][k] for e in ("start", "peak") for k in ("source_row", "temperature_c", "force_n")),
             r["blocking_force_n"], r["blocking_stress_mpa"], "; ".join(r["warnings"]), r["engine"], r["digest"]]
            for b in a.blocking if (r := results.get(b.id))]
    if not rows:
        raise ValueError("There is no current result to export")
    return csv_text(["specimen", "measurement", "source_file", "sheet", "source_sha256", "width_mm", "thickness_mm", "area_mm2",
                     *(f"{e}_{k}" for e in ("start", "peak") for k in ("file_row", "temperature_c", "force_n")),
                     "blocking_force_n", "blocking_stress_mpa", "warnings", "engine", "result_digest"], rows)
