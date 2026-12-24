# Faster Workbook import and relaxation series: baseline, changes and evidence

Baseline: PR #68 at `c6421ef22dab22f5ae387f5c915d199edf825860`. All data are synthetic. These are the author's own checks, not an
independent review. `AGENTS.md` is not in this baseline; the version in PR #66 was read and followed.

## Effort for three temperatures, from Quick Analysis to a calculated Arrhenius result

| Files | Use | Baseline: clicks + entries + dialogs + confirmations | Now |
|---|---|---|---|
| Units in the names, `Time (s)` | first and repeat | 16 + 5 + 3 + 1 = **25** | 8 + 0 + 1 + 0 = **9** |
| Units in their own row | first and repeat | 13 + 5 + 3 + 1 = **22** | 8 + 0 + 1 + 0 = **9** |
| Unclear name, `Modulus` | first | 13 + 5 + 3 + 1 = **22** | 9 + 2 + 1 + 0 = **12** |
| Unclear name, `Modulus` | repeat | **22** | 9 + 0 + 1 + 0 = **10** |

These are counts of a script that follows the shortest route, not times of real users. The filenames state the temperature. Without that,
one entry per file is added.

| Typed temperatures lost, of 3 | Baseline | Now |
|---|---|---|
| Edit a cell, rename the dataset or a column, change a unit | 1 each | 0 |
| Reload the page | 3 | 0 |
| Visit another workspace | 0 | 0 |

| Part of the plot on the first screen | Baseline | Now |
|---|---|---|
| 1366×768, fit overlay / Arrhenius | 27 % / 44 % | 100 % / 97 % |
| 1366×768 at 150 %, fit overlay / Arrhenius | 0 % / 0 % | 74 % / 32 % |

After Calculate the page also scrolls to the result; the numbers above are without that scroll. Full record: `comparison.txt`.

## What changed

- **Several files at once.** Each has its own row count, mapping, preview, reasons and decision. An unreadable file does not stop the others
  and can be tried again. Every row is counted as data, header, blank or left out.
- **Proposals with evidence.** Quantity, unit, temperature and sample name are read from headers, lines above the table and the filename.
  Nothing is used before the file is accepted. A later change takes the acceptance back.
- **Questions instead of guesses.** `Modulus`, two time columns, a unit stated twice differently, or two temperatures leave the field empty.
  A missing unit stays empty. Such files, and files with left-out rows, text cells, other sheets or the same content as another, are not
  included in "Accept all without notes".
- **Memory.** Settings confirmed for exactly the same headers are offered with a button. They are never applied on their own.
  Temperatures and sample names are not remembered.
- **Settings stay.** They are kept beside the sheets in the browser tab. A fit is still dropped when its sheet changes. Row limits and
  excluded rows are cleared, with a message, when rows were inserted or deleted, and the interval when its time column or unit changed.
- **Missing items** are named beside their control, instead of "Ready to prepare". A blank quantity or unit can be declared there.
- **Compact relaxation page.** The model and Fit are on the Prepare page too; table and overlay stand side by side. Defaults are unchanged.

## Results are unchanged

- No application Python, schema, pin, workflow or Figure Studio file changed.
- `ux_workbook_speed.py`: 18 fit requests with all cells, names, units, headers and settings, and their results, are identical between the
  baseline route and the new one. Random keys are numbered; the digests over those keys are left out.
- `ux_21_parity.py`: 32 of 32 records (20 requests, 12 files, `.vdma` and source hashes included) are identical.
- `ux_workbook_browser.py`: imported cells equal the file, the retained bytes and SHA-256 equal the original.

## Contract points for the reviewer

1. The SR-01 example said "the workbook never interprets the filename as an experimental condition". The task asks for filename proposals.
   The rule is now: never applied without acceptance. The README of that example says so.
2. `Arrhenius-160C` is proposed as 160 °C. The note beside it says that the hyphen is read as a separator. `_-40C` is −40 °C, `140-160C` gives nothing.
3. "Accept all without notes" is one confirmation for all listed values of those files.
4. Accepted proposals, their evidence and the sample name are not written to the saved dataset, because that would change the stored format.
   The original headers and file are stored as before.

## Checks

- Fail at the baseline and pass here: every sheet edit and the reload in `ux_workbook_speed.py`.
- New: `tests/js/workbook_import_proposals.test.mjs` (in pytest through `tests/test_workbook_import_proposals.py`), `validation/ux_workbook_browser.py`.
- Existing browser scripts that pass: `ux_21` (7 parts), `sr01`, `th01`, `th03`, `ftir01`, `fs01`, `fs03` (labels, records, sizes), `fs04` (publication, transfer), `gp01`, `integration_21`.
  On the final source `faab261d4bb9`: `sr01`, `th03`, `ux_21` states, `ux_21_parity` and both new scripts. The others ran one or two commits
  earlier; the source changes since then are two display texts and when the preview curve is recalculated.

## Not tested

- Native Windows window, installer, real display scaling (150 % was emulated), high contrast, screen readers, real instrument files, real users.
- At 150 % the fit table scrolls sideways to show τ, β and R².
- `wb02_workbook` and `actuation_cycle_comparison`, which fail at the baseline already, `cp15_unit_evidence` and the other parts of `fs03` and `fs04` were not run.
