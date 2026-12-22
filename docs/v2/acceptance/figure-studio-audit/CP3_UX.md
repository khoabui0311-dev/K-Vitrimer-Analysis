# CP3: Interactive editing and UX

Status: complete in Chromium on Linux. Measurements: `evidence/cp3_observations.json`, `evidence/cp3_zoom_overlay.json`.

## What works
- An edit appears in the publication preview in about 0.55–0.6 s.
- Colour, line, marker, axis title, unit, scale, limits, tick spacing and reversal can all be edited per curve or axis.
- An invalid log limit gives a specific error. No page errors occurred.

## Ranked usability problems
| Rank | Problem | Evidence | Backlog |
|---|---|---|---|
| 1 | Two overlaid films have the same colours and the same legend text | [Screenshot 1](screenshots/01_overlay_identical.png) | P0-1 |
| 2 | Reopen and "Start new figure" discard unsaved edits with no question | No dialog fired; edited colour was replaced | P0-2 |
| 3 | No text, arrow or reference-line annotation | 0 controls found | P1-3 |
| 4 | No Arial/Helvetica and no sub/superscripts; `T_g` and `10^3` print literally | [Screenshot 3](screenshots/03_laptop_scrolled.png) | P1-4 |
| 5 | No Undo; Ctrl+Z does nothing | Colour unchanged | P2-1 |
| 6 | The figure ignores click, double-click, right-click, drag and wheel, and cannot be reached by keyboard | 0 edits sent | P2-2 |
| 7 | Changing a range from Auto to Manual blanks the preview; the current limits are not filled in | [Screenshot 2](screenshots/02_manual_range.png) | P2-3 |
| 8 | At 1366×768 only 42 % of the preview is visible while editing right-axis ticks | [Screenshot 3](screenshots/03_laptop_scrolled.png) | P2-4 |
| 9 | Saving twice makes two entries with the same name; none can be renamed, deleted or overwritten | Two entries listed | P2-5 |
| 10 | Six fixed legend positions; the legend cannot be dragged | Option list | P2-6 |
| 11 | Zoom on the source plot is not carried into the figure | Range returned to Auto | P2-8 |

## Reload behaviour
Reloading lost the composer draft. One browser prompt appeared in the test, but it comes from the Workbook's own unsaved-data guard (`NumericWorkspace.tsx:101`). `FigureComposer.tsx` has no guard, so with a saved workbook no prompt is expected (**inferred from source**, not run).

## Compared with Origin
This compares observed VitriFit behaviour with general knowledge of Origin; Origin was not run. The main gaps are direct editing on the figure, undo, annotations and font control. VitriFit's pinned link from figure to source data is a strength to keep.

Untested: Firefox, Safari, touch input, screen readers.
Artifacts: `scripts/cp3_ux.py`, `scripts/cp3_zoom_overlay.py`, `screenshots/`. Next action: CP4.
