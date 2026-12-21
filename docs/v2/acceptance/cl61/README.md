# CL-61 — Bounded beta integration (for independent review)

Branch `claude/cl-61-beta-integration`, created from CL-60 `7bb5f97`. That chain already contains CX-68 → CX-69 → CL-54 → CL-55 → CL-56 → CL-57 → CL-58 → CL-59 → CL-60. Every source branch is preserved unchanged. **Nothing is merged into `main`, and nothing is self-approved.**

## What was integrated (ancestry checked first)

| Source | How | Result |
|---|---|---|
| CL-52 `10edb6b` (relaxation unit disclosure, mPa refusal, VFT T0 bound) | `--no-ff` merge | no conflicts |
| CL-51 acceptance tests (`7169839`, `605e301`, `e4fc652`) | already inside CL-52 as patch-identical `e712edd`, `47c2fd9`, `10edb6b` (`git patch-id`) | not merged again, so no duplicate commits |
| CL-53 `d3558a8` (reopen on newest saved result) | `--no-ff` merge | no conflicts |
| CL-51 G1, G2, WG-1 strict-xfails | **3 marker lines removed; no assertion edited**. Now satisfied by CL-57 (materials and batches), CL-58 (formulations) and CL-55 (restore), as the CL-54 §1.4 criteria require | pass |

No scientific calculation, saved-record format or existing assertion was changed by the integration.

## Validation on the integrated head

- **CL-51 and CL-52 tests:** 65 passed, 8 xfailed. These are the remaining open CL-51 findings listed below.
- **Focused scientific and compatibility set:** 47 files (relaxation, kinetics, VFT/Arrhenius, import and parser, units, comparison, publication, rheology/tensile, sample API and profile, material matrix, network density, backup/restore, CL-50, CL-54, CL-57, CL-58): **883 passed, 8 xfailed**.
- **End-to-end workflow** (`tests/test_cl61_end_to_end_workflow.py`): **pass**. It runs:
  1. project → material → 2 batches → theoretical and actual formulations, with a correction revision; actual is never assumed;
  2. samples with explicit links, plus a legacy sample that stays unassigned;
  3. specimens → DMA measurements with structured conditions → guided DMA analyses → DMA comparison, with aggregation still disabled;
  4. relaxation import with declared units → KWW fits → Arrhenius comparison, which recovers Ea within 3 % of the synthetic 99.8 kJ/mol;
  5. backup → verify → restore into a new library → hierarchy, formulations, links, profiles and both comparisons reproduced **exactly** from the restored copy.
- **Browser gates, all PASS:**
  - `cl53_reopen_saved_result`, `thermal_workspace`, `thermal_import_studio`, `studio_shell`;
  - `cl59_material_batch_explorer`, `cl60_formulation_editor`, `cx69_rheology_tensile`, `cl56_backup_restore`.
- **JS checks:** `npm run test:ftir` and `run_cl60_smoke.cjs` PASS.
- **Not run:**
  - the full regression suite (out of scope for CL-61);
  - GitHub CI on this branch;
  - the Windows native smoke;
  - the installer (deferred to CX-71/72).

## Unresolved scientific policy decisions (owner)

1. **D-2:** should importing relaxation data with *assumed* units require an explicit acknowledgement? CL-52 currently discloses the assumption in a warning and in `Assumed_Units`.
2. **D-3:** DMA replicate aggregation criteria. Aggregation stays disabled (`aggregation_policy_not_approved`).
3. **CX-69 GPa for rheology:** CL-50 A3 refuses it; it remains allowed for DMA. Keep it refused?
4. **CX-69 R1:** should a notice mark units recorded by a pre-CX-69 version?
5. **CX-69 R3:** the minimum rheology comparison keys are the method-defining key only (CL-50 A8). Is that acceptable?
6. **Material and batch corrections:** materials and batches are immutable. How should a mislabelled batch be corrected: a new record, or an append-only rename revision?
7. **Cross-batch comparison:** when, if ever, may results from different batches of one material be pooled? The existing cross-batch block is unchanged.

## Remaining beta blockers

- **Independent review:** Codex must review CX-69, CL-52, CL-53, CL-54 to CL-60, and this integration branch.
- **CI and Windows:** GitHub CI must pass on this head (Linux, Windows, browser), the Windows native smoke must run, and the installer must be built and tested (CX-71/72).
- **Open CL-51 findings (strict-xfail):**
  - G3: sample-note history;
  - G4: DB-level immutability for `v2_measurement_files` and `v2_measurement_analyses`;
  - G5: TGA/FTIR persistence;
  - G6/WG-3: specimen-scoped relaxation;
  - WG-2: parent links for rheology/tensile revisions.
- **Lab UAT:** the CL-51 §8 lab acceptance test with real (private, non-repository) data.
- **Known P3:** `validation/dma_comparison_browser.py` ignores `CHROMIUM_EXECUTABLE` (CX-68).
