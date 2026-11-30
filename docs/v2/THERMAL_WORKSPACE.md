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

## CX-39: native workbook and guided text import

In **DMA · DSC · Rheology · Tensile** (Sample Profile), choose project,
sample, specimen and measurement. Open the DMA or DSC workspace and select
the original .xls, .xlsx, CSV, TSV or TXT file. Click **Inspect & map file**.
For a workbook choose the data sheet rather than its metadata sheet; a
one-sheet workbook opens its preview immediately. For text choose delimiter
and decimal mark explicitly. Use Preview rows to inspect another region,
including the last physical rows.

Choose first and last numeric data rows (inclusive, one-based) and select
the appropriate column numbers and units from the table. Repeated headers
are allowed because the physical column indices are bound to the original
bytes. Never combine columns from different samples by guessing. Plot the
selected rows and confirm a heating/cooling window as before. The original
workbook is attached, not converted into a replacement CSV. The analysis
record binds sheet, row range, delimiter, decimal mark and mapping, and
recomputes from the unchanged source. The existing API's `csv_line`
field means physical workbook row for an Excel layout. Exact legacy CSV
headers and results remain supported when the layout is omitted.

The existing bounded table reader supports up to 50,000 physical rows and
100 columns per sheet. Non-numeric, empty mapped cells, duplicate mappings
and missing/interior rows are refused. For one workbook with different
samples or tests, choose a distinct mapping/range for each measurement.
No unit inference, interpolation or implicit removal of rows. The user
must confirm which sheet, columns and data range correspond to the
experiment.

## CX-41: Windows text exports and simpler mapping

Guided import is now the default for both Excel and text. Legacy UTF-8
header-name mapping is available via **Use legacy CSV header mapping**.
For text the encoding selector offers UTF-8 (with or without BOM) and
Windows-1252; the first strictly decodable option is prefilled, but it is
editable and the user must confirm the preview. A successful decode alone
does not prove which encoding the instrument used. Undefined Windows-1252
bytes, UTF-16/NUL and whitespace-only sources are refused when no supported
encoding is valid. Leading blank rows are allowed and retain their physical
row numbers. Start/End buttons in the preview set the inclusive interval;
column indices and physical units still require confirmation. Temperature
must already be °C. Reversal threshold is in Advanced segmentation settings.

New text layouts bind encoding along with the original SHA-256 and all
other mapping settings. Older six-field layouts continue to use UTF-8
without adding an encoding field to the stored config. Workbook mappings
do not include text encoding, and the original file is never transcoded
on disk.

Synthetic verification: `PYTHONPATH=. python tests/test_v2_thermal_guided_import.py`
or pytest; `node --test src/thermalBinding.test.mjs` from vitrifit2/web.
Original-byte and saved-analysis verification are exercised through real API.

## CX-44: corrected browser API route binding

The CX-41 real-browser audit found a P0 integration defect: the thermal
workspace was calling /api/measurements and /api/thermal/workspace rather
than the mounted /api/v2 routes. Direct Python and executable HTTP tests
could pass without catching this. Preview 40 and 42 are superseded for
DMA/DSC trial use.

The React workspace now uses one typed route helper and a shared manifest
for all file, inspect, trace, history, save and verify calls. The Python
test checks every manifest path/method against the actual OpenAPI routes;
the JavaScript smoke exercises the same helper and common api() prefix
with multipart, JSON and GET requests. These complement, not replace, the
real-browser acceptance gate. No analysis algorithms or stored records
are changed by this route fix.

## CX-45: DMA publication display

Saved window plots offer Pa/kPa/MPa/GPa, linear/log modulus axes, optional E″,
and SVG export from the plot toolbar. Tan δ remains dimensionless on its own
linear right axis. Any nonpositive modulus value on a log axis or positive
value that underflows during display conversion appears as a marked gap (count
reported). Changing display settings never changes stored SI points, row binding
or any peak/onset calculation. Plot settings are local to the workspace and
not part of the saved analysis.

## CX-46: quicker guided import
Use Preview first/last rows, Previous/Next 12 rows, or enter a physical row to
inspect any page. Start and End explicitly select the data interval; changing
preview page preserves selections. Column examples are taken from visible
rows inside the selected interval (not inferred headers or units).
The CL-37 real Chromium gate is integrated in browser CI, including a
regression check for page navigation and explicit mapping.

## CX-47: saved-window exports and source context
Preview around selected start shows up to six preceding physical rows and
the beginning of the data interval. Column options include read-only examples
from source rows before start; no header, unit or mapping is inferred.
Export saved observations CSV uses the immutable analysis's native point
order, exact round-trip binary64 text (including -0), record ID, source hash,
zero-based observation index and one-based source physical row. DMA moduli
are in Pa; DSC heat flow retains the declared unit. It is not a raw file
export, and figure units/scales cannot affect it. DSC also exports SVG
through the plot toolbar.

## CX-48: owner-preview interface integration
The CSV column formerly called `data_row_0based` in preview 47 is now
`observation_index_0based`, to distinguish its parsed observation index
from `source_physical_row_1based`. Values, order and units are unchanged.
DMA saved figures initially use the source's declared modulus unit, but
export remains SI. Browser acceptance compares the complete CSV before and
after switching from MPa to GPa, changing scale and hiding E″. The standalone
FTIR band and comparison/session browser gates run alongside the thermal
gate. Workspace file labels distinguish legacy-import files from guided
workspace records; sidebar selectors appear only where relevant.

## CX-49: direct entry and truthful measurement conditions
Choose the physical specimen first, then click New DMA measurement or New
DSC measurement. Exactly one measurement is created and its fresh workspace
opens, with a sample/specimen/measurement breadcrumb. These quick buttons
send no assumed conditions. The generic creation form retains optional
explicit JSON conditions for any technique, starts empty, and clears its
condition draft after successful generic creation or context changes.
Previously the example values could be stored as real conditions without
confirmation. Existing records are deliberately not rewritten; users should
check historical metadata against their actual experiment. The optional
backup verification card is below the workspace.
