# CL-17 — FTIR band analysis prototype (proposal, isolated)

Status: **prototype, not wired into the API, UI, schema or M1.** Operational definition only: no standards,
instrument-calibration, quantitation or chemical-assignment claim. Synthetic data only. Contract: the independent
CX-15 oracle (`validation/science_contract_oracles.py`, `c28e688`, FTIR cases).

Files: `vitrifit2/ftir_band_analysis.py`, `tests/test_cl17_ftir_band_analysis.py`. Method id
`ftir_band_two_point_baseline_v1`, algorithm version `cl17-band-1`.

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

`analyze_probe_band(raw, probe_result, ...)` accepts a CL-15 import result only after the bit-exact `verify_ftir_probe`
check, uses its exact decimal text, takes the signal type from the declared import settings and echoes the physical
file line numbers of the peak and anchors.

## Limits and open decisions

- The tie tolerance (the CX-15 example uses 1e-9) and the "peak strictly inside the band" rule are proposals.
- A two-point baseline through observed anchors is noise-sensitive; the result reports the anchors and slope, no threshold.
- Not covered: multi-band fitting, peak deconvolution, ATR/penetration-depth or path-length corrections, atmospheric
  subtraction, units other than cm⁻¹, assignment of bands to chemistry (explicitly excluded).
