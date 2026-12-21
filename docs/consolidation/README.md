# VitriFit Final Consolidation: audit and preparation

Status: **documentation only**, prepared 2026-12-21 under the owner's approval "Branch Audit and Consolidation
Preparation". Nothing has been merged, tagged, deleted or closed, and no scientific engine has been changed.
Each execution step below needs its own owner approval. Codex implements after the plan is approved.

| File | Content |
|---|---|
| [BRANCH_AUDIT.md](BRANCH_AUDIT.md) | The 66 branches outside the baseline, each classified, with evidence and follow-up |
| [archive_tag_manifest.csv](archive_tag_manifest.csv) | All 165 remote branches: exact head SHA, proposed archive tag, dependency, open PRs |
| [DUPLICATE_ENGINES.md](DUPLICATE_ENGINES.md) | Duplicate scientific engines and recommended consolidation |

## Owner decisions applied

- Baseline: `consolidation/m2-r` at `7b1631be22b9ef6b027846a0dd77adb9e3ad62e6`.
- DMA and Tensile: **option (a)**. `vitrifit_dma` (branch `claude/awesome-hypatia-ultkzm`) is integrated as an
  independent module, labelled experimental. Comparison with the `vitrifit2` engines comes afterwards
  (DUPLICATE_ENGINES.md D1–D3).
- Branch model after consolidation:
  - `main`: validated releases only.
  - `develop`: integration.
  - `feature/*`: one task each, deleted after merge.
  - Archive tags for history.
- One codebase with independent modules. Engines are not merged into a monolith.

## Facts at audit time (`git fetch --prune`, 2026-12-21)

- **Branches:** 165 remote branches. 99 have their head contained in the baseline; 66 do not.
- **`main` is behind the baseline:** `main` (`0f0a707`, 2026-11-30) is the v1 Streamlit release line, and the
  baseline already contains it. `git merge-tree` of the two is a no-op apart from the merge commit itself.
- **Open PRs:** #1, #7–#21, #23–#26 and #28 (21 in total). Every one of their head branches is contained in the
  baseline. PRs #2–#5 are merged.
- **Name conflict:** a branch named `develop/v2` exists. Git cannot hold `develop` and `develop/v2` at the same
  time, so `develop/v2` must be tagged and deleted before `develop` is created. `develop/v2` is contained in the baseline.
- **Audit result for the 66 branches:**

  | Class | Branches |
  |---|---:|
  | Already Integrated | 31 |
  | Reusable | 5 |
  | Requires Validation | 13 |
  | Archive Only | 17 |

## Archive tags

- **Name:** `archive/2026-12/<branch name>`, for example `archive/2026-12/claude/cl-34-viscosity-stack-check`.
  - The date segment keeps the tags apart from existing `archive/*` branch names, so no name refers to both a
    tag and a branch.
  - The three existing `archive/*` branches get tags such as `archive/2026-12/archive/accepted-cx68`.
- **Coverage:** every one of the 165 branches, `main` included, at the exact SHA in the manifest. Branches that
  point to the same commit get one tag each; the manifest lists them in `same_commit_as`.
- **Tag type:** annotated. The message records the branch name, the SHA, the audit class and the date.
- **Verification before any deletion:**
  - `git ls-remote --tags origin 'archive/2026-12/*'` returns 165 tags.
  - Each tag's peeled SHA equals the manifest's `head_sha`.
  - Any branch that moved after this audit is re-audited first.
- **Deletion:** only after verification and a separate owner approval. Keep `main`, `consolidation/m2-r` until
  `develop` exists, and any branch in the "Reusable" or "Requires Validation" class until it is integrated or rejected.

## Proposed execution (each gate needs owner approval)

| Gate | Step | Owner of the work |
|---|---|---|
| G0 | Approve this plan, the classes and the tag naming | Owner |
| G1 | Create and push the 165 annotated archive tags, then verify against the manifest | Codex |
| G2 | Tag and delete `develop/v2`. Create `develop` from `consolidation/m2-r` and merge `main` into it (no-op content). Protect `main` and `develop` | Codex; branch protection by the owner in GitHub settings |
| G3 | Integrate the 5 Reusable branches on `feature/*` branches, one PR each into `develop`: `planning/kpa-unified-workspace-20261214` (docs); `claude/cl-29-integration-contract` (docs, status refreshed); `claude/cl-03-thermal-compare-golden-fixtures` (fixtures); `claude/awesome-hypatia-ultkzm` (option (a); resolve the one-line `.gitignore` conflict); `packaging/th01-portable-7b1631be` (CI change) | Codex; Claude reviews |
| G4 | Requires Validation, one `feature/*` branch each, in this order: TH-02; the CL-34 viscosity stack (canonical for CL-20/23/25/26/28); the FTIR and TGA acceptance tests and oracles (`cl-33`, `cl-45`, `codex/ftir-pipeline-acceptance`, `codex/scientific-acceptance-oracles`); the browser harness; the v1 installer workflow only if the v1 line continues | Codex; independent review |
| G5 | Additive parity tests for duplicate engines D1 and D5. Then the owner decides on definition IDs | Codex; owner |
| G6 | Validation of `develop`, then a PR `develop → main`. Before `main` moves, tag the current `main` (already in G1) | Codex; owner approves the merge |
| G7 | Close the 21 superseded PRs with a link to `develop`. Delete branches already tagged | Owner approval; Codex executes |

### Validation required before `develop → main` (G6)

- Full `pytest` suite on Linux and Windows, Python 3.11 and 3.13, through GitHub Actions on the exact head.
- Web UI build (`npm ci`, `npm run build`) and JavaScript tests.
- The browser gates in `validation/`, run against the exact head, including `validation/dma_app_browser.js`
  for `vitrifit_dma`.
- The Windows portable build launches offline (the packaging workflow in G3).
- Independent review recorded for every module changed since the last `main`.
- Results listed per gate as PASS, FAIL, NOT_RUN or BLOCKED. A gate that was not run is not a pass.

## Open owner decisions

1. **Does the v1 Streamlit app (`can_relax/gui`) continue as a release line?** This decides
   `codex/rc2-legacy-upgrade-verification` and the v1-only duplicate paths D4 and D5.
2. **Duplicate DMA definition IDs (D1):** after the parity tests, which implementation keeps
   `turning_point_hysteresis_v1` and `storage_modulus_tangent_intersection_v1`?
3. **Tensile (D3):** which engine `vitrifit2` adopts after option (a). The candidate is the `vitrifit_dma` rules:
   no default E window, user-picked break point.
4. **Branch deletion and PR closure (G7):** timing.
5. **The KPA unified-workspace plan:** it stays frozen. It is merged as documentation only.

## Freeze

Feature development stays paused until G6.
- Work that is not part of G1–G7 continues only on `feature/*` branches from `develop`, after G2.
- The five gaps in BRANCH_AUDIT.md follow-up notes are tracked as `feature/*` tasks rather than fixed in place:
  - CL-35 opt-ins.
  - CL-41 test.
  - CL-13 condition coverage.
  - CX-51 restore cases.
  - CL-27 UI wiring.

## How the audit was made

Read-only `git` queries on fresh remote refs, plus the GitHub REST API for PRs. The method is described at the
end of BRANCH_AUDIT.md. Before G1 starts, re-run the audit to detect branches that moved after 2026-12-21.
