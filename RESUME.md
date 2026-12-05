# RESUME — Claude work while Codex is usage-limited (ledger: issue #6)

## Candidates awaiting independent review (none self-approved)
| Item | Branch @ head | Validation (local) |
|---|---|---|
| CL-52 relaxation units and VFT bound | `claude/cl-52-relaxation-unit-safety` @ `10edb6b` | full suite 1866 passed; 2 browser gates PASS |
| CL-53 reopen on saved result | `claude/cl-53-reopen-saved-result` @ `d3558a8` | 4 gates and a new check PASS |
| CX-69 rheology/tensile safety | `claude/cx-69-rheology-tensile-safety` @ `ab483f2` | **1852 passed, 0 failed**; 8 CI gates, a new check and JS smokes PASS |
| CL-54 beta preparation (test/docs) | `claude/cl-54-beta-preparation` @ `d2fcb87` | backup/restore tests 12 passed, 4 strict-xfail |
| CL-55 backup restore (new library only) | `claude/cl-54-beta-preparation` @ `1bda063` | CL-54 file 17 passed (R1–R3 un-xfailed, R4 added); backup/restore focused set 41 passed |
| CL-56 Backup & Restore UI | `claude/cl-54-beta-preparation` @ `a775b70` | `validation/cl56_backup_restore_browser.py` PASS; `studio_shell_browser` PASS; screenshots in `docs/v2/acceptance/cl56/` |
| CL-57 Material/Batch backend (no formulation, no UI) | `claude/cl-54-beta-preparation` @ `d29566d` | `tests/test_cl57_material_batches.py` 15 passed; focused backup/profile/matrix/DMA/project set 107 passed |
| CL-58 formulation backend (no UI, no calculator) | `claude/cl-54-beta-preparation` @ `87daef5` | `tests/test_cl58_formulations.py` 24 passed; with CL-57 and backup/restore set 80 passed |
| CL-59 Material/Batch explorer UI | `claude/cl-54-beta-preparation` @ `12abc6f` | `validation/cl59_material_batch_explorer_browser.py` PASS; studio_shell, cx69, cl56, thermal_workspace, thermal_import_studio, dma_comparison browser gates PASS; screenshots in `docs/v2/acceptance/cl59/` |
| CL-60 synthesis formulation editor | `claude/cl-54-beta-preparation` @ `7bb5f97` | `validation/cl60_formulation_editor_browser.py` PASS; `node validation/js/run_cl60_smoke.cjs` PASS; cl59 + studio_shell gates PASS; CL-57/58 API tests 39 passed; screenshots in `docs/v2/acceptance/cl60/` |
| CL-61 bounded beta integration (CL-52 + CL-51 tests + CL-53 onto CL-60) | `claude/cl-61-beta-integration` | focused 883 passed / 8 xfailed; end-to-end workflow pass; 8 browser gates PASS. Decisions and blockers: `docs/v2/acceptance/cl61/README.md` |
| CL-62A audited material/batch metadata corrections (owner decision D-7); all 7 owner decisions recorded in `docs/v2/policy/BETA1_OWNER_DECISIONS.md` | `claude/cl-62a-material-batch-corrections` | 23 API/persistence tests pass; CL-57/58/61/62A 63 passed; browser gates CL-62A, CL-59, CL-60, studio shell PASS. Aggregation unchanged (still disabled). D-2, D-3, D-5, D-6 pending |
| CL-62B integrity and provenance: G4 DB triggers, D-2 assumed-unit acknowledgement on every path (persisted), D-5 provenance notices | `claude/cl-62b-integrity-provenance` | 31 new tests; focused 478 passed / 6 xfailed; browser gates CL-62B, CX-69, studio shell, CL-56, thermal workspace PASS. Record: `docs/v2/acceptance/cl62b/README.md` |
| CL-63 specimen-scoped stress relaxation (G6, WG-3): explicit per-curve specimen links, confirmation for several curves, context in Relaxation source and Sample Profile | `claude/cl-63-specimen-relaxation` | 21 new tests; focused 497 passed / 4 xfailed; browser CL-63, studio shell, CL-59, CX-69, CL-62B PASS. Record: `docs/v2/acceptance/cl63/README.md` |
| CL-64 Beta 1 RC preparation (docs only): scope freeze, readiness checklist, blockers vs Beta 2, Codex review plan, installer criteria, lab UAT | `claude/cl-64-beta1-rc` | candidate code commit `6ee211a`; no code change. `docs/v2/release/BETA1_RC_HANDOVER.md` |
| CL-65 private Windows Early Beta installer (one build, existing workflow) | `claude/cl-64-beta1-rc` (docs) | built from `6ee211a`; run 47368289549 success; artifact 15859330243. `docs/v2/release/EARLY_BETA_WINDOWS_CL65.md` |
| CL-66 FTIR interactive band selection (UAT fix, UI only) | `claude/cl-66-ftir-band-selection` | drag band/anchors, snap via CL-43 mapping, Advanced manual entry, baseline preview, Axis Properties collapsed. `docs/v2/acceptance/cl66/` |
| CL-67 Research Workspace UX simplification (UI only) | `claude/cl-67-workspace-ux` | tree-only explorer, New measurement wizard, readable saved-measurement list, collapsed details/assignment. `docs/v2/acceptance/cl67/` |
| CL-68 Unified Stress Relaxation Analysis workspace (UI only) | `claude/cl-68-relaxation-workspace` | Prepare Data / Fit & Overlay / Kinetics views with shared context, fit-results table, overlay, include/exclude kinetics. `docs/v2/acceptance/cl68/` |
| CL-69 Figure Studio UX — **WIP checkpoint, paused by owner UX review (issuecomment-7438345486)** | `claude/cl-69-figure-studio` | gallery (FigureGallery.tsx), figure-first layout, Save/Style/Export split, explicit file name + Save As/downloads (figureExport.ts), Send to Figure Studio from Fit & Overlay/Kinetics/Compare. Type-checks and builds; NO browser gate, NO layout CSS, NO after screenshots. Before screenshots in `docs/v2/acceptance/cl69/`. |

## Not run here
- Windows native smoke.
- GitHub CI on the candidate heads.
- The installer (deferred to CX-71/72 by instruction).

## Waiting on the owner
- D-1: hierarchy and migration (CL-54 §1). Material/Batch (CL-57) and formulations (CL-58) authorised for development and synthetic testing; note revisions pending.
- D-2: CL-52 acknowledgement gate.
- D-3: DMA aggregation criteria.
- CX-69: GPa for rheology (CL-50 A3 refuses it), R1 earlier-version notice, R3 minimum keys.

## Next eligible work (no schema)
1. CX-70 U-1: read-only Data Explorer tree, Proposal A (CL-54 §2). This is a UI change to the Codex-owned explorer, so coordinate first.
2. Integration order for Codex: CX-68 → CL-51 → CL-52 → CL-53 → CX-69 → CL-54. The branches are independent, apart from CL-51 commits included in CL-52.
