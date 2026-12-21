# Branch audit: 66 branches outside `consolidation/m2-r`

Baseline: `consolidation/m2-r` at `7b1631be22b9ef6b027846a0dd77adb9e3ad62e6` (tree `aef2e0a686e8fc7f6b96c5766b9d7033fb3536b2`). Data from `git fetch --prune` on 2026-12-21. Read-only audit: nothing was merged, tagged, deleted or closed.

Columns: **ahead** = commits not reachable from the baseline; **unique** = of those, commits with no patch-equivalent in the baseline (`git cherry`); **merge** = `git merge-tree` against the baseline (clean / conflict, or *no-op* when the merged tree equals the baseline tree); **depends on** = nearest branch whose head is an ancestor of this head, with the commit distance.

| Class | Branches | Meaning |
|---|---:|---|
| Reusable | 5 | Not in the baseline; can be brought in after a normal review, little or no change |
| Requires Validation | 13 | Code or tests not in the baseline, or a scientific-core change: re-run, review and owner approval before integration |
| Already Integrated | 31 | Content already in the baseline: identical, patch-equivalent, or superseded by a later revision |
| Archive Only | 17 | Proposals, designs and superseded prototypes: keep the archive tag only |

## Reusable (5)

| Branch | Head | Date | Ahead / unique | Merge | Depends on | Evidence | Follow-up |
|---|---|---|---|---|---|---|---|
| `claude/awesome-hypatia-ultkzm` | `b3ad6c935055` | 2026-12-20 | 7 / 6 | conflict (1) | on `main` (+6) | Option (a): independent package vitrifit_dma (DMA ramp + tensile); only conflict is one .gitignore line. | Before merge: parity check against vitrifit2/thermal_analysis for shared definition IDs (see DUPLICATE_ENGINES.md). |
| `claude/cl-03-thermal-compare-golden-fixtures` | `9dd920efeafd` | 2026-11-29 | 1 / 1 | clean | on `claude/v2-thermal-workspace` (+1) | Docs and synthetic DMA tan δ / DSC midpoint fixtures; merges cleanly. | Use as shared parity fixtures for both DMA engines. |
| `claude/cl-29-integration-contract` | `54fc314ef54f` | 2026-11-30 | 2 / 1 | clean | on `main` (+1) | Integration contract for the isolated viscosity/TGA/FTIR cores; merges cleanly. | Refresh status columns (TGA/FTIR cores now integrated). |
| `packaging/th01-portable-7b1631be` | `23806e11afbd` | 2026-12-14 | 1 / 1 | clean | on `consolidation/m2-r` (+1) | One workflow change: manual-dispatch Windows portable build. | CI change: owner approval required. |
| `planning/kpa-unified-workspace-20261214` | `8ac5be24c8ce` | 2026-12-14 | 1 / 1 | clean | on `consolidation/m2-r` (+1) | Docs only (roadmap WP0–WP9, source manifest, acceptance). | Merge as docs; plan stays frozen until owner approval. |

## Requires Validation (13)

| Branch | Head | Date | Ahead / unique | Merge | Depends on | Evidence | Follow-up |
|---|---|---|---|---|---|---|---|
| `claude/cl-20-generalized-maxwell-core` | `aa86a8d46843` | 2026-11-30 | 4 / 4 | clean | on `claude/cl-19-integral-viscosity-core` (+1) | generalized_maxwell.py not in baseline; QA pending. | Covered by CL-34 (identical blob). |
| `claude/cl-23-spectrum-integral-viscosity` | `d5ceebb56a77` | 2026-11-30 | 5 / 5 | clean | on `claude/cl-20-generalized-maxwell-core` (+1) | spectrum_viscosity.py not in baseline; QA pending. | Covered by CL-34. |
| `claude/cl-25-integral-threshold-from-fits` | `6994ae2ef06f` | 2026-11-30 | 7 / 7 | clean | on `claude/cl-20-generalized-maxwell-core` (+3) | integral_threshold_series.py not in baseline; QA pending. | Covered by CL-34. |
| `claude/cl-26-threshold-confidence-interval` | `dd037027b4a4` | 2026-11-30 | 4 / 4 | clean | on `claude/cl-19-integral-viscosity-core` (+1) | threshold_confidence.py (Fieller interval) not in baseline; QA pending. | Covered by CL-34. |
| `claude/cl-28-vft-threshold` | `3ac5adcad2b7` | 2026-11-30 | 4 / 4 | clean | on `claude/cl-19-integral-viscosity-core` (+1) | vft_threshold.py not in baseline; QA pending. | Covered by CL-34. |
| `claude/cl-33-ftir-format-acceptance` | `ee189c509125` | 2026-11-30 | 1 / 1 | clean | on `codex/ftir-comparison` (+1) | Acceptance test + doc not in baseline; written before CX-37/CX-40. | Run against current parser; keep only passing or intentionally updated cases. |
| `claude/cl-34-viscosity-stack-check` | `28b62a9e4b6b` | 2026-11-30 | 1 / 1 | clean | on `codex/ftir-comparison` (+1) | Carries five isolated cores not in baseline (generalized Maxwell, spectrum viscosity, integral threshold series, Fieller CI, VFT threshold), QA pending. | Canonical source for CL-20/23/25/26/28 (identical blobs). |
| `claude/cl-45-ftir-numeric-block-contract` | `bb0e3c4ffa7e` | 2026-12-03 | 3 / 2 | conflict (2) | on `codex/v2-preview-64` (+3) | Numeric-block contract tests + 16 fixtures not in baseline. | Run against current FTIR import. |
| `codex/ftir-pipeline-acceptance` | `29ac1bcefc08` | 2026-11-30 | 4 / 4 | conflict (3) | on `claude/cl-15-ftir-import-probe` (+2) | validation/ftir_pipeline_acceptance.py not in baseline; band module differs. | Run against current FTIR modules. |
| `codex/rc2-legacy-upgrade-verification` | `32cfa3d15f1c` | 2026-11-22 | 2 / 2 | conflict (1) | on `codex/vitrifit-reports` (+2) | Desktop workflow for v1 rc.2 installer upgrade checks; baseline workflow changed. | Only if the v1 (Streamlit) installer line continues. |
| `codex/scientific-acceptance-oracles` | `c28e68805690` | 2026-11-29 | 1 / 1 | clean | on `codex/v2-integrated-candidate` (+1) | Exact-arithmetic TGA/FTIR oracles not in baseline; merges cleanly. | Run against current cores; useful independent gate. |
| `codex/v2-integrated-browser-harness` | `8a7d0a19e156` | 2026-11-29 | 1 / 1 | clean | on `codex/v2-integrated-candidate` (+1) | Portable integrated browser harness not in baseline. | Check overlap with later browser gates; keep only if it adds coverage. |
| `feature/th-02-tga-ftir` | `246185fb4c0d` | 2026-12-13 | 1 / 1 | clean | on `consolidation/m2-r` (+1) | TH-02 not accepted. Adds numeric_tga.py, numeric_ftir.py and edits the tga_maxdtg_onset core. | Independent review + full test suite; core edit needs owner approval. |

## Already Integrated (31)

| Branch | Head | Date | Ahead / unique | Merge | Depends on | Evidence | Follow-up |
|---|---|---|---|---|---|---|---|
| `claude/cl-13-thermal-conditions` | `983a599745c1` | 2026-11-29 | 6 / 6 | conflict (6) | on `codex/thermal-unit-binding-review` (+3) | Superseded by a different baseline design: explicit thermal units (d0bb1b5) and declared DMA conditions in numeric_thermal / dma_comparison. | Confirm every CL-13 condition (rate, frequency, strain, mode, DSC cycle) is representable before archiving. |
| `claude/cl-14-tga-numerical-core` | `2d694c4de277` | 2026-11-29 | 7 / 7 | conflict (1) | on `claude/cl-06-thermal-registry-contract` (+5) | Baseline has tga_onset_core.py (later revised by CX-33, CX-57) and tests/test_cl14_tga_onset_core.py. | Acceptance-packet docs not carried. |
| `claude/cl-15-ftir-import-probe` | `e9dcd60c2150` | 2026-11-29 | 2 / 2 | conflict (1) | on `claude/v2-thermal-workspace` (+2) | ftir_import_probe.py superseded (branch blob is in baseline history). | Proposal doc FTIR_IMPORT_PROBE.md not carried; archive only. |
| `claude/cl-17-ftir-band-analysis` | `33cd95eb8bc6` | 2026-11-30 | 4 / 4 | conflict (2) | on `claude/cl-15-ftir-import-probe` (+2) | FTIR probe and band modules superseded (blobs in baseline history). | Proposal doc not carried. |
| `claude/cl-18-tga-maxdtg-onset` | `427d459595c5` | 2026-11-30 | 9 / 9 | conflict (2) | on `claude/cl-14-tga-numerical-core` (+2) | Baseline has tga_maxdtg_onset.py and tests/test_cl18_tga_maxdtg_onset.py (revised). | Docs not carried. |
| `claude/cl-19-integral-viscosity-core` | `7c47dce5449a` | 2026-11-30 | 3 / 3 | no-op | on `codex/v2-integrated-candidate` (+3) | Merge would not change the baseline tree. | — |
| `claude/cl-21-tga-onset-bounds-policy` | `6ec2288c6d77` | 2026-12-01 | 12 / 12 | conflict (2) | on `claude/cl-18-tga-maxdtg-onset` (+3) | Baseline has onset_bounds support and tests/test_cl21_tga_onset_bounds.py. | Docs not carried. |
| `claude/cl-22-maxwell-equivalent-threshold` | `28d369734136` | 2026-11-30 | 5 / 5 | no-op | on `claude/cl-19-integral-viscosity-core` (+2) | Merge would not change the baseline tree. | — |
| `claude/cl-24-ftir-band-ratio-conversion` | `d0bfd5e21a7e` | 2026-11-30 | 5 / 5 | conflict (2) | on `claude/cl-17-ftir-band-analysis` (+1) | Band modules superseded; baseline has ftir_band_ratio.py and tests/test_cl24_ftir_band_ratio.py. | Proposal docs not carried. |
| `claude/cl-27-tga-multistep-mass-loss` | `6ff34ceaa147` | 2026-11-30 | 12 / 12 | conflict (3) | on `claude/cl-18-tga-maxdtg-onset` (+3) | Baseline has tga_mass_loss_steps.py and tests/test_cl27_tga_mass_loss_steps.py. | Module header says 'not wired in': UI wiring is TH-02 scope. |
| `claude/cl-30-web-package-lock` | `eb0711ffa2aa` | 2026-11-30 | 1 / 1 | no-op | on `codex/v2-windows-beta-installer` (+1) | Merge would not change the baseline tree. | — |
| `claude/cl-35-ftir-layout-optins` | `5364a042fe44` | 2026-11-30 | 1 / 1 | conflict (6) | on `codex/ftir-session` (+1) | Superseded by CX-37 explicit FTIR layout (footer rows, column count, axis/signal columns). | Two CL-35 opt-ins (trailing delimiter, quoting) are not in baseline; re-propose only if needed. |
| `claude/cl-37-thermal-browser-gate` | `346681a03b5b` | 2026-11-30 | 1 / 1 | conflict (1) | on `codex/v2-preview-44` (+1) | Baseline holds later revisions of validation/thermal_workspace_browser.py (CX-67, CL-67). | — |
| `claude/cl-41-tga-windows-1252` | `aea4c5c984ba` | 2026-11-30 | 1 / 1 | conflict (3) | on `claude/cl-40-tga-ftir-browser-gates` (+1) | Baseline tga_workspace accepts windows-1252 (different implementation). | tests/test_cl41_tga_windows_1252.py not carried; optional regression test. |
| `claude/cl-42-wp1-tga-lineage` | `a58c57d687eb` | 2026-12-03 | 1 / 0 | no-op | on `codex/v2-preview-60` (+1) | Merge would not change the baseline tree. | — |
| `claude/cl-43-ftir-wavenumber-selection` | `efd8921bca41` | 2026-12-03 | 1 / 0 | no-op | on `codex/v2-preview-62` (+1) | Merge would not change the baseline tree. | — |
| `claude/cl-44-ftir-import-acceptance` | `ff4a697b85af` | 2026-12-03 | 1 / 0 | conflict (2) | on `codex/v2-preview-64` (+1) | All commits patch-equivalent in baseline; differing files are older versions of baseline files. | — |
| `claude/cl-47-thermal-import-safety` | `4a9738e13606` | 2026-12-03 | 1 / 0 | conflict (1) | on `codex/v2-preview-64` (+1) | All commits patch-equivalent; differing test is an older baseline version. | — |
| `claude/cl-48-dma-comparison-acceptance` | `0e71d5c29441` | 2026-12-03 | 1 / 0 | no-op | on `codex/v2-preview-65` (+1) | Merge would not change the baseline tree. | — |
| `claude/cl-49-axis-controls-acceptance` | `94f252b42983` | 2026-12-03 | 1 / 0 | conflict (1) | on `codex/v2-preview-66` (+1) | All commits patch-equivalent; differing test is an older baseline version. | — |
| `claude/cl-50-rheology-tensile-safety` | `29d5f0e7ab3f` | 2026-12-03 | 1 / 0 | conflict (1) | on `codex/v2-preview-66` (+1) | All commits patch-equivalent; differing test is an older baseline version. | — |
| `claude/cl-51-beta-readiness` | `e4fc652f3103` | 2026-12-03 | 3 / 0 | conflict (4) | on `codex/v2-preview-66` (+7) | All commits patch-equivalent; 4 differing files are older baseline versions. | — |
| `claude/thermal-import-hardening` | `fd112a3e171e` | 2026-11-29 | 2 / 2 | conflict (3) | on `claude/thermal-temperature-unit` (+1) | Superseded by d0bb1b5 explicit-unit import. | — |
| `claude/thermal-temperature-unit` | `054bb6c9c876` | 2026-11-29 | 1 / 1 | conflict (3) | on `claude/v2-thermal-workspace` (+1) | Optional declared unit superseded by required explicit units (d0bb1b5). | — |
| `codex/tga-advanced` | `f3c328e7bdb8` | 2026-11-30 | 2 / 2 | conflict (9) | on `codex/tga-workspace` (+1) | All 9 differing files superseded (blobs in baseline history). | — |
| `codex/tga-workspace` | `90d1576b1d1a` | 2026-11-30 | 1 / 1 | conflict (6) | on `codex/ftir-workspace` (+1) | Ancestor of codex/tga-advanced, whose files are all in baseline history. | — |
| `codex/thermal-current-base-preview` | `711b7ac3b73b` | 2026-11-29 | 1 / 1 | conflict (6) | on `codex/v2-integrated-candidate` (+1) | Test candidate carrying the superseded thermal proposals. | — |
| `codex/thermal-unit-binding-review` | `58c23b20e7ed` | 2026-11-29 | 3 / 3 | conflict (6) | on `claude/thermal-import-hardening` (+1) | Review of the superseded optional-unit design. | — |
| `codex/v2-integrated-restore-regression` | `613041e28ab5` | 2026-11-29 | 1 / 1 | conflict (1) | on `codex/v2-integrated-candidate` (+1) | Baseline has its own tests/test_v2_integrated_restore.py (CX-51). | Compare cases before archiving; keep any missing case as a test. |
| `codex/v2-thermal-unit-review` | `1463a976494c` | 2026-11-29 | 2 / 2 | conflict (3) | on `claude/thermal-temperature-unit` (+1) | Review of the superseded optional-unit design. | — |
| `main` | `0f0a707d7c45` | 2026-11-30 | 1 / 0 | no-op | on `codex/fit-reliability-workspace` (+1) | Baseline tree already contains main; main is ahead only by merge commit 0f0a707. | Fast-forward target: develop starts from m2-r plus this merge. |

## Archive Only (17)

| Branch | Head | Date | Ahead / unique | Merge | Depends on | Evidence | Follow-up |
|---|---|---|---|---|---|---|---|
| `archive/design-mockups-20261203` | `70b8caca793d` | 2026-12-03 | 1 / 1 | clean | on `codex/v2-preview-59` (+1); same commit as `codex/v2-studio-mockups-20261203` | Already an archive branch of the mockups. | — |
| `claude/chp-assembly-01-m1` | `75e81a1e68c1` | 2026-12-12 | 1 / 1 | conflict (6) | on `claude/cl-68-relaxation-workspace` (+1) | Alpha generic numeric workspace; superseded by WB-01 NumericWorkspace. | — |
| `claude/cl-04-tga-acceptance-packet` | `23858700e3c3` | 2026-11-29 | 1 / 1 | clean | on `claude/v2-thermal-workspace` (+1) | Proposal doc; science later implemented as CL-14/18/21/27. | — |
| `claude/cl-06-thermal-registry-contract` | `fcb65e664fc5` | 2026-11-29 | 2 / 2 | clean | on `claude/cl-04-tga-acceptance-packet` (+1) | Proposal docs. | — |
| `claude/cl-11-r2-cx12` | `6f1b45b79949` | 2026-11-29 | 4 / 4 | conflict (4) | on `claude/cl-06-thermal-registry-contract` (+2) | Revised proposal docs and fixtures; implemented later. | — |
| `claude/cl-11-tga-onset-dtg` | `44b27ba3aff7` | 2026-11-29 | 5 / 5 | conflict (2) | on `claude/cl-06-thermal-registry-contract` (+3) | Proposal docs and fixtures; implemented later. | — |
| `claude/cl-32-spectroscopy-reuse-matrix` | `5b4f14be1b99` | 2026-11-30 | 1 / 1 | clean | on `claude/v2-thermal-workspace` (+1) | Docs-only feasibility matrix. | — |
| `claude/cl-35b-guided-import-proposal` | `8e6d3ad63ddd` | 2026-11-30 | 1 / 1 | clean | on `codex/ftir-explicit-layout` (+1) | Proposal realised differently by CX-40 guided XYDATA import. | — |
| `claude/cl-46-studio-pilot-acceptance` | `c8318a208a48` | 2026-12-03 | 2 / 2 | clean | on `codex/v2-preview-64` (+2) | Review docs and evidence scripts for an earlier Studio. | — |
| `claude/cl-69-figure-studio` | `6678964d9865` | 2026-12-05 | 1 / 1 | conflict (3) | on `claude/cl-68-relaxation-workspace` (+1) | Paused, unverified WIP; superseded by FS-01 Figure Composer. | FigureGallery idea may be re-proposed on develop. |
| `claude/v2-m0-prototype-polish` | `377faa6fcbfa` | 2026-11-29 | 3 / 3 | clean | on `codex/v2-m0-refined` (+1) | M0 design prototype docs. | — |
| `codex/v2-m0-design` | `e700f7c86b0b` | 2026-11-29 | 1 / 1 | clean | on `codex/v2-stability-series` (+1) | M0 design docs. | — |
| `codex/v2-m0-refined` | `6d0cb01e7dff` | 2026-11-29 | 2 / 2 | clean | on `codex/v2-m0-design` (+1) | M0 design docs. | — |
| `codex/v2-m1-contract-proposal` | `7b9bc4822f5e` | 2026-11-29 | 1 / 1 | clean | on `codex/v2-integrated-candidate` (+1) | M1 registry contract design; specimen model later built as CL-57..63. | — |
| `codex/v2-m1-contract-reconciled` | `efadac4ae4f7` | 2026-11-29 | 2 / 2 | clean | on `codex/v2-m1-contract-proposal` (+1) | M1 contract design. | — |
| `codex/v2-m1-mapping-validation` | `02a7fe63c2d2` | 2026-11-29 | 3 / 3 | clean | on `codex/v2-m1-contract-reconciled` (+1) | M1 contract design checks. | — |
| `codex/v2-studio-mockups-20261203` | `70b8caca793d` | 2026-12-03 | 1 / 1 | clean | on `codex/v2-preview-59` (+1); same commit as `archive/design-mockups-20261203` | Design mockups (same commit content as archive/design-mockups-20261203). | — |

## Method (reproducible, read-only)

For every remote branch `B` not reachable from the baseline:

1. `git rev-list --count m2-r..B` (ahead) and `git cherry m2-r B` (unique commits).
2. `git merge-tree --write-tree m2-r B`: conflict files, or the resulting tree compared with the baseline tree.
3. For each file changed since `git merge-base m2-r B`: identical in the baseline, missing, unchanged in the baseline since the fork, or changed on both sides. For the last case, whether the branch's exact blob appears anywhere in `git log m2-r -- <file>` (superseded by a later baseline revision).
4. `git branch -r --merged B` for dependencies; open PRs from the GitHub REST API.
5. Classification by reading the commit subjects and the files concerned; spot checks with `git grep` on the baseline (cited in the Evidence column).

Limitations: superseded does not mean behaviour-identical. Already Integrated branches should still be skimmed for tests or cases that were not carried before their tags become the only record.
