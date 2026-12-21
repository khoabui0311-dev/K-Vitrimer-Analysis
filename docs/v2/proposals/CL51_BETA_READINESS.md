# CL-51 — Scientific QA and Beta Readiness

Status: independent audit, test/docs only. Base `8a58ab6`. Runtime behaviour was also re-checked at CX-67 `0143578` and CX-68 `6eb42d4`. Synthetic data only. No runtime, UI, CI or schema changes.

| Deliverable | Location | Result at base |
|---|---|---|
| Data-model acceptance (§2) | `tests/test_cl51_data_model.py` | 8 passed, 8 strict-xfail |
| Cross-module scientific audit (§3) | `tests/test_cl51_cross_module.py` | 16 passed, 3 strict-xfail |
| Laboratory workflow, end to end (§4) | `tests/test_cl51_lab_workflow.py` | 10 passed, 3 strict-xfail |
| Synthetic fixtures | `docs/v2/acceptance/fixtures/cl51/` (`make_fixtures.py` is deterministic and byte-reproducible) | 3 systems, 5 batches |
| UI capture (§5) | `docs/v2/acceptance/cl51/capture_ui.py`, `screenshots/`, `ui_metrics.json` | 5 viewports × 6 screens |

A strict xfail records a **known gap**. It must flip to pass only when the gap is closed. It is never deleted or weakened to make a run green.

## 1. Summary verdict

**Not yet beta-ready. There is no P0.** Raw data are immutable, content-addressed and verified on read. The backup round-trips and verifies. Saved records are never rewritten. Missing measurements stay absent rather than becoming zero.

The blockers are:
- **five P1s**: silent unit defaults or assumed units that produce wrong-by-a-constant results with no signal to the user (CL-50 P1-1..4 and X-P1-1);
- **two structural P2s** that a laboratory meets on day one:
  - the required Material → Batch → Specimen hierarchy is not representable as distinct levels (G1);
  - TGA, FTIR and stress relaxation are not stored against a specimen (G5, G6).

Beta can start once the P1s are closed (CX-69 for CL-50; CX-70 for X-P1-1) and the owner has decided the hierarchy gaps (D-1 below). The P2 implementation can follow during beta under the UAT checklist in §8.

## 2. Research data model (Stage 1)

Required: Project > Material/System > Synthesis Batch > Specimen > Measurement > Raw / Analysis / Revision.
Implemented: Project > **Sample** > Specimen (`metadata_json` free dict) > Measurement (`conditions_json`) > File (SHA-256 blob) / Analysis. Thermal workspace revisions add `parent_id`.

| ID | Behaviour | Status |
|---|---|---|
| H1 | One project holds several systems as samples | ✔ |
| H2 | Repeated same-technique measurements on one specimen stay distinct records (one shared blob, two file rows) | ✔ |
| H3 | Specimens need not share techniques | ✔ |
| H4 | A technique that was not measured is absent from the material matrix, never 0 | ✔ |
| H5 | Blob tampering is detected on read | ✔ |
| H6 | Thermal revision appends with `parent_id`, and a DB trigger refuses UPDATE | ✔ |
| H7 | The backup contains every blob and verifies | ✔ |
| H8 | No DELETE route. The only PUT is sample notes. | ✔ |
| **G1** (P2) | There are no distinct Material/System and Synthesis Batch levels, so "sample" must stand for one of them. Batch-to-batch comparison of one material therefore relies on naming conventions ("System A / Batch 1"). | xfail |
| **G2** (P2) | There is no structured formulation record (theoretical vs actual stoichiometry). Today it can only go in specimen metadata or free-text notes. | xfail |
| **G3** (P3) | Sample notes are overwritten in place. A recorded formulation edit loses the earlier text. | xfail |
| **G4** (P2) | `v2_measurement_files` and `v2_measurement_analyses` have no DB immutability triggers, unlike thermal workspace analyses. Immutability is enforced by application code only. | xfail |
| **G5** (P2) | TGA and FTIR analyses are stateless. They are not linked to a specimen or measurement, and they are not in the backup. | xfail |
| **G6** (P2) | Stress relaxation hangs off samples (legacy path), not specimens. It cannot sit beside the DMA or tensile results of the same specimen. | xfail |

**No schema is proposed here.** G1, G2 and G4–G6 each need an additive (non-destructive) migration decision: **owner decision D-1**. The tests define the acceptance behaviour whichever design is chosen. Recommended order: G4 (triggers only), G6, G5, then G1/G2 together.

## 3. Cross-module scientific audit (Stage 2)

DMA/DSC import is covered by CL-47, DMA comparison by CL-48 (now integrated in CX-68), axis display by CL-49, and rheology/tensile by CL-50. They are not repeated here.

**Safeguards that must not regress** (S-tests):
- TGA: temperature unit, mass unit and reference mass have no defaults, and unknown units are refused.
- FTIR: axis unit and signal type have no defaults.
- Relaxation: declared min/kPa are converted exactly, and h, GPa, °F and ms are refused.
- VFT requires four **distinct** temperatures, not four points.
- Actuation thresholds must be explicit and increasing.
- Kinetic prediction requires explicit extrapolation permission.

| ID | Finding | Evidence |
|---|---|---|
| **X-P1-1** (P1) | Relaxation headers with no units (`Time,Modulus`) are read as s and MPa **with no warning**. A kPa or min file becomes wrong by 1000× or 60×. This is the validated v1 parser (`can_relax/io/parser.py`), and existing tests use this header style, so the fix needs owner approval. **Proposal:** keep the parse, but add a per-curve warning "units assumed s / MPa — confirm", and require confirmation before fitting. | F1 |
| **X-P2-1** (P2) | `Modulus (mPa)` (millipascal) is lower-cased and read as **MPa**, a 1e9 error. Rheology already matches units case-sensitively (CL-50 A3), so relaxation should do the same. | F2 |
| **X-P2-2** (P2) | A VFT fit whose T0 sits on its bound (0 K for Arrhenius-like data, R² = 1) is returned with no boundary flag. A reader then sees a VFT "T0 = 0 K" as a result. **Proposal:** add a `boundary` flag and a UI warning, and do not prefer VFT over Arrhenius when T0 is on the bound. | F3 |
| X-P3-1 (P3) | TGA heating rate and FTIR acquisition settings are not recorded, because both modules are stateless (follows from G5). | — |

## 4. Realistic laboratory workflow (Stage 3)

Synthetic programme: 3 systems (A: Ea 80 kJ/mol, B: 105, C: 60), 5 batches, 10 specimens, repeated DMA, DSC (heat/cool/reheat), tensile, and relaxation at 120/135/150/165 °C. Everything is driven through the HTTP API.

| Step | Covered by | Outcome |
|---|---|---|
| 1 Project · 2 Materials and batches | fixture `lab` | Representable only as "System X / Batch n" samples (G1) |
| 3 Formulation theoretical vs actual | specimen metadata | Stored as free metadata, not a record (G2) |
| 4 Imports · 5 Mapping and units | w04, w05 | Repeats traceable. DMA MPa→Pa exact. DSC segments heat/cool/heat identified. |
| 6 Windows | w05 | DMA heating rows 0–140. DSC second heating starts at row > 300. |
| 7 Analyses and fitting | w06, w07 | DSC Tg within 0.3 °C of the analytic value. Tensile E exact. KWW τ within 2 %. |
| 8 Comparison | w08, w08b | Kinetics recover Ea within 3 % with no extrapolation, and the comparison is saved. The material matrix leaves gaps as gaps. |
| 9 Figure customisation · 10 Export | w09, w10 | Composition SVG, matrix CSV and kinetics CSV |
| 11 Save / reopen / revise | w11 | Reopened with a fresh client. The thermal revision has a parent and verifies. A relaxation region exclusion marks the old run not current, and its results are unchanged. |
| 12 Backup integrity | w12 | Verify reports `verified` / `ok`. Extract to a new directory, reopen, compare raw SHA, verify. |
| gaps | WG-1..3 | **WG-1** (P2): there is no in-app restore; restore is a manual extraction into `VITRIFIT2_DATA_DIR`. **WG-2** (P3): rheology and tensile re-analyses carry no parent link. **WG-3** (P2): relaxation runs are not linked to a specimen (same root as G6). |

## 5. UI/UX QA (Stage 4)

Captured at the CX-67 head `0143578` with `capture_ui.py`. These are actual Chromium screenshots of the built UI with the synthetic programme.

Windows scaling is emulated as a CSS viewport of physical size ÷ scale with the device scale factor set to the scale: 1920×1080 at 100/125/150 % and 1366×768 at 100/150 %. Window chrome and the taskbar are **not** subtracted, so real usable height is about 60–80 px smaller. The committed PNGs cover 1920×1080 @100 % and 1366×768 @100/150 %. The other viewports are reproducible with the script.

### Measured (`ui_metrics.json`)
- **Horizontal overflow: none** at any viewport or screen.
- **Vertical scroll** (screens of content):

  | Screen | 1920@100 | 1366@100 | 1920@150 | 1366@150 |
  |---|---|---|---|---|
  | Sample profile | 1.15 | 1.69 | 1.85 | **2.63** |
  | Figure Studio | 1.03 | 1.47 | 1.57 | **2.40** |
  | DMA workspace | 1.13 | 1.18 | 1.20 | 1.27 |

- **Keyboard** (1366×768, 30 Tabs): 29/29 stops have visible focus, logical order, no trap, and the cycle returns to the top bar. **One unnamed input**: stop 20, an `<input>` on the Overview page, most likely the backup-verify file chooser.
- "Interactive elements without accessible name" (5–18 per page) is mostly a **measurement artefact**. Every hit was a button inside a collapsed `<details>`, where `innerText` is empty. Real naming defects are limited to the input above.

### Findings
| ID | Sev | Finding (implemented behaviour) |
|---|---|---|
| U-1 | P2 | **Hierarchy is not visible.** The Data Explorer has only Project and Sample dropdowns. Specimens appear only inside the Sample Profile, and measurements only after choosing a specimen. There is no tree and no counts per level. This is the UI face of G1. |
| U-2 | P2 | **Reopening a DMA measurement with a saved analysis lands on "2 Confirm mapping" with an empty file chooser.** The saved record is inside a collapsed "1 saved workspace record" disclosure (`3a_dma_reopened_default`). A returning user sees an import form, not their result. **Proposal:** when saved records exist, open the most recent one. |
| U-3 | P3 | While viewing a saved analysis, the stepper highlights both "2 Confirm mapping" and "4 Review & export". |
| U-4 | P3 | Row numbering is shown three ways on one screen: "physical rows 2–142" (side panel), "heating rows 0–140" and "CSV lines 2–142" (caption). Use one convention (CSV lines) everywhere, with zero-based indices only in provenance. |
| U-5 | P3 | The Data Explorer sidebar background ends partway down the page (`1366x768_100_3_dma_workspace`). |
| U-6 | P3 | "1 measurements" (pluralisation) on technique tiles. |
| U-7 | P3 | At 1366×768 @150 % the Sample Profile needs 2.6 screens and Figure Studio 2.4. The tiles and stacked headers push the measurement list below the fold. Compact the header or move tiles to the side column at less than 800 CSS px height. |
| U-8 | P3 | The CX-67 offset caption prints float noise ("Y offset 0.30000000000000004"), as already reported in 7388095217. |
| U-9 | P3 | Log-axis minor tick labels ("2", "5") read as values, as reported for CX-68 in 7388402274. |

**Implemented and working:** the four-step stepper, the right "Saved analysis" context panel with Verify and Start revision, Axis Properties, "Original data preserved" and provenance disclosures, the backup link in the explorer, and the DMA Comparison workspace (CX-68).
**Proposed only:** a hierarchy tree (U-1), auto-opening the saved result (U-2), and the compact header (U-7).

## 6. Findings register (P0–P3)

> **Superseded for release purposes by `docs/v2/release/BETA1_RC_HANDOVER.md` §4 (CL-64).** The rows below keep their original CL-51 wording.

| Sev | ID | Source | Owner | Status |
|---|---|---|---|---|
| P0 | — | — | — | none found |
| P1 | CL50 P1-1 frequency unit defaults to Hz | CL-50 | CX-69 | open |
| P1 | CL50 P1-2 rheology modulus defaults to Pa | CL-50 | CX-69 | open |
| P1 | CL50 P1-3 tensile N/mm hard-wired | CL-50 | CX-69 (R2) | open |
| P1 | CL50 P1-4 tensile geometry pre-filled 10/2/1 | CL-50 | CX-69 | open |
| P1 | X-P1-1 unitless relaxation headers assumed s/MPa | CL-51 | CX-70 (owner approval: v1 parser) | open |
| P2 | X-P2-1 mPa read as MPa | CL-51 | CX-70 | open |
| P2 | X-P2-2 VFT T0 on bound not flagged | CL-51 | CX-70 | open |
| P2 | G1/G2 material, batch and formulation levels | CL-51 | D-1 → CX-71 | open |
| P2 | G4 DB triggers for files and analyses | CL-51 | CL-62B | implemented, pending independent review |
| P2 | G5 TGA/FTIR not persisted | CL-51 | D-1 → CX-71 | open |
| P2 | G6/WG-3 relaxation not specimen-scoped | CL-51 | CL-63 | implemented, pending independent review |
| P2 | WG-1 no in-app restore | CL-51 | CX-71 | open |
| P2 | U-1 hierarchy not visible; U-2 reopen lands on import | CL-51 | CX-70 | open |
| P2 | CL50 P2-1..4 (comparison keys, strain %, sweep source rows, header contradictions) | CL-50 | CX-69 | open |
| P3 | G3, WG-2, X-P3-1, U-3..U-9, CL50 P3-1..4, CX-68 P3-1..7 | various | CX-69..72 | open |

## 7. Prioritised backlog CX-70..CX-72

**CX-70: unit and trust hardening, and navigation (no schema change)**
1. X-P1-1: warning and confirmation for unitless relaxation headers (owner approval needed for the v1 parser). F1 flips.
2. X-P2-1: case-sensitive relaxation units (refuse `mPa`). F2 flips.
3. X-P2-2: VFT boundary flag. F3 flips.
4. G4: additive DB triggers refusing UPDATE/DELETE on `v2_measurement_files` and `v2_measurement_analyses`. These are triggers only, not a table change. G4 flips.
5. U-2 open the saved result on reopen; U-1 a read-only hierarchy tree (project → sample → specimen → measurement, with counts); U-3, U-4, U-6.
6. CX-68 P3-1 (the gate honours `CHROMIUM_EXECUTABLE`) and P3-3 (the duplicate-bytes message), if they do not ride along with CX-69.

**CX-71: hierarchy completion (after owner decision D-1; additive migration only)**
1. Material/System and Synthesis Batch levels, with existing samples mapped 1:1 to batches without reinterpretation (G1). Formulation theoretical/actual as an append-only record (G2). Note history (G3).
2. Relaxation experiments attached to specimens (G6/WG-3), with legacy sample-level experiments retained and shown as "sample-level (legacy)".
3. TGA/FTIR results persisted as measurements with raw blobs (G5); this also closes X-P3-1.
4. In-app restore to a **new** library directory, never over the current one (WG-1).
5. Parent links for rheology and tensile re-analysis (WG-2).

**CX-72: beta hardening and installer milestone**
1. Compact layouts for ≤ 800 CSS px height (U-7) and the remaining a11y naming fixes.
2. Lab UAT (§8) on the Windows installer build: the first installer rebuild since Preview 66, with owner approval.
3. Owner decisions on aggregation (CL-48 criteria, including whether strain amplitude is a required key, per CX-68 P3-4).

## 8. Laboratory UAT checklist (beta)

These checks are run by a lab user on their own machine, with their own data kept private. Each is pass/fail, and evidence is recorded as a screenshot plus an exported file.
1. Create a project, then materials and batches (or "System / Batch" samples until CX-71), then specimens with geometry.
2. Import one real DMA, DSC, rheology, tensile, TGA, FTIR and relaxation file each. For every import, the unit shown before saving matches the instrument export. **No import proceeds without an explicit unit choice.**
3. Choose analysis windows: DMA first heating, DSC second heating. Confirm the CSV line numbers against the file opened in a text editor.
4. Repeat one measurement on the same specimen. Both remain visible and separate, and nothing is averaged.
5. Run fits (Tg, tan δ peak, E, KWW τ, Arrhenius Ea). Confirm that every value shows its unit and source rows.
6. Compare across specimens and batches. Unknown or mismatched conditions are shown as such, never as "matched".
7. Customise a figure (axes, log, units) and export SVG and CSV. Exported numbers equal the saved values, and any hidden points are disclosed.
8. Close the app, reopen it, find every record again via the explorer, revise one analysis, and confirm the original is unchanged.
9. Download a backup, verify it in the app, restore it into a new folder, open it, and spot-check three raw files by SHA-256.
10. Try to break it: wrong unit, empty geometry, a file with no header units, and a tampered backup. Each must be refused or warned, never silently accepted.

## 9. Release acceptance criteria (first stable)

1. **No open P0 or P1.** Every CL-50 P1 and X-P1-1 strict-xfail flips to pass, with no assertion weakened.
2. All CL-47, CL-48, CL-49, CL-50 and CL-51 suites run in CI at the release head, with xfails only for owner-deferred items, listed in the release notes.
3. The full scientific suite and all browser gates pass at the exact release SHA. The Windows native smoke and installer install/uninstall pass on a clean machine.
4. Backup → verify → restore into a new directory → verify round-trip (w12) passes, plus the UAT item 9 on Windows.
5. No route deletes or rewrites scientific records (H8), and existing records read byte-identically after upgrade from Preview 66 (no reinterpretation).
6. The lab UAT checklist (§8) is completed by at least one lab user, with all items passing or explicitly deferred by the owner.
7. Raman, XRD and NMR are absent (out of scope until after the first stable release). No paid services.

## 10. Owner decisions requested

- **D-1:** hierarchy design for G1/G2/G5/G6. This is an additive migration, and existing samples must never be reinterpreted.
- **D-2:** X-P1-1. Is a warning plus confirmation on the validated v1 relaxation parser acceptable?
- **D-3:** CL-48 aggregation criteria, including strain amplitude as a required key. Aggregation stays disabled until then.
- Carried over: CL-50 R1–R3.
