"""CL-17 FTIR band analysis, computed by the pinned Library tool FTIR-CORE-01, for spectra read by CL-15."""
from __future__ import annotations

from .ftir_import_probe import MAX_RAW_BYTES, verify_ftir_probe
from .vendor.kpa_ftir import (  # noqa: F401
    AXIS_UNIT, BAND_MAX_DIGITS as MAX_DIGITS, BAND_MAX_EXPONENT as MAX_EXPONENT, BAND_MAX_POINTS as MAX_POINTS,
    BAND_METHOD as METHOD, BAND_VERSION as ALGORITHM_VERSION, SIGNAL_SIGN, _AXIS_ALIASES, _exact, _fmt,
    FtirBandError, analyze_band,
)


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
