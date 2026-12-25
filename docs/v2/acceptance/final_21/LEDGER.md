# VitriFit 2.1 final candidate: resolved and deferred

Working checkpoint of the final branch. Base: #72 `0fedb5d` (Owner Preview 3, kept as fallback). Also in: #66 `0584b22` (tooling) and #73 (export and save of the current ticks).
All tests are self-checks by the author. Rows marked **Q** change numbers, units, comparisons or saved data: **independent qualification pending**.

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
| Library N1 to N6 | No accepted newer DMA tool exists, so nothing is re-pinned. N2 to N4 are caught in the app; N1 and N6 (multifrequency windows) wait for the Library |
| Projects saved by Owner Previews 1 to 3 | 2.0 still opens them and drops the 2.1 parts. Open and save them once in this version |
| Selected rows left out can be joined by a line, without a note (#64) | Display choice for the owner |
| An older histogram loses its "counts have changed" notice when one of its options is edited (#64) | The edit is a new choice, computed with the present rule |
| The error-bar count of the export check includes bars whose point is outside the other axis (#64) | It says more, not less |
| 0 mm margin: the unit warning can touch an axis label (#67) | Default margin leaves 1.06 mm |
| "+10 rows" marks an FTIR result Stale; one extra draft copy after two failed reads | Safe side, nothing is lost |
| Five panels at 1366 × 768: the whole page is about 232 px wide while warnings are open | Fold the warnings or use "Focus figure" |
| `results_identical` of a reopened cyclic test compares the inputs, not the numbers | Results are recalculated on opening; a changed engine would not be named here |

## Scientific limits

No real instrument data, no comparison with commercial software, no person on a Windows PC. Dual KWW is not qualified and fit uncertainties are too small.
The basic DMA and tensile engine, TTS and spectra still need their qualification. The four strict expected failures of the test suite are unchanged.

## Local checks on the candidate

| Check | Result |
|---|---|
| Full Python suite, four workers | 3590 passed, 1 failed, 3 skipped, 4 expected failures. The failure: the installer notice had lost a required sentence. The sentence is back and that test passes; CI runs the whole suite on the final head |
| Session parity with #72 (`ux_21_parity`, itself equal to #68) | All 20 requests and 12 files identical, apart from the new `project_token` field in three replies |
| 36 browser scripts, four at a time | 35 passed. `studio_export_browser` part `gone` failed: it waited for the message "Opened", which the next preview can replace at once. The script now waits for the reply; the part then passed 8 of 8 times in parallel |
