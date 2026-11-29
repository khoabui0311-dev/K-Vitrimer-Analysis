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
