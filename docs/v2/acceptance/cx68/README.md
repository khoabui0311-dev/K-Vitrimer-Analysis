# CX-68 — provisional DMA comparison workspace

Base: CX-67 candidate `0143578a19439fe6b6c68b95858c73cfff481de9`.
Independent CX-67 acceptance remains pending. Owner authorized this isolated successor while Claude is usage-limited. Final acceptance requires chronological review of CX-67, CX-68 and any CX-69 successor.

## Delivered

Research Workspace → Compare → DMA measured curves discovers guided DMA results across specimens. Select windows to overlay saved E′ and tan δ; optional E″, display variables, units, axis ranges/scales/reversal and SVG reuse CX-67 controls. The results table stays directly below the plot. Three panes are retained at 1280×720 and 1366×768; smaller widths stack with a collapsible source explorer and visible export action.

The table reports the saved observed tan δ peak (Tα, not an assigned Tg), peak tan δ and E′ at one editable target temperature. E′ uses the nearest measured row within explicit tolerance; ties and out-of-tolerance requests are unavailable, never interpolated. Actual temperature, offset and physical source line accompany values. Full source rows, conditions, config, results and SHA-256 are retained in the observation JSON export. Display settings do not change this export.

New DMA measurement creation has typed optional frequency (Hz), strain amplitude (%), deformation mode and heating/cooling rate magnitude (°C/min). All start unrecorded; advanced JSON edits the same existing conditions object. Quick creation remains unrecorded. Existing records are never rewritten. Unstructured condition text is shown, never parsed as evidence.

Scan roles are explicit, comparison-local declarations, exported with the observation report; they are not inferred from direction, order or names. Inconsistent direction/role is flagged. Repeated analyses of a specimen are counted separately from specimens and never averaged in the workspace. Duplicate revisions or reuploads of the same acquisition window are refused; one file cannot claim the same scan role for distinct windows.

## Aggregation boundary and limitations

**Calculate mean remains disabled.** The owner has not approved the CL-48 proposed statistical criteria. No public request parameter can enable summary statistics. The pure `compare_dma_sources` evaluator implements the independent CL-48 proposed contract (including explicit choose-one/mean-of-k policies) for acceptance testing and subsequent approved reuse; the public workspace explicitly disables summary calculation. No repeat policy or statistical summary is exposed in the UI/API.

Missing/invalid required conditions, known mismatches, missing strain and contradictory roles are disclosed. Unknown never means matched. Strain and other conditions are preserved for review; equality of required metadata does not establish material equivalence. Cross-batch aggregation remains unavailable. No replicate independence is inferred.

This slice compares **guided** DMA windows with physical source rows. Existing legacy Material Matrix behavior is retained; legacy records are not silently reinterpreted. Comparison state is ephemeral; downloadable JSON is an observation/provenance snapshot, not an importable persistent comparison project and does not contain original raw bytes. Export original files or library backup separately. No database or existing session schema changes, new modality, scientific algorithm changes, main merge or release.

## Independent tests and reproduction

CL-48 `0e71d5c29441201b148a3fc4c8a754cb14dbeb35` was cherry-picked with attribution. Its oracle, expectations and characterization tests are unchanged. All 20 production adapters activate: **51 passed, zero skips**. The unchanged legacy catalog characterization remains valid; the dedicated DMA catalog explicitly opts into guided sources.

```powershell
$env:PYTHONUTF8='1'
.venv/Scripts/python.exe -m pytest tests/test_cl48_dma_comparison_contract.py tests/test_v2_dma_comparison.py -q --tb=short
.venv/Scripts/python.exe -m pytest -q --tb=short
node .build-tools/package/bin/npm-cli.js --prefix vitrifit2/web run build
node .build-tools/package/bin/npm-cli.js --prefix vitrifit2/web run test:ftir
python -m validation.guided_publication_browser
```

The existing cumulative publication browser gate calls `validation.dma_comparison_browser`: guided source discovery, two-specimen overlay, exact physical rows, tied nearest refusal, repeat/unknown/mismatch disclosures, unchanged scientific export after display-unit conversion, disabled mean, compact viewports and typed condition creation. All other seven cumulative browser gates are retained. Scientific and browser workflow policies are unchanged.

For local Windows browser execution use the base Python interpreter with the repository and `.venv/Lib/site-packages` in PYTHONPATH, and `PLAYWRIGHT_BROWSERS_PATH=.build-tools/browsers`, as documented for CX-67. `CX68_SCREENSHOTS` names the capture directory. `python -m validation.dma_comparison_browser` is the focused runner; `CX68_BEFORE_ROOT` may point to a separately built exact-base checkout to capture the pre-change page.

Local full scientific run before the last added safety test: **1802 passed + 47 subtests**. Final focused CL-48 plus public-boundary tests: **66 passed**. Final exact-head CI evidence is recorded in issue #6, including the final cumulative count. Existing warning classes remain (numerical overflow refusal fixtures and dependency deprecations). Production build retains the existing large Plotly chunk warning.

## Actual screenshots

All captures use synthetic records in temporary libraries, never a user's library.

- `before-cx67-comparison-1366x768.png`: actual build from exact CX-67 base, with guided DMA records present but absent from the old Compare page.
- `dma-comparison-1440x900.png`, `dma-comparison-1366x768.png`, `dma-comparison-1280x720.png`: actual CX-68 UI, two specimens, raw traces and measured results.
- `dma-comparison-685x499.png`: scaled compact layout with source drawer collapsed; export remains visible.

## Windows acceptance scope

The native smoke now opens a real two-specimen DMA comparison in WebView2, checks the saved peak, overlay and disabled aggregation, and checks viewport/action containment. Existing bundle, clean-PATH, download, persistence and lifecycle checks remain. Dispatch native-only compatibility on the candidate (`native_compatibility_only=true`). This is **not installer or release acceptance**. No installer creation/install/uninstall is required for this iteration; Preview 66 remains the validated installer baseline, next full milestone CX-71/72 or earlier installation-sensitive changes.
