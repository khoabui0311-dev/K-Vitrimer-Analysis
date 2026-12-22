# FS-02: Figure Studio stabilization

Base: integration candidate `claude/integration-vitrifit-2.0` @ `3283ec9` (PR #45), paired with Library #58 @ `03cb5fa`.
All data are simulated. Findings come from the Figure Studio audit on branch `claude/pensive-hawking-0f3c5m`.

| Finding | On `3283ec9` | Now | Evidence |
|---|---|---|---|
| Overlaid samples look identical (P0-1) | Reproduced: two films, one colour, one label | Fixed | [1-overlay](screenshots/1-overlay.png) |
| Unsaved edits lost (P0-2) | Reproduced: no question on Reopen or Start new figure | Fixed | [4-unsaved](screenshots/4-unsaved.png) |
| Adding a panel changes the chosen size (P1-2) | Reproduced: 170 × 140 became 170 × 90 mm | Fixed | [2-size](screenshots/2-size.png) |
| Clipped points, missing units and unsaved sources not disclosed (P1-6) | Reproduced: no notice | Fixed | [3-warnings](screenshots/3-warnings.png) |

## Behaviour
- **Overlay:** automatically generated labels gain the source name. Added curves avoid colours already in the panel, and markers follow their curve. Edited labels and all existing styles stay. Coordinates, rows, units and source pins are not touched.
- **Unsaved edits:** Reopen, Start new figure, and a plot sent over an edited computed-panel draft ask to save, discard or cancel. Saving always adds a record. The browser asks on reload or close. A newly sent plot with no edits does not ask.
- **Size:** a journal size, width, height or size-bearing style preset chosen by the user is kept. A reopened figure keeps its size unless it still has the automatic one. Without a choice, the automatic size still grows with the panels.
- **Warnings:** shown under the preview and stored in the provenance of newly saved figures as `disclosures`. Existing `limitations` are unchanged.

## Verification (Linux, Python 3.13, Chromium)
| Check | Result |
|---|---|
| `validation/fs02_figure_stability_browser.py` | Both parts pass |
| Existing browser checks `fs01`, `th01`, `th03`, `ftir01`, `sr01` | Pass |
| Focused Python tests | 174 passed, 6 of them new |
| Node tests | 47 passed, 6 of them new |
| Type check and production build | Pass |
| The audit's four-panel figure, with automatic and manual limits, rendered by base and fix | SVG, PNG, TIFF and PDF identical after removing timestamps and random SVG IDs; design and earlier provenance fields identical |
| Exported 170 × 140 mm figure, measured in each file | SVG, PDF, PNG, TIFF within 0.06 mm |
| Reopened three-panel figure | Design identical; PNG byte-identical |

```
OUT=shots python validation/fs02_figure_stability_browser.py
python -m pytest -q tests/test_fs01_figures.py tests/test_fs02_figure_disclosures.py tests/test_v2_figure_composer.py tests/test_v2_rheology_snapshot.py
python -m pytest -q tests/test_v2_figure_templates.py tests/test_sr01_relaxation.py tests/test_figure_style.py
python -m pytest -q tests/test_th01_thermal.py tests/test_th02_workbook.py tests/test_ftir_workbook.py tests/test_v2_rheology_workbook.py
cd vitrifit2/web && npm run build && node --test --experimental-strip-types tests/*.test.mjs src/*.test.mjs
```
The browser script needs the built app and free ports 5173 and 8000.

## Limits
- Not run: the full suite, Windows, native builds, other browsers, real instrument data.
- Two sources with the same name get "(2)" rather than a more descriptive name.
- Longer labels need more legend space. In a small panel the legend can cover curves; move it or shorten the labels.
- Warnings appear beside the preview and in saved provenance, not on the exported artwork.
- "Apply layout" in the computed-panel composer keeps its existing two-choice question.
- Adding a panel still resets the number of columns to at most two.
- A saved source is compared with the library when the figure is saved, not on draft export (audit P2-11).

## Overlap with other work
`FigureComposer.tsx`, `figureTransfer.tsx` and `api.ts` are also changed by the Relaxation branch (#35), already merged in the base. `figureTransfer.tsx`, where the pending R7 axis-label fix belongs, is not edited here. New logic is in `figureDraft.ts` and `UnsavedFigure.tsx`.
