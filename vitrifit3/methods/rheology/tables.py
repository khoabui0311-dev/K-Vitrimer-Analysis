"""Results as CSV. Rows are row numbers of the source file, values are in the units of the column names."""
from __future__ import annotations

from vitrifit3.tables import csv_text

from .sweeps import Rheology

SIGNALS = ("storage_modulus_pa", "loss_modulus_pa", "tan_delta", "complex_modulus_pa", "complex_viscosity_pa_s")


def _current(a):
    now = a.current()
    if not now:
        raise ValueError("There is no current result to export")
    return [(s, now[s.id]) for s in a.sweeps if s.id in now]


def _join(values):
    return "; ".join(map(str, values))


def results_csv(a: Rheology, source_names: dict) -> str:
    header = ["sweep", "type", "source_file", "sheet", "source_sha256", "temperature_c", "fixed_frequency_hz", "fixed_strain_percent",
              "specimen", "geometry", "material_state", "points", "excluded_file_rows", "crossover_rad_s", "crossover_hz", "crossover_kind",
              "crossover_file_rows", "lvr_status", "reference_modulus_pa", "reference_cv", "reference_file_rows", "last_in_range", "first_departure",
              "amplitude_unit", "departure_fraction", "max_reference_cv", "reference_slope", "reference_slope_se", "reference_slope_unit",
              "quality_flags", "warning", "unit_evidence", "engine", "engine_commit", "result_digest"]
    rows = []
    for s, f in _current(a):
        r, c, first = f["results"], f["config"], s.pick.first_row - 1
        cond, cross, trend, amplitude = c["conditions"], r.get("crossovers", []), r.get("reference_trend"), s.kind != "frequency"
        rows.append([s.name, s.kind, source_names.get(s.pick.source), s.pick.sheet, s.pick.source, cond["temperature_c"], cond["frequency_hz"],
                     cond["strain_percent"], cond["specimen_id"], cond["geometry_id"], cond["material_state_id"], len(r["source_rows"]),
                     " ".join(map(str, sorted(s.excluded_rows))), _join(x["angular_frequency_rad_s"] for x in cross),
                     _join(x["frequency_hz"] for x in cross), _join(x["kind"] for x in cross),
                     _join(" ".join(str(first + i) for i in x["source_rows"]) for x in cross), r.get("status"), r.get("plateau_modulus_pa"),
                     r.get("plateau_cv"), " ".join(str(first + i) for i in r.get("plateau_source_rows", [])),
                     r.get("highest_measured_in_range_amplitude"), r.get("first_departure_amplitude"), r["x_unit"] if amplitude else None,
                     c["departure_fraction"] if amplitude else None, c["max_plateau_cv"] if amplitude else None,
                     trend and trend["parameters"]["slope"], trend and trend["parameters"]["slope_se"], trend and trend["slope_unit"],
                     _join(c["quality_flags"]), r["warning"], f["unit_evidence"]["message"], f["engine"]["tool_id"], f["engine"]["commit"], f["digest"]])
    return csv_text(header, rows)


def points_csv(a: Rheology, source_names: dict) -> str:
    rows = []
    for s, f in _current(a):
        r = f["results"]
        for i, row in enumerate(r["source_rows"]):
            hz = r["frequency_hz"][i] if s.kind == "frequency" else None
            rows.append([s.name, s.kind, f["config"]["conditions"]["temperature_c"], s.pick.first_row + row - 1, r["x"][i], r["x_unit"], hz,
                         *(r[k][i] if k in r else None for k in SIGNALS)])
    return csv_text(["sweep", "type", "temperature_c", "file_row", "x", "x_unit", "frequency_hz", *SIGNALS], rows)


def checks_csv(a: Rheology, source_names: dict) -> str:
    checks, names = a.current_checks(), {s.id: s for s in a.sweeps}
    if not checks:
        raise ValueError("There is no current LVR check to export")
    return csv_text(["frequency_sweep", "checked_against", "file_row", "frequency_hz", "status", "reason", "warning"],
                    [[names[k].name, names[names[k].lvr_sweep].name, names[k].pick.first_row + r["source_row"] - 1, r["frequency_hz"], r["status"],
                      r["reason"], c["warning"]] for k, c in checks.items() for r in c["rows"]])
