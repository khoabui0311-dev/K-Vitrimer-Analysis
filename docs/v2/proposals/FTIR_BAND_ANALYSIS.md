# CL-17 — FTIR band analysis prototype (proposal, isolated)

Status: **prototype, not wired into the API, UI, schema or M1.** Operational definition only: no standards,
instrument-calibration, quantitation or chemical-assignment claim. Synthetic data only. Contract: the independent
CX-15 oracle (`validation/science_contract_oracles.py`, `c28e688`, FTIR cases).

Files: `vitrifit2/ftir_band_analysis.py`, `tests/test_cl17_ftir_band_analysis.py`. Method id
`ftir_band_two_point_baseline_v1`, algorithm version `cl17-band-2` (CL-17B; `cl17-band-1` = `d2ef0ac`).

## Definition

Inputs (all explicit; there are no defaults): axis (cm⁻¹; `cm-1` is accepted as CL-15's spelling, µm is refused, no
implicit conversion), signal type, two anchor rows that bracket the band, a band row range of at least 3 rows, and a
relative tie tolerance.

1. Baseline: the line through the two anchor observations (exact rational arithmetic from decimal text).
2. Corrected value = sign · (signal − baseline); sign +1 for absorbance (peak), −1 for transmittance (dip).
   Fractional and percent transmittance are separate signal types (range 0–1 and 0–100, out-of-range values are refused,
   never clipped or rescaled). Types are never converted into each other.
3. Position: the **observed** row with the largest corrected value. It must be unique within the tolerance, strictly
   inside the band (not its first or last row) and positive. No interpolation, no smoothing; the local axis spacing is
   reported as the position resolution.
4. Signed area: trapezoid rule on the corrected values with absolute axis widths, so ascending and descending files
   agree. Negative residuals are included and flagged (`has_negative_residual`), never clipped.

Floats and booleans are refused as inputs; pass decimal text. Results carry exact `p/q` strings and a float for display.

## Input bounds and output policy (CL-17B, answers QA-CL15/17 `7273704993`)

- One bound for every accepted numeric type (ASCII decimal text, `int`, `Decimal`, `Fraction`): the value is 0 or
  1e-30 ≤ |value| < 1e31; text ≤ 64 characters and `Decimal` ≤ 64 significant digits; `int`/`Fraction` numerator and
  denominator ≤ 512 bits. Text grammar is ASCII-only (`[0-9]`, not `\d`), matching CL-15.
- Non-string or unknown `axis_unit` / `signal_type`, missing or non-numeric tolerance and malformed anchors/band all
  raise the typed `FtirBandError` (no `TypeError`/`OverflowError` leak).
- Every `float` in the result is the finite binary64 projection of the exact value and is nonzero whenever the exact
  value is nonzero. If that is impossible the float is `null` and `warnings` names the field (inside the bounds above
  this does not occur for `analyze_band`; the guard is tested directly). Strict `json.dumps(allow_nan=False)` passes.
- `row_labels` (direct call) must be strictly increasing positive integers (physical file line numbers).
- `analyze_probe_band` checks that `raw` is `bytes`/`bytearray` and at most CL-15's `MAX_RAW_BYTES` **before**
  hashing (an `int` would otherwise make `bytes(n)` allocate n zero bytes).
- Transmittance range (0–1 or 0–100) is checked over the **whole supplied spectrum**, not only the anchor/band rows.
  This is deliberately stricter than a targeted-region check; relaxing it to a scoped warning needs contract approval.
- Runtime uptake (not done here) must retain: raw SHA-256, import settings, physical row pins, band and anchor rows,
  axis unit and signal type, method id, algorithm version and the tie tolerance. No assignment inference, no
  absorbance/transmittance comparison, no silent normalization.

`analyze_probe_band(raw, probe_result, ...)` accepts a CL-15 import result only after the bit-exact `verify_ftir_probe`
check, uses its exact decimal text, takes the signal type from the declared import settings and echoes the physical
file line numbers of the peak and anchors.

## Limits and open decisions

- The tie tolerance (the CX-15 example uses 1e-9) and the "peak strictly inside the band" rule are proposals.
- A two-point baseline through observed anchors is noise-sensitive; the result reports the anchors and slope, no threshold.
- Not covered: multi-band fitting, peak deconvolution, ATR/penetration-depth or path-length corrections, atmospheric
  subtraction, units other than cm⁻¹, assignment of bands to chemistry (explicitly excluded).
