# Figure Studio audit: consolidated report (CP6)

Audited: app `develop` @ `7db03ec`, Library `main` @ `499e6c1`. Linux, Chromium, simulated data. No product code was changed.

## Verdict
**Figure Studio plots values correctly and exports sound files, but it is not yet a practical replacement for Origin.** A four-panel figure can be finished and exported at exact size with live text. Two problems should be fixed before relying on it:
- Overlaid samples cannot be told apart.
- Unsaved figure edits can be lost without warning.

No numerical error was found in any plotted or exported value.

**Smallest useful set of changes:** the two P0 items and the six P1 items. Direct editing on the figure is valuable, but it is a larger P2 project.

## Reports and evidence
| Checkpoint | Report |
|---|---|
| CP1 | [Architecture and reuse map](CP1_ARCHITECTURE_REUSE.md) |
| CP2 | [Scientific integrity, numerical matrix](CP2_SCIENTIFIC_INTEGRITY.md) |
| CP3 | [Editing and UX, ranked list](CP3_UX.md) |
| CP4 | [Four-panel composition](CP4_MULTIPANEL.md) |
| CP5 | [Export matrix and journal check](CP5_EXPORT.md) |

Sample figure: `figures/`. Annotated screenshots: `screenshots/`. Raw measurements: `evidence/`.

## How sure is each result
- **Verified** (run in the browser, or measured in exported files): every matrix row and every reproduction below, unless marked otherwise.
- **Inferred** (from source only): no reload prompt when the workbook is already saved; the causes and proposed corrections below; the independence of these fixes from module work.
- **Untested**: Windows and native builds, real instrument data, other browsers, "Saved publication figures" in depth, JPEG, transparent export from the browser, mouse trimming of relaxation data before transfer, and real journal submission.
- **Partly verified**: ACS limits were read from search excerpts of the publisher's page, because the site is blocked here.

## P0: wrong reading of results, or lost work

### P0-1 Overlaid samples are indistinguishable
- **Reproduce:** calculate DMA for two films. Send the first tan δ plot to Figure Studio, then the second, and choose "Overlay on (a)".
- **Evidence:** both curves are `#126a77` and named "tan δ" ([screenshot 1](screenshots/01_overlay_identical.png)). A reader cannot tell which film is which.
- **Files:** `web/src/FigureComposer.tsx` (~293), `figureTransfer.tsx`, `ThermalPlot.tsx`.
- **Correction:** on overlay, add the source name to any repeated label and give repeated colours an unused one. Show the source name in the curve list.
- **Accept when:** overlaying two or more samples gives unique label and colour pairs with no user edit, and coordinates and pins are unchanged.

### P0-2 Unsaved figure edits are lost without a question
- **Reproduce:** change a curve colour. Then choose a saved figure under "Reopen composition", or send a plot and choose "Start new figure".
- **Evidence:** no dialog fired and the edit was gone. A reload also lost the draft.
- **Files:** `web/src/FigureComposer.tsx` (`reopen` 167, `accept` 223).
- **Correction:** track unsaved changes. Confirm before Reopen and Start new figure, and add the same `beforeunload` guard the Workbook uses.
- **Accept when:** all three actions ask when there are unsaved edits, Cancel keeps the draft exactly, and there is no prompt after saving.

## P1: blocks finishing a publication figure

### P1-1 Tensile results cannot join a composed figure
- **Reproduce:** open the Figure tab in DMA & Tensile Studio and look for a send action. Or combine a saved tensile analysis with a transferred plot.
- **Evidence:** there is no send button ([screenshot 5](screenshots/05_mechanical_figure.png)), and the server refuses the mixture.
- **Files:** `vitrifit_dma/static/app.js` (905+), `web/src/figureTransfer.tsx`, `vitrifit2/snapshot_panel.py`, `figure_composer.py:56`.
- **Correction:** add "Send to Figure Studio" for displayed DMA and tensile curves, using the existing frozen-plot format with a source pin. Keep the rule against mixing frozen and computed panels.
- **Accept when:** the CP4 figure can be made without a CSV, and transferred coordinates equal the source values exactly.

### P1-2 Adding a panel overrides the chosen journal size
- **Reproduce:** choose Double column (170 × 140 mm), then add a panel.
- **Evidence:** the size became Custom 170 × 90 mm.
- **Files:** `web/src/FigureComposer.tsx:227-229`.
- **Correction:** set an automatic size only if the user has not chosen one.
- **Accept when:** a chosen preset or custom size is the same after adding three panels.

### P1-3 No annotations
- **Reproduce:** try to add a text label, arrow or reference line.
- **Evidence:** no such control exists.
- **Files:** `web/src/FigureComposer.tsx`, `figureTransfer.tsx`, `vitrifit2/snapshot_panel.py`. SCIPLOT-PROJECT-01 has `add_text` and `add_refline` to reuse.
- **Correction:** add text, arrow and reference line, placed by typed data coordinates first.
- **Accept when:** each survives save and reopen, and lands within 0.1 mm of its coordinate in SVG and PDF.

### P1-4 Scientific typography is limited
- **Reproduce:** look for Arial, or enter `T_g` or `10^3` in an axis title. Separately, request Arial for a computed panel where it is not installed.
- **Evidence:** only DejaVu fonts are offered and markup prints literally. The computed panel embedded DejaVu with no message.
- **Files:** `web/src/PlotProperties.tsx:5`, `snapshot_panel.py:286`, `figure_composer.py:65,486`, `publication_export.py`.
- **Correction:** offer installed Arial, Helvetica or Liberation Sans. Support a small, safe subscript and superscript syntax. Apply the existing missing-font check to computed panels.
- **Accept when:** the PDF embeds the chosen font, `T_g` renders as a subscript, and a missing font is always reported.

### P1-5 Journal preset is too wide and nothing checks the figure
- **Reproduce:** export the "ACS/RSC Single-Column" preset; also set 4 pt text and 0.1 pt lines.
- **Evidence:** the width is 240.9 pt against a 240 pt limit. The small text and thin lines give no warning.
- **Files:** `publication_export.py:29,38-40`, `PlotProperties.tsx:6-9`. The preflight already exists in `vitrifit_dma/vendor`.
- **Correction:** add an 82.55 mm ACS preset and keep 85 mm under a neutral name, so saved figures do not change. Show the existing preflight as warnings.
- **Accept when:** the ACS preset is ≤ 240 pt, 4 pt text and 0.1 pt lines each warn, and old figures reopen at their original size.

### P1-6 Missing disclosures about data
- **Reproduce:** (a) set limits that exclude a point; (b) plot a column with no declared unit; (c) send a plot from an unsaved workbook.
- **Evidence:** the figure notes were empty in all three cases.
- **Files:** `vitrifit2/snapshot_panel.py:258-270`.
- **Correction:** add a note for each case next to the existing gap notes.
- **Accept when:** the preview and saved provenance state the number of points outside the limits, "unit not declared", and "source not saved, coordinates not verified".

## P2: convenience and polish
Paths without a folder are in `vitrifit2/`; UI files are in `web/src/`.

| ID | Issue and reproduction | Evidence | Files | Minimal correction | Accept when |
|---|---|---|---|---|---|
| P2-1 | No undo: change a colour, press Ctrl+Z | CP3 | `FigureComposer.tsx` | Keep a history of the design (compare GI-TRANSACTION-01) | 20 edits undo and redo to the identical design |
| P2-2 | Figure cannot be edited directly: click a curve or drag the legend | CP3, screenshot 4 | `FigureComposer.tsx`, `figure_composer.py` | Click to select first, using GI-RENDER-01 and GI-DOM-01; drag later | Clicking a curve or axis opens its properties; a stationary click changes nothing |
| P2-3 | Manual range blanks the preview: switch Auto to Manual | Screenshot 2 | `AxisProperties.tsx`, `FigureComposer.tsx` | Fill in current limits; keep the last preview | Preview never blanks on switching |
| P2-4 | Preview scrolls away: edit right-axis ticks at 1366×768 | Screenshot 3, 42 % visible | UI stylesheet | Make the preview sticky | ≥ 90 % visible at 1366×768 |
| P2-5 | Duplicate saves: save twice | CP3 | `FigureComposer.tsx`, `api.py` | Add Save changes, rename, delete with confirmation | Saving again updates one entry |
| P2-6 | Legend: try to share or place it freely | CP3, CP4 | `figure_composer.py`, `PlotProperties.tsx` | Add a figure-level legend and more positions | One legend serves four panels without overlap |
| P2-7 | Panel tabs show only the technique: build CP4 | Screenshot 4 | `FigureComposer.tsx` | Add the source name | Two DMA panels are distinguishable |
| P2-8 | Source zoom is lost: zoom, then send | CP2 | `figureTransfer.tsx` | Offer "Use current view" | Limits match the zoom; all points are still sent |
| P2-9 | Soft preview: enlarge it | 736 × 606 px | `figure_composer.py` | Render at display resolution | ≥ 1.5 px per CSS pixel; edit still under 1 s |
| P2-10 | Dense markers hide fits: default relaxation panel | CP4 figure | `figureTransfer.tsx` | Offer marker spacing | Fit lines visible by default; no data removed |
| P2-11 | Draft export skips the source check: send an edited request | CP2; not reachable from the UI | `api.py:1034` | Verify pins, or mark the draft unverified | Altered coordinates are refused or marked |
| P2-12 | Bar chart omits n and SD meaning: export T4 | CP2 | `vitrifit_dma/figures.py` | Add an optional note or caption text | "mean ± SD, n = …" is available with the figure |
| P2-13 | Export details undisclosed: export a 20,001-point curve or an SVG | CP2, CP5 | `FigureComposer.tsx` | State that dense lines are thinned (0.164 pt maximum here) and that SVG fonts are not embedded | Both statements are visible at export |
| P2-14 | Main-path browser tests are not in CI | CP1 | `.github/workflows/v2-browser.yml` | Add `fs01` and `th01` | Both run on each pull request |
| P2-15 | Four figure paths: compare CP1 | CP1 | Several | Decide on one long-term path before adding features to the others | Written decision and migration plan |

## What can be done apart from current module work
| Work | Isolation |
|---|---|
| P0-1, P0-2, P1-2, P2-1, P2-3 to P2-7 | Composer UI and its save route only. Independent of Rheology and Stress Relaxation. |
| P1-3 to P1-6, P2-6, P2-9, P2-11 | Figure renderer and API only. No solver or scientific definition changes. |
| P1-1, P2-12 | Touches DMA & Tensile Studio. Independent of Rheology and Stress Relaxation. |
| P2-8, P2-10 | Touches shared transfer code. Coordinate with the Stress Relaxation agent. |
| P2-14 | CI change. Needs separate approval. |

Suggested order: P0-1 with P0-2, then P1-2, P1-6, P1-5, P1-4, P1-1, P1-3.

## Reproduce
From a `develop` checkout with the UI built and Playwright available, for example:
`PYTHONPATH=. python <audit>/scripts/cp2_probe.py <audit>/evidence`.
Browser scripts take evidence and screenshot folders; `cp4` also takes a figures folder, and `cp5` takes evidence and figures. The app must run on port 5173 or 8000.

Next action: the owner chooses which backlog items to implement. This audit stops here.
