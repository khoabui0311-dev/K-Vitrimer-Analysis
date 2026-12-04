# CL-68 — Unified Stress Relaxation Analysis workspace

UI-only consolidation. No schema migration, no changes to fitting or kinetic algorithms, no new endpoints.
Synthetic data only (`validation/cl68_seed.py`; τ = exp(−20 + 12000/T) so Arrhenius Ea = 99.77 kJ/mol).

## What changed
- **One toolbar entry, "Stress relaxation"**, replaces "Prepare relaxation curves" and "Relaxation fitting".
  It opens *Stress Relaxation Analysis* with three connected views and returns to the last view used:
  1. **Prepare Data** — run/curve selection, normalization, log time, non-destructive trim/exclude, undo/redo,
     specimen linking (CL-63) and a collapsed "Import relaxation runs for this sample" (open when the sample has none).
  2. **Fit & Overlay** — existing single-curve fitting and "Fit all" unchanged, plus a consolidated
     **Fit results** table (one row per curve: latest current fit, τ, β, R², saved fits with stale count),
     **fit selected curves**, a **measured-vs-fitted overlay** from the existing `/api/compare` curves response
     (pinned revisions, no refit), "Show" (opens the fit above) and "Reliability".
  3. **Kinetics** — saved fits grouped by temperature; tick/untick to include/exclude (stale fits disabled);
     existing Arrhenius/VFT via `/api/compare` mode `kinetics`; result table, eligibility notes and ln τ vs 1000/T plot;
     **Save kinetic analysis** creates an ordinary saved comparison, and "Open in Compare" opens it with
     predictions, windows, trends and crossings.
- Run, curve and specimen context are shared by all three views (no re-selection, no main-tab change).
- Cross-sample / cross-material comparison stays in the separate **Compare** tab (linked from the views bar).
- Fix found by the gate: Compare's saved list is refreshed before reopening a comparison saved from Kinetics.

## Provenance
Refitting adds a revision; trimming marks earlier fits stale but keeps them. The gate checks that every seeded
fit still exists with unchanged results, the trimmed curve's earlier fit is stale, and exactly 3 new fits were added.

## Tests (all PASS against a fresh build)
- `validation/cl68_relaxation_workspace_browser.py` (new, end to end; Ea in the UI equals the direct compare API)
- Adapted for the renamed entry: `cl63_specimen_relaxation_browser`, `studio_shell_browser`
- Re-run unchanged: `cl67_workspace_ux_browser`, `cl53_reopen_saved_result_browser`, `cl62a_corrections_browser`,
  `cl62b_provenance_browser`, `dma_comparison_browser`, `thermal_workspace_browser`; `node --test tests/js` (19/19)

## Screenshots
| Before | After |
|---|---|
| `before-01-prepare-1440x1000.png` | `after-01-prepare-data-1440x1000.png` |
| `before-02-fitting-1440x1000.png` | `after-02-fit-and-overlay-1440x1000.png` |
| `before-03-compare-kinetics-1440x1000.png` (kinetics lived in Compare) | `after-03-kinetics-1440x1000.png` |

Note: in headless full-page captures the disabled "Fit selected curves" button can render without its label;
element screenshots and the DOM show the label (existing disabled style, opacity 0.45).

No installer was built.
