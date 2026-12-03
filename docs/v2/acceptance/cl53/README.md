# CL-53 — Reopen a measurement on its saved result (CL-51 U-2, U-3)

Status: **implementation candidate by Claude, not self-approved.** Written while Codex was usage-limited. Branch `claude/cl-53-reopen-saved-result`, based on the CX-68 candidate `6eb42d4`. It is independent of CL-52 and can be integrated in either order.

## Change (`vitrifit2/web/src/ThermalWorkspace.tsx`, 2 lines)

- **U-2:** when a DMA/DSC measurement with saved workspace records is opened, the **most recent** record (last by `created_at, id`) is shown, together with its plot, its provenance and the Verify / Start revision actions.
  - This affects display only. No request is made and no record changes.
  - Import stays available.
  - Older records are still chosen explicitly from "n saved workspace records".
  - Choosing a new file still clears the shown record, as before.
- **U-3:** the stepper no longer highlights "2 Confirm mapping" while a saved record is shown. Only "4 Review & export" is current.

## Evidence (local, Chromium)

- New check `python -m validation.cl53_reopen_saved_result_browser`: **PASS**. It **fails at base `6eb42d4`** (no "Saved analysis" without clicks), which confirms it detects the regression. It is not wired into CI, because CI files are Codex-owned. Codex may add it to `v2-browser.yml`.
- Existing gates at this head all PASS: `thermal_workspace_browser`, `thermal_import_studio_browser`, `studio_shell_browser` and `guided_publication_browser` (which includes the DMA comparison gate).
- Screenshot: `reopen-dma-1366x768.png`.

## Known remaining item (P3, not changed here)

At 1366×768 the Axis Properties disclosure is open by default, so the "Saved analysis" card sits below it in the right panel and needs scrolling. Suggestion: collapse Axis Properties when a saved record is shown, or put the Saved analysis card first.
