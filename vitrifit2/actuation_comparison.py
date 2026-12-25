"""Read-only comparisons of explicitly selected, verified saved actuation cycles."""
import csv
import io
import math

from .actuation import get_actuation_report

MAX_CYCLES = 10
MAX_POINTS = 100_000  # includes shared hot endpoints per leg
LIMITATIONS = [
    "Each cycle uses its own measured cold-start gauge length. Positive contraction means shortening.",
    "Legs are operator-selected cold→hot and hot→cold intervals in measured order, including any dwell or reversal; the hot endpoint appears in both legs.",
    "Comparisons are descriptive, not pooled replicates. Protocol, load, geometry and temperature endpoints may differ.",
    "Work is signed mechanical work delivered to a confirmed constant tensile load: positive on shortening, negative on extension. Net is heating plus cooling, not harvested energy or thermodynamic efficiency.",
    "Work density uses the same cycle's cold-start volume (constant engineering stress referenced to cold area). No load, area, blocking force or instantaneous true stress is inferred from metadata.",
]


def cycle_catalog(store, report_id):
    report = get_actuation_report(store, report_id)
    return {k: report[k] for k in ("id", "name", "series_kind", "snapshot_digest")} | {
        "source": report["trace"]["source"],
        "cycles": [{k: c[k] for k in ("number", "included", "reason", "cumulative_hold_h",
                                       "cold_reference_contraction_pct")} for c in report["cycles"]],
    }


def _positive(value, label):
    if type(value) not in (int, float):
        raise ValueError(f"{label} must be a positive finite number")
    try:
        value = float(value)
    except OverflowError as exc:
        raise ValueError(f"{label} must be a positive finite number") from exc
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{label} must be a positive finite number")
    return value


def _checked(value, *, nonzero=False):
    if not math.isfinite(value) or (nonzero and value == 0):
        raise ValueError("Computed quantity exceeds the representable numerical range")
    return value


def contraction_pct(cold, length):
    """Contraction in percent of the cold-start length of the same cycle. Positive means shorter."""
    return _checked(100*((cold-length)/cold))


def _work(load, cold, hot, end):
    blank = dict(force_n=None, cold_area_mm2=None, stress_mpa=None,
                 heating_work_mj=None, cooling_work_mj=None, net_work_mj=None,
                 heating_density_kj_m3=None, cooling_density_kj_m3=None, net_density_kj_m3=None)
    if not isinstance(load, dict):
        raise ValueError("Specify an explicit load mode")
    mode = load.get("mode")
    if mode == "none" and set(load) == {"mode"}:
        return blank | {"mode": mode, "confirmed": False}
    if load.get("confirmed") is not True:
        raise ValueError("Confirm constant tensile load and cold-area reference before calculating work")
    if mode == "constant_force_cold_area" and set(load) == {"mode", "confirmed", "force_n", "cold_area_mm2"}:
        force = _positive(load["force_n"], "Force (N)")
        area = _positive(load["cold_area_mm2"], "Cold area (mm²)")
        stress = _positive(_checked(force / area), "Nominal stress (MPa)")
    elif mode == "constant_nominal_stress_cold_area" and set(load) == {"mode", "confirmed", "stress_mpa"}:
        force = area = None
        stress = _positive(load["stress_mpa"], "Nominal stress (MPa)")
    else:
        raise ValueError("Invalid load mode or unexpected/missing load fields")
    result = blank | dict(mode=mode, confirmed=True, force_n=force, cold_area_mm2=area, stress_mpa=stress)
    for leg, displacement in (("heating", cold-hot), ("cooling", hot-end), ("net", cold-end)):
        if force is not None:
            result[f"{leg}_work_mj"] = _checked(force * displacement, nonzero=displacement != 0)
        result[f"{leg}_density_kj_m3"] = _checked(1000 * (stress * (displacement / cold)), nonzero=displacement != 0)
    return result


def compare_cycles(store, entries):
    if not isinstance(entries, list) or not 2 <= len(entries) <= MAX_CYCLES:
        raise ValueError(f"Select 2–{MAX_CYCLES} saved included cycles")
    selected, raw_intervals, result = set(), {}, []
    report, current_id = None, None
    count = 0
    warnings = []
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"report_id", "cycle_number", "snapshot_digest", "load"}:
            raise ValueError("Each selection requires report ID, cycle number, snapshot digest and load")
        report_id, number, digest = (entry[k] for k in ("report_id", "cycle_number", "snapshot_digest"))
        if not isinstance(report_id, str) or not report_id or len(report_id) > 100 or type(number) is not int or not 1 <= number <= 1_000_000 or not isinstance(digest, str):
            raise ValueError("Invalid report selection")
        key = (report_id, number)
        if key in selected:
            raise ValueError("Duplicate report/cycle selection")
        selected.add(key)
        if report_id != current_id:
            # Keep at most one complete trace cached; selected observations only
            # are retained in the result, even for very large frozen reports.
            report = None
            report = get_actuation_report(store, report_id)
            current_id = report_id
        if report["snapshot_digest"] != digest:
            raise ValueError("Saved snapshot no longer matches selection; reopen catalog")
        cycle = next((c for c in report["cycles"] if c["number"] == number), None)
        if cycle is None or cycle["included"] is not True:
            raise ValueError("Select an included cycle from the saved report; excluded cycles remain in its audit")
        trace = report["trace"]
        source = trace["source"]
        start, hot, end = (cycle[k] for k in ("start", "hot", "end"))
        if not 1 <= start < hot < end <= len(trace["points"]):
            raise IOError("Saved cycle endpoints invalid")
        points = trace["points"][start-1:end]
        if any(points[i] != cycle[k] for i, k in ((0, "cold_start"), (hot-start, "hot_endpoint"), (-1, "cold_end"))):
            raise IOError("Saved cycle endpoints do not match frozen trace")
        count += len(points) + 1
        if count > MAX_POINTS:
            raise ValueError("Comparison exceeds 100,000 plotted rows (including shared hot endpoints); select fewer cycles")
        # Detect overlapping raw observations even when the same raw file was saved
        # with separate mappings; a shared boundary alone is expected between cycles.
        locations = {(p.get("source_sheet") or trace["mapping"].get("sheet"), p["source_row"]) for p in points}
        raw_key = source["sha256"]
        previous = raw_intervals.setdefault(raw_key, [])
        if any(len(locations.intersection(old)) > 1 for old in previous):
            warnings.append(f"Selection {len(result)+1}: overlapping raw observations with another selection; not independent data.")
        previous.append(locations)
        cold, hot_length, end_length = (_positive(cycle[k]["length_mm"], "Gauge length") for k in ("cold_start", "hot_endpoint", "cold_end"))
        normal = []
        last_time = -math.inf
        for i, p in enumerate(points, start):
            t, temp = p["time_s"], p["temperature_c"]
            length = _positive(p["length_mm"], "Gauge length")
            if p["index"] != i or not math.isfinite(t) or not t > last_time or not math.isfinite(temp) or temp <= -273.15:
                raise IOError("Saved observations contain invalid indices, time or absolute temperature")
            last_time = t
            normal.append(p | {"source_sheet": p.get("source_sheet") or trace["mapping"].get("sheet"),
                               "contraction_pct": contraction_pct(cold, length)})
        if abs(points[0]["temperature_c"]-points[-1]["temperature_c"]) > 2:
            warnings.append(f"Selection {len(result)+1}: cold endpoint temperatures differ by >2 °C; net displacement may include temperature effects (review heuristic).")
        result.append(dict(report_id=report_id, report_name=report["name"], snapshot_digest=digest,
                           trace_digest=trace["trace_digest"], source=source, series_kind=report["series_kind"],
                           cycle_number=number, cumulative_hold_h=cycle["cumulative_hold_h"],
                           cold_start=normal[0], hot_endpoint=normal[hot-start], cold_end=normal[-1],
                           legs={"cold_to_hot": normal[:hot-start+1], "hot_to_cold": normal[hot-start:]},
                           work=_work(entry["load"], cold, hot_length, end_length),
                           source_warnings=report["warnings"]))
    if len({r["series_kind"] for r in result}) > 1:
        warnings.append("Mixed continuous-cycling and thermal-stability protocols: displayed separately, not pooled.")
    return dict(entries=result, plotted_rows=count, warnings=warnings, limitations=LIMITATIONS)


def comparison_csv(report):
    """Exact plotted observations, plus per-cycle signed work and provenance."""
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    work_keys = tuple(report["entries"][0]["work"])
    writer.writerow(["selection", "report_id", "report_name", "snapshot_digest", "trace_digest",
                     "sample", "specimen", "file_id", "source_sha256", "filename", "series_kind",
                     "cycle_number", "cumulative_hold_h", "leg", "index", "source_sheet", "source_row",
                     "time_s", "temperature_c", "length_mm", "contraction_pct", "cold_length_mm", *work_keys])
    def safe(value):
        return "'" + value if isinstance(value, str) and value and (value.lstrip().startswith(("=", "+", "-", "@")) or value[0] in "\t\r\n") else value
    for i, r in enumerate(report["entries"], 1):
        s = r["source"]
        prefix = [i, r["report_id"], r["report_name"], r["snapshot_digest"], r["trace_digest"],
                  s["sample_name"], s["specimen_label"], s["file_id"], s["sha256"], s["filename"],
                  r["series_kind"], r["cycle_number"], r["cumulative_hold_h"]]
        work = [r["work"][k] for k in work_keys]
        for leg, points in r["legs"].items():
            for p in points:
                writer.writerow([safe(v) for v in [*prefix, leg, p["index"], p["source_sheet"], p["source_row"],
                    p["time_s"], p["temperature_c"], p["length_mm"], p["contraction_pct"], r["cold_start"]["length_mm"], *work]])
    return buf.getvalue().encode("utf-8-sig")
