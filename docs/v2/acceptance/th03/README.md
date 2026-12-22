# TH-01 to TH-06 · TGA and DSC checkpoint

States: TODO, IN_PROGRESS, IMPLEMENTED, DEVELOPMENT_CHECKED, BLOCKED, QUALIFICATION_PENDING.
DEVELOPMENT_CHECKED means the listed development checks passed on synthetic data. It is not scientific qualification.

| WP | State | Result |
|---|---|---|
| TH-01 recovery | DEVELOPMENT_CHECKED | TGA part of archived TH-02 recovered. FTIR part left in the archive. |
| TH-02 TGA tools | DEVELOPMENT_CHECKED, QUALIFICATION_PENDING | Library TGA-CORE-01 |
| TH-03 TGA workbook | DEVELOPMENT_CHECKED, QUALIFICATION_PENDING | Quick Analysis and saved samples, revisions, comparison, Figure Studio |
| TH-04 DSC tools | DEVELOPMENT_CHECKED, QUALIFICATION_PENDING | Library DSC-CORE-01. Midpoint, and onset/endset by manual or inflection tangent |
| TH-05 DSC workbook | DEVELOPMENT_CHECKED, QUALIFICATION_PENDING | Cycles, Tg, ΔCp, melting, crystallization, cold crystallization, ΔH area |
| TH-06 consistency | DEVELOPMENT_CHECKED | Shared plot, results, comparison, units and saved-revision path for DMA, DSC and TGA |

## Baselines

- VitriFit `ab7d22a4de64b418031352cc420308f125e0709e` (same tree as develop `7db03ec`). Archive read: `246185fb4c0ddfe42abae657d85e7584a12fdc1a`.
- Library `499e6c1ce234b2659279b90aa057faf85705392a`. Pinned tool commit and branch head `92b4a69283449edbbfc369d28bdcd2123c34b994`.
- VitriFit implementation of the 2026-12-22 decisions: `0d95e985a8ce7815bb4edfada88f8c5987b65162`. Before them: VitriFit `b963e999c1ffdf464315907d3afa974698ce7322`, Library `9ed971728ff5fed1291f89718a629b8c1c5b5f95`.
- Branch in both repositories: `claude/elegant-volta-x7cs7a`. The PR shows the latest commit.

## Reuse matrix

| Item | Class | Note |
|---|---|---|
| Workbook import, sheets and revisions | REUSE_UNCHANGED | WB-IMPORT-01 wiring belongs to the Stress Relaxation PR |
| TGA CL-14, CL-18, CL-27 engines | EXTRACT_FROM_VITRIFIT | Now one vendored file. The old modules re-export it, so the standalone TGA page uses the same core |
| DSC segments, midpoint, endpoint peak | EXTRACT_FROM_VITRIFIT | Same arrangement. DMA functions unchanged |
| Archived TH-02 workbook TGA | REUSE_WITH_ADAPTER | `numeric_tga.py`, `SignalSettings.tsx` |
| Figure Studio snapshots | EXTEND_EXISTING_TOOL | TGA panels, mg/g/µg and per-second/per-minute display units |
| Residue at temperature, dm/dt, supplied DTG, mass basis, ΔCp, onset/endset, cycles | IMPLEMENT_MISSING_TOOL | Added to the Library, then vendored |
| ANA-OLS-01, ANA-PEAK-AREA-01 | Not substituted | Would change stored digests or tie handling. Compared numerically in Library tests |
| GI-GEOMETRY-01, GI-PICK-01 | Not substituted | The shared thermal plot already selects by workbook row |
| PUB-FIGURE-01, PUB-PREFLIGHT-01 | Through Figure Studio | Added there by the Stress Relaxation PR |

## Definitions

Preserved: `dsc_midpoint_half_step_height_v1`, `dsc_endpoint_baseline_peak_v1`, `tga_onset_tangent_intersection_v1`, `tga_onset_tangent_at_max_dtg_v1`, `tga_mass_loss_steps_v1`, `tga_dtg_three_point_v1`.
Results stored by the earlier workbook DMA/DSC version keep their digests (26 compared, identical).
New: declared mass basis, residue at temperature, three-point dm/dt, supplied DTG extremum, cycle order, two-tangent Tg onset/endset (manual), inflection-tangent Tg onset/endset, smoothed DTG by local quadratic.

## Owner decisions of 2026-12-22

| Decision | Implementation |
|---|---|
| Half-step midpoint stays the primary Tg | Unchanged. Same value and construction with or without a tangent |
| Two onset/endset methods | `dsc_tg_two_tangent_onset_endset_v1` (manual tangent) and `dsc_tg_inflection_tangent_v1`. Each has its own result names, and both can be reported together |
| Optional DTG smoothing | `tga_dtg_local_quadratic_v1`, order 2, on recorded temperature or time. Suggested window 1 °C full width. Off by default |
| Sensitivity | Every smoothed DTG and inflection tangent stores the result at 0.5, 1 and 2 °C |
| DSC passes | Minimum span 5 °C and reversal 1 °C, both adjustable. The overlay needs the user's confirmation. Rule and confirmation are saved |
| DMA reversal tolerance | 0.001 to 5 °C under Advanced. Strict by default, with a warning and saved settings |

Rules chosen during implementation:

- **Noise flag.** A smoothed result is called noise-sensitive if a compared window with enough rows gives no result, a temperature moves by more than 1 °C or DTG rates differ by more than 15%. These limits were fixed before the instrument files were analyzed. They are heuristics, not uncertainties. If rows are too far apart to compare windows, the result says "sensitivity not checked" instead.
- **Near-tied flag.** Separate DTG peaks whose rates agree within 15% are listed. This was added after one instrument file showed two peaks within 2% of each other. It changes no value.
- **Raw DTG** is flagged when its peak exceeds the median rate within ±2 °C by more than 15%. For an instrument DTG column the same check gives a warning only.
- **Gaps.** A window never crosses an excluded row or leaves the selection. Rows without a complete window have no estimate.
- **Coarse clocks.** Smoothed dm/dt accepts repeated recorded times and counts them. Three-point dm/dt refuses them.
- Result names state raw, smoothed or instrument. Flags are part of the name, so a comparison table does not mix them.

## Checks

| Check | Result |
|---|---|
| VitriFit `pytest tests` at `0d95e98` | 2323 passed, 4 expected failures, 1 failed under parallel load (`test_plateau_fitting.py`, a Streamlit page test). That file passed alone, 9 passed |
| After the last label change: thermal and TGA/DSC workbook tests | Passed |
| Frontend type check and build, `node --test tests/js/*.mjs` | Passed, 42 passed |
| `validation/th03_thermal_browser.py` (TGA and DSC, import to export and reopen) | Passed in Chromium on Linux |
| `validation/th01_workbook_browser.py` (DMA and DSC regression) | Passed |
| Library full suite at `92b4a69` | Passed in CI (Linux) |
| `validation/wb02_workbook_browser.py` | Not run to completion. It targets a panel shown in the alpha profile only |
| CI | See the pull request for the latest commit. Windows `tests` jobs can stop at the 15-minute limit, as on develop. A stopped job is not a pass. CI policy was not changed |
| Test merge with develop and the Stress Relaxation branches, both repositories | No conflicts |

Vendored files are compared with their Library blobs in `tests/test_thermal_library.py`.

## Trial with instrument exports

The owner supplied TA Instruments .xls exports: two DSC, three TGA and three DMA files. They are not stored in this repository.

| Trait in the files | Handling |
|---|---|
| Details sheet first, title above names and units | The first sheet with a table opens. The layout is recognised and can be changed |
| One sheet per DSC ramp | Later sheets with the same columns can be appended. The row range of each sheet is stored |
| Repeated temperatures while the furnace settles | The proposed region starts after them and says so |
| Isolated repeated temperature within a TGA run | Listed by row. One click excludes it for mass, thresholds, residue and steps. No bridge across it |
| `% / °C` with spaces | Accepted as `%/°C` |
| DMA temperature reversals below 1 °C | Refused by default. A declared tolerance keeps every row and is saved with the result |
| Missing cells within a DSC pass | Shown as gaps in the cycle overlay. Calculations still refuse them |

- DSC enthalpy with the integration limits stored by TRIOS: within 0.3% of the TRIOS values in both files. Peak temperatures within 0.05 °C.

### DTG against the instrument column

Peak temperature in °C and maximum loss rate in %/°C. Intervals were set by hand around each peak. Smoothing in the instrument column is unknown.

| File and interval | Raw three-point | 0.5 °C | 1 °C | 2 °C | Instrument | Flag |
|---|---|---|---|---|---|---|
| A, 150–350 °C | 309.71, 0.995 | 309.78, 0.762 | 309.71, 0.678 | 309.15, 0.651 | 306.40, 0.623 | Noise-sensitive rate |
| A, 350–420 °C | 383.24, 0.656 | 383.41, 0.636 | 383.41, 0.625 | 383.16, 0.614 | 384.99, 0.542 | None |
| B, 200–300 °C | 231.49, 0.575 | 253.24, 0.461 | 250.75, 0.455 | 251.24, 0.454 | 251.83, 0.453 | Noise-sensitive temperature |
| B, 400–480 °C | 432.57, 0.494 | 432.74, 0.473 | 432.65, 0.466 | 432.65, 0.455 | 433.66, 0.447 | Near-tied |
| C, 150–380 °C | 363.71, 0.594 | 364.38, 0.442 | 364.55, 0.419 | 365.05, 0.399 | 364.30, 0.411 | None |
| C, 380–430 °C | 399.80, 0.443 | 399.88, 0.396 | 399.64, 0.367 | No interior peak | 399.88, 0.367 | Noise-sensitive |

Over the whole run of file B, smoothing selects 432.65 °C and the instrument column 251.83 °C. The two rates differ by about 2% and the result is flagged near-tied.
Recorded time is rounded to 0.01 min in all three files, so rows repeat it. Smoothed dm/dt works and was noise-sensitive in all three.

### DSC glass transition against TRIOS

TRIOS stored only an onset, from tangents at two cursors and an inflection tangent. Baselines here were lines over the stated half-width around the same cursors. The export does not say which heating was analyzed.

| File | TRIOS onset | Second heating | First heating |
|---|---|---|---|
| D | 52.364 °C | Midpoint 59.15 °C. Inflection onset 52.46 to 52.55 °C with a 5 °C window and 51.70 to 51.80 °C with 10 °C, all flagged. Refused at 1 and 2 °C | Refused: two half-step crossings |
| E | 57.475 °C | Refused: no usable half step | Onset 80.5 to 80.6 °C, on the return of a broad endotherm. Not comparable |

- File D agrees within 0.2 °C only if TRIOS used the second heating and only with a 5 °C window. Its step is 0.024 W/g and the export is rounded to 0.001 W/g, so several rows share the steepest slope in narrow windows.
- File E is not reproduced. No setting was changed to match TRIOS.
- Some baseline widths gave no valid midpoint in file D as well (4 and 8 °C half-width).

## Known limits

- One selection, one atmosphere. Multi-gas TGA programs need separate selections.
- DSC peaks use a straight baseline through the window ends. No sigmoidal or tangential baseline and no melting onset.
- The scan rate is entered by the user and is not compared with recorded time.
- Excluded rows apply to TGA mass, thresholds, residue, steps and smoothed DTG. Raw derivatives and onsets refuse them.
- The DTG-tangent onset still uses the raw three-point derivative (CL-18). Smoothing is not offered there.
- Smoothing offers order 2 with uniform weights only.
- Large files can exceed the browser autosave space. The workbook then asks the user to save.
- The shaded enthalpy area is drawn in the workbook and is not transferred to Figure Studio.
- No ASTM or ISO conformity is claimed.

## Qualification backlog

More instrument files with vendor reference results, including TGA onset and DSC glass transition, independent recalculation, Windows and installer runs, other browsers, a TRIOS glass-transition export with the analyzed step, midpoint, endset and full heat-flow resolution.

## Next action

Owner review. Merge the Library PR first so the pinned commit is reachable from main (or repin after a squash merge), then the VitriFit PR.
