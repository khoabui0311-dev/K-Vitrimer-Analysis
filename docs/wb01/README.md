# WB-01 · Workbook Workspace

Quick Analysis → **Workbook** and Research Workspace → **Workbook** open the same workspace
(`vitrifit2/web/src/NumericWorkspace.tsx`). Screenshots in `screenshots/` come from the running app with the
synthetic data in `examples/workbook/`.

## Launch locally

```bash
pip install -r requirements.txt -r requirements-v2.txt
cd vitrifit2/web && npm ci && npm run build && cd ../..
VITRIFIT2_DATA_DIR=/path/to/a/test-library python run_v2.py     # then open http://127.0.0.1:8000
```
(Windows: `run_v2.bat`.) Leave `VITRIFIT2_DATA_DIR` unset to use the normal local library.

## Tests

```bash
python -m pytest -q tests/test_wb01_workbook.py tests/test_chp_assembly01_numeric.py tests/test_chp_assembly02_relaxation.py
node --experimental-strip-types --test tests/js/*.test.mjs
node validation/js/wb01_workbook_browser_smoke.cjs     # with the app running on a throw-away library
```

## Known limitations

- A saved dataset stores the workbook table (cell text, names, quantities, units) as its original input; the
  original XLSX/CSV file bytes are not archived (the existing contract keeps those only for the documented template).
- Saving requires every cell to be a number and every column a name and unit (the existing strict contract).
  Blank or text cells are allowed while editing and plot as gaps; trailing empty rows are left out on save.
- Saved display keeps X, first Y and first right-axis Y; extra Y columns, log scales and ranges are not saved.
- Quantity is free text with suggestions; it is stored but not validated against units (deferred to dataset integration).
- Overlay matches columns by quantity, then name; unrelated units on one axis are refused by the existing axis controls.
- Quick Analysis work is kept in browser-tab session storage only; closing the tab discards it (a warning is shown).
- CSV export uses the template v1 format, which carries names and units but not quantities.
- At most 32 columns can be saved (existing contract); files up to 256 columns can be opened and plotted.
