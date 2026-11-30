# CL-24 — FTIR band ratio and conversion series

Status: **proposal / isolated prototype**. New files only; not wired into API, UI, schema or M1.
No standards, calibration, chemical-assignment or kinetics claim. Synthetic data only.

## Functions (`vitrifit2/ftir_band_ratio.py`)

- `band_ratio(axis, signal, *, target, reference, signal_type, axis_unit, relative_tolerance, quantity)`
  → `R = Q_target / Q_reference`, with `Q` the CL-17 baseline-corrected **height** or signed trapezoid
  **area** (`quantity`, explicit, no default). Both bands are recomputed from the raw spectrum by
  CL-17 `analyze_band`; caller result dictionaries are never accepted as evidence.
- `conversion_series(axis, signals, *, times, time_unit, ..., direction, reference_index, end_index)`
  over spectra sharing **one** axis (no resampling):
  - `consumption`: `alpha_i = 1 − R_i / R_ref`
  - `formation`: `alpha_i = (R_i − R_start) / (R_end − R_start)` (explicit `end_index`)

## Scientific rules

| rule | why |
|---|---|
| absorbance only; transmittance refused, never converted | only absorbance is proportional to concentration (Beer–Lambert); the ratio then cancels path length / ATR contact |
| target and reference anchor ranges must not overlap | shared rows make the two quantities dependent |
| reference quantity must be > 0 | a ratio to a non-positive band is undefined; a negative target is reported with a warning |
| conversion outside [0, 1] reported unchanged and flagged | clipping hides baseline problems or the wrong reference spectrum |
| exact rationals throughout, floats refused as input (CL-17 rules) | no hidden binary rounding |
| per-row target/reference peak wavenumbers echoed | band shifts across the series stay visible |

## Executed

`python3 -I -m pytest tests/test_cl15_ftir_import_probe.py tests/test_cl17_ftir_band_analysis.py tests/test_cl24_ftir_band_ratio.py -q`
→ 224 passed (45 new). Oracle: hand arithmetic on exact triangle bands over a sloped baseline
(height h, area 2h·Δν), path-length scaling invariance, descending axis parity.

## Open (owner/Codex)

- Choice of the internal reference band per chemistry (user-declared; no default, no assignment).
- Whether conversion should accept a declared final-state spectrum from another file (not done: one axis only).
- Kinetic fitting of alpha(t) is out of scope.
