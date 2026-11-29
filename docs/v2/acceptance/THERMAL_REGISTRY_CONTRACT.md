# CL-06 — Thermal registry, read projection and Compare contract (proposal, docs only)

Status: **design proposal only**. It changes no code, schema or scientific definition and authorizes no M1 work.
M1 runtime stays gated on INT-01 acceptance plus an independent contract review; Codex owns the shared registry and
read projection, Claude owns the thermal client. This document is the thermal half of that contract.

Evidence labels: **[R]** read in code/docs at the SHA named, **[V]** executed, **[U]** unverified / open.
Inputs: M0 design `6d0cb01` [R]; CL-03 `9dd920e` and CL-04 `2385870` [R]; CX-06 review recommendations (comment 7261541350) [R];
thermal code at `7db445fd5bce5e1cdcd96e12d3a920a156c68919` [R]. Standards are not quoted; no conformance is claimed.

## 1. What the thermal code stores today [R]

| Item | Fact at `7db445f` |
|---|---|
| Workspace record | table `v2_thermal_workspace_analyses`: `analysis_id, measurement_id, file_id, parent_id, method, algorithm_version, label, config_json, results_json, created_at`; immutable by triggers; verified by recompute |
| Legacy record | table `v2_measurement_analyses`, `algorithm_version = "thermal_csv_v1"`; config holds `heating_rate_c_min` and units; results are the old shape |
| DSC config | `scan_rate_c_min` (free number, optional), `heat_flow_unit`, `window.direction`, `midpoint_windows`, `midpoint_method` (only when given) |
| DMA config | `modulus_unit`, `onset_windows`, `onset_method`; **no frequency, no rate, no deformation mode** |
| Measurement conditions | `v2_measurements.conditions_json` is a free dictionary; no schema, no required keys |
| **Temperature unit** | **not declared anywhere.** The mapped column is named `temperature_c` and is assumed to be °C. A Kelvin file mapped there is analysed as if it were °C and is labelled °C (**gap**, executed once with a synthetic Kelvin trace; see §6 and test T-12) |
| Heating cycle | not stored (first vs second heating cannot be told apart except by the user's window and label) |

Consequence: the Compare keys of §3 need **declared measurement conditions**. They cannot be recovered from the analysis
record, and "unknown" is the honest value for every record made before they exist.

## 2. Registry entries for the thermal client (shape; Codex owns the shared schema)

One entry per definition. `definition_id` is immutable; a changed rule is a new id (`…_v2`). Labels are display only and are
never used to compare.

```json
{
  "definition_id": "dsc_midpoint_half_step_height_v1",
  "label": "Tg (DSC midpoint)",
  "technique": "DSC",
  "source_kind": "thermal_workspace_v1",
  "quantity": {"result_path": "dsc_midpoint.midpoint_temperature_c", "canonical_unit": "°C"},
  "valid_when": {"result_path": "dsc_midpoint.valid", "equals": true},
  "refusal_reason_path": "dsc_midpoint.reason",
  "provenance_paths": {"rows": "dsc_midpoint.crossing_between_rows",
                       "on_row": "dsc_midpoint.midpoint_on_observed_row"},
  "comparability_keys": [
    {"key": "heating_cycle",  "source": "measurement.conditions", "match": "exact", "unknown": "incompatible"},
    {"key": "scan_direction", "source": "analysis.config.window.direction", "match": "exact", "unknown": "incompatible"},
    {"key": "scan_rate_c_min","source": "analysis.config.scan_rate_c_min", "match": "exact", "unknown": "incompatible"},
    {"key": "temperature_unit","source": "measurement.conditions", "match": "exact", "unknown": "incompatible"}
  ],
  "legacy_adapters": []
}
```

| `definition_id` | Technique | Canonical unit | Comparability keys (all `unknown → incompatible`) |
|---|---|---|---|
| `dsc_midpoint_half_step_height_v1` | DSC | °C | heating cycle (first/second/other), scan direction, scan rate, temperature unit |
| `dma_tan_delta_peak_v1` | DMA | °C | frequency (Hz), scan rate, deformation mode, scan direction, temperature unit |
| `storage_modulus_tangent_intersection_v1` (the existing `ONSET_METHOD` id [R]; a DMA id prefix may be added only as a new id) | DMA | °C | the DMA keys above **plus** the declared onset windows are part of provenance, never of the key |
| `tga_tx_*` (placeholders, §7) | TGA | °C | atmosphere, scan rate, mass basis id, temperature source |

Rules the registry must enforce:

- R-1. **Distinct observables never share an id.** Tg (DSC midpoint) and Tα (DMA tan δ peak) are different quantities; so are the
  DMA tan δ peak and the E″ peak. A label such as "Tg" may not appear on a DMA-derived value.
- R-2. **A value exists only if the result says so.** `valid_when` false, a missing path, a non-finite number or an `unavailable`
  state produces *no number* and a reason; it is never written as 0, NaN or an empty cell in a table or an export.
- R-3. **Canonical unit conversion is explicit.** The registry declares the conversion (for example K→°C = −273.15) and the
  projection records original unit, factor and canonical unit. No conversion is inferred from a column name.
- R-4. **The registry never recomputes.** It reads the stored `results_json` of the pinned analysis. Verification is the existing
  recompute-from-raw, reported as a separate status (`verify`), not folded into availability or review.
- R-5. **Legacy values keep their own ids.** `thermal_csv_v1` outputs project as `legacy.thermal_csv_v1.<name>` with
  `adapter = "legacy_readonly"`. They are never relabelled as a workspace definition (R11 in CL-03).

## 3. Read projection row (read-only, computed; no new table) [proposal]

```
projection_row = {
  technique, definition_id, label,
  value, unit,                        # null when unavailable; canonical unit
  original_unit, conversion,          # e.g. null / {"factor":1,"offset":-273.15}
  availability,                       # the six M0 states, availability only
  availability_reason,                # the stored refusal text, verbatim
  review_state,                       # separate field: not_reviewed | reviewed
  verify,                             # not_run | reproduced | failed (existing verify result)
  conditions: {heating_cycle, scan_direction, scan_rate_c_min, frequency_hz, deformation_mode, temperature_unit},  # null = unknown
  source: {project_id, sample_id, specimen_id, measurement_id, file_id, source_sha256},
  analysis: {analysis_id, parent_id, algorithm_version, config_digest},
  provenance: {rows, csv_lines, on_row, windows}
}
```

- `config_digest` = SHA-256 of the canonical JSON of `config_json`; it lets Compare prove "same analysis" without copying the config.
- Rows from superseded revisions stay reachable by `analysis_id`; Compare consumes a **pinned** `analysis_id`, never "latest".
- Availability mapping: valid number → `available`; refusal in `results_json` → `unavailable_under_method`; mapped cells refused at
  import → no record exists, so the projection has nothing to show and the import error is the only trace.

## 4. Pool / compare decision (ordered; every failing reason is returned, the first is the headline)

`check_pool(a, b)` over two projection rows. Outcome codes extend CL-03 §4 (names remain placeholders, O6).

| # | Check | Outcome |
|---|---|---|
| 1 | either row has `verify = failed` | `SOURCE_INTEGRITY_FAILED` (value hidden from Compare and export) |
| 2 | either `value` is null | `EXCLUDED_INVALID_RESULT` (reason shown, no number) |
| 3 | `definition_id` differs | `POOL_DEFINITION_MISMATCH` (side-by-side display allowed) |
| 4 | `algorithm_version` or adapter differs | `ALGORITHM_VERSION_MISMATCH` |
| 5 | same `source_sha256` **and** same `config_digest` | `DUPLICATE_SOURCE` (counted once) |
| 6 | same `source_sha256`, different window or config | `SAME_SOURCE_NOT_REPLICATE` |
| 7 | any registry comparability key is null on either side | `METADATA_UNKNOWN` (unknown never equals a value or another unknown) |
| 8 | a key differs (heating cycle, direction, rate, frequency, deformation mode) | `CONDITION_MISMATCH` carrying the key name (`RATE_MISMATCH`, `FREQUENCY_MISMATCH`, `DIRECTION_MISMATCH`, `HEATING_CYCLE_MISMATCH` as specific names of it) |
| 9 | canonical units differ after the declared conversion | `UNIT_MISMATCH` |
| 10 | specimen identity: rows from the same specimen are separate series, not replicates; independent specimens of one batch are not pooled unless the user opts in | `SPECIMEN_SCOPE` |
| otherwise | | `COMPATIBLE` |

Equality is **exact** on the canonical value after declared conversion (O3 proposes exact; a tolerance, if Khoa wants one, is a
registry field per key, never a global constant). Pooled statistics (mean, SD, n) are allowed only on `COMPATIBLE` and only
within one `definition_id`. A difference between two *different* definitions is not shown by default (CL-03 O1).

## 5. Tests the M1 thermal client must pass (each is a golden test; fixtures from CL-03/CL-04, hashes pinned)

| ID | Test | Expected |
|---|---|---|
| T-01 | project `dsc_midpoint_main.csv` through the real workspace | row value 212/3 °C within 1e-9; rows [10, 11]; CSV lines [12, 13]; `on_row` null |
| T-02 | project `dsc_midpoint_on_row.csv` | 70.0 °C; rows [9, 11]; `midpoint_on_observed_row` 10 (**the field added by `7db445f`; the base `be77c28` lacks it, so the client must pin the SHA**) |
| T-03 | project `dsc_midpoint_three_crossings.csv` | `value null`, availability `unavailable_under_method`, reason lists the 3 crossings; no 0 anywhere in table/export |
| T-04 | project `dma_tan_delta_main.csv` (MPa→Pa) | Tα 90.0 °C, tan δ 0.5, row 6, CSV line 9; E″ peak 80 °C is a separate id |
| T-05 | project `dma_tan_delta_tied_peak.csv` | `value null`, reason "not unique"; Compare `EXCLUDED_INVALID_RESULT` |
| T-06 | DSC row + DMA row, request pool | `POOL_DEFINITION_MISMATCH`; both shown side by side; no mean/SD/difference |
| T-07 | two DSC rows, 10 vs 20 °C/min | `CONDITION_MISMATCH` (rate) |
| T-08 | two DMA rows, 1 Hz vs 10 Hz; and tension vs 3-point-bending | `FREQUENCY_MISMATCH`; deformation-mode mismatch |
| T-09 | DSC first vs second heating, same file | `HEATING_CYCLE_MISMATCH` or `SAME_SOURCE_NOT_REPLICATE`, never pooled |
| T-10 | rate / frequency / cycle / unit unset on either side, also both unset | `METADATA_UNKNOWN` in all three cases |
| T-11 | the same analysis listed twice | `DUPLICATE_SOURCE`, n = 1 |
| T-12 | a Kelvin file mapped as `temperature_c` | **today: analysed as °C with no warning (gap) [V]: a synthetic step at 343.15 K returned `midpoint_temperature_c = 343.15`.** Acceptance: the declared `temperature_unit` is required, K→°C conversion is recorded, an undeclared unit blocks Compare |
| T-13 | tamper with the raw blob of a restored backup | `SOURCE_INTEGRITY_FAILED`; the row is hidden from Compare and export; other techniques stay readable (extends CX-07) |
| T-14 | legacy `thermal_csv_v1` row next to a workspace row of the "same" label | `ALGORITHM_VERSION_MISMATCH`; the legacy payload is byte-identical to the stored record |
| T-15 | four existing techniques before/after the registry | golden outputs unchanged (no legacy table or result altered) |
| T-16 | projection called twice, in a different order, after backup/restore | identical rows (it is a pure function of stored records) |
| T-17 | UI/CSV export of a row with `value null` | the cell is empty with a reason column; a formula-prefixed label is escaped |

All tests run on synthetic data. None may assert a scientific truth about a material; they assert that a stored number is
reported with its definition, its conditions and its refusals, and never silently pooled.

## 6. Findings for the contract (not defects of a released feature)

1. **[R] No declared temperature unit** in the thermal workspace (§1). It is acceptable while only °C data are expected, but Compare
   and any import adapter must not rely on the column name. Proposal: a required, recorded `temperature_unit` per measurement,
   with K→°C as the only registry-declared conversion; an old record with no unit is `unknown`, not `°C`.
2. **[R] Conditions have no schema.** `conditions_json` is a free dictionary, so a typo (`freq`, `frequency`) silently becomes "unknown".
   Proposal: the registry declares the key names per technique; the UI offers them; unknown extra keys are kept but ignored by Compare.
3. **[R] DMA frequency, rate and deformation mode are not part of any DMA analysis record.** Tα values made before M1 are
   `METADATA_UNKNOWN` and must not be pooled; the user can add the conditions to the measurement, and the projection reads them
   from there (no change to the immutable analysis).
4. **[R] Heating cycle (first/second) is not stored.** Same handling as 3; the CX-06 recommendation to make it a Compare key is adopted.
5. **[U] Whether conditions edited after an analysis was saved should create a new projection or be append-only.** Proposal:
   append-only revisions of the *measurement conditions* with an id, and the projection pins the revision it used.

## 7. TGA choices proposed for Khoa (answers to CL-04's OD-n; none is decided)

| OD | Proposal | Reason |
|---|---|---|
| OD-1 | Two distinct definition ids: `tga_tx_initial_mass_v1` (basis = first selected point) and `tga_tx_dry_mass_v1` (basis = a **user-chosen row**, recorded). Ship initial first | No silent basis substitution; dry basis needs a human decision |
| OD-2 | Basis = first selected point; if any later mass exceeds it, show a warning and keep the value; refuse if the first selected point is already below the threshold (CX-06) | Matches CL-04 case B and avoids an invented maximum |
| OD-3 | Linear in temperature between bracketing rows; an observation equal to the threshold is reported as `on_row`; no extrapolation | Same shape as the DSC rule |
| OD-4 | Refuse several crossings and list them; refuse an equality plateau or touch without a definite falling crossing (CX-06) | Same as the DSC three-crossings rule |
| OD-5 | Residue only at a user-stated temperature and gas; a step window spanning a gas switch is refused; a crossing whose bracket spans a switch is refused | Mass changes across a gas switch are not one process |
| OD-6 | User-chosen temperatures for step loss; **DTG deferred** to its own definition | DTG needs smoothing/derivative conventions |
| OD-7 | No blank/buoyancy correction in the first slice; record "uncorrected" in the result; do not gate on it | A correction is a separate, later definition |
| OD-8 | Accept mg, µg, g and %; % requires the user to state what 100 % is; a dry basis from % alone is refused | CL-04 case D |
| OD-9 | A crossing inside an isothermal hold reports hold time, not temperature | Temperature carries no information there |
| OD-10 | Temperature source (sample vs furnace/program) is a required recorded key; no lag correction | Part of the comparability key set in §2 |

These are choices for Khoa, not decisions. Nothing here implements TGA, and the standards named in CL-04 remain unread by me.

## 8. What this contract does not cover

Real instrument-file adapters, FTIR/XRD/NMR, the shared registry schema and its migrations (Codex), UI layout, publication and
Material Matrix consumption beyond "pinned compatible rows", thermal-lag, rate or frequency correction, and any standards claim.
