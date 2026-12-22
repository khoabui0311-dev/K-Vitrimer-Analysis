# FS-04: Figure Studio publication workflow

Base: accepted Figure Studio correction #51 @ `62b3c4c307bff1950df740fa6c9882d179ff76c4`.
Future development, separate from the 2.0 integration candidate. All data are synthetic.

## CP0 · Matrix

One renderer (`figure_composer.render_composition`, Matplotlib) and one figure record stay in use. The browser never draws the figure. It only places handles over the rendered preview.

| CP | Audit items | Reused | Added | Accepted when |
|---|---|---|---|---|
| 1 Mechanical transfer | P1-1 | `vitrifit_dma` figure inputs, `plot_bar` (SCIPLOT-01), frozen snapshots, records | Snapshot kinds `Mechanical` and `Statistics`, a send button in the studio | Coordinates, n and SD equal the studio's; browser transfer, overlay, save, reopen, export pass |
| 2 Annotations | P1-3, P2-2 | Plot geometry (GI-GEOMETRY-01) | Text, arrow, horizontal and vertical line with stated coordinates | Position in the SVG equals the entered coordinate; data digests unchanged |
| 3 Typography | P1-4 | Matplotlib mathtext, bundled DejaVu and STIX | Sub/superscripts, italics, font list, glyph check | All four formats correct; old figures unchanged |
| 4 Layout | P1-5, P2-9 | PUB-PREFLIGHT-01, constrained layout | Column presets with sources, mm/pt, margins, gaps, panel letters, preflight | Measured sizes match; unverified rules never shown as compliant |
| 5 Editing | P2-1, P2-2, P2-7 | Draft state and save guard from #47/#51 | Undo/redo, duplicate, named panel tabs, handles | Failed or cancelled edits keep the draft |
| 6 End to end | P0–P1 | `mechanical_studio`, `fs01`–`fs03` checks | Four-panel case through the UI | Four formats measured; old figures identical |

Closed before this branch: P0-1, P0-2, P1-2, P1-6, P2-11, P2-12.
Not planned here: P2-5 (rename or delete saves), P2-6 (shared legend), P2-8, P2-10, P2-13 to P2-15.

### Overlap with other open branches
| Branch | Shared files | Handling |
|---|---|---|
| #49 Relaxation, Dual KWW | `figure_composer.py`, `snapshot_panel.py`, `api.py`, `FigureComposer.tsx`, `App.tsx`, `style.css` | New logic in new modules, small hooks in shared files |
| #50 Rheology D3 | None in Figure Studio | None |
| #51, #45, Library pins | Frozen | Not changed |
