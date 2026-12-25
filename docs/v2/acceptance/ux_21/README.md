# First-use workflow of the 2.1 draft: findings, changes and evidence

Baseline: PR #67 at `6f7e4fbbf02a07896b5a7d52d850e4d029b31eea`. First interface source: `208a1041dd03`. Source after the review: `4b2e10655031`, after the second review: `3d5643dcf32c`; other
commits on this branch add only checks and evidence. All data are synthetic. These are the author's own checks, not an independent review.

## Findings and what changed

| # | Reproduce at the baseline | Now |
|---|---|---|
| U1 | Quick Analysis shows 4 tools. Stress relaxation, DSC, rheology and plotting are only named in a paragraph. | Eight cards: seven techniques and Plot data. Each opens an existing tool. Second routes (one saved DMA scan, TGA and FTIR file previews) are links on the card. |
| U2 | Send a plot, leave, press Figure Studio: the legacy settings form opens and the draft seems lost. | Figure Studio opens Figure Composer with the draft. The old page is "Legacy publication figures". |
| U3 | The empty composer is a long form without guidance. An open transferred figure has no way to start a new one. | "Start a figure" lists the four sources and saved figures. "New figure" is always there and asks before it drops edits. Page size and layout templates are closed until used, then stay as left. |
| U4 | Set up a plot or an analysis in the Workbook, visit another page, return: the tool is closed and its settings are gone. | The last workbook and the DMA & Tensile Studio stay open while other pages are shown. |
| U5 | Nothing says what a backup covers, or which version runs. | "Where is my work saved?" on every page: scopes, backup coverage, version and source commit. |
| U6 | Nothing says that 2.0 drops parts of a 2.1 `.vdma` file when it saves it. | The studio names the affected parts after saving or opening such a file. |
| U7 | "Temporary", "Preview", "⚠ stale" and "unqualified" are used side by side. | Labels Draft, Current, Stale, Withheld and Exploratory stand beside the unchanged specific text. |
| U8 | With plain sheets, the workbook library cannot create a project or sample. | It can. |
| U9 | After choosing a technique nothing says which data it needs. | A "Next step" line names the columns and leads to the tool. It sets nothing. |

Also changed: fits saved in a workbook are offered in the composer without a page reload.

## Changes after the review of `52a0010`

- "Current" was said of every saved result. Now an FTIR result whose sheet was edited, a regression with a superseded fit and a figure
  with superseded fits are "Stale", also when the fit changes on another page while they stay open. A saved figure is only called
  current when all its panels hold fits, because nothing else is compared with its source.
- A technique chosen during a calculation, save or import opens when that has finished. An unsaved result of the earlier technique
  is then dropped, as when another technique is chosen in the toolbar.
- "Contains 2.1-only parts" stays after the page is reloaded.
- The `states`, `composer` and `studio` parts of `ux_21_browser.py` cover this and fail on the reviewed version. Screens:
  `ftir-stale`, `kinetics-stale`, `late-result`. The parity comparison was repeated: 32 of 32 identical.

## Changes after the second review, which accepted `c6421ef`

- Renaming a sheet or a column no longer makes its FTIR result stale. A changed cell, quantity or unit does.
- A calculation, save or import that fails after another tool was chosen gives its reason in the tool that opens.
- The `keyboard` check listens for the file chooser from the start, because it sometimes missed it. It passed 7 of 7 runs.
- The `states` part covers the first two and fails on `c6421ef`. Parity was repeated: 32 of 32 identical.

## Results are unchanged

- No Python file of the application changed: `git diff --stat 6f7e4fb -- 'can_relax/**' 'vitrifit2/*.py' 'vitrifit_dma/*.py'` is empty.
- `validation/ux_21_parity.py` drives the same session in both versions: workbook DMA scan, two relaxation fits, synthetic
  DMA and tensile project, four saved figures. All 20 requests with their responses, and all 12 files (JSON, CSV, SVG, `.vdma`), are
  identical, SHA-256 source values included. Server identifiers, times and random SVG names are masked. Record: `parity.txt`.
- A project saved by this version was opened and saved with the code of `develop` (`c1db493`, 2.0): the protocols and the tensile
  corrections were gone, samples and data hashes were the same. Cyclic tests were not part of that trial.
- The 2.0 file `tests/fixtures/tensile_v45_demo.vdma` opens with the same data hashes.

## Checks

- `validation/ux_21_browser.py`: technique routing, kept settings, composer, compatibility notice, 1366×768 and 1920×1080 at
  100, 125 and 150 %, and import to figure with the keyboard. All seven parts pass.
- Existing browser scripts: all that pass at the baseline pass here. These do not pass at the baseline either:
  `wb02_workbook_browser` and `actuation_cycle_comparison_browser` look for elements that no longer exist. `fs05_studio_browser` misses a
  preview time limit when four scripts share the machine; alone, that part passes in both versions (median 1146 ms before, 1136 ms now).
  `cp15_unit_evidence_browser` and `integration_entry_browser` need arguments and were not run.
- Existing scripts changed only where the interface did: the "Figure Composer" name, one label, the closed templates section, and
  one step because the studio now returns to the page a plot was sent from.

## Not tested

- Windows: the native window, WebView2, the installer, real display scaling, high contrast and screen readers. Scaling was
  emulated in Chromium on Linux.
- Real instrument files and large real projects. No first-time researcher has tried it yet.
- `.vdma` files: the library backup still does not contain them; the interface only says so.
- The version shown is `2.1.0-draft`. The installer, native window title, `/api/health` and `app_version` in `.vdma` files keep
  their earlier values, because changing them would touch packaging or saved files.

`before/` and `after/` hold the same steps at both sizes. `03-composer-empty` is a full-page view.
