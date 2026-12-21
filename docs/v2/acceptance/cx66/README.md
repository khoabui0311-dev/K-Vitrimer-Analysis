# CX-66 — Studio Import Workflow and Thermal Safety

Base: accepted CX-65 `fc372d3b5c61dbb1fd5d8f735e10b6563f433293`.
CL-47 `4a9738e13606ae231c0d9a357da6b470eb99dd1f` is integrated with an attributed cherry-pick.
Exact final commit, CI runs and independent review are recorded in GitHub issue #6.

## Delivered slice

- DMA/DSC guided and legacy imports start with empty signal units. New API/workflow calls refuse omitted units; pure legacy analysis entry points require their unit argument. Existing saved records retain their original config and results. A missing stored unit is never restored with a fallback.
- Explicit °C and signal-unit confirmation precedes plotting/analysis. File, mapping, layout, unit and analysis-setting changes clear confirmation. No Kelvin/Fahrenheit conversion was introduced. Header text is a hint, including mismatch warnings; it never confirms units. The DSC heating rate is absent unless entered.
- Strict encoding/separator/decimal and numeric-block proposals implement CL-47's independent acceptance table: minimum 10 rows, tied locales and comma-only integers require manual settings, multiple blocks remain separate, physical rows and inherited verbatim headers are visible. Short runs are reported; damaged adjacent numeric rows require explicit exclusion acknowledgement. No block is automatically selected. All raw bytes remain archived.
- Unambiguous column roles are hints applied only when the user chooses a block. Source tan δ is compare-only; its maximum absolute disagreement with E″/E′ is reported without changing analysis inputs or saved results.
- Reusable explorer, central preview/plot/results and properties/action panes. Below 1440 px the source explorer becomes a drawer above the central pane. File settings, record provenance, old records and measurement creation are expandable. One plot is visible, results sit below it, and the primary action remains visible at 1280×720 and 1366×768.
- Existing segmentation, DMA/DSC numerical definitions, CSV/SVG exports, verification and immutable revisions are retained. The analysis module changes only two required keyword arguments; its calculations are unchanged.

This is a DMA/DSC import slice. FTIR, Figure Studio, comparison/statistics, new hierarchy, structured condition editing and the broader CL-46 pilot backlog are not rebuilt. Existing optional condition JSON remains available; unknown conditions are never presented as a match. No database or portable-session migration, new modality, main merge, release or paid resource is involved.

## Reproduce

Install the project's existing Python requirements plus pytest, pytest-subtests and Playwright; install Chromium. Build `vitrifit2/web` with the locked npm dependencies and `npm run build`.

```sh
python -m pytest -q --tb=short
python -m pytest -q tests/test_cl47_thermal_import_safety.py tests/test_v2_thermal_studio_import.py
cd vitrifit2/web && npm run test:ftir
# From repository root:
python -m validation.thermal_workspace_browser
python -m validation.thermal_import_studio_browser
python -m validation.studio_shell_browser
python -m validation.guided_publication_browser
```

Set `CX66_SCREENSHOTS=docs/v2/acceptance/cx66` to regenerate the six after-images with the import browser gate. It uses a fresh temporary library and only CL-47 synthetic files. It checks empty units, explicit confirmation, role suggestions, source rows 23–283, Tα = 70 °C, exact raw verification, stale-state refusal, one plot, no horizontal overflow and visible actions at both target viewports. The existing browser gate additionally exercises CP1252, BOM UTF-16, DSC Excel, legacy CSV, display-independent exports, SVG, revision restore and measurement creation.

The Windows preview workflow runs portable and installed API/native checks. Its actual WebView2 smoke now imports a synthetic Unicode-named DMA file, refuses unconfirmed units, analyses the 45 °C peak, and checks primary-action visibility/overflow at 1280×720, 1366×768 and 1920×1080 with 125%/150% WebView zoom. Zoom checks do not claim a native OS file-dialog or long-path acceptance test.

CL-47's 17 strict expected failures are promoted to passing tests; all 19 implementation adapters are active. Its oracle, fixtures and expected scientific values are unchanged. Existing regression calls now pass the units they previously relied on implicitly; their expected results are unchanged.

## Bounded fixes after Claude's exact-head review

Review [7383081412](https://github.com/khoabui0311-dev/K-Vitrimer-Analysis/issues/6#issuecomment-7383081412) covers implementation head `d0bb1b5`. Its three P2 findings and browser harness blocker are addressed on the existing CX-66 branch:

- The compact browser gate tolerates a previous gate's TIME_WAIT socket while explicitly refusing an active listener.
- Excel proposals are bound to file, format and sheet; text encoding is compared only for text imports. Changing sheets clears proposals, row selection, mapping, units and confirmation. Browser acceptance selects a single-sheet block, verifies compare-only tan δ, changes between differently mapped sheets and confirms old proposals cannot revive.
- Error and working status remain visible in the action pane when a saved record is open. Browser acceptance injects a failed integrity verification, checks its visible alert alongside the saved result, then verifies successfully against the original bytes.
- The thermal binding suite now expects an empty irrelevant DSC modulus unit, tests refusal of missing stored signal units, and runs all 14 cases through the existing `test:ftir` CI smoke entry point.
- Headers with explicit time units cannot suggest temperature. Twelve unit cases (including `min.`/`sec.`), bare lowercase `t` versus uppercase `T`, and a real Excel `t (min)`/temperature mapping exercise this guard.
- Short viewports retain a visible primary action; the browser gate also checks 1024×576, 914×512, 685×499 and 546×499, including hit-target visibility. The native Windows gate reports actual CSS viewport dimensions and action bounds for its zoom checks, so runner screen-size constraints are visible in acceptance logs. Below 760 px, the stacked layout uses a fixed action bar and reserves page-bottom space so controls remain reachable.

Claude's [bounded review 7383943866](https://github.com/khoabui0311-dev/K-Vitrimer-Analysis/issues/6#issuecomment-7383943866) verified the original requested fixes at `8f2c304`, including a sheet-binding mutation check. It identified the remaining 150% Windows zoom failure at an actual 685×499 viewport; the two sub-760 browser sizes and fixed action bar address that observed failure. Acceptance requires a new green Windows run, not the failed `8f2c304` run.

The after-images are regenerated from the bounded-fix build. Final exact-head project, cumulative browser and portable/installed Windows results are linked in issue #6; local Chromium checks alone are not reported as native Windows acceptance.

## Visual evidence

The **before** image is the user's supplied CX-65/CL-46 guided-import screenshot, copied unchanged. It is labelled as supplied evidence, not a new local capture. CL-46's original capture scripts are available on its `c8318a2` report branch. The **after** images are captured from this implementation by the reproducible browser gate above.

| Before (supplied) | After (real browser, 1280×720) |
| --- | --- |
| [Long guided-import form](before-guided-import.png) | [Import and mapping](after-import-1280x720.png) |
| | [Raw plot](after-raw-plot-1280x720.png) |
| | [Saved result and properties](after-results-1280x720.png) |

1366×768: [import](after-import-1366x768.png), [raw plot](after-raw-plot-1366x768.png), [saved result](after-results-1366x768.png).

PNG files are intentionally included as the user-requested review evidence despite the repository's general PNG ignore rule.
