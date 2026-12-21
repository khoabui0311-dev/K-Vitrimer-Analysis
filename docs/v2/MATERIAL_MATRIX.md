# Material Matrix

Create a property comparison across explicitly selected, immutable specimen
analyses (one per measurement). The Material Matrix tab offers a searchable
catalog, a side-by-side matrix, source details and export. The existing
Comparison tab continues to handle relaxation kinetics.

## Scientific contract

- DMA: select up to four target temperatures and an explicit 0–5 °C
  absolute tolerance. The uniquely nearest measured row is used, with the
  actual temperature, signed offset and zero-based observation index.
  A tie or no match is reported as missing, never averaged or interpolated.
  A nearby observed endpoint may be displayed with its actual temperature;
  no extrapolated value is created. E′ and E″ convert Pa to MPa; tan δ is
  the stored loss/storage ratio. A unique interior tan δ peak is only an
  observed alpha-relaxation candidate, not DSC Tg.
- DSC: the saved maximum absolute heat-flow slope temperature is a diagnostic
  only, potentially an endpoint or nonunique maximum. Tg onset and enthalpy
  remain unavailable in the legacy workflow.
- Tensile: report positive saved Young modulus when a finite fit R² exists,
  with the fitted strain window and point count; no new fitting. Maximum
  recorded engineering stress is not necessarily fracture strength. The
  engineering strain at maximum stress requires a unique maximum. Last
  recorded strain is not necessarily fracture strain. Crosshead strain is
  not necessarily local gauge strain.
- Individual specimens and measurement conditions remain separate; no
  automatic equivalence, replicate aggregation, or ranking is implied.
- Supported versions: DMA/DSC `thermal_csv_v1` and tensile `tensile_csv_v1`.
  Other versions require a reviewed adapter; the newer thermal workspace is
  deliberately not interpreted by this implementation.

## Persistence and export

The user explicitly saves a named snapshot. It freezes numeric values, missing
reasons, source IDs and SHA-256 hashes, measurement conditions, configuration,
specimen metadata and limitations in SQLite. Reopening and exporting verify
original file integrity; a missing/corrupt source blocks the operation. A new
analysis does not modify a saved snapshot.

JSON retains the complete matrix and scientific metadata. CSV is long-format
(one metric/analysis/target per row, where applicable), with source provenance
on each row, blank unavailable values, reasons, units, and formula-safe
user-provided strings. Use JSON for the exact unescaped names. Raw uploads
are not embedded; retain a full workspace backup for reproducibility.

Endpoints: `POST /api/material-matrices`, `GET /api/material-matrices`,
`GET /api/material-matrices/{id}`, and `/export.csv` or `/export.json`
under the saved ID. No rewrite or delete endpoint is provided.

## Stress relaxation and optional apparent Arrhenius kinetics (v2 snapshots)

The Material Matrix source catalog additionally lists saved stress-relaxation
fits by exact measured temperature, model, relaxation-time definition and
current/historical revision. These are sample-level curves, not fabricated
specimen identities. Select one fit per measured curve, up to 40 total mixed
sources. The original specimen-only v1 snapshot and CSV format are unchanged.

- Fitted τ (model/component/plateau and exact fit configuration define separate
  property rows), single-KWW β, R² and a saved model plateau when available.
  A fitted plateau is not validated equilibrium or rubbery modulus. Recorded
  first/last retained moduli and elapsed observation span are distinct metrics.
- First-retained-observation-relative 1/e interval: uses the existing crossing
  calculation, only a unique downward crossing, with linear interpolation of
  the bracketing retained observations. The original row bracket and any gap
  from excluded points are disclosed. This is not fitted τ or an extrapolation.
- Optional Arrhenius regression requires explicit user confirmation that
  selected experiments are comparable; changing the selection clears that
  confirmation. Select only the intended temperature window. Separate groups by
  sample ID, model, τ definition, entire saved fit configuration and exact
  recorded conditions. Missing condition metadata is explicitly disclosed;
  a user confirmation is not independent scientific validation.
- No stale-at-save, unresolved multi-mode, out-of-window, unverified model /
  time origin / plateau, or observation/revision-mismatched τ enters kinetics.
  A flagged fitted τ remains visible as a stored result, with an exclusion
  reason; other quality warnings remain in source details for scientific review.
- Require >=3 distinct eligible stored temperatures. Use
  `equal_temperature_mean_ln_tau_v1`: one mean log-time per exact temperature,
  equal weights, with conditional 95% regression CI (df = distinct temperatures
  - 2), separate R² on means and individual points, included/excluded runs and
  the measured temperature range. No extrapolation or inferred mechanism.
  CI does not propagate individual fit uncertainty. Zero-width CI is not certainty.
- Freeze the exact run and pinned revision digests in addition to original raw
  SHA-256, configuration, recorded conditions, fit evidence summary and both
  eligibility and grouped results. Re-trimming later does not change a saved
  matrix, but raw/analysis/revision tampering blocks reopening/export.
- V2 mixed CSV appends source provenance columns and group-result rows
  (Ea, CI endpoints, R² diagnostics, full group JSON including run IDs).
  JSON contains the complete new snapshot. No silent retrofit of old matrices.
