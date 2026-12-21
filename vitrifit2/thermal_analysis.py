"""Conservative DMA temperature-ramp and DSC transition screening.

Outputs are descriptive measurements, not unqualified Tg assignments.
No baseline subtraction, heat-flow normalization or onset extrapolation is
performed without explicit instrument and method metadata.
"""
from __future__ import annotations

import numpy as np

# Segments, windows, the DSC midpoint and the line fit live in the pinned Library tool DSC-CORE-01.
# The DMA methods below share the same segment and window rules.
from .vendor.kpa_dsc import (  # noqa: F401
    MIDPOINT_METHOD, MIN_WINDOW_POINTS, SEGMENTER_VERSION, _fit_line, _midpoint, _row_int, _threshold,
    _window_slice, analyze_dsc_window, propose_segments,
)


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
                     modulus_unit, tan_delta=None):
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
                      heat_flow_unit, heating_rate_c_min=None):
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
WORKSPACE_ALGORITHM = "thermal_workspace_v1"
ONSET_METHOD = "storage_modulus_tangent_intersection_v1"
_MODULUS_SCALES = {"Pa": 1.0, "kPa": 1e3, "MPa": 1e6, "GPa": 1e9}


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
    if np.any(epw <= 0) or np.any(eppw < 0) or not np.all(np.isfinite(epw + eppw)):
        raise ValueError("DMA moduli must be finite with E'>0 and E''>=0 inside the window")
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
