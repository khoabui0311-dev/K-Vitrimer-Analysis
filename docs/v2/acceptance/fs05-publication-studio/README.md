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
- A setting is used only for the curve and sources it was made for. Otherwise it is left out and the figure says so.
- Points outside manual limits are counted in a warning.

A figure without these settings is stored and drawn as before: the same 48 comparison lines as in CP1 are identical.

![Legend moved by hand](evidence/cp2-editing.png)
![Calculated panels](evidence/cp2-calculated.png)

Tests: `tests/test_fs05_editing.py`, `vitrifit2/web/tests/figurePick.test.mjs`, `validation/fs05_studio_browser.py editing` and `calculated_editing`.
