# CL-49 — Universal Axis Controls: acceptance contract for CX-67

Status: test/docs only. Base `9a0310a` (CX-66 DONE). No runtime, UI or schema changes. Synthetic data only.

Tests:
- `tests/js/cl49_axis_contract.test.mjs` (Node ≥ 22.6, `--experimental-strip-types`)
- `tests/test_cl49_axis_controls_contract.py` (runs the JS contract; publication-export invariants)

## 1. Principle

Axis controls are **display state**. They may change what is drawn, never what is selected, computed or saved.
Any setting that cannot be drawn faithfully is **refused with a reason** (invalid range or unit) or **disclosed with a count** (points hidden on a log axis). It is never silently repaired: no swapping, no clipping, no abs(), no epsilon.

## 2. Proposed module contract (`vitrifit2/web/src/axisControls.ts`)

The names are a proposal. If CX-67 picks other names, the adapters in section C of the JS test are re-pointed, and the expectations stay the same.

```
Settings  = { x:  {variable, scale, range, reversed},
              y1: {variables[], unit, scale, range, reversed},
              y2: null | same as y1 }
scale     = "linear" | "log";   range = null | [min, max];   reversed = boolean
Variable  = {label, dimension, unit, values[], rows[]}      // values in canonical unit, file order

validateAxisSettings(settings, variables) -> {ok:true} | {ok:false, errors:[{axis, code}]}
axisLayout(settings, variables)           -> Plotly xaxis / yaxis / yaxis2 (throws if invalid)
displayValues(values, axis, unitFactor)   -> {y: (number|null)[], hidden: {nonfinite, nonpositive_on_log, underflow}}
```

## 3. Acceptance criteria

| ID | Criterion | Covered by |
|---|---|---|
| AX-1 | X, Y1 and Y2 scales are independent (any mix of linear and log). | JS B1 and B2, "independent scales" |
| AX-2 | A manual range is null or `[min, max]` with both bounds finite and `min < max`. min ≥ max, NaN, ±∞, strings and one-sided ranges are refused. **Bounds are never swapped.** | JS B1; Py P1 |
| AX-3 | A log axis with a range minimum ≤ 0 is refused (`log_range_nonpositive`). | JS B1; Py P1 |
| AX-4 | Plotly log ranges are written in log10 units (`[1, 1000]` → `[0, 3]`). | JS B2 (mutant `log10Range`) |
| AX-5 | FTIR cm⁻¹ is reversed by default, and **stays reversed under a manual range** (`[1600, 1800]` → `range: [1800, 1600]`). Today `FtirWorkspace.tsx` uses `autorange: "reversed"`, which a manual range would override. | JS B2 (mutant `reverseManual`) |
| AX-6 | Zero and negative values are plotted on linear axes. On log axes they become `null` placeholders, counted in `hidden.nonpositive_on_log`, and the count is shown to the user. NaN and ±∞ are always `null` and counted. Unit-conversion underflow is `null` and counted. | JS B3 (mutant `nullPlaceholders`); A1 |
| AX-7 | Displayed arrays stay **index-aligned** with `rows[]`: no sorting, compaction or removal. Hover and export rows must map to physical source rows. | JS B3 and B4 |
| AX-8 | Units come from the variable's dimension (Pa/kPa/MPa/GPa for modulus, and so on). Unknown units, case-wrong units (`mpa`) and dimension mismatches are refused. The axis title names the unit actually used. | JS B1 and B2 |
| AX-9 | Variables are chosen manually. Unknown variables, an empty Y1, the same variable on X and Y, the same variable on Y1 and Y2, and mixed dimensions on one axis are refused. Two variables of one dimension may share an axis (E′, E″). | JS B1 (mutant `dimensionCheck`) |
| AX-10 | Dual axis: Y2 is `overlaying: "y", side: "right"`, with its own scale, range and unit. | JS B2 |
| AX-11 | **Export equals display**: PNG, SVG and PDF are rendered from the same `axisLayout()` output the user sees after the change. Data/CSV export is **never filtered** by display range or log hiding. | Section 5 browser gate (CX-67) |
| AX-12 | **Science isolation**: axis settings are not part of `sourceKey`, `saveBody`, analysis configs, onset/midpoint windows, FTIR band rows or stored results. Changing them never invalidates or alters a saved analysis. | JS A2 and A3; Py P4 and P6 |
| AX-13 | Pure functions: settings, values and row arrays are not mutated. | JS B4; Py P4 |
| AX-14 | Publication export: invalid manual limits are refused before any limit is applied. Material X stays linear. Log time refuses zero time. Pinned sources and hashes are identical for every axis setting. | Py P1–P3, P6 and P7 |
| AX-15 | Responsive layout: at 1280×720, 1366×768 and 685×499 (Windows 150% zoom of 1028×748), and at Windows 100/125/150%, the axis controls are reachable without horizontal page overflow. The plot keeps a minimum readable size. Apply/Reset is visible without scrolling the plot out of view. | Section 5 browser gate (CX-67) |

## 4. Current behaviour (baseline at `9a0310a`)

- `dmaFigure.modulusDisplay` already hides and counts non-finite, non-positive-on-log and underflow values (A1).
- The guided DMA raw view hard-codes `type: dma ? "log" : "linear"`. There is no manual range and no reversal control.
- FTIR reversal is done with `autorange: "reversed"` only. AX-5 matters as soon as manual ranges exist.
- `thermalBinding.sourceKey` and `saveBody` carry no display fields (A2). FTIR band selection works by value and file-order row (A3).
- Publication `_limits` refuses non-finite, non-increasing and non-positive-log limits (P1).

**Decision D1 (owner).** On a log axis with non-positive values, the Studio UI *hides and counts* (AX-6), but publication `material_panel` *refuses* ("Log Y axis would hide non-positive measurements"); P5 pins this. Both are honest, but they differ. My recommendation is to keep both: refusal suits a final figure, and hide-and-count suits interactive exploration. The UI must show the count, and the figure export from the Studio must state the count in its caption or manifest, or refuse. CX-67 must not hide data silently in an exported figure.

## 5. Browser gate for CX-67 (to run at the exact head)

1. Load the synthetic DMA fixture → set Y1 to log in MPa → set a manual range → export PNG/SVG. The SVG axis ticks match the on-screen range, and the CSV export row count equals the source row count.
2. Toggle X/Y1/Y2 scale and range repeatedly → the saved analysis JSON (`GET` the analysis) is byte-identical, and there is no "unsaved analysis changes" prompt.
3. FTIR: enter a manual range of 1600–1800 → the axis is still high→low, and the selected band rows are unchanged.
4. Enter min > max, NaN, or a log minimum ≤ 0 → an inline error names the axis, and the previous valid plot stays.
5. Run viewports 1280×720, 1366×768 and 685×499 with `deviceScaleFactor` 1/1.25/1.5 → `scrollWidth ≤ clientWidth`, and the axis controls are inside the viewport or reachable by vertical scroll within their panel.

## 6. Mutants (all must be killed by the table)

`strictIncreasing`, `logPositive`, `log10Range`, `reverseManual`, `nullPlaceholders`, `dimensionCheck`. JS B5 disables each rule in turn and asserts that the suite fails.
