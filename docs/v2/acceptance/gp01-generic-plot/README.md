# GP-01: plots of any workbook columns

Base: #58 @ `d0b0f1cf2bbd50388fda8950fc8862acb461eed6` (Figure Studio, FS-05 complete). #45, #52, #58 and the DMA and Tensile branches are not changed.
No new dependency, no Library change, no CI change. All data are synthetic.

The four findings of the independent review are corrected in [REVIEW_FIXES.md](REVIEW_FIXES.md). What follows describes `608d6d5` and is kept as it was, except where marked.

**Path for a user:** Workbook → *Plot columns* → choose columns, rows, type and axes with a live preview → *Open in Figure Studio* → style, save, export.

## CP0 · Inventory at the base

| Feature | Workbook | Figure Studio | Decision |
|---|---|---|---|
| Line, scatter, line + symbol | Line with markers only | All three | KEEP, now chosen in the Workbook too |
| Independent X per curve | One X per sheet, overlay by matching name | Curves keep their own X | GAP in the Workbook |
| Selected rows, split by a column | No | Rows kept if sent | GAP |
| Step, bar, stacked bar, histogram | No | Bars only as mean ± SD of the Statistics panel | GAP |
| Error bars of any column, asymmetric, in X | No | No | GAP |
| Second Y axis | Yes | Yes | KEEP |
| Third Y axis, side, distance, colour | No | No | GAP |
| Log, reversed, limits, tick spacing, display unit | Yes | Yes | KEEP, same fields reused |
| Curve styles, annotations, legends, panels, style presets, undo, live preview | – | Yes | KEEP |
| Inset | No | No | GAP |
| Versions, copy, rename, delete, SVG, PDF, PNG, TIFF, provenance | – | Yes | KEEP |

**Library tools at `a5b8d44`**

| Tool | Decision |
|---|---|
| SCIPLOT-01 (`kpa_sciplot.py`) | Used. The vendored copy is identical to Library. Means, SD, SE and 95 % intervals come from it. Bin edges came from it too, until the review corrections |
| PUB-FIGURE, geometry and pick tools | KEEP. In use since FS-04 and FS-05 |
| SCIPLOT-PLOTS, STUDIO, QUICK, SHEET, PROJECT | Read, not adopted. They would be a second renderer and a second store. Their bar and histogram functions also hide missing errors as 0, stack negative values on positive ones, can leave the largest value out of the last bin, force axes to start at 0, know two Y axes only and keep no row identity |

**Path chosen:** one more kind of frozen plot, `plot`, in the existing composer (`vitrifit2/figure_composer.py`). The Workbook preview is a picture from the same renderer that exports.

## What was built

| Part | Behaviour |
|---|---|
| Columns | Any X, Y and error column of any open sheet. X can be the row number. Up to 80 curves, rows as `1-20, 25`, one curve per entry of a column with *Split by* |
| Types | Line, scatter, line + symbol, step (after, before, halfway), bars (ordinary, grouped, stacked), histogram. Curves and bars can share a plot |
| Error bars | Y with a separate lower column if wanted, and X. Negative or incompatible errors are refused |
| Bars | *Bars show* has no default: single values, mean, sum or number of values. Repeated rows with *single values* are refused with their row numbers. The error of a mean has no default either |
| Histogram | Bins by number, width or typed edges, no default. Count, percent or density. The first bin starts at the smallest listed value, and hiding a curve or changing the display unit does not move bins |
| Y axes | Up to three. Each has its own title, unit, scale, limits, ticks, direction, colour, side and distance. Two axes on one side are spaced automatically |
| Inset | Enlarges a part of the same plot and draws the same points |
| Order and precision | Rows stay in the order of the sheet. Numbers are stored as in the cell, 64-bit |

**Warnings, shown in the Workbook, in Figure Studio and stored with the figure:** points hidden on a log axis, error bars cut, points outside the limits, missing rows, text in a number column, bars that do not start at zero, bars on two axes whose starts differ in height, axes that overlap, units not set, unsaved source, a source that no longer matches, a later version of the sheet.

**Refused:** two quantities on one axis, bars from 0 on a log axis without a typed start, stacked bars on a log axis, axes that do not fit on the page, columns that were removed, saving altered coordinates of a saved source.

A unit conversion happens only inside one quantity (s to min) and is stated in the caption text.

**One change outside plotting:** the import dialog guessed too many header rows when a table has a column of names, and up to four measurements were left out unless the user corrected it. It now recognises such rows. Layouts of instrument files are unchanged.

## CP5 · Evidence

| Check | Result |
|---|---|
| Known coordinates (`tests/test_gp01_generic_plot.py`) | 62 passed. Expected positions are worked out in the test and compared with the paths in the SVG, and for bars, whiskers and a log axis also with those in the PDF and with pixels of PNG and TIFF. Covers every plot type, bar starts, stacking with negatives, symmetric and separate error bars, each Y axis, reversed and log axes, 95 % intervals from t tables, bin edges |
| Existing figures | 48 comparison exports. 47 are byte for byte as recorded for the base. One old SVG has the hash it already had in #58, where the text of scientific SVG files was changed |
| Full Python suite, run locally | 2713 passed, 3 skipped, 4 Streamlit tests timed out. Run alone, 3 of the 4 pass and `test_publication_presets_legends_and_no_figure_leak` times out again. The same four timed out on the base |
| Web tests, type check, build | 76 passed, no type errors, built |
| Chromium, new | 3 of 3: import to four exports with three Y axes, save and reopen; bars and histogram; changed sheet |
| Chromium, older checks | 23 of 25 passed. `wb02_workbook_browser` and `cx69_rheology_tensile_browser` fail in the same place on the unchanged base |

Commands, from the repository root:

```
python -m pytest tests/test_gp01_generic_plot.py
cd vitrifit2/web && node --test --experimental-strip-types tests/*.test.mjs && npm run build
OUT=shots python validation/gp01_generic_plot_browser.py
```

### Pictures
Workbook builder with three Y axes:
![Builder](evidence/01-builder-three-axes.png)
Figure Studio with an inset:
![Studio](evidence/02-studio-three-axes-inset.png)
Bars by category and a histogram as two panels:
![Panels](evidence/06-studio-two-panels.png)
Six types from `tests/gp01_helpers.py` data:
![Types](evidence/plot-types.png)

## Limits
- Vertical bars only. No box plots, contour plots, broken axes or curve fitting. Fits stay in their own tools.
- An inset enlarges the same panel. It cannot hold other data.
- A plot has one X axis. X in two units needs two panels.
- Category names are text. `5` and `5.0` are two categories.
- The column selection lives in the open Workbook tab. The figure itself is saved in the library. To change its columns later, choose them again and send a new panel.
- In a dense plot no legend place is free. It can be dragged or placed outside.
- An older VitriFit version cannot draw a saved figure of this new kind. All older figures open in both.
- 100,000 values per figure, the existing limit.
