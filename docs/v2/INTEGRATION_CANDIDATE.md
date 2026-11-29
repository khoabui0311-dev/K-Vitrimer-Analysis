# VitriFit 2 — isolated integration candidate (INT-01)

Owner decision: issue #22 comment 7261268477 (2026-11-29); work ledger #6 comment 7261271671.
Draft only. No main merge, release, workflow changes, migration of existing records, or approval to begin implementation of M1 before the combined acceptance gate.

## Immutable input pins and merge

| Input | Exact commit | Tree |
|---|---|---|
| Shared #12 | 7eedd7e20225b11a0131b360feeae5bb0327808e | 69066fae16cca58a585ac1cedcadb8258a6dd28e |
| Codex #25 (includes #24 chain) | 159f18b386c8d333f5d182ed4b503532524bb43a | 2965a808053279ef522430c169094308fd908e7c |
| Claude #14 | 7db445fd5bce5e1cdcd96e12d3a920a156c68919 | fc8566b3ac7820190e9d5e1842b42c106eb87baf |

Remote merge commit: `b04b7ba3781efa70e1741f2169cf5ab0fe16a2c4` (local tested merge commit `aaa9b52087982368beba2574b6b46ca097097345`, identical tree) (parents #25 then #14).
Merge tree: `a84482d56207aac77427055bdf70f2b5cfa862fa`, exactly matches independent git merge-tree calculation. Merge base is shared #12. Git ort merge completed with no conflicts or manual edits. The subsequent manifest-only commit does not modify application or test sources. Existing source branches are unchanged.

Claude's M0/CL-03/CL-04 design-only branches intentionally remain independent proposals; not part of this runtime candidate.

## Local verification of the merge tree

- PASS: 5/5 existing workbook chronological-order tests (`PYTHONPATH=. python tests/test_v2_actuation_stability_order.py`).
- PASS: 19/19 Node tests (`node --test tests/stabilityOrderEvidence.test.mjs src/thermalBinding.test.mjs`, run in web directory).
- PASS: TypeScript/Vite production build using existing cached dependencies, not a clean install. Existing large bundle warning (~5.1 MB minified). No dependency or workflow changes.
- PASS: Python bytecode compilation of vitrifit2.
- PASS: both actual thermal API test functions in tests/test_v2_thermal_workspace_api.py invoked using isolated temporary workspaces and an environment setter (pytest itself unavailable): DMA heating/cooling, raw-byte retrieval, verification and legacy separation; DSC midpoint numerical result, persistence and invalid-window refusal.
- PASS: git diff --check merge relative to #25; zero merge conflicts.
- Not run: full pytest matrix locally (pytest, xlwt and streamlit absent); clean npm install; real-browser smoke (Chromium launcher exists but binary missing); full backup/restore, publication parity, Windows candidate, independent real-data acceptance. No private research data used. These remain gates, not inferred from green predecessor checks.

## Acceptance and next decisions

1. Record GitHub Project checks (four OS/Python jobs), clean browser build, and Windows reference candidate on exact combined head; never attribute a predecessor run to the combined head. Respect the owner's existing free quota and do not rerun merely for activity.
2. Claude independently reviews exact combined commit/tree, ancestry, thermal vs legacy adapters, immutable source IDs, data/figure provenance and previous scientific regressions. Run bounded checks where feasible; report any unverified work. Codex fixes verified issues only on a separately claimed branch or this exclusive branch, with renewed review.
3. Verify combined runtime browser flows, backup/restore, legacy parity and relevant numerical golden fixtures before accepting integration. Document unresolved scientific conventions. No production use or stable release based solely on CI.
4. Only when integration passes and the independent M1 contract review is resolved may M1 implementation begin. Codex owns registry/read projection and Claude owns thermal binding; TGA/FTIR follow shared contract and scientific choices. XRD/NMR, migrations, main and release remain distinct gates.
