# FTIR in the Workbook (FTIR-01)

Open spectra in **Workbook**, then choose **FTIR**. The existing IR / FTIR workspace is unchanged.

1. Import CSV, TXT or Excel. The import step proposes the table, the last data row and the decimal mark.
   It quotes `XUNITS` and `YUNITS` but assigns nothing.
2. Select up to eight spectra. Declare wavenumber and absorbance, transmittance or arbitrary intensity.
   The first spectrum is the reference for changes.
3. Drag integration limits and baseline anchors, or click a peak. A click without limits proposes ±20 cm⁻¹.
4. Analyze, compare, save a revision for each spectrum, export CSV or JSON, or send the figure to Figure Studio.

| Rule | Behaviour |
|---|---|
| Limits | Stored in cm⁻¹. The server maps them to the nearest observed row of each spectrum. |
| Baseline and area | Straight line through two observed anchors. Signed trapezoid area over absolute steps. |
| Conversion | Only when chosen. Values above 100 %T are kept and reported. |
| Ratios and normalization | Absorbance only. A reference band that is not positive is refused. |
| Gaps | Shown as gaps. A band across a gap is refused. |
| Offset | A drawing property. Saved values and results do not contain it. |
| Assignments | None. Band labels are the user's text. |

## Evidence

Synthetic files in `examples/workbook/ftir01`. Run from the repository root after `npm run build`:

```
pytest tests/test_ftir_workbook.py
node --test tests/js/ftir01_workbook.test.mjs
OUT=shots python validation/ftir01_browser.py
```

| File | B1 area | B2 area | B1 / B2 |
|---|---|---|---|
| Before, height 2 and width 100 cm⁻¹ | 100 | 50 | 2 |
| Before, reversed, as spaced TXT and as Excel | 100 | not asserted | not asserted |
| After | 37.5 | 75 | 0.5 (−75 %) |
| Instrument-export, %T converted to absorbance | 40 | 20 | 2 |

Screenshots: [select](01-select.png), [results](02-results.png), [Figure Studio](03-figure-studio.png),
[import](04-import.png), [transmittance](05-transmittance.png).

## Not qualified

- No comparison with instrument software or a reference standard. No ASTM or ISO claim.
- No smoothing, ATR correction, spectral subtraction, peak fitting or peak search.
- `.xls`, native instrument formats and Windows were not tested for this workflow.
