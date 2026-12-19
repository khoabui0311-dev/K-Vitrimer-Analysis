"""DMA temperature-ramp analysis engine (numpy/scipy only, no user interface).

Every result is recomputed from a trace plus an explicit *recipe* that the user
confirmed. Nothing is smoothed, interpolated beyond measured rows (except the
explicit linear interpolation in ``modulus_at_temperature``) or silently removed.
A result that cannot be defined is returned with ``valid=False`` and a reason,
never with a number.

Definitions shared with VitriFit TH-01 (``vitrifit2/thermal_analysis.py``):
``turning_point_hysteresis_v1``, ``dma_tan_delta_peak_v1`` (observed, unique,
interior maximum of tan δ = E''/E' inside a window) and
``storage_modulus_tangent_intersection_v1``. Tests check numerical parity.
"""
from __future__ import annotations

import hashlib
import json
import math

import numpy as np
from scipy.signal import find_peaks, peak_prominences, peak_widths

from .vendor.kpa_ols import fit_xy
from .vendor.kpa_peak_area import measure_window

ENGINE_VERSION = "vitrifit-dma-ramp-1"
GAS_CONSTANT = 8.314462618  # J mol-1 K-1 (CODATA 2018, exact)
KELVIN_OFFSET = 273.15
MODULUS_SCALES = {"Pa": 1.0, "kPa": 1e3, "MPa": 1e6, "GPa": 1e9}
TEMPERATURE_UNITS = ("°C", "K")
TIME_SCALES = {"s": 1.0, "min": 60.0, "h": 3600.0}
MIN_WINDOW_POINTS = 4
TAN_DELTA_MISMATCH_LIMIT = 0.02   # relative; measured vs E''/E'
PLATEAU_FLATNESS_LIMIT = 0.10     # relative E' change across a plateau window
CANDIDATE_MIN_PROMINENCE = 0.02   # fraction of the tan δ range inside the segment

DEFINITIONS = {
    "dma_ramp_table_v1": "Temperature in °C (K accepted when declared), E′ and E″ in Pa from the declared unit; "
                         "tan δ = E″/E′ unless the measured column is chosen explicitly.",
    "turning_point_hysteresis_v1": "Heating/cooling segments proposed from temperature only; a reversal is a retreat "
                                   "of at least the threshold from the running extreme (VitriFit TH-01).",
    "dma_tan_delta_peak_candidates_v1": "Every observed local maximum of tan δ in a segment with prominence at least "
                                        "2 % of the segment tan δ range. Proposal only; nothing is selected.",
    "dma_tan_delta_peak_v1": "Tα: observed maximum of tan δ inside a user window; reported only when unique and "
                             "not at the window edge (VitriFit TH-01). No interpolation.",
    "dma_loss_modulus_peak_v1": "Observed maximum of E″ inside a user window; unique and not at the window edge.",
    "storage_modulus_tangent_intersection_v1": "Intersection of two OLS lines of log10(E′/Pa) versus T fitted on a "
                                               "user glassy window and a user transition window (VitriFit TH-01).",
    "dma_tan_delta_peak_shape_v1": "Height and full width at half maximum of the selected tan δ peak above a zero or "
                                   "linear (window end-point) baseline, measured rows only (Library ANA-PEAK-AREA-01).",
    "dma_modulus_at_temperature_v1": "E′ at a user temperature by linear interpolation between the two bracketing "
                                     "measured rows of one monotonic window.",
    "dma_modulus_window_mean_v1": "Mean, SD and OLS slope of E′ over a user window; a relative change above 10 % "
                                  "across the window is reported as a non-flat plateau.",
    "rubber_elasticity_affine_v1": "Tensile E′: ν = E′/(3RT), T in K; Mc = ρ/ν. Assumes an affine, incompressible "
                                   "network at equilibrium; an estimate, not a measured network density.",
    "dma_replicate_summary_v1": "Mean, sample SD (n−1) and n over samples the user chose; only valid values are used.",
}


class DMAError(ValueError):
    """Input that cannot be analysed; the message names the row or option."""


# --------------------------------------------------------------------------- helpers

def _finite_list(values, name, row_ids):
    out = []
    for rid, v in zip(row_ids, values):
        if v is None:
            raise DMAError(f"{name}: empty cell at {rid}")
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise DMAError(f"{name}: non-numeric or non-finite value at {rid}")
        out.append(float(v))
    return np.asarray(out, dtype=float)


def _positive(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise DMAError(f"{name} must be a positive finite number")
    return float(value)


def _number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise DMAError(f"{name} must be a finite number")
    return float(value)


def _invalid(definition_id, reason, **extra):
    return {"definition_id": definition_id, "valid": False, "reason": reason, "value": None, **extra}


def digest(value) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- trace

def build_trace(*, sample_id, label, row_ids, temperature, storage, loss=None, tan_delta=None,
                time=None, temperature_unit="°C", modulus_unit="MPa", time_unit="s",
                tan_delta_source="computed", source=None):
    """Normalise one DMA ramp to °C and Pa. ``loss`` or ``tan_delta`` is required.

    tan_delta_source: 'computed' (E''/E', default, as VitriFit TH-01) or 'measured'
    (the instrument column; requires ``tan_delta``).
    """
    if not isinstance(sample_id, str) or not sample_id.strip():
        raise DMAError("Sample ID required")
    ids = [str(r) for r in row_ids]
    n = len(ids)
    if n < MIN_WINDOW_POINTS or len(set(ids)) != n:
        raise DMAError(f"At least {MIN_WINDOW_POINTS} rows with unique row IDs required")
    if temperature_unit not in TEMPERATURE_UNITS:
        raise DMAError("Temperature unit must be °C or K")
    if modulus_unit not in MODULUS_SCALES:
        raise DMAError("Modulus unit must be Pa, kPa, MPa or GPa")
    if loss is None and tan_delta is None:
        raise DMAError("E″ or tan δ column required")
    if tan_delta_source not in ("computed", "measured"):
        raise DMAError("tan δ source must be 'computed' or 'measured'")
    if tan_delta_source == "measured" and tan_delta is None:
        raise DMAError("Measured tan δ chosen but no tan δ column mapped")
    for name, col in (("Temperature", temperature), ("E′", storage), ("E″", loss), ("tan δ", tan_delta),
                      ("Time", time)):
        if col is not None and len(col) != n:
            raise DMAError(f"{name} column length differs from the row count")

    warnings = []
    t = _finite_list(temperature, "Temperature", ids)
    if temperature_unit == "K":
        if np.any(t <= 0):
            raise DMAError("Kelvin temperatures must be positive")
        t = t - KELVIN_OFFSET
    scale = MODULUS_SCALES[modulus_unit]
    ep = _finite_list(storage, "E′", ids) * scale
    if np.any(ep <= 0):
        bad = ids[int(np.argmax(ep <= 0))]
        raise DMAError(f"E′ must be positive (first at {bad})")
    measured_tan = None if tan_delta is None else _finite_list(tan_delta, "tan δ", ids)
    if measured_tan is not None and np.any(measured_tan < 0):
        raise DMAError(f"tan δ must be non-negative (first at {ids[int(np.argmax(measured_tan < 0))]})")
    if loss is not None:
        epp = _finite_list(loss, "E″", ids) * scale
        loss_origin = "measured"
    else:
        epp = measured_tan * ep
        loss_origin = "derived from tan δ × E′"
        warnings.append("E″ derived as tan δ × E′ (no E″ column mapped).")
    if np.any(epp < 0):
        raise DMAError(f"E″ must be non-negative (first at {ids[int(np.argmax(epp < 0))]})")
    computed_tan = epp / ep
    mismatch = None
    if measured_tan is not None and loss is not None:
        denom = np.maximum(np.abs(computed_tan), 1e-12)
        rel = np.abs(measured_tan - computed_tan) / denom
        mismatch = float(rel.max())
        if mismatch > TAN_DELTA_MISMATCH_LIMIT:
            row = ids[int(np.argmax(rel))]
            warnings.append(f"Measured tan δ differs from E″/E′ by up to {mismatch:.1%} (at {row}); "
                            "check the column mapping and units.")
    tan = measured_tan if tan_delta_source == "measured" else computed_tan

    time_s = None
    if time is not None:
        if time_unit not in TIME_SCALES:
            raise DMAError("Time unit must be s, min or h")
        time_s = _finite_list(time, "Time", ids) * TIME_SCALES[time_unit]

    trace = {
        "schema": "vitrifit-dma-trace-1",
        "definition_id": "dma_ramp_table_v1",
        "sample_id": sample_id.strip(),
        "label": (label or sample_id).strip(),
        "row_ids": ids,
        "temperature_c": t.tolist(),
        "storage_pa": ep.tolist(),
        "loss_pa": epp.tolist(),
        "tan_delta": tan.tolist(),
        "time_s": None if time_s is None else time_s.tolist(),
        "declared_units": {"temperature": temperature_unit, "modulus": modulus_unit,
                           "time": time_unit if time is not None else None},
        "loss_origin": loss_origin,
        "tan_delta_source": tan_delta_source,
        "tan_delta_mismatch_max": mismatch,
        "source": source or {},
        "warnings": warnings,
    }
    trace["data_sha256"] = digest({k: trace[k] for k in ("row_ids", "temperature_c", "storage_pa", "loss_pa",
                                                          "tan_delta", "time_s")})
    return trace


def _arrays(trace):
    return (np.asarray(trace["temperature_c"], float), np.asarray(trace["storage_pa"], float),
            np.asarray(trace["loss_pa"], float), np.asarray(trace["tan_delta"], float))


# --------------------------------------------------------------------------- segments and windows

def propose_segments(temperature_c, *, reversal_threshold_c):
    """Heating/cooling proposal from temperature only (same rule as VitriFit TH-01)."""
    thr = _positive(reversal_threshold_c, "Reversal threshold (°C)")
    t = np.asarray(temperature_c, dtype=float)
    if t.ndim != 1 or len(t) < 2 or not np.all(np.isfinite(t)):
        raise DMAError("At least two finite temperature observations required")
    n = len(t)
    spans, start, direction, extreme = [], 0, None, 0
    for i in range(1, n):
        if direction is None:
            if t[i] - t[0] >= thr:
                direction, extreme = "heating", i
            elif t[0] - t[i] >= thr:
                direction, extreme = "cooling", i
        elif direction == "heating":
            if t[i] > t[extreme]:
                extreme = i
            elif t[extreme] - t[i] >= thr:
                spans.append((start, extreme, "heating"))
                start, direction, extreme = extreme + 1, "cooling", i
        else:
            if t[i] < t[extreme]:
                extreme = i
            elif t[i] - t[extreme] >= thr:
                spans.append((start, extreme, "cooling"))
                start, direction, extreme = extreme + 1, "heating", i
    spans.append((start, n - 1, direction or "undetermined"))
    out = []
    for k, (a, b, d) in enumerate(spans):
        part = t[a:b + 1]
        out.append({"segment_index": k, "direction": d, "row_start": a, "row_end": b, "n_points": b - a + 1,
                    "temperature_start_c": float(t[a]), "temperature_end_c": float(t[b]),
                    "temperature_min_c": float(part.min()), "temperature_max_c": float(part.max())})
    return out


def check_window(temperature_c, row_start, row_end, direction, reversal_threshold_c, *, label="Window",
                 min_points=MIN_WINDOW_POINTS):
    """Validate one monotonic pass (VitriFit TH-01 rule); returns (start, stop) slice bounds."""
    t = np.asarray(temperature_c, dtype=float)
    thr = _positive(reversal_threshold_c, "Reversal threshold (°C)")
    for v, name in ((row_start, "row_start"), (row_end, "row_end")):
        if isinstance(v, bool) or not isinstance(v, int):
            raise DMAError(f"{label}: {name} must be an integer row index")
    if direction not in ("heating", "cooling"):
        raise DMAError(f"{label}: direction must be heating or cooling")
    if not 0 <= row_start < row_end < len(t):
        raise DMAError(f"{label}: rows must satisfy 0 <= start < end < {len(t)}")
    if row_end - row_start + 1 < min_points:
        raise DMAError(f"{label} needs at least {min_points} points")
    path = (1.0 if direction == "heating" else -1.0) * t[row_start:row_end + 1]
    if path[-1] - path[0] < thr:
        raise DMAError(f"{label} does not move at least {thr:g} °C in the {direction} direction")
    retreat = np.maximum.accumulate(path) - path
    if retreat.max() >= thr:
        row = row_start + int(np.argmax(retreat >= thr))
        raise DMAError(f"{label} reverses by at least {thr:g} °C at row {row}; split it into separate windows")
    return row_start, row_end + 1


def window_from_temperature(trace, segment, t_low, t_high, *, label="Window"):
    """Rows of one segment whose temperature lies in [t_low, t_high] (contiguous run)."""
    lo, hi = sorted((_number(t_low, f"{label} lower T"), _number(t_high, f"{label} upper T")))
    t = np.asarray(trace["temperature_c"], float)
    a, b = segment["row_start"], segment["row_end"]
    inside = [i for i in range(a, b + 1) if lo <= t[i] <= hi]
    if len(inside) < MIN_WINDOW_POINTS:
        raise DMAError(f"{label} {lo:g}–{hi:g} °C contains fewer than {MIN_WINDOW_POINTS} rows of the segment")
    start, end = inside[0], inside[-1]
    if end - start + 1 != len(inside):
        raise DMAError(f"{label} {lo:g}–{hi:g} °C is not one contiguous run of rows in this segment")
    return {"row_start": start, "row_end": end, "direction": segment["direction"],
            "t_low_c": lo, "t_high_c": hi, "label": label,
            "row_id_start": trace["row_ids"][start], "row_id_end": trace["row_ids"][end]}


def _slice(trace, window, thr):
    return check_window(trace["temperature_c"], window["row_start"], window["row_end"], window["direction"], thr,
                        label=window.get("label", "Window"))


# --------------------------------------------------------------------------- peaks

def tan_delta_peak_candidates(trace, segment, *, min_prominence_fraction=CANDIDATE_MIN_PROMINENCE):
    """Observed local maxima of tan δ in one segment. Proposal only; the user selects."""
    t, _, _, tan = _arrays(trace)
    a, b = segment["row_start"], segment["row_end"] + 1
    y = tan[a:b]
    if len(y) < 3:
        return []
    span = float(y.max() - y.min())
    if span <= 0:
        return []
    idx, _ = find_peaks(y, prominence=min_prominence_fraction * span)
    if not len(idx):
        return []
    prom, left, right = peak_prominences(y, idx)
    _, _, half_l, half_r = peak_widths(y, idx, rel_height=0.5, prominence_data=(prom, left, right))
    ts = t[a:b]
    out = []
    for k, (i, p, lb, rb, hl, hr) in enumerate(zip(idx, prom, left, right, half_l, half_r), 1):
        i = int(i)
        # Suggested window: twice the half-prominence width on each side, kept within the peak's bases.
        lo_i = max(int(lb), int(np.floor(i - 2 * (i - hl))))
        hi_i = min(int(rb), int(np.ceil(i + 2 * (hr - i))))
        out.append({"candidate": k, "row_index": a + i, "row_id": trace["row_ids"][a + i],
                    "temperature_c": float(t[a + i]), "tan_delta": float(y[i]), "prominence": float(p),
                    "suggested_window_c": sorted([float(ts[lo_i]), float(ts[hi_i])])})
    out.sort(key=lambda c: c["temperature_c"])
    return out


def _peak(trace, window, thr, values, definition_id, quantity, unit):
    try:
        a, stop = _slice(trace, window, thr)
    except DMAError as exc:
        return _invalid(definition_id, str(exc), quantity=quantity, window=window)
    t = np.asarray(trace["temperature_c"], float)[a:stop]
    y = np.asarray(values, float)[a:stop]
    i = int(np.argmax(y))
    unique = bool(np.count_nonzero(y == y[i]) == 1)
    interior = 0 < i < len(y) - 1
    base = {"definition_id": definition_id, "quantity": quantity, "window": window,
            "is_unique": unique, "is_interior": bool(interior), "unit": "°C"}
    if not unique:
        return {**base, "valid": False, "value": None, "reason": "Tied maximum: no unique observed peak in the window"}
    if not interior:
        edge = trace["row_ids"][a + i]
        return {**base, "valid": False, "value": None,
                "reason": f"Maximum at the window edge ({edge}); widen the window to include both flanks"}
    return {**base, "valid": True, "reason": None, "value": float(t[i]), "peak_value": float(y[i]),
            "peak_unit": unit, "row_index": a + i, "row_id": trace["row_ids"][a + i]}


def tan_delta_peak(trace, window, reversal_threshold_c):
    return _peak(trace, window, reversal_threshold_c, trace["tan_delta"], "dma_tan_delta_peak_v1",
                 "tan_delta_peak_temperature", "")


def loss_modulus_peak(trace, window, reversal_threshold_c):
    return _peak(trace, window, reversal_threshold_c, trace["loss_pa"], "dma_loss_modulus_peak_v1",
                 "loss_modulus_peak_temperature", "Pa")


def tan_delta_peak_shape(trace, window, peak, *, baseline="zero"):
    """Height and FWHM of the selected tan δ peak (Library ANA-PEAK-AREA-01)."""
    did = "dma_tan_delta_peak_shape_v1"
    if not peak.get("valid"):
        return _invalid(did, "No valid tan δ peak selected", quantity="tan_delta_fwhm")
    if baseline not in ("zero", "linear"):
        raise DMAError("Peak-shape baseline must be 'zero' or 'linear'")
    a, b = window["row_start"], window["row_end"] + 1
    x = trace["temperature_c"][a:b]
    y = trace["tan_delta"][a:b]
    ids = trace["row_ids"][a:b]
    spec = {"kind": "zero"} if baseline == "zero" else {"kind": "anchors", "row_ids": [ids[0], ids[-1]]}
    try:
        m = measure_window(x, y, ids, baseline=spec, polarity="positive", mode="peak", peak_row_id=peak["row_id"])
    except ValueError as exc:
        return _invalid(did, f"Peak shape not measurable: {exc}", quantity="tan_delta_fwhm", baseline=baseline)
    p = m["peak"]
    valid = p["fwhm"] is not None
    return {"definition_id": did, "quantity": "tan_delta_fwhm", "valid": valid,
            "reason": None if valid else "Window lacks a half-height crossing on one side; widen it",
            "value": p["fwhm"], "unit": "°C", "height": p["signed_height"], "baseline": baseline,
            "left_half_c": p["left_half_x"], "right_half_c": p["right_half_x"], "warnings": m["warnings"]}


# --------------------------------------------------------------------------- onset

def storage_modulus_onset(trace, glassy, transition, reversal_threshold_c):
    did = "storage_modulus_tangent_intersection_v1"
    caveat = ("Depends on the selected windows, frequency, heating rate and thermal lag; an operational DMA onset "
              "candidate, not a validated Tg.")
    lines, out = {}, {"definition_id": did, "quantity": "storage_modulus_onset", "unit": "°C", "caveat": caveat,
                      "basis": "log10(E′ / Pa) versus temperature (°C)"}
    spans = {}
    for name, w in (("glassy", glassy), ("transition", transition)):
        try:
            a, stop = _slice(trace, w, reversal_threshold_c)
        except DMAError as exc:
            return {**out, **_invalid(did, str(exc))}
        spans[name] = (a, stop - 1)
        x = np.asarray(trace["temperature_c"][a:stop], float)
        y = np.log10(np.asarray(trace["storage_pa"][a:stop], float))
        fit = fit_xy(x.tolist(), y.tolist())
        prm = fit["parameters"]
        lines[name] = (prm["slope"], prm["intercept"], float(x.min()), float(x.max()), float(x.mean()))
        out[name] = {"window": w, "n_points": int(stop - a), "slope_log10_per_c": prm["slope"],
                     "intercept_log10": prm["intercept"], "slope_se": prm["slope_se"],
                     "r_squared": fit["statistics"]["r_squared"], "warnings": fit["warnings"]}
    (g0, g1), (t0, t1) = spans["glassy"], spans["transition"]
    if not (g1 < t0 or t1 < g0):
        return {**out, **_invalid(did, "Glassy and transition windows must not overlap")}
    (m1, b1, lo1, _, c1), (m2, b2, _, hi2, c2) = lines["glassy"], lines["transition"]
    if c1 >= c2:
        reason = "Glassy window must lie at lower temperature than the transition window"
    elif not m2 < 0:
        reason = "Transition tangent does not decrease with temperature (E′ must fall through the transition)"
    elif not m2 < m1:
        reason = "Transition tangent is not steeper (more negative) than the glassy baseline"
    else:
        tx = (b2 - b1) / (m1 - m2)
        if lo1 <= tx <= hi2:
            return {**out, "valid": True, "reason": None, "value": float(tx)}
        reason = (f"Tangents intersect outside the selected windows' temperature range [{lo1:g}, {hi2:g}] °C; "
                  "no onset reported")
    return {**out, **_invalid(did, reason)}


# --------------------------------------------------------------------------- moduli and network

def modulus_at_temperature(trace, window, temperature_c, reversal_threshold_c, *, quantity):
    did = "dma_modulus_at_temperature_v1"
    try:
        a, stop = _slice(trace, window, reversal_threshold_c)
        target = _number(temperature_c, "Temperature")
    except DMAError as exc:
        return _invalid(did, str(exc), quantity=quantity, unit="Pa")
    t = np.asarray(trace["temperature_c"][a:stop], float)
    e = np.asarray(trace["storage_pa"][a:stop], float)
    order = np.argsort(t, kind="stable")
    ts, es = t[order], e[order]
    if np.any(np.diff(ts) <= 0):
        return _invalid(did, "Window temperatures repeat; choose a strictly monotonic window", quantity=quantity,
                        unit="Pa")
    if not ts[0] <= target <= ts[-1]:
        return _invalid(did, f"{target:g} °C lies outside the window ({ts[0]:g}–{ts[-1]:g} °C)",
                        quantity=quantity, unit="Pa")
    j = int(np.searchsorted(ts, target))
    ids = np.asarray(trace["row_ids"][a:stop])[order]
    if ts[j] == target:
        value, rows = float(es[j]), [str(ids[j])]
    else:
        f = (target - ts[j - 1]) / (ts[j] - ts[j - 1])
        value, rows = float(es[j - 1] + f * (es[j] - es[j - 1])), [str(ids[j - 1]), str(ids[j])]
    return {"definition_id": did, "quantity": quantity, "valid": True, "reason": None, "value": value,
            "unit": "Pa", "temperature_c": target, "source_rows": rows, "window": window}


def modulus_window_mean(trace, window, reversal_threshold_c, *, quantity):
    did = "dma_modulus_window_mean_v1"
    try:
        a, stop = _slice(trace, window, reversal_threshold_c)
    except DMAError as exc:
        return _invalid(did, str(exc), quantity=quantity, unit="Pa")
    t = np.asarray(trace["temperature_c"][a:stop], float)
    e = np.asarray(trace["storage_pa"][a:stop], float)
    fit = fit_xy(t.tolist(), e.tolist())
    mean = float(e.mean())
    span = float(t.max() - t.min())
    rel_change = float(fit["parameters"]["slope"] * span / mean)
    warnings = list(fit["warnings"])
    if abs(rel_change) > PLATEAU_FLATNESS_LIMIT:
        warnings.append(f"E′ changes by {rel_change:+.0%} across the window: not a flat plateau "
                        "(for a vitrimer, bond exchange may already relax the network).")
    return {"definition_id": did, "quantity": quantity, "valid": True, "reason": None, "value": mean, "unit": "Pa",
            "sd": float(e.std(ddof=1)), "n": int(len(e)), "temperature_c": float(t.mean()),
            "slope_pa_per_c": fit["parameters"]["slope"], "relative_change": rel_change,
            "window": window, "warnings": warnings}


def crosslink_density(modulus_result, *, density_g_cm3=None):
    """Tensile E′ → ν = E′/(3RT); Mc = ρ/ν when density is given."""
    did = "rubber_elasticity_affine_v1"
    if not modulus_result.get("valid"):
        return _invalid(did, "No valid rubbery E′", quantity="crosslink_density", unit="mol/m³")
    e = float(modulus_result["value"])
    tk = float(modulus_result["temperature_c"]) + KELVIN_OFFSET
    if tk <= 0:
        return _invalid(did, "Absolute temperature must be positive", quantity="crosslink_density", unit="mol/m³")
    nu = e / (3.0 * GAS_CONSTANT * tk)
    out = {"definition_id": did, "quantity": "crosslink_density", "valid": True, "reason": None, "value": nu,
           "unit": "mol/m³", "temperature_k": tk, "modulus_pa": e,
           "assumptions": "Tensile E′, affine incompressible network at equilibrium (E = 3νRT).",
           "warnings": list(modulus_result.get("warnings", []))}
    if density_g_cm3 is not None:
        rho = _positive(density_g_cm3, "Density (g/cm³)")
        out["density_g_cm3"] = rho
        out["mc_g_mol"] = rho * 1e6 / nu
    return out


def heating_rate(trace, window, reversal_threshold_c):
    if trace.get("time_s") is None:
        return None
    a, stop = _slice(trace, window, reversal_threshold_c)
    fit = fit_xy(trace["time_s"][a:stop], trace["temperature_c"][a:stop])
    return {"quantity": "heating_rate", "value": fit["parameters"]["slope"] * 60.0, "unit": "°C/min",
            "r_squared": fit["statistics"]["r_squared"]}


def replicate_summary(values):
    """values: [(sample_id, result_dict)] chosen by the user. Invalid results are listed, not used."""
    did = "dma_replicate_summary_v1"
    used = [(sid, float(r["value"])) for sid, r in values if r and r.get("valid") and r.get("value") is not None]
    skipped = [sid for sid, r in values if not (r and r.get("valid") and r.get("value") is not None)]
    if not used:
        return _invalid(did, "No valid values among the chosen samples", n=0, samples=[], skipped=skipped)
    x = np.asarray([v for _, v in used])
    sd = float(x.std(ddof=1)) if len(x) > 1 else None
    return {"definition_id": did, "valid": True, "reason": None, "value": float(x.mean()), "mean": float(x.mean()),
            "sd": sd, "n": int(len(x)), "samples": [s for s, _ in used], "skipped": skipped,
            "warnings": [] if len(x) > 1 else ["n = 1: no SD"]}


# --------------------------------------------------------------------------- recipe

def _modulus(trace, segment, spec, thr, quantity):
    if not spec:
        return None
    if spec.get("mode") == "point":
        lo, hi = segment["temperature_min_c"], segment["temperature_max_c"]
        w = window_from_temperature(trace, segment, lo, hi, label=quantity)
        return modulus_at_temperature(trace, w, spec["temperature_c"], thr, quantity=quantity)
    if spec.get("mode") == "window":
        w = window_from_temperature(trace, segment, spec["t_low"], spec["t_high"], label=quantity)
        return modulus_window_mean(trace, w, thr, quantity=quantity)
    raise DMAError(f"{quantity}: mode must be 'point' or 'window'")


def default_recipe():
    return {"segment": 0, "reversal_threshold_c": 2.0, "peaks": [], "loss_peaks": [], "onset": None,
            "glassy_modulus": None, "rubbery_modulus": None, "density_g_cm3": None, "peak_shape_baseline": "zero"}


def analyze(trace, recipe):
    """Run every confirmed item of a recipe on one trace. Items are independent:
    one invalid item never prevents another from being reported."""
    r = {**default_recipe(), **(recipe or {})}
    thr = _positive(r["reversal_threshold_c"], "Reversal threshold (°C)")
    segments = propose_segments(trace["temperature_c"], reversal_threshold_c=thr)
    if not isinstance(r["segment"], int) or not 0 <= r["segment"] < len(segments):
        raise DMAError(f"Segment {r['segment']} does not exist ({len(segments)} proposed)")
    seg = segments[r["segment"]]
    if seg["direction"] not in ("heating", "cooling"):
        raise DMAError("The selected segment has no heating/cooling direction")
    items, errors = [], []

    def guarded(fn):
        try:
            res = fn()
            if res is not None:
                items.append(res)
            return res
        except DMAError as exc:
            errors.append(str(exc))
            return None

    for p in r["peaks"]:
        def run_peak(p=p):
            w = window_from_temperature(trace, seg, p["t_low"], p["t_high"], label=p.get("label", "Tα"))
            res = tan_delta_peak(trace, w, thr)
            res["label"] = p.get("label", "Tα")
            if res["valid"]:
                shape = tan_delta_peak_shape(trace, w, res, baseline=r["peak_shape_baseline"])
                shape["label"] = f"FWHM {res['label']}"
                res["shape"] = shape
            return res
        guarded(run_peak)
    for p in r["loss_peaks"]:
        def run_loss(p=p):
            w = window_from_temperature(trace, seg, p["t_low"], p["t_high"], label=p.get("label", "E″ peak"))
            res = loss_modulus_peak(trace, w, thr)
            res["label"] = p.get("label", "E″ peak")
            return res
        guarded(run_loss)
    if r["onset"]:
        def run_onset():
            g = window_from_temperature(trace, seg, *r["onset"]["glassy"], label="Glassy tangent")
            tr = window_from_temperature(trace, seg, *r["onset"]["transition"], label="Transition tangent")
            res = storage_modulus_onset(trace, g, tr, thr)
            res["label"] = "E′ onset"
            return res
        guarded(run_onset)
    glassy = guarded(lambda: _modulus(trace, seg, r["glassy_modulus"], thr, "glassy_modulus"))
    if glassy is not None:
        glassy["label"] = "E′ glassy"
    rubbery = guarded(lambda: _modulus(trace, seg, r["rubbery_modulus"], thr, "rubbery_modulus"))
    if rubbery is not None:
        rubbery["label"] = "E′ rubbery"
        net = guarded(lambda: crosslink_density(rubbery, density_g_cm3=r["density_g_cm3"]))
        if net is not None:
            net["label"] = "ν"
    rate = None
    try:
        rate = heating_rate(trace, {**window_from_temperature(trace, seg, seg["temperature_min_c"],
                                                              seg["temperature_max_c"], label="Segment"),
                                    "label": "Segment"}, thr)
    except DMAError:
        rate = None
    return {"schema": "vitrifit-dma-analysis-1", "engine_version": ENGINE_VERSION,
            "sample_id": trace["sample_id"], "label": trace["label"], "data_sha256": trace["data_sha256"],
            "recipe": r, "segment": seg, "segments": segments, "heating_rate": rate,
            "items": items, "errors": errors,
            "definitions": {i["definition_id"]: DEFINITIONS[i["definition_id"]] for i in items},
            "warnings": list(trace.get("warnings", []))}


def summary_rows(analysis):
    """Flat rows for result tables and CSV export (SI units kept in the unit column)."""
    rows = []
    for it in analysis["items"]:
        rows.append({"sample_id": analysis["sample_id"], "label": it.get("label", it.get("quantity")),
                     "quantity": it.get("quantity"), "value": it.get("value"), "unit": it.get("unit"),
                     "valid": it["valid"], "reason": it.get("reason"), "definition_id": it["definition_id"]})
        shape = it.get("shape")
        if shape:
            rows.append({"sample_id": analysis["sample_id"], "label": shape["label"], "quantity": shape["quantity"],
                         "value": shape.get("value"), "unit": shape.get("unit", "°C"), "valid": shape["valid"],
                         "reason": shape.get("reason"), "definition_id": shape["definition_id"]})
        if it.get("quantity") == "crosslink_density" and it.get("mc_g_mol") is not None:
            rows.append({"sample_id": analysis["sample_id"], "label": "Mc", "quantity": "mc", "value": it["mc_g_mol"],
                         "unit": "g/mol", "valid": True, "reason": None, "definition_id": it["definition_id"]})
    return rows
