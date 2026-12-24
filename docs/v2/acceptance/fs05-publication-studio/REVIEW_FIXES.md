# FS-05 review · corrections of the three blocking findings

Independent review of #58 at `d0b0f1cf2bbd50388fda8950fc8862acb461eed6`. Synthetic data only.

`validation/fs05_review_fixes_browser.py` follows the three reproducers in Chromium. The same script ran on `d0b0f1c` and on this branch. Everything it saw is in [`controls/review`](controls/review).

| Finding | Seen on `d0b0f1c` | Seen now |
|---|---|---|
| **1. A typed name moves to another source** | Inspector still shows “Reference (unaged)”, no notice. After a colour change that name is saved for the second fit and printed in the SVG | Name is not used and the figure says so. Only the colour is saved for the second fit, and the SVG shows “Film · 120 °C” |
| **2. Marker spacing removes a measured point** | Row 13 has no line and no marker in SVG, PNG and TIFF | Row 13 has its marker in SVG, PDF, PNG and TIFF. The line path is the same and still has both gaps |
| **3. Export note denies thinning** | “a vertex for every point inside the axes”, while the SVG has 132 of 19,859 vertices | “132 of 19,859 vertices are written. The saved data keep every point.” |

![A name typed for another source](evidence/review-labels.png)
![A measured point between two gaps](evidence/review-gaps.png)

## Rules now

**Curve settings**
- They belong to the exact list of sources, in its order. Adding, removing, replacing or reordering a source stops their use. An index and a curve text can be equal for two different fits, so neither is enough.
- The notice names the unused settings. It is shown with the preview and kept in the record of a figure or version saved in that state.
- The draft keeps them until a curve is edited. Choosing the earlier sources again brings them back, and Undo works. The first edit starts a new list for the current sources.
- The editor binds each edit to the sources of the picture on screen, so an edit made while a new preview is loading cannot reach the new source either.

**Marker spacing**
- A marker at every nth point, and at each point that no line can show: gaps on both sides, including values hidden on a log axis, or equal points between gaps.
- The record says how many points lie between gaps. Figures without such points are drawn as before.

**Export note**
- It compares the vertices written with those the same line has without thinning, both within the same limits. Points outside the limits have their own row, as before.
- Missing values are no longer counted as vertices. This made the stated number too high for thinned lines with gaps.

## Normal export and “Write every data point”

20,001 points, X limits 0 to 1.39:

| | Normal | Every point |
|---|---|---|
| Vertices in the SVG | 132 | 19,859 |
| Note beside the export button | 132 of 19,859 vertices are written | A vertex for every point inside the axes |
| Points in Data JSON | 20,001 | 20,001, same values |
| Warning in Data JSON | 143 of 20,001 points outside the limits | The same |

19,859 is 19,858 points inside the limits and the first one outside, where the line leaves the plot.

## Checks

| Check | Result |
|---|---|
| New tests, `tests/test_fs05_review_fixes.py` | 15 passed. On `d0b0f1c` 11 of them fail; the other 4 guard behaviour that was right |
| New Chromium script | 3 of 3 parts pass. On `d0b0f1c` all 3 fail |
| All Python tests, run here | 2667 passed, 3 skipped, 3 Streamlit tests ran out of time |
| Those 3, one at a time | All 3 pass. Each needs up to 75 s on a cold start here and then exceeds its 60 s limit; `test_publication_presets_legends_and_no_figure_leak` did so on `d0b0f1c` too |
| Older Chromium checks | 26 passed: FS-01 to FS-05, Studio shell, DMA & Tensile Studio, guided publication, FTIR, relaxation, thermal |
| 48 comparison exports of older and saved figures | As on `d0b0f1c`: 47 as at the accepted reference, and the one SVG that CP5 describes |
| Browser logic, types, build | 65 passed, no type error, build passed |

Not run again: `wb02_workbook_browser` and `cx69_rheology_tensile_browser`, which already fail on `d0b0f1c`.

## Minor findings, not changed

| | Finding |
|---|---|
| P2-16 | Rename a figure, then save changes: the old name returns |
| P2-17 | Text copied from an SVG has `T_{g}^{∞}` in another order |
| P2-18 | Shared legend: two curves with one name in the same panel are both called “Film (b)” |
| P2-19 | Caps of SD whiskers are counted as points outside the axes |
