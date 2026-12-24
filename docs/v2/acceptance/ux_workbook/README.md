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
- **Settings stay.** They are kept beside the sheets in the browser tab. A fit is still dropped when its sheet changes. Row limits, excluded
  rows and the interval belong to measurements. They are cleared, with a message beside the dataset name, when a pasted block replaces time or
  modulus values or when another time or modulus column is used. Inserted or deleted rows clear the row numbers; another time unit clears the interval.
- **Missing items** are named beside their control, instead of "Ready to prepare". A blank quantity or unit can be declared there.
- **Compact relaxation page.** The model and Fit are on the Prepare page too; table and overlay stand side by side. Defaults are unchanged.

## Fixes after the independent review of `2e813ef`

| Finding | Now |
|---|---|
| Exclusions and interval moved to other measurements | Cleared with the reason, on both relaxation pages and for every selected dataset. The temperature, single-cell edits, renames, pasting equal values, and pasting into other columns or below keep them |
| Doubtful temperature in a filename: joined or unusual hyphen, U+2212, range, `+`, "minus", kelvin, at or below absolute zero | Empty, with the reason in the Check column. Not part of "Accept all without notes" |
| Another temperature in the file | Every line outside the data is read, also one the layout takes as names or units. Different or unreadable statements give a question |
| Unknown unit in a name (`ms`, `psi`, …) against the units row | Compared as text; the unit stays empty with a question |
| Typed temperature at or below absolute zero | The file cannot be accepted |
| Blank page for files without headers | Columns are shared, and remembered, only when every column is named and the headers and number of columns are the same |
| Keyboard focus lost | Goes to Undo or Accept of the same file, to Import after "Accept all", and to the open sheet after the import |
| "Accept all" below the window | The buttons stay at the bottom edge of the window |

`ux_workbook_review_browser.py` states its expected values as literals. At `2e813ef` all four parts fail; now all 102 checks pass (`review-fixes.txt`).

## Results are unchanged

- No application Python, schema, pin, workflow or Figure Studio file changed.
- `ux_workbook_speed.py`: 18 fit requests with all cells, names, units, headers and settings, and their results, are identical between the
  baseline route and the new one. Random keys are numbered; the digests over those keys are left out.
- `ux_21_parity.py`: 32 of 32 records (20 requests, 12 files, `.vdma` and source hashes included) are identical.
- `ux_workbook_browser.py`: imported cells equal the file, the retained bytes and SHA-256 equal the original.

## Contract points for the reviewer

1. The SR-01 example said "the workbook never interprets the filename as an experimental condition". The task asks for filename proposals.
   The rule is now: never applied without acceptance. The README of that example says so.
2. `Arrhenius-160C` gives no value. The Check column asks, and "Use -160 °C" and "Use 160 °C" set it for that file only. `_-40C` is −40 °C.
3. "Accept all without notes" is one confirmation for all listed values of those files.
4. Accepted proposals, their evidence and the sample name are not written to the saved dataset, because that would change the stored format.
   The original headers and file are stored as before.

## Checks

- Fail at the baseline and pass here: every sheet edit and the reload in `ux_workbook_speed.py`.
- New: `tests/js/workbook_import_proposals.test.mjs` (in pytest through `tests/test_workbook_import_proposals.py`), `validation/ux_workbook_browser.py`,
  `validation/ux_workbook_review_browser.py`.
- Existing browser scripts that pass: `ux_21` (7 parts), `sr01`, `th01`, `th03`, `ftir01`, `fs01`, `fs03` (labels, records, sizes), `fs04` (publication, transfer), `gp01`, `integration_21`.
  All of them, the two parity scripts and the three new scripts ran again on the source with the review fixes.

## Not tested

- Native Windows window, installer, real display scaling (150 % was emulated), high contrast, screen readers, real instrument files, real users.
- At 150 % the buttons can cover file rows below the first; the number in "Accept all without notes (3)" says how many files it takes.
- A name such as `A160C` or `22,5C` gives no temperature and no question. A curve retyped cell by cell is not recognized as another measurement.
- At 150 % the fit table scrolls sideways to show τ, β and R².
- `wb02_workbook` and `actuation_cycle_comparison`, which fail at the baseline already, `cp15_unit_evidence` and the other parts of `fs03` and `fs04` were not run.
