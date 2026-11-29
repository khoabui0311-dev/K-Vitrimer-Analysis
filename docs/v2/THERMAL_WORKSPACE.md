# DMA / DSC thermal workspace (`thermal_workspace_v1`)

Additive layer on the existing specimen-centric profile. The original `thermal_csv_v1`
import, `get_thermal_analysis`, `list_thermal_analyses`, their fields, units and method
names are unchanged and never read or written by the workspace.

## Workflow
1. **Store the file** – raw bytes are attached once (content-addressed, SHA-256). Nothing is analysed.
2. **Open a trace** – the stored bytes are re-parsed with an explicit column mapping. Every row keeps its
   zero-based data-row index and the physical CSV line number (blank lines are skipped, not renumbered).
   Heating/cooling segments are *proposed* from the temperature column only (`turning_point_hysteresis_v1`,
   explicit `reversal_threshold_c`). Nothing is persisted.
3. **Confirm a window** – the user picks `row_start`, `row_end` and a direction (box-select on the plot or a
   proposed segment). The window must make one monotonic pass: net movement ≥ threshold in the stated
   direction and no retreat ≥ threshold anywhere inside. Otherwise it is refused with the offending row.
4. **Save** – a new row in `v2_thermal_workspace_analyses` (own table; `UPDATE`/`DELETE` are blocked by
   SQLite triggers). A re-analysis is a new row with `parent_id`; it must use the same raw file.
   `verify` recomputes from the original bytes and compares with the stored result.

## What is computed
**DMA (`temperature_ramp`)** inside the window only: E′, E″ (converted to Pa from the declared unit),
tan δ = E″/E′, *observed* tan δ and E″ peaks (reported only if unique and interior to the window, with row and CSV line).

Optional **E′ onset** (`storage_modulus_tangent_intersection_v1`): the user supplies a glassy window and a
transition window; each is an ordinary-least-squares line of log10(E′/Pa) vs T; the onset is their intersection.
It is reported only if the glassy window is at lower temperature, the transition slope is negative (E′ falls) and steeper
than the glassy slope, and the intersection lies inside the temperature range spanned by the two windows; otherwise `valid=false`
with a reason and no number. It is an operational candidate, not a validated Tg: it depends on the windows,
frequency, heating rate and thermal lag.

### Owner-chosen definitions (Khoa, 2026-11-29)
- **DSC Tg = midpoint** and **DMA T<sub>α</sub> = temperature of the tan δ peak**. These are different quantities
  and must never be labelled with one another's name. The existing `tan_delta_peak` result is the T<sub>α</sub>
  candidate (definition id `dma_tan_delta_peak_v1`, shown as "T<sub>α</sub> (observed tan δ peak; not Tg)" in the UI);
  its calculation is unchanged. The E′ onset above remains an optional operational value.

**DSC (`calorimetry`)**: raw heat flow in the window and the observed maximum |dQ/dT| location.
Optional **Tg midpoint** (`dsc_midpoint_half_step_height_v1`, results schema `thermal-dsc-window-2`): the user supplies a
*pre* and a *post* baseline window (pre must end before post starts, in scan order). Each is an OLS line of heat flow vs T.
The midpoint is the temperature where the measured curve crosses the mean of the two extrapolated baselines (half the
step height), found by linear interpolation between the two bracketing points, searched between the two windows. If an observed point lies exactly on the half-step line, that row is reported (`midpoint_on_observed_row`) and the bracketing rows are its neighbours; several consecutive such points are refused as ambiguous.
It is independent of the heat-flow sign convention (the step height keeps its sign). It is refused (`valid=false`, reason, no number) when
the curve never crosses, crosses more than once, or the step is not larger than 3× the larger baseline residual scatter
(a plausibility guard, not a standard's criterion). The definition follows the midpoint concept of ASTM E1356 (preview text
read); its full procedure/calibration is not implemented and ASTM E1356 / ISO 11357-2 conformance is **not** claimed.
Heating/cooling rate and thermal lag are not corrected; the rate is only recorded.
Without midpoint windows the output is exactly as before (`t_g_onset_c` and `enthalpy_j_g` stay `null`; sign convention `"unknown"`),
so older records recompute identically. Onset and enthalpy are still **not** implemented
(requests that send onset windows for DSC are refused; `midpoint_windows` for DMA is refused).

## Not done / limitations
- Numeric cells must be plain decimal or scientific notation (`12`, `-3.5`, `1e-3`). Text that Python's `float()` would silently
  accept, such as `1_0`, full-width digits, `nan` or `inf`, is refused with the CSV line and column. The legacy `thermal_csv_v1`
  path is unchanged.
- No time column, frequency or heating-rate metadata is read; unknown metadata stays unknown.
- No thermal-lag, frequency or rate correction; no Tg is chosen automatically (DSC midpoint needs your two baselines; DMA T<sub>α</sub> is only the observed tan δ peak).
- Strictly one pass per window. DSC windows additionally need temperature *strictly* advancing in the stated direction
  (any repeat or small reversal is refused with its row) because the heat-flow derivative is otherwise meaningless;
  no smoothing or silent row removal is applied.
- Original-file integrity is rechecked on every read; algorithm/numpy versions are stored in each record's config.

## API (all under `/api/v2`)
`POST /measurements/{id}/thermal/workspace/files`, `POST …/workspace/trace`, `POST …/workspace/analyses`,
`GET …/workspace/analyses`, `GET /thermal/workspace/analyses/{id}`, `GET /thermal/workspace/analyses/{id}/verify`.

## UI source binding
The plot, the column mapping, units, scan rate and threshold are bound together when a trace loads successfully
(`thermalBinding.ts`). A failed load clears the old trace/window; changing any setting after plotting marks the plot
stale and disables saving until the user replots and re-confirms the window. The save payload is always built from the
bound source, never from live form fields. "Start a revision" first restores the stored file, mapping, units, rate and
threshold and loads that trace; the parent link survives only for the same raw file. A file picked but not yet stored
and plotted counts as a different, unconfirmed source (saving disabled); identity is a per-selection token, never
name/size/mtime (two different files can share all three), and a stored upload is reused only for the selection that made it; a failed upload/plot clears the previous trace; a
verification answer is attached to the record it was requested for and history switching is disabled while a request is in flight. Pure-logic tests:
`node --test vitrifit2/web/src/thermalBinding.test.mjs` (not wired into CI by this PR).

## Temperature unit

New web uploads require a declaration of the mapped input temperature unit: Celsius (`C`) or Kelvin (`K`).
Both plot and save requests carry this declaration. Celsius records store `temperature_conversion: "identity_C"`;
Kelvin records store `temperature_conversion: "K_to_C_subtract_273.15"`, and every mapped temperature is
converted to Celsius before analysis. The original raw bytes remain untouched. The trace distinguishes
`input_temperature_unit` (declared unit or null) from the historical effective `temperature_unit`.
API requests that omit the unit retain the historical Celsius interpretation without claiming a declaration.
Older records with no declaration retain their exact config and numerical interpretation. On reopening such a
record, the web form warns that its original unit was not recorded and requires an explicit declaration and
replot before saving a revision. A revision of any record with a declared unit requires an explicit unit
in the API; a deliberate correction creates a new immutable record. Inconsistent stored conversion metadata
is refused by verification. Nothing is guessed from a header or value range. Declaring the unit does not
correct thermal lag, rate or calibration.

## Spreadsheet padding and actionable refusals

An export taken from a compiled spreadsheet can end with a block of rows whose mapped cell is empty (column padding). By default
the whole file is still refused, with the first offending CSV line and column. A request may declare `trailing_empty: "exclude"`:
then ONE contiguous block at the end of the file, in which a mapped cell is empty and every remaining mapped cell is finite numeric or empty, is set aside.
The excluded CSV line range and count are returned by the trace preview and recorded in the analysis config (only when the option is
used, so earlier records recompute identically). An empty cell anywhere else, any non-numeric text, or a file that is all padding still
refuses. Raw bytes are never changed. A DMA window refused for a non-positive storage modulus or negative loss modulus now names the first
offending row and CSV line and the number of offending rows; no row is dropped or repaired.

The web form exposes this opt-in choice, restores it on revision and binds it to the confirmed trace.
Verification recomputes the excluded-row metadata and refuses a mismatch. Source changes require a replot.
Run the synthetic HTTP regression with `python validation/thermal_unit_binding_smoke.py` and the pure
frontend tests with `node --test vitrifit2/web/src/thermalBinding.test.mjs`. Neither replaces real browser acceptance.

## Declared measurement conditions (CL-13 proposal, not M1)

`create_thermal_workspace_analysis(..., measurement_conditions={...})` (API field
`measurement_conditions`) records conditions the user explicitly declares. They are pinned in the
immutable config as `config.measurement_conditions` with `version: thermal_conditions_v1` and
`source: user_declared`, and they change no computed value.

| Method | Field | Rule |
|---|---|---|
| DMA `temperature_ramp` | `heating_rate_c_min` | finite number > 0, stored as float (°C/min) |
| DMA | `frequency_hz` | finite number > 0, stored as float (Hz) |
| DMA | `strain_amplitude_percent` | finite number > 0, stored as float (%), no upper bound imposed |
| DMA | `deformation_mode` | one of `tension`, `compression`, `shear`, `single_cantilever`, `dual_cantilever`, `three_point_bending` (proposed list, owner/Codex to confirm) |
| DSC `calorimetry` | `heating_cycle` | integer ≥ 1 (1 = first heating); 2 and 3 are distinct values, never pooled |

- **Omitted means unknown.** An undeclared field is absent, never `null`, never a default. Records
  without a declaration keep their exact historical config shape and still verify.
- **No inference or inheritance.** Nothing is read from the trace or file name, and a revision does
  not copy its parent's declaration; it declares again or stays unknown.
- **Refused:** booleans, strings for numbers, zero/negative/NaN/±inf, unknown fields, fields of the
  other method (DSC heating rate stays `scan_rate_c_min`), an empty or `null` object. A refusal
  writes no record.
- `verify` re-checks the stored declaration (version, source, rules, canonical form) before recomputing.
- Not in this proposal: UI controls, comparability rules that use these fields, and any M1 registry
  or adapter wiring.
