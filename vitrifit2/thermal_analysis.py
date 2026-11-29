"""Conservative DMA temperature-ramp and DSC transition screening.

Outputs are descriptive measurements, not unqualified Tg assignments.
No baseline subtraction, heat-flow normalization or onset extrapolation is
performed without explicit instrument and method metadata.
"""
from __future__ import annotations

import numpy as np


def _arrays(x, *ys):
    values = [np.asarray(v, dtype=float) for v in (x, *ys)]
    if (any(v.ndim != 1 or len(v) < 4 for v in values)
            or any(v.shape != values[0].shape for v in values)
            or any(not np.all(np.isfinite(v)) for v in values)):
        raise ValueError("At least four paired finite observations required")
    if np.any(np.diff(values[0]) <= 0):
        raise ValueError("Temperature must be strictly increasing; sort or split cycles first")
    return values


def analyze_dma_ramp(temperature_c, storage_modulus, loss_modulus, *,
                     modulus_unit="Pa", tan_delta=None):
    """Return measured E', E'', tan delta and observed tan-delta peak."""
    scales = {"Pa": 1.0, "kPa": 1e3, "MPa": 1e6, "GPa": 1e9}
    if modulus_unit not in scales:
        raise ValueError("DMA modulus unit must be Pa, kPa, MPa or GPa")
    t, ep, epp = _arrays(temperature_c, storage_modulus, loss_modulus)
    ep, epp = ep * scales[modulus_unit], epp * scales[modulus_unit]
    if np.any(ep <= 0) or np.any(epp < 0) or not np.all(np.isfinite(ep + epp)):
        raise ValueError("DMA moduli must be finite with E'>0 and E''>=0")
    measured = epp / ep
    if not np.all(np.isfinite(measured)):
        raise ValueError("DMA tan delta overflow; inspect modulus magnitudes")
    if tan_delta is not None:
        provided = np.asarray(tan_delta, dtype=float)
        if provided.shape != t.shape or not np.all(np.isfinite(provided)):
            raise ValueError("Invalid supplied tan delta")
        discrepancy = float(np.max(np.abs(provided - measured)))
        if not np.isfinite(discrepancy):
            raise ValueError("DMA supplied tan delta discrepancy overflow")
    else:
        discrepancy = None
    # Report only interior peaks; an endpoint maximum is not evidence of
    # a captured transition in the observed temperature window.
    peak_idx = int(np.argmax(measured))
    # A flat maximum or a tied peak cannot define a unique observed alpha peak.
    unique_maximum = np.count_nonzero(measured == measured[peak_idx]) == 1
    peak = (float(t[peak_idx]) if unique_maximum
            and 0 < peak_idx < len(t)-1 else None)
    return {"temperature_c": t.tolist(), "storage_modulus_pa": ep.tolist(),
            "loss_modulus_pa": epp.tolist(), "tan_delta": measured.tolist(),
            "tan_delta_peak_temperature_c": peak,
            "tan_delta_peak_is_interior": peak is not None,
            "provided_tan_delta_max_absolute_difference": discrepancy,
            "warning": ("Tan-delta peak is an observed DMA alpha-relaxation candidate, "
                        "not a DSC Tg onset; frequency and heating rate matter. "
                        "No extrapolated onset is inferred.")}


def analyze_dsc_trace(temperature_c, heat_flow, *,
                      heat_flow_unit="mW", heating_rate_c_min=None):
    """Inspect a monotonic DSC segment without inventing Tg or enthalpy."""
    if heat_flow_unit not in {"mW", "W", "W/g", "mW/mg"}:
        raise ValueError("Explicit supported heat-flow unit required")
    t, q = _arrays(temperature_c, heat_flow)
    if heating_rate_c_min is not None and (
            not isinstance(heating_rate_c_min, (int, float))
            or isinstance(heating_rate_c_min, bool)
            or not np.isfinite(heating_rate_c_min) or heating_rate_c_min <= 0):
        raise ValueError("Heating rate must be positive")
    slope = np.gradient(q, t)
    if not np.all(np.isfinite(slope)):
        raise ValueError("DSC heat-flow slope overflow; check units and temperature spacing")
    return {"temperature_c": t.tolist(), "heat_flow": q.tolist(),
            "heat_flow_unit": heat_flow_unit,
            "heating_rate_c_min": heating_rate_c_min,
            "max_abs_heat_flow_slope_temperature_c":
                float(t[int(np.argmax(np.abs(slope)))]),
            "t_g_onset_c": None, "enthalpy_j_g": None,
            "warning": ("Maximum heat-flow slope is not a validated Tg onset. "
                        "Tg and enthalpy require baseline selection, heat-flow sign "
                        "convention, sample mass and validated transition windows. "
                        "No thermal transition is automatically assigned.")}


# ---------------------------------------------------------------------------
# Thermal workspace (additive, versioned).  Everything above this line is the
# original ``thermal_csv_v1`` implementation and is intentionally unchanged.
# Row indices are zero-based positions among the CSV *data* rows and are
# always carried alongside values so every reported number can be traced back
# to the original file.
# ---------------------------------------------------------------------------
SEGMENTER_VERSION = "turning_point_hysteresis_v1"
WORKSPACE_ALGORITHM = "thermal_workspace_v1"
ONSET_METHOD = "storage_modulus_tangent_intersection_v1"
MIN_WINDOW_POINTS = 4
MIDPOINT_METHOD = "dsc_midpoint_half_step_height_v1"
_DIRECTIONS = ("heating", "cooling")
_MODULUS_SCALES = {"Pa": 1.0, "kPa": 1e3, "MPa": 1e6, "GPa": 1e9}


def _threshold(value) -> float:
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not np.isfinite(value) or value <= 0):
        raise ValueError("Reversal threshold (°C) must be a positive finite number")
    return float(value)


def _row_int(value, name) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer row index")
    return value


def propose_segments(temperature_c, *, reversal_threshold_c):
    """Propose heating/cooling segments from the temperature column only.

    A reversal is declared when temperature retreats from the running extreme
    by at least ``reversal_threshold_c``.  The turning point belongs to the
    segment it ends.  Leading points before any movement of at least the
    threshold belong to the first segment, whose direction stays
    ``undetermined`` if the trace never moves that far.  This is a proposal:
    an analysis is only ever made on windows the user confirms.
    """
    thr = _threshold(reversal_threshold_c)
    t = np.asarray(temperature_c, dtype=float)
    if t.ndim != 1 or len(t) < 2 or not np.all(np.isfinite(t)):
        raise ValueError("At least two finite temperature observations required")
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
        out.append({"segment_index": k, "direction": d, "row_start": a, "row_end": b,
                    "n_points": b - a + 1,
                    "temperature_start_c": float(t[a]), "temperature_end_c": float(t[b]),
                    "temperature_min_c": float(part.min()),
                    "temperature_max_c": float(part.max())})
    return out


def _window_slice(t, row_start, row_end, direction, thr, *, min_points=MIN_WINDOW_POINTS,
                  label="Window"):
    """Validate a user-selected window and return the (start, stop) slice."""
    a, b = _row_int(row_start, "row_start"), _row_int(row_end, "row_end")
    if direction not in _DIRECTIONS:
        raise ValueError("Window direction must be 'heating' or 'cooling'")
    if not (0 <= a < b < len(t)):
        raise ValueError(f"{label} rows must satisfy 0 <= start < end < {len(t)}")
    if b - a + 1 < min_points:
        raise ValueError(f"{label} needs at least {min_points} points")
    part = t[a:b + 1]
    sign = 1.0 if direction == "heating" else -1.0
    path = sign * part
    if path[-1] - path[0] < thr:
        raise ValueError(f"{label} does not move at least {thr:g} °C in the {direction} direction")
    retreat = np.maximum.accumulate(path) - path
    if retreat.max() >= thr:
        row = a + int(np.argmax(retreat >= thr))
        raise ValueError(f"{label} reverses by at least {thr:g} °C at row {row}; split cycles into separate windows")
    return a, b + 1


def _fit_line(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    xm = x.mean()
    sxx = float(np.sum((x - xm) ** 2))
    if sxx <= 0:
        raise ValueError("Baseline/tangent window has no temperature spread")
    slope = float(np.sum((x - xm) * (y - y.mean())) / sxx)
    intercept = float(y.mean() - slope * xm)
    resid = y - (intercept + slope * x)
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    r2 = None if ss_tot == 0 else float(1.0 - np.sum(resid ** 2) / ss_tot)
    return slope, intercept, r2


def _peak(t, y, rows, lines):
    idx = int(np.argmax(y))
    unique = bool(np.count_nonzero(y == y[idx]) == 1)
    interior = 0 < idx < len(y) - 1
    ok = unique and interior
    return {"temperature_c": float(t[idx]) if ok else None,
            "value": float(y[idx]) if ok else None,
            "row_index": int(rows[idx]) if ok else None,
            "csv_line": int(lines[idx]) if ok else None,
            "is_interior": bool(interior), "is_unique": unique}


def _onset(t, ep, rows, onset_windows, a, thr):
    """Tangent intersection of two user-selected lines in log10(E') vs T."""
    if (not isinstance(onset_windows, dict)
            or set(onset_windows) != {"glassy", "transition"}):
        raise ValueError("Onset needs explicit 'glassy' and 'transition' row windows")
    fits = {}
    spans = {}
    for name in ("glassy", "transition"):
        w = onset_windows[name]
        if not isinstance(w, dict) or set(w) != {"row_start", "row_end"}:
            raise ValueError(f"Onset {name} window needs row_start and row_end")
        s, e = _row_int(w["row_start"], "row_start"), _row_int(w["row_end"], "row_end")
        lo, hi = a + int(np.searchsorted(rows, s)), a + int(np.searchsorted(rows, e, side="right"))
        if not (rows[0] <= s < e <= rows[-1]):
            raise ValueError(f"Onset {name} window must lie inside the analysis window")
        if hi - lo < MIN_WINDOW_POINTS:
            raise ValueError(f"Onset {name} window needs at least {MIN_WINDOW_POINTS} points")
        spans[name] = (s, e)
        fits[name] = (lo - a, hi - a)
    (gs, ge), (ts_, te) = spans["glassy"], spans["transition"]
    if not (ge < ts_ or te < gs):
        raise ValueError("Onset windows must not overlap")
    out = {"method": ONSET_METHOD, "basis": "log10(E' / Pa) versus temperature (°C)",
           "onset_temperature_c": None, "valid": False, "reason": None}
    lines = {}
    for name, (lo, hi) in fits.items():
        x, y = t[lo:hi], np.log10(ep[lo:hi])
        slope, intercept, r2 = _fit_line(x, y)
        lines[name] = (slope, intercept, float(x.min()), float(x.max()), float(x.mean()))
        out[name] = {"row_start": spans[name][0], "row_end": spans[name][1], "n_points": hi - lo,
                     "slope_log10_per_c": slope, "intercept_log10": intercept, "r_squared": r2}
    (m1, b1, lo1, hi1, c1), (m2, b2, lo2, hi2, c2) = lines["glassy"], lines["transition"]
    if c1 >= c2:
        out["reason"] = "Glassy window must lie at lower temperature than the transition window"
    elif not m2 < 0:
        out["reason"] = "Transition tangent does not decrease with temperature (E' must fall through the transition)"
    elif not m2 < m1:
        out["reason"] = "Transition tangent is not steeper (more negative) than the glassy baseline"
    else:
        tx = (b2 - b1) / (m1 - m2)
        if lo1 <= tx <= hi2:
            out.update(onset_temperature_c=float(tx), valid=True)
        else:
            out["reason"] = ("Tangents intersect outside the selected windows' temperature range "
                             f"[{lo1:g}, {hi2:g}] °C; no onset reported")
    out["caveat"] = ("Depends on the selected windows, frequency, heating rate and thermal lag; "
                     "an operational DMA onset candidate, not a validated Tg.")
    return out


def analyze_dma_window(temperature_c, storage_modulus, loss_modulus, *, modulus_unit,
                       row_start, row_end, direction, reversal_threshold_c,
                       csv_lines=None, onset_windows=None):
    """Analyze one user-selected heating or cooling window of a DMA trace.

    Reports measured E', E'', tan delta = E''/E' and *observed* interior peaks
    of tan delta and E''.  The optional E' onset is computed only from two
    explicit user windows and carries its own validity flag and caveat.
    """
    if modulus_unit not in _MODULUS_SCALES:
        raise ValueError("DMA modulus unit must be Pa, kPa, MPa or GPa")
    thr = _threshold(reversal_threshold_c)
    t, ep, epp = (np.asarray(v, dtype=float) for v in (temperature_c, storage_modulus, loss_modulus))
    if t.ndim != 1 or t.shape != ep.shape or t.shape != epp.shape or not np.all(np.isfinite(t + ep + epp)):
        raise ValueError("Paired finite temperature, E' and E'' observations required")
    lines_all = np.arange(2, len(t) + 2) if csv_lines is None else np.asarray(csv_lines, dtype=int)
    if lines_all.shape != t.shape:
        raise ValueError("csv_lines must match the observations")
    a, stop = _window_slice(t, row_start, row_end, direction, thr)
    sc = _MODULUS_SCALES[modulus_unit]
    tw, epw, eppw = t[a:stop], ep[a:stop] * sc, epp[a:stop] * sc
    bad = (epw <= 0) | (eppw < 0) | ~np.isfinite(epw + eppw)
    if np.any(bad):
        k = int(np.argmax(bad))
        raise ValueError("DMA moduli must be finite with E'>0 and E''>=0 inside the window; "
                         f"first violation at row {a + k} (CSV line {int(lines_all[a + k])}), "
                         f"{int(bad.sum())} row(s) in the window. Narrow the window (no row is dropped or repaired)")
    tan = eppw / epw
    if not np.all(np.isfinite(tan)):
        raise ValueError("DMA tan delta overflow; inspect modulus magnitudes")
    rows = np.arange(a, stop)
    lines = lines_all[a:stop]
    result = {
        "schema": "thermal-dma-window-1",
        "window": {"row_start": int(row_start), "row_end": int(row_end), "direction": direction,
                   "n_points": int(stop - a), "csv_line_first": int(lines[0]), "csv_line_last": int(lines[-1])},
        "row_index": rows.tolist(), "csv_line": lines.tolist(),
        "temperature_c": tw.tolist(), "storage_modulus_pa": epw.tolist(),
        "loss_modulus_pa": eppw.tolist(), "tan_delta": tan.tolist(),
        "tan_delta_peak": _peak(tw, tan, rows, lines),
        "loss_modulus_peak": _peak(tw, eppw, rows, lines),
        "storage_modulus_onset": (None if onset_windows is None
                                  else _onset(tw, epw, rows, onset_windows, 0, thr)),
        "warning": ("Observed DMA alpha-relaxation candidates inside the selected window only; "
                    "frequency, heating/cooling rate and thermal lag are not corrected. "
                    "No Tg is assigned.")}
    return result


def _midpoint(t, q, rows, midpoint_windows, heat_flow_unit):
    """DSC glass-transition midpoint: temperature at which the measured curve reaches half the
    step between two linearly extrapolated user-selected baselines (half-step-height)."""
    if (not isinstance(midpoint_windows, dict)
            or set(midpoint_windows) != {"pre", "post"}):
        raise ValueError("Midpoint needs explicit 'pre' and 'post' baseline row windows")
    spans, idx = {}, {}
    for name in ("pre", "post"):
        w = midpoint_windows[name]
        if not isinstance(w, dict) or set(w) != {"row_start", "row_end"}:
            raise ValueError(f"Midpoint {name} window needs row_start and row_end")
        s, e = _row_int(w["row_start"], "row_start"), _row_int(w["row_end"], "row_end")
        if not (rows[0] <= s < e <= rows[-1]):
            raise ValueError(f"Midpoint {name} window must lie inside the analysis window")
        lo, hi = int(np.searchsorted(rows, s)), int(np.searchsorted(rows, e, side="right"))
        if hi - lo < MIN_WINDOW_POINTS:
            raise ValueError(f"Midpoint {name} window needs at least {MIN_WINDOW_POINTS} points")
        spans[name], idx[name] = (s, e), (lo, hi)
    if not spans["pre"][1] < spans["post"][0]:
        raise ValueError("The pre-transition baseline must end before the post-transition "
                         "baseline starts (in scan order); the windows must not overlap")
    out = {"method": MIDPOINT_METHOD, "valid": False, "midpoint_temperature_c": None,
           "step_height": None, "step_height_unit": heat_flow_unit, "reason": None,
           "definition": ("Temperature where the measured heat flow equals the mean of the two "
                          "linearly extrapolated baselines (half step height)")}
    fits = {}
    for name in ("pre", "post"):
        lo, hi = idx[name]
        x, y = t[lo:hi], q[lo:hi]
        slope, intercept, r2 = _fit_line(x, y)
        sigma = float(np.sqrt(np.sum((y - (intercept + slope * x)) ** 2) / (len(x) - 2)))
        fits[name] = (slope, intercept, sigma)
        out[name] = {"row_start": spans[name][0], "row_end": spans[name][1], "n_points": hi - lo,
                     "slope_per_c": slope, "intercept": intercept, "residual_sigma": sigma,
                     "r_squared": r2}
    (m1, b1, s1), (m2, b2, s2) = fits["pre"], fits["post"]
    lo_r, hi_r = idx["pre"][1] - 1, idx["post"][0]
    tr, qr = t[lo_r:hi_r + 1], q[lo_r:hi_r + 1]
    f = qr - 0.5 * ((m1 + m2) * tr + (b1 + b2))
    nz = np.flatnonzero(f != 0.0)
    crossings, flat = [], False
    for i, j in zip(nz[:-1], nz[1:]):
        if f[i] * f[j] < 0:
            if j == i + 1:
                crossings.append((int(i), 1, float(tr[i] + (tr[j] - tr[i]) * f[i] / (f[i] - f[j])), False))
            elif j == i + 2:
                crossings.append((int(i), 2, float(tr[i + 1]), True))   # a point sits exactly on the half-step line
            else:
                flat = True
    if flat:
        out["reason"] = "Heat flow sits exactly on the half-step line for several points; ambiguous"
    elif not crossings:
        out["reason"] = ("The measured curve never crosses the half-step-height line between the "
                         "two baselines; no midpoint reported")
    elif len(crossings) > 1:
        out["reason"] = (f"{len(crossings)} crossings of the half-step-height line between the "
                         "baselines (noise or more than one step); narrow the windows; no midpoint reported")
    else:
        k, span, tm, on_row = crossings[0]
        step = float((m2 - m1) * tm + (b2 - b1))
        if step == 0.0 or abs(step) <= 3.0 * max(s1, s2):
            out["reason"] = ("Step height is not above 3x the baseline residual scatter; "
                             "no resolvable step, no midpoint reported")
        else:
            out.update(valid=True, midpoint_temperature_c=tm, step_height=step,
                       crossing_between_rows=[int(rows[lo_r + k]), int(rows[lo_r + k + span])],
                       midpoint_on_observed_row=int(rows[lo_r + k + 1]) if on_row else None,
                       half_step_value=float(0.5 * ((m1 + m2) * tm + (b1 + b2))))
    out["caveat"] = ("Depends on the selected baseline windows, heating/cooling rate and thermal lag. "
                     "Follows the half-step-height midpoint concept of ASTM E1356 (preview text read); "
                     "its full procedure and calibration are not implemented and conformance to "
                     "ASTM E1356 or ISO 11357-2 is not claimed.")
    return out


def analyze_dsc_window(temperature_c, heat_flow, *, heat_flow_unit, row_start, row_end,
                       direction, reversal_threshold_c, scan_rate_c_min=None, csv_lines=None,
                       midpoint_windows=None):
    """Inspect one DSC window. Tg midpoint only from explicit user baselines; no enthalpy."""
    if heat_flow_unit not in {"mW", "W", "W/g", "mW/mg"}:
        raise ValueError("Explicit supported heat-flow unit required")
    if scan_rate_c_min is not None and (
            isinstance(scan_rate_c_min, bool) or not isinstance(scan_rate_c_min, (int, float))
            or not np.isfinite(scan_rate_c_min) or scan_rate_c_min <= 0):
        raise ValueError("Scan rate must be positive")
    thr = _threshold(reversal_threshold_c)
    t, q = np.asarray(temperature_c, dtype=float), np.asarray(heat_flow, dtype=float)
    if t.ndim != 1 or t.shape != q.shape or not np.all(np.isfinite(t + q)):
        raise ValueError("Paired finite temperature and heat-flow observations required")
    lines_all = np.arange(2, len(t) + 2) if csv_lines is None else np.asarray(csv_lines, dtype=int)
    a, stop = _window_slice(t, row_start, row_end, direction, thr)
    tw, qw = t[a:stop], q[a:stop]
    step = np.diff(tw) * (1.0 if direction == "heating" else -1.0)
    if np.any(step <= 0):
        row = row_start + 1 + int(np.argmax(step <= 0))
        raise ValueError(
            f"DSC windows need temperature strictly advancing in the {direction} direction; "
            f"repeat or reversal at row {row}. Narrow the window (no smoothing or row removal is applied)")
    slope = np.gradient(qw, tw)
    if not np.all(np.isfinite(slope)):
        raise ValueError("DSC heat-flow slope overflow; check units and temperature spacing")
    rows = np.arange(a, stop)
    k = int(np.argmax(np.abs(slope)))
    result = {"schema": "thermal-dsc-window-1",
            "window": {"row_start": int(row_start), "row_end": int(row_end), "direction": direction,
                       "n_points": int(stop - a), "csv_line_first": int(lines_all[a]),
                       "csv_line_last": int(lines_all[stop - 1])},
            "row_index": rows.tolist(), "csv_line": lines_all[a:stop].tolist(),
            "temperature_c": tw.tolist(), "heat_flow": qw.tolist(), "heat_flow_unit": heat_flow_unit,
            "scan_rate_c_min": scan_rate_c_min,
            "max_abs_heat_flow_slope": {"temperature_c": float(tw[k]), "row_index": int(rows[k])},
            "t_g_onset_c": None, "enthalpy_j_g": None,
            "heat_flow_sign_convention": "unknown",
            "warning": ("Maximum heat-flow slope is not a validated Tg onset. Tg and enthalpy "
                        "need an explicit baseline, sign convention, sample mass and validated "
                        "transition window; none is assigned automatically.")}
    if midpoint_windows is not None:
        result["schema"] = "thermal-dsc-window-2"
        result["dsc_midpoint"] = _midpoint(tw, qw, rows, midpoint_windows, heat_flow_unit)
        result["warning"] = ("Maximum heat-flow slope is not a validated Tg onset. The midpoint above "
                             "comes only from the two baseline windows you selected; enthalpy and "
                             "onset are not computed and the heat-flow sign convention is unknown.")
    return result
