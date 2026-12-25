# VitriFit 2.1 final candidate: resolved and deferred

Working checkpoint of the final branch. Base: #72 `0fedb5d` (Owner Preview 3, kept as fallback). Also in: #66 `0584b22` (tooling) and #73 (export and save of the current ticks).
All tests are self-checks by the author. Rows marked **Q** change numbers, units, comparisons or saved data: **independent qualification pending**.

## Owner Preview 5: re-pin only

Base: `85a5b3a` (Preview 4). Two Library files at Library #69 `2562442`, accepted in an [independent review](https://github.com/khoabui0311-dev/Library/pull/69#issuecomment-8066135718), and what the app needs for them. No other pin, feature or method. **Q: independent qualification of the app side pending.**

| Point | Before | Now | Evidence |
|---|---|---|---|
| Pins | DMA-PROTO-01 `fb487cc9`, MECH-TENSILE-01 `9b206b67` | `5ae752ec` and `4b5e83c9`, with SHA-256 and review link in the pin files | `tests/test_repin_21.py`; the blobs equal the reviewed ones |
| N2, tensile windows | A row at the typed end of a hold, tangent window or tolerance could be lost to rounding | It belongs to the window. 180 holds in s, min and h and 40 tangent windows, raw and corrected, against exact fractions | same file; 13 of its 16 tests fail with the old files |
| N1 | A measured row was read although the curve reaches that time or temperature again | Told beside the value, in the warnings and in the exports; between rows the value is withheld | same file |
| N3 | The app worked out the covered part of a slope itself | The Library reports it. Shown on the page and, new, for each sample of a batch and in its CSV | same file |
| N4 | The app checked double samples | The Library check is used as well: empty names are refused. A frequency selected twice defers the fit | same file |
| N6 | The Arrhenius fit did not say that windows differ between frequencies | The window of each point is shown and exported, and a difference is named in a warning. The windows stay the researcher's choice | same file |
| Older projects: protocols | Would have been recalculated without a word | Holds, hold batches and cycles read at a temperature are **withheld as outdated** until *Review & confirm*. Others stay current. The record is not changed | same file, `validation/dma_protocols_browser.py`; also a project written by the Preview 4 code |
| Older projects: tensile | Same | Tangent modulus, observed yield and cycles with a tolerance are recalculated and **marked** until their settings are applied or confirmed again, also after saving | same file, `validation/tensile_extension_browser.py` |
| Figures with a hold from an earlier preview | | Unchanged. A warning says that the hold is outdated | same file |

Versions: `vitrifit-dma-protocols-2`, `vitrifit-tensile-mechanics-3`, `vitrifit-tensile-compare-3`, `vitrifit-tensile-cyclic-2`.

Known limits: a project file holds settings, not old numbers, so the app cannot say whether a value really changed. A Preview 5 project opened in Preview 1 to 4 is calculated with the old rules there. Frequency windows on the page still exist for Tα only (rest of N6).

## Resolved

| Area | What was wrong | Now | Evidence |
|---|---|---|---|
| CP1 | Save, Send and export could use older ticks (#73, review 8063623301) | Every file is compared with the screen. A difference is told, also when the second store fails | `validation/studio_export_browser.py` |
| CP1 **Q** | A late request of project 1 changed project 2 (F3 / S2) | Each open project has an identity. Requests of another project are refused with 409 and a reason, in both servers | parts `late_project`, `two_pages`, `store`; `tests/test_studio_figure_selection.py` |
| CP1 **Q** | `140ºC-160C`, `140oC_160C`, `140celsius 160C` were read as one temperature (F1) | They are asked about, never filled in | `tests/js/workbook_import_proposals.test.mjs` |
| CP3 **Q** | Holds that drift in opposite directions were pooled; a sample could count twice; partial coverage was silent | Compared at both ends; refused; told | `tests/test_dma_protocols.py` |
| CP3 | Protocol results could not go to Figure Studio | Saved and current ones can, with their record | transfer part `protocol` |
| CP4 **Q** | Histogram counts in h and min could differ from the same data in ms or s | Times that are whole milliseconds are compared as such. Older figures tell when their counts change | `tests/test_final_21_figures.py` |
| CP4 | Single points between gaps vanish on a line without markers; equal names in the shared legend; caps counted as points (P2-18, P2-19) | Told; numbered; counted as error bars | same file |
| CP6 **Q** | 2.0 opened a 2.1 `.vdma` and dropped protocols, corrections and cyclic tests on save | 2.0 refuses such a file. A copy for 2.0 is a separate file that lists what it leaves out | `tests/test_project_safety.py`, checked with the 2.0 code of `develop` |
| CP2 **Q** | Measured rows beside a text column that holds one number were taken for header rows (told, but not imported) | They are data, as written. A units row with `1` stays a units row | `tests/js/workbook_import_proposals.test.mjs` |
| CP2 | FTIR failures were not named after another tool was opened | Named with sheet and reason | `validation/ux_21_browser.py states` |
| CP4 | Saving changes brought back an old figure name (P2-16); copied SVG text had `∞` before `g` (P2-17) | A name given elsewhere is kept unless another is typed; the subscript is read first | `tests/test_fs05_library.py`, `tests/test_final_21_figures.py` |
| CP5 | Open warnings shrank the figure to 292 × 188 px at 125 and 150 % | They lie over its lower part and scroll; the figure keeps 473 × 304 and 370 × 238 px | `validation/fs06_recovery_browser.py canvas` |
| CP1 | "Opened · data differ for …" could be replaced by the next preview message before it was read | A dialog that stays until it is closed | part `gone` |
| CP7 | `wb02_workbook_browser` and `actuation_cycle_comparison_browser` failed | The scripts were outdated, not the app: alpha profile, port, route, labels. Both pass with their value checks unchanged | the scripts |
| CP7 | Send, Export and the owner session were not in all checks | In the browser workflow and in `tools/verify.json` | |
| CP8 | | One session: five files, Arrhenius (Ea against the closed form), DMA, tensile, cyclic, 3Y, five panels, undo, recovery, project and figure reopened, SVG, PDF, PNG, TIFF. 1366, 1093 and 911 px | `validation/owner_preview_21_browser.py` |

Already fixed before this branch, so not repeated: #52 glyph fallback, the n = 1 error bar, the 1e308 histogram, #68 renamed sheets, #70 web tests in CI.

## Deferred

| Item | Why |
|---|---|
| Library N6, page | Windows per frequency for the loss peak, and the E′ onset, are not on the page. They would be a new feature |
| Library `kpa_sciplot.py` (#68) | Only `fit_line` changed, which the app does not call |
| Projects saved by Owner Previews 1 to 3 | 2.0 still opens them and drops the 2.1 parts. Open and save them once in this version |
| Selected rows left out can be joined by a line, without a note (#64) | Display choice for the owner |
| An older histogram loses its "counts have changed" notice when one of its options is edited (#64) | The edit is a new choice, computed with the present rule |
| The error-bar count of the export check includes bars whose point is outside the other axis (#64) | It says more, not less |
| 0 mm margin: the unit warning can touch an axis label (#67) | Default margin leaves 1.06 mm |
| "+10 rows" marks an FTIR result Stale; one extra draft copy after two failed reads | Safe side, nothing is lost |
| Five panels at 1366 × 768: the whole page is about 232 px wide while warnings are open | Fold the warnings or use "Focus figure" |

## Scientific limits

No real instrument data, no comparison with commercial software, no person on a Windows PC. Dual KWW is not qualified and fit uncertainties are too small.
The basic DMA and tensile engine, TTS and spectra still need their qualification. The four strict expected failures of the test suite are unchanged.

## Local checks on Preview 5

| Check | Result |
|---|---|
| Full Python suite, four workers | 3607 passed, 3 skipped, 4 expected failures |
| 36 browser scripts, four at a time | 36 passed |
| `tests/test_repin_21.py` with the two old Library files | 13 of 16 fail, as they should |
| Project written by the Preview 4 code (`85a5b3a`) and one by Preview 3 | Data identical; the hold, the tangent modulus and the cycles with a tolerance are named as outdated |

## Local checks on Preview 4 (`85a5b3a`)

| Check | Result |
|---|---|
| Full Python suite, four workers | 3590 passed, 1 failed, 3 skipped, 4 expected failures. The failure: the installer notice had lost a required sentence. The sentence is back and that test passes; CI runs the whole suite on the final head |
| Session parity with #72 (`ux_21_parity`, itself equal to #68) | All 20 requests and 12 files identical, apart from the new `project_token` field in three replies |
| 36 browser scripts, four at a time | 35 passed. `studio_export_browser` part `gone` failed: it waited for the message "Opened", which the next preview can replace at once. The script now waits for the reply; the part then passed 8 of 8 times in parallel |
