# VitriFit 2.1 trial integration

Status on 2026-12-24: **blocked trial, not a candidate**. Two of the five inputs are CHANGES REQUIRED and one has no
independent verdict. No integration PR, full CI run or Windows build was started. Synthetic data only.

## Inputs

| Input | Exact head | Independent verdict |
|---|---|---|
| App #59, DMA protocols | `942b89033431d173860aaf4a6761aa09651e9c24` | **CHANGES REQUIRED**, 2026-12-24 01:58 UTC |
| App #63, tensile extension (contains #60) | `bebb9643b1e3db5badb7377f7ccad3e2ee6c9ad7` | ACCEPT, 2026-12-23 21:16 UTC |
| App #64, generic plots (contains #61 and #62) | `34b19d63e2d2af57ea76fb7fc37006324845fc3f` | **CHANGES REQUIRED**, 2026-12-24 02:05 UTC |
| Library #63, DMA-PROTO-01 | `84dc187ce600e12e4b70ac825f99b0fe3641ac9f` | **None found** |
| Library #64, MECH-TENSILE-01 | `79ed2feea98fa6f3b2a305dc94fcf9a30c040671` | ACCEPT, recorded in the reviews of app #60 and #63 |

Bases: app `develop` `c1db493f2c54fc6a9dec33173119121f50fd8aa5`, Library `main` `c063f97b15b153bbb730306b318c825b4d387ab8`.
CI on each input head was green. That does not replace a verdict.

## What blocks the candidate

1. **App #59, F1.** Holds measured at different temperatures (150 and 180 °C) are averaged without a warning. The
   measured temperature has to be shown, and the mean withheld or marked. `vitrifit_dma/protocols.py` here equals #59, so
   the defect is in this tree.
2. **App #64, histogram edges.** Values with computed steps can fall one bin too low. Reproduced here: 0 to 300 s every
   10 s gives one value per bin, the same times in minutes give 2, 1, 0, 2, 0, … .
3. **Library #63.** An independent review of the exact head is needed. The head also tracks a compiled file,
   `components/materials-analysis/dma/__pycache__/dma_protocols.cpython-313.pyc`.
4. **This integration.** The changes below are new code that no input review covers.

## How the trees were built

Both branches are `claude/trusting-planck-0r95yk`. Each tip was merged once, with its history.

| Repository | Merges in order | Tree tested |
|---|---|---|
| Library | `79929eb` (#63), `0772bac` (#64) | `0772bac` |
| App | `cf314fe` (#63), `7f7815e` (#59), `1ffce7f` (#64), then the fixes below | `f728218`, plus `validation/integration_21_browser.py` |

`git show --remerge-diff COMMIT` shows how the conflicts of a merge were resolved. `git diff 1ffce7f HEAD` shows the rest.

### Conflicts

- Library `TOOLS.json`, `TOOLS.md` and the component README: entries of both sides kept.
- Studio `server.py`, `app.js`, `index.html`: Protocols and Tensile methods both kept, as tabs and as routes.
- `App.tsx`: one listener for the embedded studio takes both kinds of transfer. Two would have used the same frame reference.
- `api.py`, `figure_composer.py`, `snapshot_panel.py`, `FigureComposer.tsx`: the notices for unqualified kinetics and unit
  evidence from `develop` and the source checks of #62 are all kept. In the merge, `_prepare` was also changed to read the
  curves of a generic plot; without this it stopped with an error.

### Changes beyond the merges

| Commit | Change | Reason |
|---|---|---|
| `34e5f64` | `tensile_workspace.py` writes `mechanics` and `cyclic` only when used | #63 added empty fields to every saved project, which failed the check of #59 that a 2.0 project saves unchanged |
| `b70cb2b` | `unit_evidence.py` also covers generic plots | A frequency column with an unproved unit had no notice in a generic plot |
| `b70cb2b` | `figure_shared.py`, `figure_composer.py` keep room for that notice | It overlapped a shared legend below the panels, and axes of a set size |
| `f728218` | `tests/test_integration_21.py`, 18 tests | 8 of them fail on the bare merge `1ffce7f` |

No scientific method was changed.

## Checks

| Check | Result |
|---|---|
| App: DMA, tensile, figure, generic plot, unit evidence, persistence and release tests | 917 passed, 3 skipped |
| Web: build; `web/tests`; `tests/js`; `test:ftir` | Pass; 60 passed; 49 passed; pass |
| Desktop unit tests | 24 run, 1 skipped, no failure |
| Server smoke, from source and from a Linux PyInstaller bundle | Pass; the new modules are in the bundle |
| Library: focused tests; toolbox up to date | 135 passed; yes |
| Vendored tools equal the Library blobs and the pins | Yes: DMA-PROTO-01 `fb487cc9…`, MECH-TENSILE-01 `9b206b67…` |
| Existing Chromium scripts, 13: protocols, tensile (2), mechanical studio, generic plots (2), FS-02, FS-04, FS-05 (2), shell, unit evidence, DMA comparison | Pass |
| `integration_candidate.py check` and `integration_entry_browser.py` | Pass, all entry points |
| `integration_21_browser.py`, new | Pass |

The new script runs one session of the built app: a hold in the embedded studio, a tensile correction, transfers from the
Figure tab and from Tensile methods, and a plot with three Y axes, all in one figure. The figure is saved, reopened after a
page load and exported to SVG, PDF, PNG and TIFF. The project file is saved, a 2.0 project is opened, and the first one is
reopened with the same results. Cyclic correction, comparison and transfer are covered by the existing tensile scripts.

## Not done

- Full Python suite of either repository, full CI, Windows bundle, native shell and installer. There is no download.
- Illustrator, Acrobat and Inkscape were not used.
- A 2.0 app that opens and saves a 2.1 project drops its protocols (noted in the review of #59, not blocking).
- Leaving the Workbook tab closes the open plot builder. #64 alone does the same.

## Next

1. New heads for #59 and #64 with a limited independent ACCEPT each, and a verdict for Library #63.
2. Merge the new heads into these branches and repeat the DMA and generic plot checks.
3. Independent review of the conflict resolutions and of the table "Changes beyond the merges".
4. Then open the paired draft PRs, run full CI once and build the Windows owner-test artifact.

To repeat the combined session: build `vitrifit2/web`, then `OUT=shots python validation/integration_21_browser.py`.
