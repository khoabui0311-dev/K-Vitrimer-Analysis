# CX-67 — Universal Plot and Axis Controls

Base: accepted CX-66 `9a0310a5d2dc0a9cca6381f68fc6228cbf522a1d`.
CL-49 `94f252b` is integrated with attribution as `bbcb305`. Exact-head CI and independent review are recorded in issue #6.

## Delivered

DMA, DSC and FTIR now share a display-only axis model, right-panel Axis Properties and Plotly rendering/export component. Each axis independently supports linear/log scales, automatic/manual limits, additive tick spacing, reversal and automatic reset. Limits are entered in displayed units; logarithmic exponents are only the internal Plotly layout representation. Compatible multiple Y traces and an optional independent Y2 are supported. Modulus uses the existing DMA conversion factors; DSC supports W/mW and equivalent W/g/mW/mg. FTIR wavenumber orientation remains reversed by default.

Variable selection is restricted to confirmed parsed variables and canonical source-row indices. It does not remap analysis columns, infer units, interpolate or modify results. Changing display units/variables clears draft limits to avoid reinterpreting numbers in another unit. Invalid choices retain the last valid display. Nonpositive log values, nonfinite values and underflow become indexed gaps with warnings; SVG includes hidden X/Y counts per affected series. Tick counts are bounded for every overlay. Raw arrays, physical rows, analysis windows, saved records, CSV and exact analytical JSON remain unchanged.

The central plot and results remain together, with independently scrolling properties and a visible primary action. FTIR reuses the Studio workspace. Narrow-layout action errors have a bounded height, and keyboard focus reserves space above the fixed action bar. Plotly zoom/reset and SVG remain available.

## Acceptance and reproduction

Local Windows development acceptance: **1737 scientific tests passed**, **24 desktop harness tests passed**, locked production build and all JavaScript smoke tests passed. CL-49 has 14 Python tests and 12 JavaScript contracts, including production adapters and oracle mutation checks. Only its Python launcher was adjusted to explicitly request TAP output; assertions and expected scientific values were not changed.

All eight cumulative Chromium gates passed: Studio navigation, thermal workspace, compact thermal import, FTIR workspace, FTIR comparison/session, guided FTIR, TGA and guided publication. New browser assertions exercise actual-unit log limits, invalid-range refusal, independent Y axes, compatible-unit conversion, unchanged CSV/JSON, source-row selection despite conflicting point indices, reversed FTIR, SVG gap disclosure, visible keyboard focus and compact viewports.

```sh
python -m pytest -q --tb=short
python -m unittest desktop_v2.test_smoke_environment desktop_v2.test_desktop_host desktop_v2.test_native_smoke
# In vitrifit2/web, after npm ci:
npm run build
npm run test:ftir
# From repository root, with Playwright Chromium installed:
python -m validation.studio_shell_browser
python -m validation.thermal_workspace_browser
python -m validation.thermal_import_studio_browser
python -m validation.ftir_workspace_browser
python -m validation.ftir_comparison_browser
python -m validation.ftir_guided_browser
python -m validation.tga_workspace_browser
python -m validation.guided_publication_browser
```

Set `CX67_SCREENSHOTS=docs/v2/acceptance/cx67` to regenerate the after-images. Each gate uses a disposable library and synthetic measurements. Native WebView2 acceptance additionally checks actual-unit manual limits, unit changes and unchanged 45 °C DMA results, plus the existing desktop download/persistence/lifecycle and 100/125/150% zoom checks. Passing the Python harness alone is **not** native WebView2 acceptance.

## Actual visual evidence

| Source | Before | After |
| --- | --- | --- |
| DMA | [CX-66 browser capture, 1366×768](before-dma-cx66-1366x768.png) | [1366×768](dma-axis-1366x768.png), [1280×720](dma-axis-1280x720.png) |
| FTIR | [User-supplied CX-65/CL-46 application capture](before-ftir-supplied.png) | [1366×768](ftir-axis-1366x768.png), [1280×720](ftir-axis-1280x720.png) |
| DSC | — | [1366×768](dsc-axis-1366x768.png), [1280×720](dsc-axis-1280x720.png) |

The FTIR before-image is supplied historical evidence, not an exact CX-66 recapture. After-images are actual browser captures, not mockups. Additional [DMA](dma-axis-685x499.png) and [FTIR](ftir-axis-685x499.png) captures document stacked narrow layouts. PNGs are intentionally included despite the generic ignore rule.

## Bounded independent-review fixes

Claude's review of `8a58ab6` ([7386427862](https://github.com/khoabui0311-dev/K-Vitrimer-Analysis/issues/6#issuecomment-7386427862)) identified lost FTIR offset disclosure. Offset mode now labels every affected axis with `+ display offset`, captions each trace's offset inside the figure/SVG, and restores unshifted/display/offset hover values. The exported SVG is asserted in the real comparison browser gate. [Actual offset figure capture](ftir-offset-disclosure.png).

All four P3 observations are addressed: tick-density validation covers the union extent across overlays; FTIR observed features use 10-pixel markers and reference annotations have a distinct colour; DMA E″/tan δ retain dotted/dashed lines; resetting one axis leaves other pending edits unapplied. Focused helper and browser assertions cover these behaviours.

For P2 performance, source-derived datasets and applied display arrays are memoized independently of draft edits. Maximum-sized actual browser imports retain all 200,000 FTIR points and 50,000 DMA rows (two marker traces). Local measured import/render times were 1.51 s / 2.56 s, with draft edits 0.14 s / 0.37 s. The browser gate logs timings, verifies full Plotly calculated-point counts and array identity across draft edits, and requires edits under 5 s. These are local Chromium measurements, not universal hardware guarantees or a claim of maximum-size native WebView2 measurement. SVG rendering is retained without downsampling; final native compatibility still exercises actual WebView2 and scaled viewports.

## Boundaries

Display settings are ephemeral and are not added to saved records or portable-session schemas. SVG reflects the current displayed axes; existing point CSV and provenance JSON retain their existing formats and complete data, rather than becoming axis-settings sessions. FTIR comparison remains below the main spectrum workspace and has its own shared properties. Other modalities and Figure Studio retain their existing interfaces for a later integration. No algorithms, database schema or raw-byte storage changed.

The [owner-approved CI separation](../../proposals/CX67_CI_RESOURCE_SEPARATION.md) adds a manual native compatibility workflow. Existing scientific/browser files and default installer behavior are unchanged. A manual opt-in on the registered Windows workflow calls the new native workflow without requiring a main merge; its default false preserves full-installer execution. Native compatibility retains the Windows bundle and WebView2 gates but omits installer creation and install/uninstall. **Preview 66 remains the last validated installer**. The next full installer milestone is CX-71/72, or earlier for installation-sensitive changes. Development, native compatibility, installer and release acceptance are separate; CX-67 does not claim a new installer or release.
