# CL-66: FTIR interactive band selection (Early Beta UAT fix)

Branch `claude/cl-66-ftir-band-selection`. It is based on the frozen Beta 1 candidate `6ee211a` plus the CL-64/65 docs (`9dff577`). UI only: there are no backend, scientific-algorithm, schema or CI changes, and no installer was built.

## What changed

| UAT request | Implementation |
|---|---|
| Drag to select a band on the spectrum | A **Plot tool** radio group above the plot offers *Zoom / pan* (the default), *Select band* and *Select baseline anchors*. For absorbance only, where the ratio applies, it adds *Select reference band* and *Select reference anchors*. Selecting a band moves the tool on to the anchors. |
| Adjustable band boundaries; separately adjustable anchors | The band is a shaded rectangle whose edges, or the whole rectangle, can be dragged. Each anchor is its own dashed line and can be dragged on its own. |
| Snap to measured points with the existing rules | A drag gives two X values, which go through the unchanged CL-43 `selectWavenumberWindow`: nearest measured point, midpoint ties inward. The fields then hold the snapped **measured** wavenumbers. A drag end beyond the spectrum moves to the end point and says so; typed out-of-range input is still refused. |
| Fields sync with the plot; manual entry under Advanced | *Advanced: enter target/reference wavenumbers manually* (collapsed) holds the existing fields. Plot selections fill them, and typing in them redraws the shapes. |
| Selection separate from zoom and pan | Plotly's `dragmode` follows the tool. In a select mode, zoom/pan is paused and the hint says so. After each drag, Plotly's selection outline is removed so it never covers the shapes. |
| Baseline preview before analysis | The baseline is drawn as a solid line through the two measured anchor points, which is exactly the backend's two-point baseline. The text gives both points and states the feature measured: a peak above the baseline for absorbance, a trough below it for transmittance. If the anchors don't bracket the band, a warning appears. After analysis, the result's own baseline replaces the preview. |
| Axis Properties collapsed; Band analysis first | In FTIR, `AxisProperties` (new `collapsed` prop) sits below Band analysis and starts closed. Other workspaces are unchanged. |
| Preserve calculations, provenance, reversed axis | Requests are the same file-order row windows as before. Plot selection and typed selection give a **byte-identical** result JSON (browser gate). The wavenumber axis stays reversed. Provenance, the SHA and physical lines are unchanged. |

Plot selection needs Wavenumber on a linear X axis, because shapes are drawn in data coordinates. With any other axis setting, the plot tools are disabled and a hint points to Advanced.

## Evidence (synthetic data only)

- `validation/cl66_ftir_band_selection_browser.py`: **PASS**. It covers an absorbance peak at 1700 cm⁻¹ (ascending file order) and a %-transmittance trough at 1650 cm⁻¹ (descending file order). Checks: zoom never selects; drag band then drag anchors; snapped to measured points; baseline preview equals the anchor points; an anchor line and a band edge dragged and re-snapped; manual entry redraws the shapes; analysis feature `peak` / `dip`; plot vs typed results byte-identical; no overflow at 390 px.
- `tests/js/cl66_ftir_band_plot.test.mjs`: 7/7. Covers snapping equal to typed mapping in both orders and drag directions, inward ties, the disclosed end clamp, refusal of narrow drags, baseline definition, shape/role alignment and an unmodified axis.
- Existing gates are still **PASS**: `ftir_workspace_browser` (including the CX-67 FTIR axes and the 200 000-point check), `ftir_guided_browser`, `ftir_comparison_browser`, `thermal_workspace_browser` (shared `ScientificPlot` selection), `npm run test:ftir`, and FTIR pytest (152 passed).
- Gate adaptations are navigation only, with no assertion changed:
  - the three FTIR gates open the *Advanced* section before typing;
  - `open_axis` opens a collapsed Axis Properties panel.

## Screenshots

- `absorbance-peak-selection-before-analysis-1440x1000.png`
- `absorbance-peak-analysed-1440x1000.png`
- `transmittance-trough-selection-before-analysis-1440x1000.png`
- `transmittance-trough-analysed-1440x1000.png`
- `transmittance-trough-390x844.png`

## Known limitations

- The SVG export includes the selection shapes while they are shown.
- Touch drag is Plotly's own; it was not tested on touch devices.
