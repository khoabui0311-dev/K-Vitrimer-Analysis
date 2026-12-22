# CP1: Architecture and reuse map

Status: complete. Read-only inspection plus the existing test and browser gates.

## Identities
| Item | Value |
|---|---|
| App baseline | `develop` @ `7db03ece91e1172284259defcbaa5ffbc7af36f7` (2026-12-21) |
| Library | `main` @ `499e6c1ce234b2659279b90aa057faf85705392a` (2026-12-18) |
| Library commit pinned by the app | `35f4fb289c465569432caa860de152a3ffbf57c1`; all 8 vendored files are byte-identical to Library `main` |
| Environment | Linux, Python 3.13, Matplotlib 3.11.2, NumPy 2.5.5, Node 22, Chromium (Playwright). Not Windows |

Instructions read: Library `AGENTS.md`, `SHARED_GRAPH_CONTRACT.md`, `FIGURE-STUDIO-P0.md`; app `README.md`, `RESUME.md`, `PUBLICATION_COMPOSER.md`, `CX52_GUIDED_PUBLICATION.md`. The app has no `AGENTS.md`/`CLAUDE.md`.

## Four separate figure paths
| # | Path (UI) | Renderer | Sources | Edit model | Save / export |
|---|---|---|---|---|---|
| A | **Transferred plot**: "Send to Figure Studio" → Multi-panel Studio (`FigureComposer.tsx` 281-436, `PlotProperties.tsx`) | `figure_composer.py` + `snapshot_panel.py` | Frozen coordinates from Workbook, workbook relaxation/kinetics, workbook DMA/DSC | Per curve, axis and panel; live preview | `figure_compositions`; SVG/PDF/PNG/TIFF |
| B | **Computed panels**: Multi-panel Studio opened directly (`FigureComposer.tsx` 438-end) | same `figure_composer.py`, `material_publication.py`, `publication_export.py` | Saved runs, sessions, thermal and tensile analyses, by ID | Global style only; no axis limits/titles, no curve colour; manual preview | same table; adds JPEG, CMYK |
| C | **Saved publication figures** ("Figure Studio" tab, `App.tsx` 929+) | `publication_export.py`, `thermodynamic_figures.py` | Relaxation fits only | v1 `pub_*` keys; one panel | `figures` table |
| D | **DMA & Tensile Studio → Figure** (iframe, `vitrifit_dma/static/app.js` 905+) | `vitrifit_dma/figures.py` + vendored `kpa_pub_figure`, `kpa_sciplot`, `kpa_journal_preflight` | `.vdma` project | Templates F1-F4, T1-T4; one figure | `.vdma` file, outside the library ZIP |

Rules that separate them: A and B panels cannot share a figure (`normalize_design`: "Keep frozen plots separate from panels calculated on demand"). D has no transfer into A or B.

## Data flow of path A (the main path)
`plot in workspace` → `SendToStudio.capture()` deep copy → `Snapshot {axes, traces[x,y,rows,units,pin]}` → `POST /figure-compositions/preview` (110 dpi PNG) → `POST …/export?fmt&dpi` or `POST /figure-compositions` (render check + `verify_sources`) → SQLite.
- Selection and fitting live in the source workspace. The composer has no analytical selection and no solver call.
- Unit conversion and log masking happen at draw time; stored coordinates are not edited.
- `verify_sources` compares coordinates with the pinned source **on save only**. Draft export and Data JSON are not verified.

## Reuse map
| Capability | Already in the app | Already in the Library, unused by paths A/B |
|---|---|---|
| Exact mm size, constrained layout, clipping check | `figure_composer.py` | PUB-FIGURE-01 (used by D) |
| Journal preflight | D only | PUB-PREFLIGHT-01, already vendored |
| Pixel ↔ data, hit boxes, drag threshold | D's interactive graph | GI-GEOMETRY-01, already vendored |
| Curve picking | D's tensile graph | GI-PICK-01, already vendored |
| Hit boxes from the rendered figure | none | GI-RENDER-01 `render_bridge.py`; SciPlot `render_graph` |
| Overlay, drag, double-click routing | none | GI-DOM-01 `overlay.mjs` |
| Undo/redo of presentation edits | none | GI-TRANSACTION-01 `transactions.py` |
| Rubber-band zoom of the figure | none | GI-VIEWPORT-01 / GI-RANGE-01 |
| Text annotations, reference lines | none | SCIPLOT-PROJECT-01 `add_text`, `add_refline` |
| Style transfer | presets by curve order | GI-FORMAT-01 by stable ID |

Library status: these GI components are marked experimental. Their own records state that native browser navigation is not verified. Treat them as candidates.

## Duplicate or missing
- Duplicate: three style vocabularies (`pub_*` composer, `pub_*`/`eyr_`/`vh_` v1, `vitrifit_dma` format), three save locations, and two navigation entries inside "Figure Studio".
- Missing in every path: annotations, undo/redo, direct manipulation of the rendered figure, shared legend, per-panel sizing. FTIR and TGA have no transfer.
- CI gap: `validation/fs01_figure_browser.py` and `th01_workbook_browser.py`, the only browser gates for path A, are not in `.github/workflows/v2-browser.yml`.

## Baseline verification
- 184 existing figure/publication/thermal/axis tests passed.
- Browser gates `fs01`, `th01`, `mechanical_studio` passed on ports 5173/8000. Other ports return 403 by the app's origin guard; this is intentional.

Next action: CP2 numerical probes on paths A and B, then the DMA/tensile path D.
