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

## Delta review of `34b19d6`

Findings 1, 3 and 4 and the merge were accepted. The first bin rule was not: it compared a value with the exact edge by the digits in the cell. A cell cannot hold 1/6, so 10 s written as 0.16666666666666666 min fell one bin too low. Times in seconds and the same times in minutes gave two histograms.

Two changes were needed. 832 grids of evenly spaced values, each a whole number divided by 3 to 3600, in 3 to 60 bins chosen by number:

| Rule | Grids with a wrong count |
|---|---|
| `608d6d5` | 418 |
| `34b19d6` | 547 |
| A value stored as the same number as the edge is on the edge | 223 |
| The same, and the first and last value read as the fraction they stand for | **0**, by width too |

The third row still fails when the first or last value is itself the result of a division, such as 31/6 min. [`edges-34b19d6.json`](controls/review/edges-34b19d6.json) and [`edges-after.json`](controls/review/edges-after.json) show 10 to 110 s in minutes, in Chromium.

Also corrected: bins that reach beyond the largest number a cell can hold are refused with a message instead of a server error, and the visible part of an error bar is reported when its bar lies outside.

## Rules now

**Bars and bins at the limits**
- *Not drawn:* nothing of the bar lies inside the limits. *Cut:* a side, the end or the start lies outside. Both axes count, also for grouped and stacked bars. Empty bins are not counted.
- If an axis does not include the value where bars start, this is stated, for histograms too. On a log axis, or with another typed start, bars equal to the start have no height and bars below it point downwards. Both are stated.
- The preflight reads the bars and error bars that were drawn, on every Y axis. This also covers the bars of the older Statistics panel, whose drawing is not changed.

**Bin edges**
- Edges are exact fractions. They start from the smallest and largest value and a typed width or edge: 0.3 is three tenths, and 0.16666666666666666, which needs more than 15 digits, is the simplest fraction stored as this number, 1/6.
- A value is on an edge if a cell holds the same number for both. There is no tolerance, and no value is changed or rounded. The two stored numbers next to 0.3 or 1/6 stay on their own sides.
- Values that a calculation left one stored step beside the edge, such as 0.1 + 0.2 for 0.3, are therefore not on it. They are counted by their stored number.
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
| New Python tests | 66 passed. At `34b19d6` there were 43, of which 33 failed on `608d6d5`. Of the 66, 12 fail on `34b19d6`. Expected counts are worked out in the tests with decimal numbers and fractions |
| Full Python suite, local | 2794 passed, 3 skipped, 4 Streamlit tests timed out under load. Run alone, all 4 pass |
| Web tests, types, build | 127 passed in all test files (125 before), no type errors, built |
| Chromium, new | 5 of 5 parts. One revises the sheet after saving, reopens the figure in a new page and exports SVG, PDF, PNG and TIFF as before the revision |
| Chromium, older | 3 GP-01 parts run again. At `34b19d6`, 35 parts of the Workbook, Figure Studio, FS-04, FS-05, GP-01 and #62 scripts run through |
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

From the delta review:
- Changing a histogram option of a figure saved by `608d6d5` also ends the notice about its earlier counts
- The preflight counts error bars of points outside the other axis, the other notices do not, so the two numbers can differ
