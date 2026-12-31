# Adding a method to VitriFit 3

A method is found by its folder name, the `kind` in the analysis file. Adding one changes no shared file, so several can be
built at the same time. `stress_relaxation` is the worked example.

| Place | What goes there |
|---|---|
| `vitrifit3/methods/<kind>/__init__.py` | exports `METHOD`, a `Method` (see `vitrifit3/methods/__init__.py`) |
| `vitrifit2/web/v3/methods/<kind>/index.ts` | exports a `Method` by default (see `vitrifit2/web/v3/method.ts`) |
| `tests/test_v3_<kind>.py` | numbers against 2.1 and against known values, save and reopen, damaged files, refusals |
| `validation/v3_methods/<kind>.py` | `run(browser, shots)`: open data, analyse, save, reopen, export. `v3-browser` starts it |

The kinds are `stress_relaxation`, `dma`, `tensile`, `rheology`, `dsc`, `tga`, `ftir`, `actuation`. Name, order and one-line description
of each are already in `vitrifit2/web/v3/catalog.ts`. The card appears when the folder exists.

## Python side

- Text tables, `.xlsx` and `.xls` are read by the 2.1 reader. Another instrument format is one module in `vitrifit3/readers/`, which every method then
  has; the method lists the suffix in its `accept`. A method that needs its own request to read a file sets `read` in `index.ts`.
- `analysis`: a `common.Strict` model with everything the researcher confirmed, the settings and the results.
- `check(analysis, sources)`: rebuilds the data from the source bytes and refuses results that do not belong to them. It
  recalculates no fit. It returns True when another engine version made the results.
- `upgrade(analysis)`, optional: fills in settings that a file from an older version lacks. It runs on opening, after the file was
  checked as saved, and changes no value and no result.
- `router`: own requests, served below `/api/<kind>/`. They keep no state. The calculation is a call into `vitrifit2`, never a new formula.
  Functions of 2.1 that need the library store are not usable directly; call the function below them that takes data.
- `figure` and `panels`: a subclass of `figures.Style`, and a function that returns 2.1 plot snapshots with caption notes.
  Build them with `figures.trace` and `figures.axis_settings`.
- `tables`: CSV exports, written with `tables.csv_text`.
- `measured` and `measured_tables`, optional: plots and CSV of what was measured. They get the source files of the request, so they work before
  anything is confirmed or calculated. DSC and TGA draw their stored `views` instead.

`common.table` reads columns of a sheet as a 2.1 workbook dataset. `common.digest` treats 120.0 and 120 as the same number, as the
browser does. Compare and sign results with it only.

## Interface side

- `legacy`: suffixes of older files, such as `[".vdma"]`. The frame posts the bytes to `/api/<kind>/legacy` and opens the returned `{doc, notes}`
  as an unsaved analysis. When several methods find something in one file, the researcher chooses.
- `steps`: the first is `Data`, where the researcher confirms columns and units, and the last is `Figure`. Use as few as the method needs.
- A result holds the request it was made from. It is current while `same(result.request, request of the settings on screen)`;
  otherwise show it as stale and keep it out of figures and CSV.
- Shared parts: `common.ts` (colours, numbers), `ui.tsx` (fields, `Chart`), `columns.tsx` (columns, units, rows), `files.ts` (requests), `intervals.ts` (RheoCompass exports),
  `trim.tsx` (removing points, undo),
  `FigureFrame.tsx` (preview, size, text, export). Reading proposals of 2.1 in `vitrifit2/web/src` can be imported when they are pure functions.
- Put styles that only one method needs in its own folder.

## Rules for every method

- Measured data can be seen, drawn and exported as soon as its columns and units are known. Only a calculation asks for the rest and for the confirmation.
- Units, columns and conditions are proposals until confirmed. What a file does not state stays empty and is asked for.
- Raw values never change. Rows left out are stored beside the data in row numbers of the file.
- Warnings and reason codes of the engine are shown, in plain sentences.
- Example names in screenshots and gates are materials ("Material A"), never the names of models.

Run `node tools/verify.mjs v3-build v3-browser` and the tests of the method.
