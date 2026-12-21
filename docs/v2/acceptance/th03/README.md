# TH-01 to TH-06 · TGA and DSC checkpoint

States: TODO, IN_PROGRESS, IMPLEMENTED, DEVELOPMENT_CHECKED, BLOCKED, QUALIFICATION_PENDING.
DEVELOPMENT_CHECKED means the listed development checks passed on synthetic data. It is not scientific qualification.

| WP | State | Result |
|---|---|---|
| TH-01 recovery | DEVELOPMENT_CHECKED | TGA part of archived TH-02 recovered. FTIR part left in the archive. |
| TH-02 TGA tools | DEVELOPMENT_CHECKED, QUALIFICATION_PENDING | Library TGA-CORE-01 |
| TH-03 TGA workbook | DEVELOPMENT_CHECKED, QUALIFICATION_PENDING | Quick Analysis and saved samples, revisions, comparison, Figure Studio |
| TH-04 DSC tools | DEVELOPMENT_CHECKED, QUALIFICATION_PENDING | Library DSC-CORE-01. Onset/endset definition needs approval. |
| TH-05 DSC workbook | DEVELOPMENT_CHECKED, QUALIFICATION_PENDING | Cycles, Tg, ΔCp, melting, crystallization, cold crystallization, ΔH area |
| TH-06 consistency | DEVELOPMENT_CHECKED | Shared plot, results, comparison, units and saved-revision path for DMA, DSC and TGA |

## Baselines

- VitriFit `ab7d22a4de64b418031352cc420308f125e0709e` (same tree as develop `7db03ec`). Archive read: `246185fb4c0ddfe42abae657d85e7584a12fdc1a`.
- Library `499e6c1ce234b2659279b90aa057faf85705392a`. Pinned tool commit `0ac769ba44589820b7a2c87be93c15e2361e9a68`. Branch head `9ed971728ff5fed1291f89718a629b8c1c5b5f95` only reorders index entries.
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
New: declared mass basis, residue at temperature, three-point dm/dt, supplied DTG extremum, cycle order, two-tangent Tg onset/endset.

## Decisions needed

1. **Tg onset and endset.** `dsc_tg_two_tangent_onset_endset_v1` intersects a line fitted to a user-selected transition window with both baselines. The alternative is a tangent at the inflection point, which needs an agreed derivative and smoothing policy. The interface labels current values as pending approval. The Tg midpoint does not depend on this choice.
2. **Cycle naming.** A pass must reverse by at least 1 °C and span at least 5 °C. Names are shown as proposals.

3. **Smoothing for calculated DTG.** None is applied. Closely spaced data need a declared window and method, or the instrument DTG column.
4. **DMA reversal tolerance.** The opt-in limit accepts 0.001 to 5 °C and is off by default. It changes scan selection in the shared workbook code, not the DMA definitions.

## Checks

| Check | Result |
|---|---|
| VitriFit `pytest tests` at `d9bd97b` | 2314 passed, 4 expected failures |
| After the instrument-export changes: `pytest tests` | 2317 passed, 4 expected failures, 1 failed under parallel load (`test_plateau_fitting.py`, a Streamlit page test). That file passed alone |
| Frontend type check and build, `node --test tests/js/*.mjs` | Passed, 42 passed |
| `validation/th03_thermal_browser.py` (TGA and DSC, import to export and reopen) | Passed in Chromium on Linux |
| `validation/th01_workbook_browser.py` (DMA and DSC regression) | Passed |
| Library: full test suite (Python and Node) | 803 Python tests and all Node scripts passed. One browser test needed Chromium at `/usr/bin/chromium` |
| `validation/wb02_workbook_browser.py` | Not run to completion. It targets a panel shown in the alpha profile only |
| CI Windows `tests` jobs | Stopped at the 15-minute limit, as on develop. Not passed |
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
- Calculated DTG without smoothing is dominated by noise at about 0.08 °C per row. It gave higher maximum rates than the instrument DTG in all three files, and in one file a peak 100 °C away. The result now carries a warning.
- TRIOS reported its glass transition with an inflection tangent and a half-height midpoint. This is relevant to decision 1.

## Known limits

- One selection, one atmosphere. Multi-gas TGA programs need separate selections.
- DSC peaks use a straight baseline through the window ends. No sigmoidal or tangential baseline and no melting onset.
- The scan rate is entered by the user and is not compared with recorded time.
- Excluded rows apply to TGA mass, thresholds, residue and steps. Derivatives and onsets refuse them.
- Large files can exceed the browser autosave space. The workbook then asks the user to save.
- The shaded enthalpy area is drawn in the workbook and is not transferred to Figure Studio.
- No ASTM or ISO conformity is claimed.

## Qualification backlog

More instrument files with vendor reference results, including TGA onset and DSC glass transition, independent recalculation, Windows and installer runs, other browsers, owner review of the decisions above.

## Next action

Owner review. Merge the Library PR first so the pinned commit is reachable from main (or repin after a squash merge), then the VitriFit PR.
