# CL-46 — Studio UI/UX and pilot acceptance review

**Scope.** This review compares the four owner-supplied Studio mockups (Import & mapping, FTIR, DMA, Figure Studio) with two references:
- the approved Studio direction: #22 7374119476 and the P1–P9 list in 7373358339/7373523240;
- the working software at CX-65 `7d70aee5`.

It is documentation only. It makes no production, schema, workflow or visual-direction change. All data are synthetic.

**Evidence.**
- Real Chromium screenshots of the built app at 1440×900 (and 1366×768 / 1280×720). The repository ignores `*.png` (`.gitignore:24`), so the screenshots are not committed. They were shared with the owner separately, and `cl46/scripts/` regenerates every one of them. A file name such as `08_legacy_mapping_default_pa.png` below names the screenshot that a script writes.
- `make_synthetic_inputs.py` regenerates the inputs byte-identically.

## 1. Verdict

1. **The numbers the software produces are correct.** No P0 was found.
   - FTIR, synthetic 1720 cm⁻¹ Gaussian band: height 0.4300000 and area 9.145875 signal·cm⁻¹. The analytic values are 0.43 and 0.43·12·√π = 9.1458.
   - DMA, synthetic ramp with tan δ peaking at 70 °C by construction: the app reports Tα = 70.00 °C, tan δ 0.850, citing the physical CSV line.
   - UTF-16 is preselected from the BOM, and Vietnamese file names and specimen labels are stored byte-exactly.
2. **One P1 scientific-integrity defect exists today. It predates CX-65.**
   - The legacy DMA header-mapping path saves an immutable analysis in **Pa** when the user never chose a unit. DSC defaults to **mW** in the same way.
3. **The mockups describe a product the software is not yet.** The pilot-relevant gaps are workflow gaps, not cosmetic ones:
   - DMA results from the guided workspace cannot be compared across specimens;
   - segments must be found by hand;
   - measurement conditions can only be entered as JSON.
4. **Do not implement the mockups literally.** Four of them contain scientific or semantic errors (§3).

## 2. Measured effort (real app, synthetic files)

| Task | Real app (CX-65) | Mockup intent |
|---|---|---|
| FTIR: open file → one band result | **13** interactions. One 2700-px column: the inputs are at the top, the result below the ratio section. | about 6, in three panels |
| DMA: existing project/sample → first saved Tα | **21** interactions: a browser `prompt()` for the specimen, then paging 12 rows at a time to find the heating segment (rows 39–289 of 455) and typing them | about 6: choose the detected block, confirm units, analyse |
| DMA from nothing | +4: project and sample, each through a browser `prompt()` | Quick Analysis import, then save to a project |
| Compare 2 DMA specimens | **Not possible** for guided-workspace analyses (see P1-2) | one table plus a mean |

## 3. Errors in the mockups (do not copy)

| # | Mockup | Problem | What to build instead |
|---|---|---|---|
| M1 | Import | Unit selects are pre-filled (`s`, `°C`, `MPa`, `MPa`), and a **green** "5 columns mapped" banner appears while the units are only suggestions. | The units stay empty. A header-derived hint is shown as text ("header says `[MPa]`"). Green only after each unit is explicitly confirmed. |
| M2 | Import | "Tan Delta" is mapped as an input column. | tan δ is computed as E″/E′ (as the code does today). If an imported tan δ exists, compare it with E″/E′ and report the maximum disagreement. Never two sources of truth. |
| M3 | Import vs DMA | Frequency and deformation mode are "Not specified (optional)" at import, but the DMA screen says **"Conditions match"**. | "Unknown" never counts as a match. Missing conditions show as "not recorded"; a mismatch blocks the mean. Tα shifts by several °C per frequency decade, so this is a scientific gate. |
| M4 | FTIR | The anchors (1780/1640) are not drawn. "Spectrum A · reference" clashes with "Reference ratio". The tolerance is hidden with an unstated default. The area sign and integration direction are not stated. | Draw both anchors and the band. Rename the comparison role to "first loaded". Show the tolerance value used with every result. State "signed area, integrated in ascending cm⁻¹". |
| M5 | FTIR | The A and B results imply the same points ("Peak 1720" for both). | Map each spectrum separately with CL-43 and show each spectrum's actual bounds and point count. Axes can differ. |
| M6 | DMA | "Calculate mean" over P-01 and P-02 from **one batch**, labelled "2 independent specimens". | This contradicts the agreed semantics (the mean of batch means, with n = batches). Specimens from one batch are within-batch replicates. Show the statistical unit and n. Repeat acquisitions are "choose one" or "mean of k" and count once. |
| M7 | DMA | "E′ at 25 °C" does not say how the value is obtained. | Use the Material Matrix contract: the nearest measured row within an explicit tolerance, displaying the actual temperature and offset. No interpolation or extrapolation. |
| M8 | Figure | "G(t)/G(ref)" is undefined. The panel A legend overlaps the data. FTIR and TGA are listed as sources. | Define the reference (G at t_ref). The legend must not overlap data. FTIR and TGA are not persistent records today (P2-7). |
| M9 | All | A drawn title bar, a permanent "SYNTHETIC DATA" badge, and "+ Import", History and Settings that do not exist. | Native Windows title bar only. Show the badge only in demo mode. Treat History and Settings as post-pilot. |

## 4. Gaps between the mockups and the software

Columns: P = severity; **Pre** = must be fixed before the lab pilot; **Post** = after the pilot.

| ID | P | When | Gap (evidence) |
|---|---|---|---|
| **P1-1** | P1 | Pre | **Silent default unit.** "Use legacy CSV header mapping" opens with Modulus unit = `Pa` and **Store** enabled. A file in MPa was saved as an immutable record "modulus unit Pa" with no unit choice (`08_legacy_mapping_default_pa.png`, `scripts/legacy_unit46.py`). Cause: `ThermalWorkspace.tsx:44` `useState("Pa")` and `:45` `useState("mW")`; "Choose unit" exists only when `guided`. Present since CX-46. CL-38 (mine) also touched this code and missed it. |
| **P1-2** | P1 | Pre* | **DMA comparison is unreachable.** After saving a guided-workspace DMA analysis, `/api/material-matrices/sources` returns **0**. `list_material_sources` defaults to `include_workspace=False` ("legacy-only quantitative semantics"). The only importer that reads real exports therefore cannot feed the DMA comparison the mockup centres on. |
| **P1-3** | P1 | Pre* | **Conditions can only be entered as JSON.** "Quick entry starts with no assumed measurement conditions"; conditions go into a raw `Conditions JSON` textarea under "advanced". Frequency, deformation mode and heating rate are therefore missing in practice, and the M3 gate cannot work. |
| **P1-4** | P1 | Pre | **No block or segment detection in thermal import.** With the mockup-shaped 3-segment UTF-16 file, the user must page 12 rows at a time and type rows 39–289 (`04_dma_inspect_rows.png`). This was the owner's top pilot friction. Segment proposal (`turning_point_hysteresis_v1`) runs only *after* the rows are chosen. |
| P2-1 | P2 | Pre | `window.prompt()` is used for the project, sample, specimen, comparison and figure names (`App.tsx:211,219,347,371,392`, `SampleProfile.tsx:106`). In WebView2 this shows "127.0.0.1:8000 says…", with no validation, no hierarchy fields and no keyboard-focus return. |
| P2-2 | P2 | Pre | Single-column pages: FTIR is about 2700 px tall and the DMA measurement page about 4470 px. The result is far from its inputs. The DMA page stacks measurement creation, the saved list, the workspace, the legacy import and backup verification. |
| P2-3 | P2 | Pre | FTIR: the band window and anchors are not shaded on the plot. The tolerance is mandatory and has no explanation. The result appears below the ratio section. |
| P2-4 | P2 | Pre | FTIR has no multi-spectrum band table. Each pinned spectrum needs "Use X for analysis" and a re-run (mockup: one table for A and B). |
| P2-5 | P2 | Pre | The app is still relaxation-centric: "Import relaxation runs" and the counters "Experiments / Saved fits" are on Overview; Figure Studio opens on a relaxation-only tab (`02_research_overview.png`). This was the owner's addendum complaint. |
| P2-6 | P2 | Pre (labels) / Post (M1) | Hierarchy: the UI and schema have Project › **Sample** › Specimen › Measurement. There are no Material or Batch levels and no tree. Pre-pilot, label only (no schema): explain what "Sample" means (e.g. "Sample (material batch)"). The real Project > Material > Batch > Specimen > Measurement needs the gated M1 contract. |
| P2-7 | P2 | Post | FTIR and TGA are standalone, with no persistence under a specimen, so they cannot appear in the Research tree counts, Figure Studio or History as drawn. |
| P2-8 | P2 | Post (M1) | Planned versus actual formulation: there is no field anywhere, and **no mockup shows it**. The criteria in §5E apply when M1 starts. |
| P2-9 | P2 | Pre* | Repeat measurements: there is no way to mark repeat acquisitions or to choose "one" or "mean of k". Material Matrix explicitly does "no replicate aggregation". |
| P3-1 | P3 | Pre | Internal identifiers are shown to users: `utf-8`, `,`, `temperature_ramp`, `amplitude_sweep`, `thermal_workspace_v1`. Use readable labels and keep the IDs in the exports. |
| P3-2 | P3 | Pre | Some primary actions render as unstyled native buttons ("Confirm units & preview", "Analyze selected band"; `03_ftir_band_flow.png`). |
| P3-3 | P3 | Pre | The DMA step-2 plot defaults to the x-axis "Row index". Researchers expect temperature, with the row available on hover. |
| P3-4 | P3 | Pre | A file imported through the guided workspace later appears under "Legacy CSV import files (1)" for the same measurement (`07_dma_1366x768.png`). This is confusing provenance wording. |
| P3-5 | P3 | Post | No global "+ Import", History or Settings. |

\* Pre-pilot **if** the pilot includes comparing DMA specimens or batches. The approved mockup implies it does. Otherwise these move to the first post-pilot slice. **This is an owner decision.**

**Checked and not a defect.**
- The sticky Data Explorer stays at the top when scrolling; it only looked detached in full-page captures.
- There is no horizontal overflow at 1280, 1366 or 1440 px.
- The CX-65 FTIR wavenumber mapping and UTF-16 handling were reviewed in 7380691527. The `7d70aee` fix review is owned by the other Claude session (7380898064) and is not repeated here.

## 5. Acceptance criteria for CX-66 onward

### A. Import and mapping (all thermal techniques; FTIR is covered by CL-45)
1. **No default scientific unit on any path.**
   - Every unit select starts empty in the guided, legacy and Quick paths.
   - Store/Analyse stays disabled until each mapped quantity has a user-chosen unit.
   - Regression: the CL-46 legacy fixture must fail to store until a unit is chosen.
2. **Block proposal.**
   - Contiguous numeric blocks are separated by blank, comment or text lines.
   - Each block is listed with its physical rows, row count and temperature range (mockup "Data blocks"); one click selects a block.
   - Fail closed as in CL-45: ambiguous or fragmented blocks are refused and the physical line is cited. Nothing outside the selected block is analysed.
3. **Column mapping.**
   - The source header is shown verbatim.
   - A header-derived hint may *suggest* a column role, never a unit (M1).
   - tan δ is always computed (M2).
4. **Conditions as structured fields.**
   - Fields: frequency (Hz), deformation mode, heating rate (°C/min), each "not recorded" by default.
   - JSON stays available as an advanced view of the same record.
   - These fields are not a schema change: they go into the existing `conditions_json`.
5. **One-form creation.** "New DMA measurement" creates the specimen (if needed) and the measurement in one in-app dialog: no `prompt()`, with validation and the focus returned.
6. **Raw data.** The raw SHA, the physical rows and the byte-exact original are unchanged (already true; keep the regression tests).

### B. FTIR band selection
1. Both anchors and the band window are drawn on the plot, and update as the user types (CL-43 selection).
2. Every result shows:
   - the actual bounds and point count;
   - the tolerance used;
   - the area sign convention and the integration direction;
   - the physical lines.
3. A multi-spectrum band table:
   - the same requested cm⁻¹ bounds are mapped **per spectrum**;
   - each row shows its own actual bounds;
   - a refusal on one spectrum does not hide the others.
4. Tolerance: either a documented default, shown in the result and exported, or a required field with a one-line explanation. **Owner decision; it must not be hidden *and* defaulted silently.**
5. The result appears next to the inputs, with no page scroll needed at 1366×768 for the band step.

### C. DMA comparison
1. Guided-workspace DMA analyses appear in the comparison catalog, with the nearest-row ± tolerance contract (actual temperature, signed offset, missing reason).
2. Conditions gate:
   - all compared measurements share the recorded frequency and deformation mode;
   - "not recorded" is shown as unknown and never as "match";
   - a mismatch or unknown blocks *Calculate mean* (it may still be displayed side by side).
3. Statistics:
   - the default unit is the **batch** (the mean of batch means, n = batches);
   - specimens within a batch are labelled as such;
   - repeat acquisitions are "choose one" or "mean of k" and are counted once;
   - every mean shows n, the unit and the dispersion definition;
   - the user includes or excludes batches and specimens explicitly.
4. Tα is labelled "observed tan δ peak (not Tg)", with the definition and segment in the export (already true in the analysis view; keep it in the comparison).

### D. Native Windows usability
1. 1366×768 at 100% and 1920×1080 at 125% and 150% scaling: no horizontal scroll, primary actions visible, the three-panel layout collapses to two panels at < 1440 px. The test uses the WebView2 build, not Chromium only.
2. No browser dialogs (`prompt`, `alert`, `confirm`). Native file dialogs only.
3. Unicode, OneDrive and long paths: open a file from a path containing Vietnamese characters and more than 200 characters. The file name is preserved (verified at API level in CL-46).
4. The window chrome is the OS title bar only (no drawn duplicate). It works offline, needs no admin rights, and has a clean uninstall (already in the CI gates; keep them).
5. Keyboard: Tab order follows the stepper; Enter triggers the primary action; focus returns after dialogs.

### E. Hierarchy, repeats and formulation (M1, owner-gated; recorded now so that the mockups do not pre-empt them)
1. Project > Material > Batch > Specimen > Measurement > Analysis revision. Legacy samples with at most one v2 specimen map to Specimen; otherwise they are shown as "Unassigned / needs review". No silent migration.
2. The **planned** recipe is on Material; the **actual** formulation is on Batch. Deviations are visible, and Batch actuals are never overwritten by Material plans.
3. Repeat acquisition = several measurements of one specimen under the same conditions. It is "choose one" or "mean of k" and counts once in n.
4. Quick Analysis results can be "Saved to project" only with an explicit Specimen (or Unassigned) target.

## 6. Prioritized checklist

**Before the pilot (in order):**
1. ☐ P1-1: remove the default units (Pa/mW) in the legacy path, with a regression test (small; data integrity).
2. ☐ P1-4 + A2: thermal block proposal with fail-closed refusal (reuse the CL-45 approach).
3. ☐ P1-3 + A4: structured condition fields in the existing `conditions_json`.
4. ☐ P1-2 + C1–C2: guided DMA analyses in the comparison catalog, with the conditions gate (side by side; *mean* only after C3).
5. ☐ P2-1 + A5 + D2: replace `prompt()` with an in-app form; one-form specimen and measurement creation.
6. ☐ B1, B2, B5 + P2-3: FTIR anchors and band drawn, result metadata, result next to the inputs.
7. ☐ P2-5 + P2-6 labels + P3-1/P3-2/P3-3: remove the relaxation remnants from Overview and Figure Studio defaults, explain "Sample", readable labels, styled primary buttons, temperature x-axis.
8. ☐ D1, D3, D5: run the WebView2 scaling, Unicode-path and keyboard acceptance tests on Windows.

**Owner decisions needed:** whether DMA comparison/mean is in pilot scope (\*); the FTIR tolerance policy (B4); the CL-45 versus CX-65 suggestion rules (reported earlier).

**After the pilot:** M1 hierarchy (E1–E4) and the tree; C3 batch statistics UI (if not pre-pilot); P2-4 multi-spectrum FTIR table (pre-pilot if cheap); P2-7 FTIR/TGA persistence; History, Settings and global Import; panel-letter/legend polish in Figure Studio.

## 7. Reproduce

```bash
python docs/v2/proposals/cl46/scripts/make_synthetic_inputs.py <dir>
```

Build `vitrifit2/web` (`npm ci && npx vite build`) at CX-65 `7d70aee5`. Start `uvicorn vitrifit2.api:app` on port 8000 with a temporary `VITRIFIT2_DATA_DIR`. Create a project and sample through the API (`ids46.json` = `{"pid","sid"}`), then run `ftir46.py`, `dma46.py` and `legacy_unit46.py` with `CHROMIUM_EXECUTABLE` set. The scripts print the numbered interactions used in §2.
