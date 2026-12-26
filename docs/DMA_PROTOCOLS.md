# DMA Studio protocol workflows: isothermal hold, cycles, multifrequency, batch

The DMA Studio has a **Protocols** tab with five sub-views: *Isothermal hold*, *Heating/cooling cycles*,
*Multifrequency*, *Batch & replicates* and *Saved analyses*. Synthetic data only. This is draft work;
it has had no independent scientific review.

## Baselines and ownership

| Item | Exact identity |
|---|---|
| App base | #45 `claude/integration-vitrifit-2.0` at `4338d906aeef3bde4b0a269a039f1cb22b4c2870` |
| Library base | Library #58 at `a5b8d44fab4405d8740739d12459e3a679ffaa41` |
| New Library tool | DMA-PROTO-01, now Library draft PR #69, commit `256244236aae17645baef3b618c29299989c0cc4`, toolbox blob `5ae752ecae65f54104cd29b963c9db78e3af2665` (first PR #63, `84dc187`, blob `fb487cc9`) |
| App pin | `vitrifit_dma/vendor/kpa_dma_protocols.py` (same blob), recorded in `vitrifit_dma/vendor/protocol_pins.json` |

New files belong to this task: `vitrifit_dma/protocols.py`, `protocol_workspace.py`, `static/protocols.js`,
`static/protocols.css`, `vendor/kpa_dma_protocols.py`, `vendor/protocol_pins.json`, `tests/test_dma_protocols.py`,
`tests/fixtures/dma_protocols_baseline/`, `validation/dma_protocols_browser.py`.
All shared-file edits are in one commit, titled *"Wire protocol workflows into shared studio files"*:
`workspace.py`, `server.py`, `static/app.js`, `static/index.html`.
**Overlap for the integrator:** #52 (Figure Studio) also edits `vitrifit_dma/server.py` and `static/app.js`.
That branch was not modified. Figure Studio, the tensile engine, the common renderer and #45/#52 are untouched.

## CP0 inventory: what is reused, what was missing

| Need | Existing | Decision |
|---|---|---|
| Segment detection | `engine.propose_segments` → DSC-CORE-01 `studio_turning_point_hysteresis_v1` | Reused for cycles and multifrequency |
| Windows, Tα, E″ peak, E′ onset | `engine.window_from_temperature`, `tan_delta_peak`, `loss_modulus_peak`, `storage_modulus_onset` | Reused unchanged: the same definitions and windows for every cycle and frequency |
| Replicate mean/SD/n | `engine.replicate_summary` (`dma_replicate_summary_v1`) | Reused for batch summaries |
| Import, row IDs, source hash | WB-IMPORT-01 through `dataio._snapshot`, with its unit-header check | Reused. Protocol import keeps empty cells as missing (the ramp import refuses them) |
| Straight-line fit | ANA-OLS-01 `fit_xy` | Reused, inlined in DMA-PROTO-01 for the hold slope and the Arrhenius line. No new solver |
| Arrhenius of relaxation τ | REL-KIN-01 / `arrhenius_policy` | Not reused: its policy is tied to fitted τ per temperature. The frequency fit uses ANA-OLS-01 directly |
| Shear sweeps | RHEO-01 (`frequency_sweep`) | Different method (isothermal shear sweeps). Kept separate; modulus kind is declared so G′ is never mixed with E′ |
| CL-48 DMA comparison | `vitrifit2/dma_comparison.py` compares *saved research analyses* by scan role | Different surface (research DB). Not duplicated, not changed |
| Isothermal hold, gap-aware lookup | none | New pure tool DMA-PROTO-01 (Library PR #63) |
| Cycle, multifrequency and batch workflows in the studio | none | New app modules composed from the above |

## Workflows

**CP1 isothermal hold.** Import a time-sweep export. Map elapsed time, temperature, E′/G′, E″/G″, tan δ,
and declare each column's unit separately (for example E′ in MPa and E″ in kPa); nothing is guessed. Choose
the signal, hold start, duration, reference time and value rule. The value rule is either the *measured row
only*, or *linear between two acquisition-adjacent measured rows no further apart than a declared step*.
Optional: evaluation times, a slope interval, a temperature set point and a drift limit. Output for every
row: M/Mref, retention %, absolute and relative change; values at the chosen times and at the end of the hold;
the observed OLS slope (Pa/s and % of Mref per hour, with SE); the temperature range and the largest deviation
from the set point; missing rows, repeated times, time reversals and gaps. Rows are never reordered. There is
no extrapolation and no claim about degradation.

**CP2 cycles.** Works on DMA ramp samples. On your threshold, segments are labelled H1, C1, H2 … Choose the
cycles, a role (e.g. *before hold* / *after hold*) and at most one reference per direction. Choose common
temperatures with a value rule and largest step, plus Tα / E″-peak / onset windows. The same windows apply to
every cycle. Heating is never compared with cooling: a cross-direction reference is refused. The table
reports differences against the same-direction reference only. Descending and irregular ramps are handled,
since the window rule follows each segment's own direction. The CSV export holds sample, file and data
SHA-256, row range, direction, label, threshold, rule, step, definition and value with its source rows.
A selected cycle is bound to the rows it was proposed with. The UI keys a selection by sample, segment number
and row range. Editing the threshold blocks *Compare* until segments are proposed again. After a new proposal,
only segments with the same rows stay selected. The server refuses an entry whose segment now spans other rows,
and names both ranges. The comparison shows the rows each cycle used. (Review F2.)

**CP3 multifrequency.** Either one export with a frequency column (rows grouped by exact frequency value,
interleaved acquisition supported), or DMA ramp samples whose frequencies you declare. Frequency is given in
Hz or rad/s; the strain/amplitude column is reported per frequency. Tg definitions are Tα and the loss-modulus
peak, with optional per-frequency windows; you can exclude a frequency. The Arrhenius line
(ln f = ln A − Ea/RT, both parameters free; fixing a parameter is not offered) is fitted only when you choose
the model, the definition and the points. It shows Ea, SE, a Student-t 95 % interval, ln A, R², residuals,
warnings, assumptions and limits. If any selected point is excluded, invalid or mixes directions, or there are
fewer than three points, the fit is **deferred** with the reason; measured comparisons remain shown.
Tensile/flexural E′ is labelled separately from shear G′.

**CP4 batch.** The *ramp* batch takes the recipe confirmed on one sample and applies it to the samples you
select, with an expected direction that you must state. The *hold* batch takes the settings of a saved hold.
The preview shows each sample's segment, resolved window rows, declared units, results and reasons. You can
adjust a sample (segment, or hold start/duration/reference) or exclude it with a reason. An invalid sample gets
an actionable reason (e.g. *"Segment 0 is cooling; adjust this sample to segment 1"*) and the others are
unaffected. Summaries give mean, sample SD (n−1), n and every individual value. *Apply* commits only valid
samples. It is refused if anything (data, a sample's recipe, the settings) changed since the preview.
A hold summary pools a result only across samples with the same physical conditions. These are the hold start,
end and reference time (plus the evaluation time or slope interval for those results), compared in seconds, and
the set point, compared in °C. "60 min" and "3600 s" therefore pool, and so do 150 °C and 423.15 K. A different
end time, a different reference, the same number in other units, or 150 °C against 150 K does not pool. Then the
mean and SD are withheld with a reason that lists each sample's canonical value, and the individual values are
kept. The comparison tolerance (relative or absolute 1e-9) absorbs only unit-conversion roundoff. The summary
and its CSV row carry the pooled conditions. (Review F1.)

**Measured hold temperature** (`protocol_hold_temperature_v2`). The set point is what was typed, not what was
measured, so the measured column is compared as well:

- For each sample, the mean over the rows and the lowest, highest, first and last temperature are taken from the *hold rows*
  only (first to last row of the hold window), in °C. The preview, the CSV and JSON exports and an opened saved
  analysis show them with the row range, for a single hold and for a batch. If some hold rows have no temperature,
  the count is shown.
- For each of the five numbers, the spread is the largest minus the smallest value across *all* pooled samples
  together, not between neighbours. A flat 150 °C hold and a 120–180 °C drift have the same mean but do not match,
  and neither do a hold drifting from 120 to 180 °C and one drifting from 180 to 120 °C (first and last differ).
- Any difference withholds mean, SD and n, with each sample's temperatures in the reason. Individual values are kept.
- You can enter a tolerance: a temperature difference in °C (the same number in K). Holds are pooled if every
  spread is at most this value. The field starts empty and VitriFit suggests no value, because an acceptable
  difference depends on the material and the property. Real controlled holds always scatter a little, so they need
  a tolerance to be pooled. The tolerance is saved with the batch and shown beside the result and in the exports.
  Changing it marks the preview out of date. Negative, infinite or non-numeric entries are refused.
- If only some samples have a measured temperature, the result is withheld, with or without a tolerance. If none
  has one, the holds are pooled as before, and the result says that temperature was not compared.
- An absolute 1e-9 °C counts as equal. It covers only the rounding of 423.15 K − 273.15 and of the mean over the
  rows (about 1e-13 °C); no thermometer resolves it.
- Limits: the course between the first and the last temperature is not compared, and the mean is per row, not weighted by time.
- A batch saved before this check (up to `942b890`) that averaged holds which do not match is listed as *withheld*,
  with export disabled. Its record is not changed. *Review & confirm* keeps the individual values and withholds the
  means; to pool with your own tolerance, preview a new batch. Other old batches stay *current*.
  (Review F1, remaining part.)

**Saved analyses and stale results.** Every saved analysis stores its settings and a digest of each source.
If a source is removed or changed, the analysis is shown as *stale*: results and export are withheld until
*Review & confirm* succeeds on the current data. Saved analyses export as CSV (settings, sources, warnings and
limits in the header) and JSON. `.vdma` projects store the protocol files' original bytes and recompute on
open. Projects without protocol data keep exactly the #45 layout.
The Protocols tab reloads its state whenever it is shown, and fetches the open analysis again. Every draft
preview records the server's source revision: a digest of protocol datasets, studio traces and recipes. An edit
in the DMA ramp tab therefore marks saved analyses stale (with *Review & confirm*) and marks draft results out of
date. Draft inputs are kept. Marking a result out of date only shows the banner and disables Save/Apply; it never
rebuilds the form, so typing keeps focus. (Review F3, F4.)

A saved analysis whose sources are unchanged but which cannot be recomputed is listed as *withheld* with its
reason, never as *current*, and its export is disabled. The main case is a cycle analysis saved before row binding
(#59 up to `035ebed`, never released), which has no recorded rows ("Confirm the rows…"). *Review & confirm*
cannot restore it, because rows are never filled in for a stored selection. Instead *Re-select cycles* loads its
saved settings into the cycles form and lists the earlier selection as text only, with nothing ticked. The
researcher proposes segments, ticks the cycles and references again, compares, and *Save as P…* replaces the
same analysis ID. Replacing is refused for an unknown ID or a different kind. The project's file bytes and the
other analyses are unaffected. (Review R1.)

## Withheld on purpose (known limits)

- No extrapolation, smoothing, interpolation across a missing row or an over-step gap, and no sorting of rows.
- No degradation, cure or network-rearrangement claim from a retention or slope; no rate law or lifetime.
- No WLF/VFT, time–temperature superposition, mechanism or uniqueness claim, and no automatic model or point
  selection. The Arrhenius interval leaves out the uncertainty of the transition temperatures and of their
  definition and windows, and treats 1/T as exact.
- Tα and peak temperatures are observed rows (no peak interpolation), so they are quantised by the
  temperature step. The demo's Ea (307 kJ/mol, generated from 300 kJ/mol) shows this.
- Cycles in one acquisition are not independent replicates. Amplitude and rate differences are reported, not
  corrected.
- Studio ramp samples count as tensile/flexural E′. Network density stays in the ramp tab (tensile E′ only).
- Plots in the Protocols tab are inspection views. Publication figures go through the Figure tab / Figure
  Studio; transferring protocol tables into Figure Studio is left to the integrator (#52 onward).

## Review backlog (not fixed here, documented)

**N1 to N4 are closed** by the re-pin to Library #69 (`vitrifit-dma-protocols-2`), and N6 as far as the fit names windows that
differ; N5 stays in Library #63. The new behaviour and the handling of older projects are in
`docs/v2/acceptance/final_21/LEDGER.md`. The list below is the state before.

From the independent review of `6c2c338` (non-blocking):

- **N1. Repeated crossings with an exact row** (Library `dma_protocols.py`, `value_at`): `linear_consecutive`
  withholds a value that is crossed more than once, but an exact measured row bypasses that check. For
  x = 0, 10, 20, 5, 15, 25, the value at x = 10 is returned as valid.
- **N2. Decimal hold limits:** start + duration can round just below the last row, so the row is left out
  (e.g. start 0.1, duration 4.1 min and the 4.2 min row). The app now names such a row in a warning. The cause is
  in the Library.
- **N3. Slope range:** the app now also reports the measured interval of the slope rows, and warns when the data
  cover only part of the chosen one.
- **N4. Duplicate IDs:** closed. The batch refuses the same sample twice.
- **N5. Compiled file in Library #63:** `components/materials-analysis/dma/__pycache__/dma_protocols.cpython-313.pyc`.
  Library #63 is kept unchanged in this round, so it still needs removing there. The app branch tracks no
  compiled files.
- **N6. Multifrequency UI:** per-frequency windows can be set for Tα only, and E′ onset is reachable only through
  the API. The multifrequency segment is chosen by typed number with a threshold, like cycles before F2. Its
  result JSON records the rows used, but the segment is not yet bound to a confirmed proposal.


## Verification (local, Linux, Python 3.13.18, numpy 2.5.5, scipy 1.18.1)

| Check | Result |
|---|---|
| Library `tests/test_dma_protocols.py` (9 closed-form tests) + `test_toolbox.py` and build guards | 82 passed (with toolbox tests); `build_toolbox.py --check` clean |
| App `tests/test_dma_protocols.py` (46 tests: CP1–CP4 closed forms, F1 pooling mismatches, measured hold temperatures and mixed-unit positive control, F2 row binding, R1 withheld old cycle records and in-place re-selection, stale, persistence, HTTP, ASGI, #45 parity and its comparison rule) | 46 passed on Python 3.11/numpy 2.4.6/scipy 1.17.1 and Python 3.13/numpy 2.5.5/scipy 1.18.1 |
| #45 parity | `baseline_45.vdma`, `baseline_45_results.csv` and `.json` were written by 4338d906 code; the fixture is unchanged. The re-saved project, its bytes and its hash match exactly, with no `protocols` key. In the same setup, 4338d906 and this branch give byte-identical `.vdma`, results CSV and analysis JSON in all 14 setups tried: Python 3.11/numpy 2.4.6 and Python 3.13/numpy 2.5.5, each under 7 `OPENBLAS_CORETYPE` kernels. Between setups, and between CI runner CPUs, only values from the ANA-OLS-01 fit (or computed directly from it) change in their last digits, by at most 3.2e-13 relative. These values are fit statistics, the heating rate, the rubbery slope, the E′ onset, the tensile modulus fit and the replicate mean/SD of those labels. The test compares them at 1e-10 relative; everything else (structure, line endings, hashes, row ids, all other numbers) must match exactly |
| Full repository suite `python -m pytest` | 3124 passed, 4 xfailed, 0 failed, locally on Python 3.13 with the measured-temperature check. Before it: 3104 passed, 4 xfailed on both Python versions (in a parallel run `tests/test_app_workflow.py` hit its 60 s AppTest timeout under CPU contention; it passes alone in 25 s) |
| Chromium end-to-end `python -m validation.dma_protocols_browser` (preinstalled Chromium, Playwright 1.66) | 15/15 PASS (see below). The same script on `035ebed` fails at the first typed setting after a preview (F4) |
| Embedded full-profile React mount in a browser | **Not run** (needs `npm ci && npm run build`). The ASGI mount's protocol routes and static files are covered by a pytest |
| Windows package | **Not built** (Linux session). `VitriFit2.spec` already copies `vitrifit_dma/static`; the new modules are imported statically |

The Chromium run covers: the tab and demo; a hold refused for a missing choice; hold retention, drift and
missing-row warnings, a stale banner after an edit, and save; cycles proposed as H1/C1/H2, a missing step
refused, same-direction comparison, overlay, and save; multifrequency with no fit until a model is chosen,
then Ea, then a deferral after an exclusion; batch requiring a direction, an exclusion with a reason, a stale
preview refused after a recipe change, and apply; CSV/JSON export of all four kinds; a removed source
withholding results and export; a `.vdma` round trip with all analyses current; and an import refused for a
conflicting header unit. Settings are typed key by key, and each field must keep focus and the whole value.
Review additions:
- **F1:** three hold files imported in s/°C and min/K. Equal physical holds pool (64 %, n = 2, end 3600 s). A
  10 min hold withholds the mean and SD with the reason in the UI and in the exported CSV, and its individual
  value (94 %) is kept.
- **F1, measured temperature:** holds at 150 and 180 °C (set point empty) show both temperatures and withhold the
  mean. −5, abc, Infinity, NaN and "1,5" are refused as a tolerance, 29.9 °C still withholds, and 30 °C pools
  (67 %, SD 4.243, n = 2) with the tolerance in the page, CSV and JSON.
- **F2:** a new threshold blocks *Compare* until segments are proposed again. The selection is not carried to
  other rows, and the server refuses moved rows.
- **F3:** removing a Tα window in the DMA ramp drawer marks the saved batch and a draft comparison stale.
  Export is withheld, inputs are kept, and the batch is then confirmed on the current data.
- **R1:** a project whose cycle analysis has no recorded rows lists it as *withheld* with export disabled and no
  confirm button. *Re-select cycles* loads the settings with nothing ticked. After proposing, ticking, comparing
  and saving, the same P2 is *current* with its rows recorded, and the analysis count is unchanged.

## Review checklist

- [ ] Definitions and limits wording (`protocols.DEFINITIONS`, DMA-PROTO-01 header)
- [ ] `value_at` semantics: exact row vs adjacent-row interpolation, declared step, missing rows
- [ ] Hold normalisation, slope units, drift basis (set point vs range)
- [ ] Cycle labels H/C, same-direction references, relative differences only for values at a temperature
- [ ] Multifrequency grouping by exact frequency value; deferral rules; E′ vs G′ labelling
- [ ] Batch: expected direction, per-sample adjustments, exclusions, n/SD semantics, stale-preview refusal
- [ ] Stale detection digests (data SHA-256; recipe for ramp batches; canonical numbers)
- [ ] Integration overlap with #52 in `server.py` / `app.js`
- [ ] Measured hold temperature: definition, no suggested tolerance, wording of the reasons
- [ ] F1 pooling key and conditions; F2 row binding; F3 source revision; F4 no-rebuild dirty marking
- [ ] R1 withheld status for non-stale analyses that fail to recompute; in-place re-selection of old cycle records
