# GP-01 review · corrections of the four findings

Independent review of #61 at `608d6d5a7bfc15b23fc8128a1dba97bb0b8d41bd`. The accepted correction of Figure Studio, #62 at `ea2150ef41c440c5ccc9c007135142b4ed496f43`, is merged in once. Synthetic data only.

`validation/gp01_review_fixes_browser.py` follows the reproducers in Chromium. The same script ran on `608d6d5` and on this branch. Everything it saw is in [`controls/review`](controls/review).

| Finding | Seen on `608d6d5` | Seen now |
|---|---|---|
| **1. Limits hide bars and bins** | Three of five bars missing, or all bins cut. No warning, and the preflight says every point lies inside | "3 of 5 bar(s) outside the axis limits, not drawn", "3 of 3 bin(s) with values are cut", in the Workbook, Figure Studio, the saved record and the preflight |
| **2. Values on bin edges** | 0, 0.1 … 1 in ten bins: 1, 1, 2, 0, 1, 2, 1, 0, 1, 2 | 1, 1, 1, 1, 1, 1, 1, 1, 1, 2, by number and by width, in the record and as bar heights in the SVG |
| **3. Error bars cut or missing** | X errors beyond the limits, below zero on a log axis or without a value, and bar errors below zero on a log axis: nothing said | Each case is named with its number |
| **4. Error of a mean** | Figure Studio chooses *No error bars* by itself | It asks, as the Workbook does. Saving and exporting wait for the answer |

![Before and after](evidence/review-before-after.png)

## Rules now

**Bars and bins at the limits**
- *Not drawn:* nothing of the bar lies inside the limits. *Cut:* a side, the end or the start lies outside. Both axes count, also for grouped and stacked bars. Empty bins are not counted.
- If an axis does not include the value where bars start, this is stated, for histograms too. On a log axis, or with another typed start, bars equal to the start have no height and bars below it point downwards. Both are stated.
- The preflight reads the bars and error bars that were drawn, on every Y axis. This also covers the bars of the older Statistics panel, whose drawing is not changed.

**Bin edges**
- A number is taken as it is written: 0.3 is three tenths. Edges are exact fractions, and a value on an edge is compared with the exact edge. There is no tolerance and nothing is rounded. The two stored numbers next to 0.3 stay on their own sides.
- An equal value belongs to the bin that starts there. The last bin includes both edges.
- Columns in other units are compared without converting the measured values.
- Bins too narrow for the stored numbers to tell apart are refused.
- **Figures saved before:** the record is not changed. If a count differs, the figure is drawn with the corrected counts and a notice gives the earlier ones. The old rule is not kept, because it contradicts the caption.

**Error bars**
- Without a value, down to zero or below on a log axis, or cut at a limit: each is counted per curve, for Y, X and bars, whether the error is a column, SD, SE or a 95 % interval.
- If the point itself is outside but a part of its error bar is visible, that error bar counts as cut.

**Error of a mean**
- Each change to *Mean* asks again. Saved figures with means and no error bars open and export as before.

**Lines**
- A point between two gaps keeps its marker at any marker spacing, and the note no longer says that the line passes through it. The export note on left out vertices counts as in #62.

## Evidence

| Check | Result |
|---|---|
| New Python tests | 43 passed. On `608d6d5` 33 fail; the other 10 guard behaviour that was right. Expected counts come from decimal numbers and fractions in the test |
| Full Python suite, local | 2771 passed, 3 skipped, 4 Streamlit tests timed out under load. Run alone, all 4 pass |
| Web tests, types, build | 127 passed in all test files (125 before), no type errors, built |
| Chromium, new | 5 of 5 parts. One revises the sheet after saving, reopens the figure in a new page and exports SVG, PDF, PNG and TIFF as before the revision |
| Chromium, older | 35 parts of the Workbook, Figure Studio, FS-04, FS-05, GP-01 and #62 scripts run through |
| Unaffected figures | 40 exports of 10 figures, in four formats, are the same as from `608d6d5` |
| Saved figures | A figure saved by `608d6d5` opens here with an unchanged record, and one saved here opens there |

```
python -m pytest tests/test_gp01_review_fixes.py
cd vitrifit2/web && node --test --experimental-strip-types tests/*.test.mjs && npm run build && cd ../..
OUT=shots python validation/gp01_review_fixes_browser.py
```

## Backlog
Named by the review as not blocking, and not changed here:
- Import of a text column with a single number (`A, B, 3, C`), and a unit row such as `-, 1`
- A note when rows left out by a selection are joined by a line
