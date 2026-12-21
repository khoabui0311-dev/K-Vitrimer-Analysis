# CX-52 — Guided DMA/DSC windows in Multi-panel Studio

## Use

1. Save a confirmed analysis window in Sample Profile's guided DMA/DSC
   workspace.
2. Open **Multi-panel Studio** (the relaxation-only Figure Studio page is
   unchanged). Pick DMA storage modulus, loss modulus, tan delta or DSC
   heat flow as the panel content.
3. Choose the saved **Guided heating/cooling** entry (label, selected
   zero-based observation interval and workbook sheet where applicable).
   Legacy entries are explicitly labeled. Only one analysis per physical
   measurement may be selected in a single panel; use separate panels for
   different windows/revisions of the same acquisition.
4. Preview, save, reopen, and export the frozen figure and provenance JSON.

No scientific calculations are repeated, no acquisition rows are sorted,
discarded or interpolated. The renderer uses stored observations only,
including DMA temperature repeats and small reversals permitted by the
existing thermal analysis. DSC advances strictly in the declared direction.
The displayed modulus is MPa, converted from stored Pa; heat-flow sign is
unchanged and W converts to mW, mW/mg to W/g. Absolute and mass-normalized
heat flow cannot share a panel. Log scales refuse nonpositive observations.
Recorded scan direction appears in guided source legends.

## Integrity and compatibility

- The existing design/manifest `measurement_analysis_ids` now accepts
  explicitly tagged `thermal_workspace_v1:<id>` references for guided
  windows. Bare IDs continue to resolve only to legacy analyses; no
  fallback or silent reinterpretation. An older runtime cannot resolve
  the new tagged source, rather than silently omitting its observations.
- A new additive `figure_composition_thermal_windows` FK link table
  retains the exact guided record. Existing figure links, designs and
  source records are unchanged. Revisions never move a saved figure to
  the latest analysis. Use a verified backup before upgrading.
- Manifest includes raw SHA-256, pinned window, physical source rows,
  source settings (encoding/sheet/layout as applicable), parent ID,
  specimen/measurement metadata and known unit conversions.
  The original raw blob is checked before preview/save/export;
  missing or altered raw bytes produce HTTP 409 instead of an image.
- Templates remove tagged reference IDs just like legacy IDs.
- The quantitative Material Matrix catalog remains legacy-only: its
  algorithms require a separate guided-window review. No claims of
  standards conformance, cross-platform visual equivalence, or authentic
  laboratory-file validation.

Validation with synthetic acquisitions:

    python -m pytest -q tests/test_v2_guided_material_publication.py tests/test_v2_integrated_restore.py
    cd vitrifit2/web && npm run build
    cd ../.. && python -m validation.guided_publication_browser

The integrated test now restores frozen guided DMA/DSC figure pixels in
addition to the legacy figure. The browser test drives the actual
Multi-panel Studio controls and API using a disposable workspace.
