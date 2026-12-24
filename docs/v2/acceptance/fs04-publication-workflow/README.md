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

## Progress and evidence

| CP | Status | Evidence |
|---|---|---|
| 0 | Done | Matrix above |
| 1 | Done | `transfer` browser part, `tests/test_fs04_mechanical_transfer.py`, `evidence/cp1-2-four-panels.png` |
| 2 | Done | `annotations` browser part, `evidence/cp2-1-annotations.png` |
| 3 | Done | `layout` browser part, glyph and markup tests, `evidence/cp6-figure.svg` and `.pdf` |
| 4 | Done, except RSC | `layout` browser part, table below, `evidence/cp4-1-layout.png`. The RSC page refuses automated reading |
| 5 | Done | `layout` browser part, `tests/figureStudio.test.mjs`, `evidence/cp5-invalid-keeps-draft.png` |
| 6 | Done | `publication` browser part, `evidence/cp6-*` |
| 7 | Draft PR | Waiting for independent acceptance |

### Measured in the exported four-panel figure
Panels: DMA ramp, tensile curves, strength (bars, n = 3), Tα (points, n = 3 and n = 1). Numbers are in `evidence/cp6-report.json`.

| Check | Result |
|---|---|
| Size, 177.8 × 135 mm entered | SVG and PDF 177.80 × 135.00 mm. PNG and TIFF 177.80 × 134.96 mm (whole pixels at 300 DPI) |
| Tensile curves against the stored strain and stress, using the drawn ticks | 686 drawn vertices, largest distance 0.0000 pt |
| Bar height against the mean in the studio | 8.44503 and 9.88083 MPa drawn, 8.445028 and 9.880832 MPa in the studio |
| Vertical line entered at 105 °C | 0.0000 pt from 105 °C |
| Coordinates, rows, n, mean and SD after annotation, save and reopen | Identical |
| Reopened figure against the first export | Same SVG drawing |
| PNG against TIFF | Identical pixels |
| PDF against PNG, within 4 px | Nothing missing or added |
| Two figures saved before this work, four formats | Same bytes as on `62b3c4c`, dates and random SVG names left out |

### How it behaves
- **Transfer.** The studio sends its stored values in °C, Pa and fractions. Each curve carries the project, sample, file, dataset and analysis hashes and a hash of the sent coordinates. The renderer refuses changed numbers.
- **Annotations.** Each one states its coordinates: data values with units and Y axis, or fractions of the plot area. They are stored beside the plot, never in it. They do not move axis limits. One that falls outside the limits is not drawn, and a warning says so.
- **Text.** `_{sub}`, `^{super}` and `<i>italic</i>`. All other characters print as typed. A design without the new setting keeps literal text, so older figures do not change. Each character is checked with the parser that draws it, in its place (plain, script, italic) and weight. If it cannot be drawn and stored correctly there, the figure stops and names fonts that can. Plain characters beside markup have no second font, so they stop sooner than plain labels.
- **Fonts.** DejaVu and STIX come with Matplotlib under free licences. Arial, Helvetica, Times New Roman, Courier New and Liberation appear only when the computer has them. VitriFit does not ship any font.
- **Preflight.** It reports page size, text and line size, clipping, overlapping labels, units, titles, characters, resolution and source warnings. It advises and does not certify acceptance.

### Journal limits
Read on the publisher pages on 2026-12-22.

| Publisher | Used here | Source | State |
|---|---|---|---|
| ACS Macromolecules, Applied Materials & Interfaces, Macro Letters | Up to 240 pt, or 300–504 pt wide; 660 pt high with caption; text ≥ 4.5 pt; lines ≥ 0.5 pt; 300/600/1200 dpi for colour, grayscale, line art | [mamobx](https://researcher-resources.acs.org/publish/author_guidelines?coden=mamobx), [aamick](https://researcher-resources.acs.org/publish/author_guidelines?coden=aamick), [amlccd](https://researcher-resources.acs.org/publish/author_guidelines?coden=amlccd) | Confirmed |
| Elsevier | 90, 140, 190 mm; text 7 pt, scripts 6 pt (rule of thumb); 300/500/1000 dpi | [Artwork sizing](https://www.elsevier.com/about/policies-and-standards/author/artwork-and-media-instructions/artwork-sizing) | Confirmed, a journal can differ |
| Nature | 89, 183 mm; at most 170 mm high; text 5–7 pt, panel letters 8 pt bold a, b, c; 450 dpi for images | [Figure sizing](https://research-figure-guide.nature.com/figures/building-and-exporting-figure-panels/), [specifications](https://research-figure-guide.nature.com/figures/preparing-figures-our-specifications/) | Confirmed |
| RSC | 83, 171 mm; 233 mm high; 600 dpi | Search excerpt only | **Not verified**, and shown so |

The pinned Library tool PUB-PREFLIGHT-01 links ACS Macro Letters with `coden=amclct`. The page with that journal's name is `amlccd`. The limits are the same. The pin is not changed here.

### Review of `e5d91fb`
| Finding | Change |
|---|---|
| A plain character beside markup was drawn as ¤ and reported as replaced | The check now asks the renderer. A last guard refuses any ¤ that nobody typed. Tests cover four formats |
| Zero-length whisker at n = 1 | No whisker without an SD |
| Resolution wording, grayscale, Nature panel letters | Each journal's own wording, and a warning for letters that differ |

### Review of `649cb5d`
| Finding | Change |
|---|---|
| STIXGeneral draws ⋒ and ⋓ swapped | Refused with DejaVu Sans as the alternative. Of 1140 symbols that DejaVu Sans and STIXGeneral share, no other pair is swapped. Tests check the drawn shape |
| Bars at n = 1 had SD caps | Caps only where an SD is defined. A measured SD of 0 keeps its cap |
| Older figures exported with an empty box | They open, preview and save as before. Export of missing characters is refused in all formats |

### Review of `9479fce`
| Finding | Change |
|---|---|
| SVG and copied PDF text held ⋓ for ⋒ where mathtext took STIX as second font | A symbol is refused if its glyph or its stored character is not the one typed. Of 5458 characters in five fonts, only this pair was exchanged |
| Names that the figure does not print blocked export | The check runs on the finished figure and reads drawn text only |
| Bold STIXGeneral was refused, although only its regular face is swapped | Accepted, except in italic |
| Calculated panels had no check | Same check: a notice in preview, no export in any format. Unaffected figures of all six kinds are identical to #51 |

`validation/fs04_glyph_shapes.py` covers 144 cases in six fonts: 50 are drawn and stored as typed in PNG, TIFF, PDF and SVG (Chromium), 94 are refused in all four.

### Reproduce
```
pip install -r requirements.txt -r requirements-v2.txt playwright pytest
(cd vitrifit2/web && npm ci && npm run build && node --test --experimental-strip-types tests/*.test.mjs)
python -m pytest -q tests/test_fs04_mechanical_transfer.py tests/test_fs04_publication.py
OUT=shots python validation/fs04_publication_browser.py    # needs Chromium. CHROMIUM_PATH selects one
```
PyMuPDF is optional. Without it the PDF is checked by size only, and the script says so.

### Limits
- Annotations, scientific text, spacing and preflight work on transferred plots. Panels computed inside the composer keep their old editor.
- The DMA & Tensile project itself stays in its `.vdma` file. The figure keeps the coordinates and hashes and warns about this.
- The onset construction line of a DMA plot is not sent. A vertical line can mark it.
- Preflight finds labels that overlap each other. It does not find a label over a curve or marker.
- Text metrics differ slightly between raster and vector output, so a label can move by a few pixels at 300 DPI.
- SVG keeps text as text, so a viewer without the chosen font shows another one. PDF embeds it.
- Undo starts again when a figure is opened and is not saved with it.
- Browser checks ran in Chromium on Linux only.

### Independent review
- [ ] Send curves and a statistical plot from DMA & Tensile, compare n, mean and SD with the studio
- [ ] Overlay a second selection, then save, reopen and compare `Data JSON`
- [ ] Place, drag, type and cancel an annotation. Change an axis unit and check that it stays at its value
- [ ] Open the SVG and PDF in the target editor and check sub- and superscripts and embedded fonts
- [ ] Compare the journal table with the current guidelines, RSC by hand
- [ ] Reopen a figure saved before this branch and compare it with the old export
- [ ] Check the overlap with #49 before either branch is integrated
