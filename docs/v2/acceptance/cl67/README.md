# CL-67: Research Workspace UX simplification (Early Beta feedback)

Branch `claude/cl-67-workspace-ux`, based on CL-66 (`31343e3`). **UI only.** It reuses existing APIs and the existing visual design. There are no backend, database, schema or scientific-algorithm changes, and no installer was built.

## Changes

| Feedback item | Implementation |
|---|---|
| One clear project/material/batch explorer | The explorer is now **Project → Material → Batch → Sample tree**. The separate *Sample* drop-down and *+ Add sample* button are removed, because they duplicated the tree. *+ New sample* now sits in the tree and creates an **unassigned** sample, which is never placed in a batch automatically. |
| Remove redundant selectors | Removed: the Sample drop-down in the explorer, and the technique-card grid on Overview (it duplicated the toolbar and now lives in New measurement). |
| One prominent New measurement action | A **+ New measurement** button sits in the Research toolbar, plus one on Overview. |
| Guided technique → specimen → import | `NewMeasurement.tsx` works in three steps. **Step 1:** choose the technique and method: DMA ramp, DSC, rheology amplitude or frequency sweep, tensile, stress-relaxation runs, LCE, or FTIR/TGA Quick Analysis (marked as *not saved*). **Step 2:** choose an existing specimen or *New specimen* with a label. Nothing is preselected, and a duplicate label is blocked. **Step 3:** a summary ("creates DMA · temperature ramp, run N on specimen X"), then *Create measurement and import file*. That calls the existing create endpoints and opens the existing import workspace for the new measurement. Stress relaxation opens the existing relaxation import, preset to the sample. |
| Saved measurements with readable name, specimen, run, status | `MeasurementList.tsx` on Overview shows each measurement as *DMA temperature ramp · bar-1 · Run 2 · original file · status*. The status is *Awaiting file*, *File imported · not analysed* or *Analysed · n saved*. Relaxation runs show their specimen links (CL-63), or *Unassigned (sample-level)*, plus the number of curves. *Open* goes straight to the measurement or the relaxation run. The run number counts the same technique and method on the same specimen in creation order. It is a display label, not stored. |
| Formulation, metadata, history, conditions accessible but not cluttering | In the tree, *Correct details* and *Open formulation* sit inside collapsed **Details and history** / **Formulation, details and history** sections. Batch assignment and its history sit in a collapsed **Batch assignment and history** section. The multi-sample relaxation import and library summary are collapsed on Overview. Measurement conditions stay under Advanced in the measurement workspace. Backup download and restore are still visible. |
| Preserve legacy unassigned samples and records | Legacy samples are listed under *Unassigned (legacy sample)*. Overview labels them *not linked to a material or batch*. The gate checks that the legacy sample's profile, the materials/batches hierarchy and the batch-link revisions are **identical** before and after the session. Only the explicitly created specimen, measurement and sample are added. |
| No silent creation or inference | Nothing is preselected in the wizard. A specimen is created only by *Create measurement and import file* with *New specimen* chosen. New samples are unassigned. No batch, material or specimen is inferred from names or files. |

## Evidence (synthetic data only, `validation/cl67_seed.py`)

- `validation/cl67_workspace_ux_browser.py` **PASS** (all of the above, plus no overflow at 390 px).
- Existing gates adapted for the removed Sample selector and the collapsed sections. The changes are navigation only, through `validation/workspace_nav.py` (`choose_sample`, `open_explorer_details`). Two assertions were rewritten in equivalent form:
  - `cl59` and `studio_shell`: "selected sample shown in the Sample drop-down" becomes "selected sample marked `aria-current` in the tree";
  - `studio_shell`: "LCE card on Overview is project-linked" becomes "New measurement › LCE actuation says it is project-linked", then opens LCE.
- **PASS** on the final build: `cl67_workspace_ux_browser`, `studio_shell_browser`, `cl59_material_batch_explorer_browser`, `cl60_formulation_editor_browser`, `cl62a_corrections_browser`, `cl62b_provenance_browser`, `cl63_specimen_relaxation_browser`, `cl53_reopen_saved_result_browser`, `cx69_rheology_tensile_browser`, `thermal_import_studio_browser`, `thermal_workspace_browser`, `dma_comparison_browser`.
- `dma_comparison_browser` now honours the optional `CHROMIUM_EXECUTABLE`, as the other gates already do. Without it, the gate could not start a browser in this container. Assertions are unchanged.
- In the explorer, the batch *Formulation, details and history* section no longer auto-opens or closes when a formulation is opened. Users' open/closed choices are kept.

## Screenshots

| Before (CL-66 build) | After |
|---|---|
| `before-01-entry-1440x1000.png` | `after-01-entry-1440x1000.png` |
| `before-02-sample-overview-1440x1000.png` | `after-02-sample-overview-1440x1000.png` |
| `before-04-measurements-1440x1000.png` | `after-04-opened-measurement-1440x1000.png` |
| `before-05-measurements-390x844.png` | `after-05-overview-390x844.png` |
| — | `after-03-new-measurement-1440x1000.png` |

## Limitations

- Run numbers are derived for display, so deleting records (not possible today) would renumber them.
- The measurement list makes one analysis-count request per measurement. That is fine for lab-scale samples but not tuned for very large ones.
- The toolbar wraps onto a second line at 1440 px.
