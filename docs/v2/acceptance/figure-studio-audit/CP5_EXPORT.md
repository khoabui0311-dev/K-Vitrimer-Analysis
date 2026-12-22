# CP5: Publication export

Status: complete on Linux. Exported files were measured directly. The four-panel figure was used unless a row says otherwise.

| Format | Property | Declared | Measured | Verdict | Note |
|---|---|---|---|---|---|
| SVG | size mm | 170 × 140 | 170.000 × 140.000 | PASS |  |
| SVG | live text / embedded raster | text kept, 0 images | 70 text, 0 images | PASS |  |
| SVG | font | embedded or generic fallback | ["'DejaVu Sans'"] | NOTE | font named, not embedded: appearance depends on the reader's machine |
| SVG | stroke widths pt | ≥ 0.5; 1.6 set on panel (c) | [0.5, 0.8, 1.2, 1.55, 1.6] | PASS |  |
| SVG | panel alignment (mm spread) | < 0.05 | col 0.000, row 0.000, width 0.000 | PASS |  |
| PDF | size mm | 170 × 140 | 170.000 × 140.000 | PASS |  |
| PDF | fonts embedded, no Type 3 | TrueType, embedded | [('Type0', 'EHDSJJ+DejaVuSans-Bold', 'ttf'), ('Type0', 'CKKVAD+DejaVuSans', 'ttf'), ('Type0', 'ZRMRPL+DejaVuSans', 'ttf')] | PASS |  |
| PDF | vector content | 0 images | 0 images, 1734 drawings | PASS |  |
| PDF | text sizes pt | labels 9, ticks 8, legend 7 | [5.6, 7.0, 8.0, 9.0] | PASS | smaller = exponents of log ticks |
| PDF | text outside page | none | none | PASS |  |
| PDF | overlapping text | none | none | PASS |  |
| PNG | pixels @300 | (2008, 1654) | (2008, 1654) | PASS |  |
| PNG | DPI tag / mode / compression | 300 | ((300.0, 300.0), 'RGBA', None) | PASS |  |
| TIFF | pixels @300 | (2008, 1654) | (2008, 1654) | PASS |  |
| TIFF | DPI tag / mode / compression | 300 | ((300.0, 300.0), 'RGB', 'tiff_lzw') | PASS |  |
| TIFF | 170×140 mm at 600 dpi | (4016, 3307) | ((4016, 3307), 600.0) | PASS |  |
| TIFF | 170×140 mm at 1200 dpi | refused | Export exceeds 40 megapixels. Reduce figure dimensions or DPI. | PASS | UI disables export and explains |
| TIFF | 85×75 mm at 1200 dpi | (4016, 3543) | (4016, 3543) | PASS |  |
| PDF vs PNG | image correlation | > 0.97 | 0.9894 | PASS |  |
| Preview vs PNG | panel frame position (mm) | < 0.4 (≈1.5 preview px) | 0.185 | PASS | preview is 736×606 px (110 dpi), so it looks soft when enlarged |
| Path A | Arial requested, not installed here | refuse or disclose | refused: Font unavailable on this system. Choose an installed font. | PASS | UI list offers DejaVu only |
| Path B | Arial requested, not installed here | refuse or disclose | embedded ['UPBQTP+DejaVuSans-Bold', 'DBYUOC+DejaVuSans-Oblique', 'HEWEVV+DejaVuSans', 'GXDUII+DejaVuSans']; no message | FAIL | silent substitution |
| Path B | CMYK PDF content | raster (documented) | 1 image, text chars 0 | PASS |  |
| Preset | single-column preset vs Macromolecules width | ≤ 240 pt | 240.9 pt (85 mm) | FAIL | limit is 84.67 mm |
| Preset | double-column preset vs Macromolecules width | 300-504 pt | 481.9 pt (170 mm) | PASS |  |
| Composer | saved tensile analysis beside transferred plots | one figure | refused: Keep frozen plots separate from panels calculated on demand | FAIL |  |
| Path A | 4 pt text and 0.1 pt lines | warning below journal minimum | accepted, no warning | FAIL | preflight exists only in DMA & Tensile Studio |

## Journal check: ACS *Macromolecules*
The publisher's site is not reachable from this environment. These requirements come from **search-engine excerpts of the publisher's own guideline page** (page dated 15 Oct 2026), not from reading the full page. Check them against the live page before submission.
Sources: [author guidelines](https://researcher-resources.acs.org/publish/author_guidelines?coden=mamobx), [PDF version](https://researcher-resources.acs.org/publish/author_guidelines/pdf?coden=mamobx).

| Requirement (from excerpts) | Sample figure | Result |
|---|---|---|
| Double column 300–504 pt wide | 481.9 pt | Meets |
| Single column ≤ 240 pt | "ACS/RSC Single-Column" preset is 240.9 pt | **Exceeds by 0.9 pt** |
| Colour 300 dpi | 300 dpi TIFF and PNG | Meets |
| Line art 1200 dpi | 170 × 140 mm refused at 1200 dpi (40-megapixel limit); 85 × 75 mm works | Use PDF for a large line-art figure |
| Lettering ≥ 4.5 pt | Smallest is 5.6 pt (exponents) | Meets |
| Lines ≥ 0.5 pt | Thinnest is 0.5 pt | Meets, at the limit |
| Helvetica or Arial recommended | DejaVu Sans | Recommendation not met |
| Maximum depth 660 pt | 396.9 pt | Unverified: the 660 pt value comes only from the app's vendored profile |

The preset names are therefore **advisory**. "ACS/RSC" in a preset name does not establish compliance. RSC was not checked.

## Untested here
Windows and native builds, JPEG export, transparent export from the browser, opening files in Illustrator, Word or Origin, and a real journal submission check.

Artifacts: `figures/simulated_four_panel.*`, `scripts/cp5_export.py`, `evidence/cp5_export_matrix.json`.
Unresolved: P1-1, P1-4, P1-5, P2-9, P2-13. Next action: CP6.
