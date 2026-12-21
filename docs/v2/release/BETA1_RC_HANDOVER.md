# VitriFit Studio Beta 1: release-candidate handover (CL-64)

Status: **prepared by Claude for Codex's independent review. Not approved.** Claude authored most of the candidate's recent code and does not approve it. This document changes no code.

## 1. Candidate

| Item | Value |
|---|---|
| **Candidate code commit** | **`6ee211a6e7124a8ff2c8e2bc02d3eaafaf455411`** (`6ee211a`) |
| Branch holding it | `claude/cl-63-specimen-relaxation`. This handover sits on `claude/cl-64-beta1-rc`, one docs-only commit on top. |
| Last Codex-authored commit in the history | `6eb42d4` (CX-68 DMA comparison workspace) |
| Relation to `main` (`0f0a707`) | Diverged: 463 commits ahead and 1 behind. The only commit missing is the merge commit `0f0a707` itself. Its content is already in the candidate: GitHub compare reports **0 differing files**. Merging `main` later is a no-op for files. |
| Integration chain (linear, verified by ancestry) | CX-68 `6eb42d4` → CL-50 → CX-69 `ab483f2` → CL-54…CL-60 `7bb5f97` → CL-61 `4ce62b1` (merges CL-52 `10edb6b` and CL-53 `d3558a8`) → CL-62A `7559acf` → CL-62B `163a032` → CL-63 `6ee211a` |
| Not yet evidenced at this SHA | A completed CI result (push-triggered runs had started; see R2), the full regression suite, the Windows native smoke and the installer build. These are release gates (§3). |

## 2. Feature scope freeze (Beta 1)

**Frozen as of `6ee211a`.** Until Beta 1 ships, only fixes for findings in §4 that are labelled *blocker*, or that come out of the Codex review or the lab UAT, may land. No new features.

**In Beta 1:**
- **Research Workspace hierarchy:** project → material → synthesis batch → sample → specimen → measurement.
  - Explicit sample-to-batch links; legacy samples stay "Unassigned".
  - Audited material and batch corrections (D-7).
  - Theoretical and actual formulations as append-only revisions.
- **Thermal and mechanical measurements:** DMA and DSC, through guided workspace and legacy CSV, with explicit units. Rheology (amplitude and frequency sweeps) and tensile tests, both with explicit units and measured geometry (CX-69). Provenance notices (D-5).
- **Stress relaxation:**
  - import, with acknowledgement required for assumed units on every path (D-2);
  - non-destructive curve preparation, KWW/Maxwell fitting, fit reliability;
  - kinetics (Arrhenius, VFT with a bound flag), comparison, advanced relaxation;
  - explicit specimen links (CL-63).
- **Derived tools:** network density, Material Matrix, LCE actuation and stability, DMA comparison. Comparison is descriptive; aggregation is disabled.
- **Figures:** Figure Studio and Multi-panel Studio, with SVG and CSV export.
- **Library safety:**
  - content-addressed raw files verified on read;
  - DB-level immutability of files and analyses (G4);
  - backup → verify → restore into a **new** library only.
- **Quick Analysis:** FTIR and TGA as standalone tools. **They are not saved to the library** (G5; see §4).

**Out of Beta 1:**
- Raman, XRD and NMR;
- DMA, rheology or cross-batch **aggregation** (D-3, D-6, D-8);
- GPa for rheology (D-4);
- TGA/FTIR persistence (G5);
- paid services;
- code signing.

## 3. Release-readiness checklist

| # | Gate | Who | Status at `6ee211a` |
|---|---|---|---|
| R1 | Codex independent review of every Claude-authored change (§5), with findings resolved or explicitly deferred by the owner | Codex, then owner | **open** |
| R2 | GitHub CI green at the exact release SHA: `tests.yml`, `v2-browser.yml` and `v2-native-compatibility.yml`, with xfails only for owner-deferred items | Owner triggers; Codex checks | **open**. The existing push triggers started runs at this SHA (still in progress when this was written): [Project checks](https://github.com/khoabui0311-dev/K-Vitrimer-Analysis/actions/runs/47367523680) and [VitriFit 2 browser build](https://github.com/khoabui0311-dev/K-Vitrimer-Analysis/actions/runs/47367523748). The reviewer records the outcome. `v2-native-compatibility.yml` is manual (`workflow_dispatch`). |
| R3 | Windows installer built from the release SHA and accepted (§6) | Codex builds; owner approves | **open** |
| R4 | Upgrade from Preview 66: an existing library opens with records and raw files byte-identical. CL-62A, CL-62B and CL-63 add only tables and triggers. | Codex, on Windows | **open**. Additive-only behaviour is covered by synthetic tests (CL-57, CL-58, CL-62A, CL-62B, CL-63). |
| R5 | Lab UAT (§7) by at least one lab user, all items passed or deferred by the owner | Lab user, then owner | **open** |
| R6 | No open P0 or P1. Every former P1 has a strict-xfail that now passes, with no assertion weakened. | Codex verifies | **met pending R1**. CL-50 P1-1..4 were fixed by CX-69; X-P1-1 by CL-52 and D-2. |
| R7 | Remaining strict xfails are exactly the owner-deferred items and are listed in the release notes | Codex | **met pending R1**. Four remain: G3, G5 (×2) and WG-2. |
| R8 | Aggregation disabled everywhere (`disabled_pending_owner_criteria`) | Codex verifies | met |
| R9 | Release notes: scope (§2), known limitations (§4.3), data location, backup advice, unsigned-publisher warning | Claude drafts after R1; owner approves | open |
| R10 | Owner merges the reviewed SHA into `main` and tags it. Claude does not merge. | Owner | open |

Recorded focused evidence (per task, synthetic data; not a substitute for R2):
- CL-61 integration: 883 passed, 8 xfailed.
- CL-62A: 23 tests.
- CL-62B: 478 passed, 6 xfailed.
- CL-63: 497 passed, 4 xfailed.
- Browser gates PASS: CL-56, CL-59, CL-60, CL-62A, CL-62B, CL-63, CX-69, studio shell and thermal workspace.

## 4. Consolidated findings

### 4.1 Release blockers (Beta 1)

| ID | Finding | Resolution path |
|---|---|---|
| B-1 | Claude-authored code is not independently reviewed: CX-69 takeover, CL-52…CL-63 | R1 |
| B-2 | No CI, Windows native smoke or installer evidence at the candidate SHA | R2, R3 |
| B-3 | Preview 66 → Beta 1 upgrade has not been exercised on Windows with a real (private) library | R4 |
| B-4 | No lab UAT with real instrument exports | R5 |
| B-5 | ~~Is it acceptable that Quick Analysis FTIR/TGA results are not saved or backed up (G5)?~~ **Resolved (owner, CL-65):** standalone FTIR/TGA Quick Analysis is accepted for Beta 1, with clear disclosure that results are not persisted. | Disclosure in the release notes and the Early Beta notes |
| B-6 | ~~Data folder name for Beta 1.~~ **Resolved (owner, CL-65):** keep Preview 66 upgrade compatibility, meaning the same product ID and default library. Early Beta testing uses an isolated test library (`--data-dir`) and must never modify the production research library. | Early Beta instructions (`EARLY_BETA_WINDOWS_CL65.md`) |

### 4.2 Beta 2 improvements (not blocking)

| ID | Item | Origin |
|---|---|---|
| E-1 | Aggregation eligibility: same batch, full condition match, one representative measurement per specimen, n and sample SD (D-3). Rheology statistical rules (D-6, CX-69 R3). | Owner decisions |
| E-2 | Cross-batch pooling after formulation and protocol equivalence (D-8) | Owner decision |
| E-3 | Explicit GPa conversion for rheology (D-4) | Owner decision |
| E-4 | TGA/FTIR saved to specimens and the backup (G5, X-P3-1); deferred to Beta 2 by the owner (B-5) | CL-51 |
| E-5 | Sample-note history (G3); parent links for rheology and tensile re-analysis (WG-2) | CL-51 |
| E-6 | Relaxation import directly to a specimen. Specimen context in Advanced Relaxation, Material Matrix and figures. | CL-63 limitations |
| E-7 | DB triggers for `v2_measurements`, `v2_specimens` and the legacy `experiments` table | CL-62B limitations |
| E-8 | Provenance markers for thermal workspace and DSC records | CL-62B limitations |
| E-9 | Reuse of a name freed by a correction; correction of specimen labels | CL-62A limitations |
| E-10 | Usability: U-3..U-9, including compact layouts at ≤ 800 px height (U-7) and a11y naming | CL-51 §5 |
| E-11 | `validation/dma_comparison_browser.py` honours `CHROMIUM_EXECUTABLE` (CX-68 P3-1) and other CX-68 P3s; CL-50 P3s | CX-68, CL-50 |
| E-12 | Fully pinned Python dependencies for reproducible builds; installer code signing | desktop_v2 README |

### 4.3 Accepted Beta 1 limitations (to appear in the release notes)

- Comparisons are descriptive. No averaging, n or SD is reported.
- Results whose units are unverified carry a provenance notice and are flagged for exclusion from future aggregation.
- Relaxation is imported per sample and linked to specimens afterwards. One specimen per curve.
- Quick Analysis FTIR/TGA results are **not saved** to the library or backup and must be exported by the user (B-5, accepted by the owner).
- The installer is unsigned, so Windows may warn about an unknown publisher.

## 5. Codex review plan

Review the candidate as `git diff 6eb42d4 6ee211a`. This covers every Claude-authored change, including the merged CL-52 and CL-53 branches. Suggested order, with the hand-over record for each:

| Order | Range | Topic | Record |
|---|---|---|---|
| 1 | `6eb42d4..ab483f2` | CL-50 audit and CX-69 rheology/tensile units (takeover) | `docs/v2/acceptance/cx69/README.md` |
| 2 | merge `0679287` (CL-52 `10edb6b`) | Relaxation unit disclosure, mPa refusal, VFT bound, CL-51 acceptance tests | `docs/v2/proposals/CL52_RELAXATION_UNIT_SAFETY.md`, `CL51_BETA_READINESS.md` |
| 3 | `ab483f2..7bb5f97` | CL-54 to CL-60: backup/restore, material/batch, formulations, explorer, editor | `docs/v2/acceptance/cl56`, `cl59`, `cl60`; `RESUME.md` |
| 4 | `7bb5f97..4ce62b1` | CL-61 integration (plus CL-53 merge `a83aeef`) and end-to-end test | `docs/v2/acceptance/cl61/README.md` |
| 5 | `4ce62b1..7559acf` | CL-62A corrections (D-7) | `docs/v2/acceptance/cl62a/`, `docs/v2/policy/BETA1_OWNER_DECISIONS.md` |
| 6 | `7559acf..163a032` | CL-62B: G4 triggers, D-2, D-5 | `docs/v2/acceptance/cl62b/README.md` |
| 7 | `163a032..6ee211a` | CL-63 specimen-scoped relaxation | `docs/v2/acceptance/cl63/README.md` |

Points that need a reviewer's judgement:
1. **Test-fixture changes** (no assertion edited):
   - CX-69 added explicit units to existing tests.
   - CL-62B routed three legacy/tamper fixtures through `tests/out_of_band.py`, and added the D-2 acknowledgement to two unitless-import fixtures.
2. **Strict-xfail flips** (marker lines only): CL-50 group B; CL-51 F1–F3, G1, G2, WG-1, G4, G6 and WG-3. The WG-3 assertion is weak (it checks only for a key name). `tests/test_cl63_specimen_relaxation.py` adds the strong check.
3. **New tables:**
   - `v2_materials`, `v2_batches`, `v2_sample_batch_links`;
   - `v2_formulations`;
   - `v2_material_revisions`, `v2_batch_revisions`;
   - `v2_relaxation_specimen_links`.
   
   Plus triggers on `v2_measurement_files` and `v2_measurement_analyses`. Check that every one is additive and that reads create nothing they shouldn't.
4. **CX-69 deviations from the CL-50 proposal:** minimum comparison keys (R3) and legacy strain percent.
5. **D-5 notices:** they must never claim more than the record shows (`vitrifit2/record_provenance.py`).

## 6. Windows installer acceptance criteria

The build uses the existing reviewed path (`desktop_v2/`, `v2-windows-preview.yml`). That workflow triggers on `codex/v2-preview-*` branches or `workflow_dispatch`. Choosing the trigger for the release SHA is Codex's or the owner's decision, not a CI policy change made here.

**Build provenance**
1. The build is from the exact reviewed SHA.
2. The upload includes the Setup EXE with SHA-256, the source SHA, the resolved Python dependencies, a web lock byte-identical to the committed file, and smoke JSON.
3. Nothing is published automatically.

**Automated gates in the workflow**
4. The portable executable smoke and the silently installed smoke both pass from an unrelated working directory with a stripped PATH: health check, bundled JS, synthetic project/sample persistence after restart, FTIR and TGA paths, foreign Origin refused, data directory isolated.
5. The native WebView2 host starts the backend with no console and no external browser.
6. Install, launch and uninstall pass on the hosted runner.

**Manual checks on a clean Windows 10 22H2 and Windows 11 VM, as a non-admin user**
7. A per-user install, with no Python, Node or internet needed. A missing WebView2 runtime gives a clear message.
8. **Offline:** with the network disabled, the app starts, imports, analyses, backs up and restores.
9. **Fresh install:** the library is created in the documented folder (B-6), and the backup → verify → restore-to-new-folder path works. The app reopens the restored copy with `VitriFit2Desktop.exe --data-dir "<path>"`.
10. **Upgrade over Preview 66:** with a disposable copy of a Preview 66 library:
    - record counts, analysis results and raw-file SHA-256 values are unchanged;
    - `verify` passes before and after;
    - only new tables and triggers appear.
11. **Uninstall** removes program files and **keeps the library**. A reinstall finds it again.
12. A busy port 8000 is refused with a clear message, and the service is not reachable from another machine.
13. A user name or library path with spaces or non-ASCII characters works.
14. The unsigned-publisher warning is documented in the release notes with instructions.
15. Record the installer size, cold-start time and time to the first window. There are no thresholds for Beta 1; record them to compare later releases.

## 7. Lab user-acceptance test plan

**Who and how.**
- One or two lab users, on their own Windows machine with the installed Beta 1 build, over about half a day.
- They use **their own instrument exports, which stay on their machine.** Nothing goes into the repository or an issue.
- Record each step as pass, fail or not applicable, with a screenshot or exported file kept locally. Report only the step number, the outcome and a description without data.

| # | Task | Pass when |
|---|---|---|
| U1 | Create a project, a material, two synthesis batches and samples. Link the samples to batches. Correct a mistyped batch label with a reason. | The tree shows the corrected label. The history shows the old value and the reason. IDs and links are unchanged. |
| U2 | Enter the theoretical and actual formulation for one batch. Correct one actual amount. | Actual amounts are never pre-filled from theoretical ones. Both revisions are visible. |
| U3 | Create specimens with measured geometry. Import one DMA, DSC, rheology and tensile file each. | No import proceeds without an explicit unit. The unit shown matches the instrument export. |
| U4 | Import a relaxation file **without** unit headers, and one with them. | The first requires ticking the named assumed units; the second does not. |
| U5 | Link the relaxation curves to the specimens they were measured on. Link two temperatures to one specimen. | Nothing is preselected. Two curves on one specimen need the confirmation. The specimen shows "Stress relaxation (n)" in Sample Profile. |
| U6 | Choose windows (DMA first heating, DSC second heating). Check the reported source rows against the file opened in a text editor. | Row numbers match. |
| U7 | Fit Tg, tan δ peak, E, KWW τ and Arrhenius Ea. | Every value shows its unit and source rows. Values agree with the lab's own reference within its usual tolerance. |
| U8 | Repeat one measurement on the same specimen, then compare across specimens and batches. | Both repeats stay visible and separate, and nothing is averaged. Mismatched or unknown conditions are shown as such. |
| U9 | Open a record saved by an earlier preview, if available. | A provenance notice appears where units were unverified. Values are unchanged. |
| U10 | Customise a figure (axes, log scale, units) and export SVG and CSV. | Exported numbers equal the saved values. Hidden points are disclosed. |
| U11 | Close the app, reopen it and find every record. Revise one analysis. | The original remains unchanged and visible in the history. |
| U12 | Back up, verify, restore into a new folder and reopen it. Spot-check three raw files by SHA-256. | The restore is identical, and the active library is untouched. |
| U13 | Try to break it: wrong unit, empty geometry, a tampered backup, restoring over the active library. | Each attempt is refused or warned about, never silently accepted. |
| U14 | Note anything confusing, slow or missing. | This is free text, triaged into blocker, Beta 2 or no action by the owner. |

**Triage:**
- A failure in U3, U4, U6, U7, U8, U11, U12 or U13, or any data loss, is a **release blocker**.
- Usability notes go to Beta 2 unless the owner decides otherwise.

## 8. Sign-off

| Role | Name | Decision | Date |
|---|---|---|---|
| Independent reviewer (Codex) | | | |
| Owner | | | |
