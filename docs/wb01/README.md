# WB-01 · Workbook Workspace

Quick Analysis → **Workbook** and Research Workspace → **Workbook** open the same workspace
(`vitrifit2/web/src/NumericWorkspace.tsx`). For a first plot, open `examples/workbook/dma_temperature_sweep.xlsx`,
choose **DMA sweep**, confirm the header rows and select **Create dataset and plot**. Set column quantities,
check **Log Y** and **Loss modulus**, and assign **Y right** to tan delta. All examples are synthetic.

## Launch locally

```bash
pip install -r requirements.txt -r requirements-v2.txt
cd vitrifit2/web && npm ci && npm run build && cd ../..
VITRIFIT2_DATA_DIR=/path/to/a/test-library python run_v2.py     # then open http://127.0.0.1:8000
```
On Windows, run `set "VITRIFIT2_DATA_DIR=%CD%\WB01-demo"` in Command Prompt, then `run_v2.bat`.
The acceptance ZIP includes the built interface. Skip the npm step when `vitrifit2/web/dist/index.html` is present.

## Tests

```bash
python -m pytest -q tests/test_wb01_workbook.py tests/test_chp_assembly01_numeric.py tests/test_chp_assembly02_relaxation.py
node --experimental-strip-types --test tests/js/wb01_workbook_model.test.mjs
node validation/js/wb01_workbook_browser_smoke.cjs     # requires Playwright and Chromium, full profile, empty test library
```

## Known limitations

- The library stores the workbook table, including names, quantities, units and values. Keep the original file
  separately. Workbook save does not archive the uploaded CSV or Excel file.
- Saving requires every cell to be a number and every column a name and unit (the existing strict contract).
  Blank or text cells are allowed while editing and plot as gaps; trailing empty rows are left out on save.
- A library save keeps X, first Y and first right-axis Y. Extra series, log scales and ranges are temporary.
- Quantities are editable text with suggestions. Check their compatibility with units before analysis.
- Overlays require unambiguous matches by quantity or name. The plot rejects incompatible display units.
- Unsaved work is temporary. Save datasets before closing the tab.
- CSV export uses the template v1 format, which carries names and units but not quantities.
- At most 32 columns can be saved (existing contract); files up to 256 columns can be opened and plotted.
