# DMA Studio protocol workflows: isothermal hold, cycles, multifrequency, batch

The DMA Studio has a **Protocols** tab with five sub-views: *Isothermal hold*, *Heating/cooling cycles*,
*Multifrequency*, *Batch & replicates* and *Saved analyses*. Synthetic data only. This is draft work;
it has had no independent scientific review.

## Baselines and ownership

| Item | Exact identity |
|---|---|
| App base | #45 `claude/integration-vitrifit-2.0` at `4338d906aeef3bde4b0a269a039f1cb22b4c2870` |
| Library base | Library #58 at `a5b8d44fab4405d8740739d12459e3a679ffaa41` |
| New Library tool | DMA-PROTO-01, Library draft PR #63, commit `84dc187ce600e12e4b70ac825f99b0fe3641ac9f`, toolbox blob `fb487cc9a8480faa8658112d1ea429d41f445b1b` |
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

**Saved analyses and stale results.** Every saved analysis stores its settings and a digest of each source.
If a source is removed or changed, the analysis is shown as *stale*: results and export are withheld until
*Review & confirm* succeeds on the current data. Saved analyses export as CSV (settings, sources, warnings and
limits in the header) and JSON. `.vdma` projects store the protocol files' original bytes and recompute on
open. Projects without protocol data keep exactly the #45 layout.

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

## Verification (local, Linux, Python 3.13.18, numpy 2.5.5, scipy 1.18.1)

| Check | Result |
|---|---|
| Library `tests/test_dma_protocols.py` (9 closed-form tests) + `test_toolbox.py` and build guards | 82 passed (with toolbox tests); `build_toolbox.py --check` clean |
| App `tests/test_dma_protocols.py` (18 tests: CP1–CP4 closed forms, stale, persistence, HTTP, ASGI, #45 parity and its comparison rule) | 18 passed on Python 3.11/numpy 2.4.6/scipy 1.17.1 and Python 3.13/numpy 2.5.5/scipy 1.18.1 |
| #45 parity | `baseline_45.vdma`, `baseline_45_results.csv` and `.json` were written by 4338d906 code; the fixture is unchanged. The re-saved project, its bytes and its hash match exactly, with no `protocols` key. In the same setup, 4338d906 and this branch give byte-identical `.vdma`, results CSV and analysis JSON in all 14 setups tried: Python 3.11/numpy 2.4.6 and Python 3.13/numpy 2.5.5, each under 7 `OPENBLAS_CORETYPE` kernels. Between setups, and between CI runner CPUs, only values from the ANA-OLS-01 fit (or computed directly from it) change in their last digits, by at most 3.2e-13 relative. These values are fit statistics, the heating rate, the rubbery slope, the E′ onset, the tensile modulus fit and the replicate mean/SD of those labels. The test compares them at 1e-10 relative; everything else (structure, line endings, hashes, row ids, all other numbers) must match exactly |
| Full repository suite `python -m pytest` | 3096 passed, 4 xfailed, 0 failed (locally on both Python versions; also on CI at 6c2c338 for Ubuntu and Windows × Python 3.11 and 3.13, with `windows-desktop` 2308 passed, 4 xfailed) |
| Chromium end-to-end `python -m validation.dma_protocols_browser` (preinstalled Chromium, Playwright 1.66) | 10/10 PASS (see below) |
| Embedded full-profile React mount in a browser | **Not run** (needs `npm ci && npm run build`). The ASGI mount's protocol routes and static files are covered by a pytest |
| Windows package | **Not built** (Linux session). `VitriFit2.spec` already copies `vitrifit_dma/static`; the new modules are imported statically |

The Chromium run covers: the tab and demo; a hold refused for a missing choice; hold retention, drift and
missing-row warnings, a stale banner after an edit, and save; cycles proposed as H1/C1/H2, a missing step
refused, same-direction comparison, overlay, and save; multifrequency with no fit until a model is chosen,
then Ea, then a deferral after an exclusion; batch requiring a direction, an exclusion with a reason, a stale
preview refused after a recipe change, and apply; CSV/JSON export of all four kinds; a removed source
withholding results and export; a `.vdma` round trip with all analyses current; and an import refused for a
conflicting header unit.

## Review checklist

- [ ] Definitions and limits wording (`protocols.DEFINITIONS`, DMA-PROTO-01 header)
- [ ] `value_at` semantics: exact row vs adjacent-row interpolation, declared step, missing rows
- [ ] Hold normalisation, slope units, drift basis (set point vs range)
- [ ] Cycle labels H/C, same-direction references, relative differences only for values at a temperature
- [ ] Multifrequency grouping by exact frequency value; deferral rules; E′ vs G′ labelling
- [ ] Batch: expected direction, per-sample adjustments, exclusions, n/SD semantics, stale-preview refusal
- [ ] Stale detection digests (data SHA-256; recipe for ramp batches; canonical numbers)
- [ ] Integration overlap with #52 in `server.py` / `app.js`
