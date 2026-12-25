# Mechanical Studio recovery and integration

Baseline: develop `7b1631be22b9ef6b027846a0dd77adb9e3ad62e6`.
Recovered source: archive/2026-12/claude/awesome-hypatia-ultkzm
(`70d81491c3d02aed2ff610afae48beb9bb31dd63`).
The original archived source and tags are not modified. The candidate integrates
through the normal development and promotion pull requests.

## Product decisions

- Full-profile Quick Analysis now has a DMA & Tensile studio powered by Claude's recovered workflow, mounted on the existing local FastAPI server; no second server needs to be started. The project file (.vdma) retains the raw bytes, recipes, and figure settings. It is not automatically stored in the research SQLite database. **Save to library** stores the exact project file as a version in the research library (`vitrifit2/studio_library.py`), and the library backup includes it.
- Existing project/sample measurements and immutable saved analyses remain readable. The old project-linked tensile CSV endpoint uses the same recovered conversion/OLS core through a compatibility adapter that preserves its legacy API and defaults. New records have an explicit algorithm version; Material Matrix and Figure Studio accept both versions. The studio never assumes an E window or fracture point.
- DMA segments, validation of a temperature window, and observed peak selection share the baseline thermal core. The studio's onset implementation keeps its distinct definition ID; synthetic comparison against TH-01 is included, not a claim of exhaustive parity or scientific qualification. The existing workbook DMA, DSC and project-linked thermal modes are retained; they have distinct persistence and output contracts.
- Engineering work per initial volume (toughness) is calculated from the engineering stress–strain curve, even when displaying true or mixed measures. The definition ID and engine version are bumped. The analysis JSON and result CSV preserve calculation/source provenance; the original .vdma importer may report changed trace hashes after re-computation.
- Explicit header units that conflict with chosen units are rejected, including a mixed E′/E″ unit file (currently the studio expects a shared modulus unit, so convert the source or select matching columns); no silent scale conversion. Multiline CSV records whose physical line IDs would be ambiguous are rejected.
- Excluded samples are removed from group statistics, representative proposals/selection, and figures. Raw source and individual result history remain.
- The full profile mount is covered by the same localhost restriction. Alpha's allowlist refuses the entire mount. Native Windows packaging recipe includes studio static assets, but no Windows executable was produced in this Linux session.

## Verification

Run the recovered five original test modules and integration tests plus existing tensile API/physics/workflow tests:
```sh
python -m pytest tests/test_dma_engine.py tests/test_dma_import.py tests/test_dma_figures.py tests/test_dma_app.py tests/test_tensile.py tests/test_mechanical_studio_integration.py tests/test_v2_tensile_physics.py tests/test_v2_tensile_api.py tests/test_v2_tensile_workflow.py -q
```

Build React using the repository lock file: `cd vitrifit2/web && npm ci && npm run build`.
Browser smoke: `python -m validation.mechanical_studio_browser` starts its own full-profile local server on port 8000 with a disposable data folder. Leave port 8000 free. Chromium can be chosen with `CHROMIUM_EXECUTABLE`. Browser smoke uses synthetic data only. Windows and independent scientific review remain separate qualification gates.

Observed local verification (Linux, Python 3.12): 87 targeted tests passed (including 63 recovered original tests); TypeScript and Vite production build passed. Full-profile Chromium smoke passed with synthetic fixtures: React entry, embedded studio, demo, Tensile results, figure preview, .vdma download. Chromium used a temporary npm-provided headless binary because the preinstalled browser executable and Playwright CDN were unavailable. No runtime dependency or lockfile change. This initial local test did not cover the full repository suite, real instrument qualification, independent parity suite, or Windows native build. Check the exact candidate's GitHub Actions for subsequent repository and native checks.
