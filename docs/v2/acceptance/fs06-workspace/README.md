# Figure Studio as a canvas-first workspace: findings, changes and evidence

Baseline: #68 at `c6421ef22dab22f5ae387f5c915d199edf825860`. Interface source: `6510390` (first version `7946ac9`,
changed after the independent review, see "After the review"). Later commits on this branch add only evidence. All data are synthetic. These are the author's own checks, not an independent review.

## What was there (CP0)

| Area | At the baseline |
|---|---|
| Direct editing | Curves, bars, axes, legends and annotations could already be clicked, and legends and annotations dragged. Nothing said so: no hover, and a click only scrolled a long form. |
| Settings | One column with every setting of the figure, the panel, the curve and all axes. The page was 2119 to 2383 px high in a window of 768 px. |
| Renderer | One Python renderer for preview and the four exports. It draws one figure at a time. |
| Preview | Waited 320 ms after an edit. Cancelling a request did not stop the server, so drawings could queue up. |
| Styles | Saved style presets and layout templates. Page size and type started from the default in every new figure. |
| Generic plots | Line, scatter, step, bar and histogram, up to three Y axes. Curves with different units on one axis were refused; the person had to find the right axis. |
| Figures | "Transferred" figures with frozen coordinates, figures calculated from saved analyses, and the legacy publication page. |
| Unsaved figures | Kept while other pages were shown. A reload lost them. |

## What changed

- **Workspace.** The figure stands in the middle, the panels, curves, axes and legend by name on the left, the settings of the selected part
  on the right. Each area scrolls by itself. New, open, name, undo, redo, save, copy and export stay in view. Both sides fold and resize,
  and are remembered.
- **Selection.** Click a part on the figure or in the list. The figure outlines it and names it under the pointer. In the list, Enter leads to
  the settings and Escape back. Only the settings of that part are shown; less used ones are folded and stay as they were left.
- **Preview.** One drawing at a time. While it runs, only the newest edit waits; an outdated drawing is never shown as current, and copy and
  export wait for the current one.
- **Unsaved figures.** They come back after a reload, also with an edit made just before it. Figures left in another window are offered on the
  start page and open only when asked. Ctrl+S saves.
- **Axes from units.** With curves of different units the plot builder proposes axes and says why. Nothing moves until "Use these axes" is
  pressed or an axis is chosen in the table. Columns without a unit are named and never assigned. Bar aggregation and the error definition
  are still open questions to the person.
- **Size and type for the next figure.** Page size, journal, font, type sizes, axis lines and panel letters carry over. Scales, limits, units,
  text mode and file options do not. "Use the standard look" goes back.
- **Copy figure.** Copies the PNG of the validated export at the chosen resolution, repeats its warnings, says that a picture carries no source
  information and offers the provenance record. A figure from saved analyses copies its saved version.

The legacy publication page is unchanged and still available.

## Presses and scrolls

`validation/fs06_measure.py` runs the same steps in both versions: open the plot builder, create, edit colour, width, axis limits, axis title,
legend and page width, undo and redo, save, export four formats. A press is one button or field, a list counts 2. A scroll is counted when the
next control is not fully visible. Each cell is presses + scrolls. Copy is new and not part of the total.

**1366 x 768**

| Figure | Version | open | create | edit | undo, redo | save | copy | export | total | figure visible | page height |
|---|---|---|---|---|---|---|---|---|---|---|---|
| line | before | 1 + 0 | 3 + 1 | 10 + 3 | 2 + 1 | 1 + 0 | – | 12 + 1 | 29 + 6 | 96% | 2119 px |
| line | after | 1 + 0 | 3 + 0 | 11 + 0 | 2 + 0 | 1 + 0 | 1 + 0 | 12 + 0 | 30 + 0 | 100% | 805 px |
| scatter | before | 1 + 0 | 3 + 1 | 10 + 3 | 2 + 1 | 1 + 0 | – | 12 + 1 | 29 + 6 | 96% | 2119 px |
| scatter | after | 1 + 0 | 3 + 0 | 11 + 0 | 2 + 0 | 1 + 0 | 1 + 0 | 12 + 0 | 30 + 0 | 100% | 805 px |
| bar | before | 1 + 0 | 13 + 1 | 9 + 2 | 2 + 1 | 1 + 0 | – | 12 + 1 | 38 + 5 | 96% | 2375 px |
| bar | after | 1 + 0 | 13 + 0 | 10 + 0 | 2 + 0 | 1 + 0 | 1 + 0 | 12 + 0 | 39 + 0 | 100% | 805 px |
| three | before | 1 + 0 | 11 + 1 | 10 + 3 | 2 + 1 | 1 + 0 | – | 12 + 1 | 37 + 6 | 96% | 2383 px |
| three | after | 1 + 0 | 8 + 0 | 11 + 0 | 2 + 0 | 1 + 0 | 1 + 0 | 12 + 0 | 35 + 0 | 100% | 805 px |

**911 x 512, the same screen at 150 %**

| Figure | Version | open | create | edit | undo, redo | save | copy | export | total | figure visible | page height |
|---|---|---|---|---|---|---|---|---|---|---|---|
| line | before | 1 + 0 | 3 + 1 | 10 + 3 | 2 + 1 | 1 + 0 | – | 12 + 1 | 29 + 6 | 92% | 2391 px |
| line | after | 1 + 0 | 3 + 0 | 11 + 0 | 2 + 0 | 1 + 0 | 1 + 0 | 12 + 0 | 30 + 0 | 100% | 552 px |
| scatter | before | 1 + 0 | 3 + 1 | 10 + 3 | 2 + 1 | 1 + 0 | – | 12 + 1 | 29 + 6 | 92% | 2391 px |
| scatter | after | 1 + 0 | 3 + 0 | 11 + 0 | 2 + 0 | 1 + 0 | 1 + 0 | 12 + 0 | 30 + 0 | 100% | 552 px |
| bar | before | 1 + 0 | 13 + 1 | 9 + 3 | 2 + 1 | 1 + 0 | – | 12 + 1 | 38 + 6 | 92% | 2553 px |
| bar | after | 1 + 0 | 13 + 0 | 10 + 0 | 2 + 0 | 1 + 0 | 1 + 0 | 12 + 0 | 39 + 0 | 100% | 552 px |
| three | before | 1 + 0 | 11 + 1 | 10 + 3 | 2 + 1 | 1 + 0 | – | 12 + 1 | 37 + 6 | 92% | 2655 px |
| three | after | 1 + 0 | 8 + 2 | 11 + 2 | 2 + 0 | 1 + 0 | 1 + 0 | 12 + 0 | 35 + 4 | 100% | 552 px |

The gain is in scrolling and in seeing the figure while editing, not in fewer presses: line, scatter and bar figures need one press more, because
the page width is now behind "Page and style". Three axes need two presses fewer. At 150 % the three-axis figure still needs four scrolls,
two while creating and two while editing.

## Results are unchanged

- No Python file of the application changed: `git diff --stat c6421ef -- 'can_relax/**' 'vitrifit2/*.py' 'vitrifit_dma/**'` is empty.
  No schema, saved format or dependency changed.
- The four figures above give the same design, provenance, warnings and files (SVG, PDF, PNG, TIFF) in both versions and at both sizes.
  Times, random mark names and the random identifiers of a sheet are masked, with the digest that covers those identifiers. Record: `parity.txt`.
- Figures saved by the baseline open here with the same design; looking through their settings changes nothing, and all 16 files are the same
  (`fs06_measure old`).
- `validation/ux_21_parity.py`, the session of #68 with calculated figures and the DMA and tensile studio: 32 of 32 requests and files identical.

## Checks

- `validation/fs06_workspace_browser.py`, seven parts: selection by figure, list and keyboard; undo and redo; hidden curves; fold and resize;
  1366×768, 911×512 (the same screen at 150 %) and 640 px; slow and refused previews; drafts over navigation, reload and windows; axis proposal
  and override; size carried over; copied pixels equal to the PNG export; refused clipboard; figures from saved analyses.
- `vitrifit2/web/tests/figureWorkspace.test.mjs`: preview queue, axis proposal, remembered size, selection.
- Existing browser scripts of the figure, plot, workbook, thermal, FTIR, tensile and TGA tools: with the seven new parts and `ux_21_browser`, 62 runs, all pass on
  `7946ac9`, among them the nine that CI runs. 769 Python tests of figures, plots, FTIR and publication pass, 3 are skipped.

### Changed existing scripts

Only steps were changed, not what is compared. `validation/studio_parts.py` selects the part that has a field before the field is used. Axis limits
are visible without opening a section, "logarithmic" is now the existing scale list, and the sources of a calculated figure are one of its views.
Four steps differ because behaviour did: after a page load the unsaved figure is open again, so `fs01`, `fs03` (twice) choose "Start new figure";
`fs03` also forgets the remembered size before it checks the automatic one.

## After the review

The review of `66cb89c` found two blockers in the recovery of unsaved figures. Both were reproduced, and a third way to the same loss was found:
a figure opened before the browser had read its kept drafts was replaced as well.

- **Late reply.** A recovered figure opens at once and its saved record is read afterwards. The reply only connects the two. It counts only
  while that draft is still open and waiting, and it never changes the draft, its name or its undo history.
- **Failed read.** The draft keeps the ID and name of its saved figure, also over further reloads. The page says what failed and offers "Try
  again". No save, button or Ctrl+S, is possible until the record was read.
- **Missing record (404).** This is said. The draft stays connected until a person presses "Keep as a new figure".
- **Leaving such a draft.** The question offers "Keep for later", "Discard changes" and "Cancel". Kept figures are listed on the start page.
- **Figure already open.** A draft that is found late is stored under its own name and offered with "Open it". The open figure stays.
- **Open saved….** Choosing the empty entry of this list no longer detaches the open figure from its record.
- **Low windows.** Up to 700 px height the warnings are folded behind their number, "⚠ 5 warnings", beside "Rendered". One press shows all.
- **Focus figure** folds both sides and the page header. Both sides can be opened again there, and everything can be edited.

Size of one three-axis figure on the screen, both sides open, in px:

| Window | `66cb89c` | now | focus view |
|---|---|---|---|
| 1366×768 | 660 × 425 | 660 × 425 | 847 × 544 |
| 1093×614 (125 %) | 292 × 188 | 473 × 304 | 680 × 437 |
| 911×512 (150 %) | 292 × 188 | 370 × 238 | 521 × 335 |

`validation/fs06_recovery_browser.py` has seven parts: late, slow, failed, missing, windows, calculated, canvas. All seven fail on `66cb89c` and
pass here. `tests/test_figure_web_units.py` runs the unit tests of the interface with pytest; without npm packages it leaves out five files that
need one, and the browser workflow runs all eleven.

Repeated on `6510390`:

- 69 of 69 browser runs: the 62 of the first version and the seven new ones.
- Against `c6421ef`: 48 of 48 records of the four figures at two window sizes (design with coordinates and provenance, warnings, SVG, PDF, PNG,
  TIFF) and 32 of 32 records of the #68 session are the same (`parity.txt`, `parity-session.txt`). At 150 % the measurement presses the warning
  number once before it reads the warnings; this press is not in the table above.
- Figures saved by `c6421ef` open with the same design and give the same 16 files.
- 784 Python tests of figures, plots, FTIR and publication pass, 3 are skipped. All 67 unit tests of the interface pass.

One run on the way failed and showed a real fault: the waiting "Save changes" button turned into "Save copy" when the record arrived, so a press
at that moment stored an unrelated copy. It is one button now, and the part "failed" checks it.

New pictures: `after/1093-canvas.png`, `1093-focus.png`, `911-canvas.png`, `911-focus.png`, `record-not-read.png`, `record-missing.png`.

## Integration outside Figure Studio

The Workbook import and the navigation code were not touched. These places are shared and could conflict with other work:

| File | Change |
|---|---|
| `PlotBuilder.tsx`, `genericPlot.ts` | "Plot columns" in the Workbook: proposed axes, "Open in Figure Studio" at the top, the same preview queue, remembered size. |
| `style.css` | One block at its end. While a figure is open, the page heading of the app is visually hidden and its margins are smaller, by selector only. |
| `Remembered.tsx` | An optional class name. |
| `api.ts` | The error of a refused request also carries its HTTP status. Messages are the same. |
| `v2-browser.yml`, `run_ftir_smokes.cjs` | The browser workflow also runs the recovery probes and every unit test in `web/tests`. Nothing was removed. |

## Limits

- A duplicated browser tab shares the name of its unsaved figure with the first one; after a reload only the one edited last comes back.
- Undo history does not survive a reload.
- The unsaved figure is kept in this browser only. If the browser refuses storage, the workspace says so.
- A browser may re-encode a copied picture. In Chromium the pixels were equal; resolution and metadata of the PNG are not promised by other programs.
- With both sides open the figure is still smaller than on #68 at 125 and 150 %, where the page scrolled instead. Focus view makes it larger than there.
- While the saved figure of a draft cannot be read, the draft cannot be saved, not even as a copy. It can be edited, exported, or kept for later.

## Not tested

Windows: native window, WebView2 (also its clipboard), installer, real display scaling, high contrast and screen readers. Firefox and Safari.
Real instrument files and very large figures. No researcher outside this work has tried it.
