"""CL-17: isolated FTIR band analysis (two-point linear baseline, signed area).

PROPOSAL / PROTOTYPE. Not wired into the API, UI, schema or M1. No standards,
instrument-calibration or chemical-assignment claim. Synthetic data only.

Definition (operational, from the independent CX-15 oracle ``c28e688``):

* The user gives an explicit axis unit (cm^-1), an explicit signal type
  (absorbance, transmittance_fraction or transmittance_percent), two anchor
  rows that bracket the whole band, and a band row range (>= 3 rows).
* Baseline: the straight line through the two anchor observations (exact).
* Corrected signal = sign * (signal - baseline), sign = +1 for absorbance
  (a peak) and -1 for transmittance (a dip). The two are different
  definitions: signal types are never converted into each other.
* The band extremum is the OBSERVED row with the largest corrected value. It
  must be unique (explicit relative tie tolerance, no default), interior to
  the band, and strictly positive. No interpolation, no smoothing.
* Signed area: trapezoid rule on the corrected values with ABSOLUTE axis
  widths, so ascending and descending files give the same area. Negative
  residuals are reported (``has_negative_residual``) and never clipped.

All arithmetic is exact (``fractions.Fraction`` from decimal text); floats are
refused as inputs so no hidden binary rounding enters the result.

Input bounds (CL-17B) are the same for every accepted numeric type (ASCII
decimal text, int, Decimal, Fraction): zero, or a magnitude in
[1e-30, 1e31) with a bounded number of significant digits. Every returned
``float`` is the finite, nonzero (for a nonzero exact value) binary64
projection of the exact value; if that is impossible the float is ``null``
and a warning names the field. Nothing is rounded to zero silently.
"""
from __future__ import annotations

import re
from decimal import Decimal
from fractions import Fraction

from .ftir_import_probe import MAX_RAW_BYTES, verify_ftir_probe

METHOD = "ftir_band_two_point_baseline_v1"
ALGORITHM_VERSION = "cl17-band-2"
AXIS_UNIT = "cm^-1"
_AXIS_ALIASES = {"cm^-1": AXIS_UNIT, "cm-1": AXIS_UNIT}  # "cm-1" is CL-15's spelling
SIGNAL_SIGN = {"absorbance": 1, "transmittance_fraction": -1, "transmittance_percent": -1}
_RANGE = {"transmittance_fraction": (0, 1), "transmittance_percent": (0, 100)}
MAX_POINTS = 200_000
MAX_TEXT = 64
MAX_EXPONENT = 30
MAX_DIGITS = 64          # significant decimal digits (Decimal / text)
MAX_RATIONAL_BITS = 512  # numerator / denominator size for int and Fraction
_LOW = Fraction(1, 10 ** MAX_EXPONENT)
_HIGH = Fraction(10 ** (MAX_EXPONENT + 1))
# ASCII digits only: ``\d`` would accept e.g. Arabic-Indic digits.
_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", re.ASCII)


class FtirBandError(ValueError):
    """Refusal with an explicit reason; no number is produced."""


def _bounded(q: Fraction, label: str) -> Fraction:
    """One magnitude bound for every input type: 0 or 1e-30 <= |q| < 1e31."""
    if q and not _LOW <= abs(q) < _HIGH:
        raise FtirBandError(f"{label}: magnitude out of range (allowed: 0 or 1e-{MAX_EXPONENT}"
                            f" <= |value| < 1e{MAX_EXPONENT + 1})")
    return q


def _exact(value, label: str) -> Fraction:
    """Exact rational from int / decimal text / Decimal / Fraction; never float."""
    if isinstance(value, bool) or isinstance(value, float):
        raise FtirBandError(f"{label}: floats and booleans are refused; pass decimal text")
    if isinstance(value, (int, Fraction)):
        q = Fraction(value)
        if (q.numerator.bit_length() > MAX_RATIONAL_BITS
                or q.denominator.bit_length() > MAX_RATIONAL_BITS):
            raise FtirBandError(f"{label}: magnitude out of range (number too large)")
        return _bounded(q, label)
    if isinstance(value, str):
        text = value.strip()
        if not text or len(text) > MAX_TEXT or not _NUMBER.fullmatch(text):
            raise FtirBandError(f"{label}: not a finite decimal number (ASCII digits only)")
        value = Decimal(text)
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise FtirBandError(f"{label}: non-finite value")
        if len(value.as_tuple().digits) > MAX_DIGITS:
            raise FtirBandError(f"{label}: more than {MAX_DIGITS} significant digits")
        if value and abs(value.adjusted()) > MAX_EXPONENT:
            raise FtirBandError(f"{label}: magnitude out of range (exponent beyond +/-{MAX_EXPONENT})")
        return _bounded(Fraction(value), label)
    raise FtirBandError(f"{label}: unsupported type {type(value).__name__}")


def _rows(window, size: int, minimum: int, label: str):
    if (not isinstance(window, (tuple, list)) or len(window) != 2
            or any(type(v) is not int for v in window)):
        raise FtirBandError(f"{label}: needs two integer row indices [first, last]")
    lo, hi = window
    if not 0 <= lo <= hi < size or hi - lo + 1 < minimum:
        raise FtirBandError(f"{label}: invalid row range (needs >= {minimum} rows inside 0..{size - 1})")
    return lo, hi


def _tolerance(value) -> Fraction:
    if value is None:
        raise FtirBandError("relative_tolerance is required (no default)")
    tol = _exact(value, "relative_tolerance")
    if not 0 <= tol < 1:
        raise FtirBandError("relative_tolerance must satisfy 0 <= tol < 1")
    return tol


def _fmt(q: Fraction, name: str, warnings: list) -> dict:
    """Exact string plus a faithful binary64 projection, or ``None`` + warning."""
    exact = f"{q.numerator}/{q.denominator}" if q.denominator != 1 else str(q.numerator)
    try:
        f = float(q)
    except OverflowError:
        f = None
    if f is not None and (f != f or f in (float("inf"), float("-inf")) or (q and f == 0.0)):
        f = None
    if f is None:
        warnings.append(f"{name}: exact value has no finite nonzero binary64 projection; "
                        "float is null, use the exact value")
    return {"exact": exact, "float": f}


def _labels(row_labels, n: int):
    """Physical line numbers: strictly increasing positive ints (JSON-safe)."""
    if isinstance(row_labels, (str, bytes)) or not hasattr(row_labels, "__len__"):
        raise FtirBandError("row_labels must be a sequence of physical line numbers")
    if len(row_labels) != n:
        raise FtirBandError("row_labels must match the number of points")
    labels = list(row_labels)
    if any(type(v) is not int or v < 1 for v in labels):
        raise FtirBandError("row_labels must be positive integer physical line numbers")
    if any(b <= a for a, b in zip(labels, labels[1:])):
        raise FtirBandError("row_labels must be strictly increasing (file order)")
    return labels


def analyze_band(axis, signal, *, anchors, band, signal_type: str, axis_unit: str,
                 relative_tolerance, row_labels=None) -> dict:
    """Return the band result or raise :class:`FtirBandError`.

    ``row_labels`` (optional, same length) are physical line numbers (strictly
    increasing positive ints) echoed for the peak and anchors; they never
    enter the math.
    """
    if not isinstance(axis_unit, str) or axis_unit not in _AXIS_ALIASES:
        raise FtirBandError("explicit wavenumber unit required: cm^-1 (no implicit um conversion)")
    if not isinstance(signal_type, str) or signal_type not in SIGNAL_SIGN:
        raise FtirBandError("explicit signal type required: absorbance, transmittance_fraction "
                            "or transmittance_percent")
    tol = _tolerance(relative_tolerance)
    if (isinstance(axis, (str, bytes)) or isinstance(signal, (str, bytes))
            or not hasattr(axis, "__len__") or not hasattr(signal, "__len__")):
        raise FtirBandError("axis and signal must be sequences")
    if len(axis) != len(signal) or len(axis) < 3:
        raise FtirBandError("axis and signal need the same length (>= 3)")
    if len(axis) > MAX_POINTS:
        raise FtirBandError(f"more than {MAX_POINTS} points")
    labels = None if row_labels is None else _labels(row_labels, len(axis))
    x = [_exact(v, f"axis[{i}]") for i, v in enumerate(axis)]
    y = [_exact(v, f"signal[{i}]") for i, v in enumerate(signal)]
    if any(v <= 0 for v in x):
        raise FtirBandError("wavenumbers must be positive")
    if signal_type in _RANGE:
        # Conservative: checked over the WHOLE supplied spectrum, not only the
        # anchor/band rows (documented; a scoped warning needs contract approval).
        lo, hi = _RANGE[signal_type]
        if any(not lo <= v <= hi for v in y):
            raise FtirBandError(f"{signal_type} value outside {lo}..{hi} (not clipped, not rescaled)")
    ascending = all(b > a for a, b in zip(x, x[1:]))
    if not (ascending or all(b < a for a, b in zip(x, x[1:]))):
        raise FtirBandError("wavenumber axis must be strictly monotonic (duplicates refused)")
    a, b = _rows(anchors, len(x), 2, "anchors")
    c, d = _rows(band, len(x), 3, "band")
    if not a <= c < d <= b:
        raise FtirBandError("anchors must bracket the entire band")

    slope = (y[b] - y[a]) / (x[b] - x[a])
    sign = SIGNAL_SIGN[signal_type]
    corrected = [sign * (y[i] - (y[a] + slope * (x[i] - x[a]))) for i in range(c, d + 1)]
    best = max(corrected)
    ties = [i for i, v in enumerate(corrected) if abs(v - best) <= tol * max(abs(v), abs(best))]
    if len(ties) != 1:
        raise FtirBandError("band extremum is not unique within the stated tolerance")
    k = ties[0]
    if k in (0, len(corrected) - 1):
        raise FtirBandError("band extremum lies on the first or last band row (not interior)")
    if best <= 0:
        raise FtirBandError("no positive baseline-corrected feature")
    area = sum((u + v) * abs(x[j + 1] - x[j]) / 2
               for j, (u, v) in enumerate(zip(corrected, corrected[1:]), c))
    p = c + k
    warnings: list = []
    out = {
        "method": METHOD,
        "algorithm_version": ALGORITHM_VERSION,
        "signal_type": signal_type,
        "feature": "peak" if sign == 1 else "dip",
        "axis_unit": AXIS_UNIT,
        "axis_orientation": "ascending" if ascending else "descending",
        "anchors": [a, b],
        "band": [c, d],
        "peak_row": p,
        "peak_wavenumber_cm_inv": _fmt(x[p], "peak_wavenumber_cm_inv", warnings),
        "peak_height": _fmt(best, "peak_height", warnings),
        "signed_area": _fmt(area, "signed_area", warnings),
        "has_negative_residual": any(v < 0 for v in corrected),
        "baseline_slope": _fmt(slope, "baseline_slope", warnings),
        "baseline_intercept_at_anchor_start": _fmt(y[a], "baseline_intercept_at_anchor_start", warnings),
        "tie_relative_tolerance": _fmt(tol, "tie_relative_tolerance", warnings),
        "local_axis_spacing_cm_inv": [
            _fmt(abs(x[p] - x[p - 1]), "local_axis_spacing_cm_inv[0]", warnings),
            _fmt(abs(x[p + 1] - x[p]), "local_axis_spacing_cm_inv[1]", warnings)],
        "caveats": [
            "Observed-row position only: no interpolation; resolution is the local axis spacing.",
            "Operational definition (two-point linear baseline, trapezoid area), not a standard.",
            "Signal types are never converted; no smoothing, clipping or rescaling; no assignment.",
        ],
    }
    out["warnings"] = warnings
    if labels is not None:
        out["row_labels"] = {"peak": labels[p], "anchors": [labels[a], labels[b]]}
    return out


def analyze_probe_band(raw: bytes, result, *, anchors, band, relative_tolerance) -> dict:
    """Run :func:`analyze_band` on a CL-15 probe result after re-verifying it.

    The raw bytes must reproduce the recorded probe exactly (bit-exact
    ``verify_ftir_probe``). Exact decimal text is used, and physical line
    numbers are echoed as ``row_labels``. A micrometre axis is refused.
    """
    # Check type and size BEFORE hashing: ``bytes(n)`` on an int would
    # allocate n zero bytes, and an oversized buffer is refused by CL-15 anyway.
    if not isinstance(raw, (bytes, bytearray)):
        raise FtirBandError("raw must be bytes")
    if len(raw) > MAX_RAW_BYTES:
        raise FtirBandError(f"raw exceeds {MAX_RAW_BYTES} bytes")
    if not verify_ftir_probe(raw, result):
        raise FtirBandError("probe result does not match the raw bytes; refusing to analyse")
    s = result.settings
    if s["axis_unit"] not in _AXIS_ALIASES:
        raise FtirBandError("axis unit is not wavenumber (cm-1); no implicit conversion")
    return analyze_band(
        [p.axis_decimal for p in result.points], [p.signal_decimal for p in result.points],
        anchors=anchors, band=band, signal_type=s["signal_type"], axis_unit=s["axis_unit"],
        relative_tolerance=relative_tolerance, row_labels=[p.line_number for p in result.points])
