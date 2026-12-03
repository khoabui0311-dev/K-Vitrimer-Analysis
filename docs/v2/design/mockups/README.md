# VitriFit Studio — visual design review, 3 December 2026

These are **static design mockups**, not implementation or a release. All data, files, specimen identifiers and plotted values are synthetic. They extend the owner-requested visual direction in issue #22 comments 7360760500 and 7360792325 and reflect the specimen-first requirement recorded in 7368829469. No application/UI, API, database, schema, CI workflow or scientific engine changes are included.

## Mockup 1 — Research Workspace

![Research Workspace](vitriFit-studio-workspace.png)

- Three resizable/collapsible panels: Data Explorer, plot-first Analysis Workspace, Properties. Independent method tabs and a lower result/provenance drawer.
- Proposed hierarchy: project → system → formulation → specimen → measurement → analysis revision. Existing unbound legacy relaxation tests must remain visible and be assigned explicitly if the contract is approved; no implicit backfill.
- Demo selects three specimens of the same formulation; two compatible independent stress-relaxation tests are reviewed and included, and a third is retained but excluded with the recorded reason. Selection is distinct from inclusion. The aggregate shows a **proposed** mean ± sample SD and n, not an automatic averaging rule: 420 s and 470 s give 445 ± 35 s (rounded), n=2. The exact method, eligibility rules, minimum n, grouping scope and review record remain design decisions. No claim that these controls exist in the current app.
- Use overlaid traces for comparison; preserve independent scientific results and explicit source/conditions. Never pool repeated windows from one acquisition or incompatible conditions without an approved scientific contract.

## Mockup 2 — Quick Analysis

![Quick Analysis](vitriFit-studio-quick-analysis.png)

Open a local file without first creating a project. Preview columns and raw graph, confirm method, mapping and units explicitly, and only then enable analysis. The eventual attachment of a result to a project/specimen is proposed and still gated. No file is uploaded to a remote service by this design.

## Claude review requested by owner

Review the **PNG images themselves** (SVG originals provided for inspection/editing), not just this text. Please assess visual hierarchy, compact readability and large/small desktop fit, control clarity, the distinction between selection and inclusion, specimen grouping, explicit confirmation before aggregation, and the transition between Quick Analysis and the Research Workspace. Identify the smallest design corrections and any unsafe or ambiguous controls; separate visual feedback from unresolved M1 requirements. Do not start a redesign or modify runtime, schemas or workflows. Final UI and M1 implementation gates remain with the owner. This is a one-off design handoff, not an extension of the sprint or additional paid work.
