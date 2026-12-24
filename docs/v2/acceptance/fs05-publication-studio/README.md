# FS-05: complete Figure Studio for publication work (VitriFit 2.1)

Base: accepted #52 @ `e2e6506452eb581f7db28c150112650f45c0d316`. #45, #52, scientific solvers, source records and Library pins are not changed. All data are synthetic.
Backlog: P2-1 to P2-15 of the audit in #48. Each checkpoint is a separate draft PR on top of the one before.

## CP0 · Inventory on the accepted build

Measured in Chromium at 1366 × 768 with `validation/fs05_backlog_browser.py`. Raw answers are in `controls/backlog-*.json`.

| Item | State at `e2e6506` | Evidence | Planned |
|---|---|---|---|
| P2-1 Undo, redo | Done for transferred plots | Undo restores the exact design. The calculated editor has no buttons | CP2 |
| P2-2 Edit on the figure | Partly | Annotations have handles. Clicking an axis, curve or legend does nothing | CP2 |
| P2-3 Manual range | Mostly done | Switching keeps the drawn view and the preview stays. After manual → automatic → manual the old limits return instead of the current view | CP2 |
| P2-4 Preview stays visible | Open | 10 % of the preview is visible at the last control. Target 90 % | CP2 |
| P2-5 Save changes, rename, delete | Open | Only "Save new figure" | CP4 |
| P2-6 Legend | Open | Six fixed positions, no shared legend | CP2, CP3 |
| P2-7 Panel names | Done for transferred plots | Tabs list panel, kind and sources. Calculated panels show kind and count | CP3 |
| P2-8 Zoom of the source plot | Open | The zoom is not offered | CP3 |
| P2-9 Preview resolution | Done | 2.28 picture pixels per screen pixel. Target 1.5 | Keep |
| P2-10 Marker spacing | Open | No control | CP3 |
| P2-11 Source check on export | Open for direct exports | Altered coordinates export with status 200 and no warning | CP1 |
| P2-12 n and SD | Done | Caption text with n, mean, SD and its definition | Keep |
| P2-13 Line thinning, SVG fonts | Open | Not stated | CP5 |
| P2-14 Browser tests in CI | Proposal only | Changing workflows needs approval | CP6 |
| P2-15 One figure renderer | Proposal only | Needs a tested migration plan | CP6 |

One writer: no other open pull request works on Figure Studio. #49 shares files and needs a merge check when both meet.

**Controls.** `controls/hashes.txt` holds 16 exports (four figures, four formats) and their recorded design. `controls/four-panel.*` and `controls/editor-1366x768.png` show the accepted state.

## CP1 · Integrity

| Finding | Reproduced | Now |
|---|---|---|
| Character check remembered its answer without the text mode | Both orders failed: a wrong ⋓ was exported after a calculated figure, and a valid calculated figure was refused after a scientific one | The mode belongs to the answer. Both orders give the same result |
| Calculated preview hid its warnings | Sent by the server, not displayed | Displayed in the preview and after export. Points outside the fit window are named |
| Direct and saved exports said nothing about sources | Altered coordinates exported silently | Preview, direct export, saved export and record carry the same list. Export is still allowed |
| Zero-height SD whisker for n = 1 in the DMA & Tensile Studio | T2, T4 and F4 | No whisker without an SD. A measured SD of 0 keeps its whisker. Means are unchanged |

Unchanged: 16 control exports, 24 exports of calculated panels and 8 lines for two older figures, all byte for byte apart from dates and random IDs.

Tests: `tests/test_fs05_integrity.py`, `validation/fs05_studio_browser.py calculated`.

## CP2 · Editing on the figure

The server reports where the drawn legend, axes and curves lie. The browser compares a click with that and never draws the figure itself.

| Part | Behaviour | Checked by |
|---|---|---|
| Pick | Click a curve, bar, axis or legend and its controls open and are marked. Reach 6 screen pixels. Gaps in the data belong to no curve | `editing`, `figurePick.test.mjs` |
| Clicks that do not move | No change, also with a hand that shakes by a pixel or a drag that returns | Design compared before and after |
| Legend | Drag, arrow keys, or type its corner. Stored as `custom` with a fraction of the plot area | Dropped within 0.4 % of the page, typed within 0.2 % of the plot area |
| Manual limits (P2-3) | Always start from the drawn view | View kept within 0.001 %, linear and log, twice in a row |
| Numbers | An empty or impossible value stays out of the draft and the field shows the last valid one | `editing` |
| Preview (P2-4, P2-9) | Stays beside the controls. Live after each edit | At 1366 × 768 at least 97 % visible at every control, 2.56 picture pixels per screen pixel, 0.85 s from typing to the new picture |
| Undo, redo (P2-1) | Buttons and keys in both editors | `editing`, `calculated_editing` |

**Panels calculated from saved analyses** now have the same preview, annotations, free legend and undo, plus curve names, colours, markers, axis titles, limits and ticks.
These settings are stored beside the sources. Three rules protect the data:
- Measured points cannot be joined by a line or hidden, because rows left out of the analysis would look measured.
- A setting is used only for the curve and sources it was made for. Otherwise it is left out and the figure says so. [Corrected after review](REVIEW_FIXES.md).
- Points outside manual limits are counted in a warning.

A figure without these settings is stored and drawn as before: the same 48 comparison lines as in CP1 are identical.

![Legend moved by hand](evidence/cp2-editing.png)
![Calculated panels](evidence/cp2-calculated.png)

Tests: `tests/test_fs05_editing.py`, `vitrifit2/web/tests/figurePick.test.mjs`, `validation/fs05_studio_browser.py editing` and `calculated_editing`.

## CP3 · Layout and style

| Setting | Behaviour | Measured |
|---|---|---|
| One legend for the figure (P2-6) | Below, above or right of the panels, with as many columns as fit. Equal entries are listed once. The same name with another look gets its panel letter. A panel can be left out | Lies outside every plot area, title and tick label |
| Plot area in mm (P2-7) | Every plot area gets exactly the chosen size. Rows and columns stay aligned. A size that does not fit is refused with the largest possible one | 50 × 38.5 mm within 0.0001 mm in the SVG |
| Panel title | Optional text beside the panel letter | `layout` |
| Marker spacing (P2-10) | A marker at 1 in n points. Needs a line, because otherwise points would disappear | Line path identical with n = 1 and n = 10. Points between gaps: [corrected after review](REVIEW_FIXES.md) |
| Open or filled markers | Per curve | `test_marker_spacing_and_open_markers_keep_every_point_on_the_line` |
| Ticks | Inside, outside or across, length, minor ticks on or off, all four sides | Lengths read from the SVG |
| Every data point in SVG and PDF | Optional. By default Matplotlib leaves out points that do not change the printed line, as in accepted figures | 711 of 711 points in the file |
| Zoom of the source plot (P2-8) | Offered as manual limits when a zoomed plot is sent, never applied by itself. Points outside are counted in a warning | Limits within 0.01 °C of the zoomed plot |
| Same line width and marker size | One button for all curves of the figure | `layout` |
| Style preset | Also carries the settings above. Saved without data, names or titles. Curve looks apply by order in the active panel | Used again on the original figure: same design |

All settings are optional. Without them the 48 comparison lines of CP1 are identical.

The zoom offer covers plots drawn with Plotly: workbook, relaxation, kinetics, thermal, rheology and FTIR results. DMA & Tensile Studio sends its figure from a separate tab that has no zoomed plot.

![One legend, equal plot areas, one marker in 25 points](evidence/cp3-layout.png)

Tests: `tests/test_fs05_layout.py`, `vitrifit2/web/tests/sourceView.test.mjs`, `validation/fs05_studio_browser.py layout` and `zoom`.

## CP4 · Saved figures

| Action | Behaviour | Checked by |
|---|---|---|
| Save changes (P2-5) | Adds a version. Earlier versions keep their ID, design and sources | Every stored row compared before and after |
| Save copy | Independent figure. An unchanged name gets “(copy)” | `library` |
| Version list | Reopens any version exactly. Saving from an earlier one adds a new latest version | `library` |
| Failed save | Draft, undo history and library stay as they are | Request interrupted before and after storing |
| Outdated save | Refused when a newer version exists, also when six saves arrive together | `test_two_people_saving_at_once_get_one_version` |
| Cancel | Keeps the draft and the open version | `library` |
| Rename, delete, restore | For figures, layouts and styles. Delete asks first and hides the item. Nothing is erased, because analyses can refer to a version by its ID | `test_rename_delete_and_restore_touch_no_record` |
| Reuse | Layouts without sources, styles without data | `calculated_library`, `layout` |

**Storage.** Two new tables hold versions, names and hidden items. No existing table or row changes.
A library written by the accepted app (`e2e6506`) opened in this one with identical records, got a version, a new name and a hidden figure, and then opened again in the accepted app.
The accepted app does not know the new tables, so it lists each version as a figure of its own and shows hidden ones.

The project rule that no route deletes or rewrites records (`test_h8_no_route_deletes_or_rewrites_scientific_records`) still holds unchanged. There is no way in the app to erase a figure for good.

![Delete asks first](evidence/cp4-library.png)

Tests: `tests/test_fs05_library.py`, `validation/fs05_studio_browser.py library` and `calculated_library`.

## CP5 · Exports

| Item | Result | Checked by |
|---|---|---|
| Line thinning stated (P2-13) | Vertices written and vertices without thinning are named beside the export button and in the preflight. A 20,001-point curve stays within 0.2 pt of all its points | `test_thinning_…_measured`, `test_stated_vertices_match_the_file_…` (linear, log and right axes) |
| SVG font stated (P2-13) | The SVG names its font but does not contain it. The PDF contains it | `pdffonts`: every font embedded, with a Unicode map |
| SVG text as outlines | New option. Curves are the same, text becomes shapes | `test_svg_text_as_outlines_draws_the_same_figure` |
| Copied SVG text | **Defect fixed.** Formatted labels copied with line breaks and in the order of their styles. Now “n = 3 per group” and “Tα” copy as typed | `test_formatted_svg_labels_read_in_order_and_do_not_move` |
| Preflight | New rows: points outside the axes, n and SD of each group, line vertices, text in files. Page, text size, clipping, overlap, units, titles and sources were there | `tests/test_fs05_exports.py` |
| Journals | ACS, Elsevier and Nature pages read on 2026-12-22. www.rsc.org refuses automated reading (HTTP 403, tried again on 2026-12-23), so RSC limits stay “Not verified” and can never pass | `JOURNALS` in `figure_layout.py` |

The preflight advises. It does not say that a journal accepts a figure.

**One accepted output changes.** The SVG of a figure with scientific text has its characters in reading order now. In the control figure all 28 formatted characters keep position and style, and Chromium draws the old and the new file with no pixel difference. PNG, TIFF and PDF are identical.

**Other programs.** Four-panel figure, 177.8 × 135 mm, and a figure calculated from saved fits. Dark pixels at 300 dpi that have no counterpart nearby in VitriFit's own PNG:

| Program | File | Four panels | Calculated |
|---|---|---|---|
| Poppler | PDF | 0 within 0.5 mm | 0 within 0.5 mm |
| MuPDF | PDF | 0 within 0.5 mm | 0 within 0.5 mm |
| LibreOffice Draw | SVG, outlines | 0 within 0.5 mm | not tested |
| LibreOffice Draw | SVG, editable text | 0 within 0.85 mm | 0 within 1.5 mm: it moves an axis title by 1.3 mm |

Use PDF or outlines when the place of the text matters in another program. Illustrator, CorelDRAW and Inkscape are not available here and were not tested.

Values measured in the exported SVG with its own ticks: curves 0.0 pt from the stored points, bars equal to the group means, page 177.80 × 135.00 mm.

![Export notes](evidence/cp5-exports.png)

Tests: `tests/test_fs05_exports.py`, `validation/fs05_studio_browser.py exports` and `calculated_library`.

## CP6 · Regression, performance, proposals

App code is the CP5 head `43878ab`. CP6 changes two older browser scripts, adds the renderer comparison and documents.

| Check | Result |
|---|---|
| All Python tests, run here | 2651 passed, 3 skipped, 4 failed. The 4 are Streamlit tests that ran out of time |
| The same 4, one at a time | 2 pass, 2 time out again. The accepted `e2e6506` gives the same result on this machine |
| GitHub CI on `43878ab` | All jobs passed: Linux and Windows with Python 3.11 and 3.13, browser build, Windows desktop |
| Browser logic, types | 65 passed, no type error |
| Chromium | 25 checks passed: FS-01 to FS-05, Studio shell, DMA & Tensile Studio, guided publication, FTIR, thermal |
| 48 comparison lines | 47 identical, 1 changed as described in CP5 |

**Two older Chromium checks failed first.** Both were left behind by CP4, and the app was right.
- `fs01`: the style section has a second fold-out, and the save button reads “Save copy” while a saved figure is open.
- `fs03 sizes`: a copy with an unchanged name is now called “Film (copy)”.

The scripts now use the new names. Their other assertions are unchanged.

**Speed.** Median of 5, four panels, seconds:

| | Points | Preview | SVG | PDF |
|---|---|---|---|---|
| Accepted | 3,815 | 0.67 | 0.60 | 0.78 |
| Now | 3,815 | 0.65 | 0.55 | 0.89 |
| Accepted | 96,017 | 0.93 | 0.86 | 1.12 |
| Now | 96,017 | 0.94 | 0.98 | 1.03 |

Single values vary by about 0.1 s between runs, in both directions.

**Proposals, not implemented:** [one figure renderer](RENDERER_PLAN.md) (P2-15) and [browser checks in CI](CI_PROPOSAL.md) (P2-14).

## State of the backlog

P2-1 to P2-13 are closed by the checkpoints above, or were already done in #52 as listed in CP0. P2-14 and P2-15 are proposals that wait for a decision. The four minor findings of the independent review are P2-16 to P2-19 in [REVIEW_FIXES.md](REVIEW_FIXES.md).
