# VitriFit 2 — M0 design and integration proposal

**Status:** Owner approved M0 exploration in issue #22 on 2026-11-29. Design and review only. Not an implementation, scientific validation, production navigation change, migration, merge or release authorization. Later gates need the owner's explicit approval.

## How to evaluate the alternatives

Open [m0-prototype.html](m0-prototype.html) in any modern browser, offline. Toggle **A · Technique explorer** and **B · Evidence timeline** at the top. Both use exactly the same synthetic physical specimens, fictional acquisition IDs and synthetic traces. No real research files, network requests, database, fitting, import or exports. Disabled actions are intentionally not implemented. All future methods are labeled planned.

| Decision | A — sample/technique explorer | B — specimen evidence timeline |
|---|---|---|
| Primary question | What technique and properties do I have for this specimen? | What happened, in which source revision, and what was derived? |
| First screen | Technique inventory, trace, separate derived quantities, source conditions | Ordered acquisition/result/draft-figure events, selected lineage, coverage gaps |
| Best for | Rapid laboratory comparison and technique-driven analysis | Audit, paper preparation, reconstruction of decisions |
| Main risk | Hides history unless explicitly expanded; menu growth | Busy with many acquisitions; poorer side-by-side technique discovery |
| Mitigation | Source/revision detail always visible; group techniques through registry, not hard-coded UI | Filter by event type, preserve selected source, show coverage and missing reasons |

**Recommendation:** A as default research working view, B as an alternate evidence/history view on the same read model. If owner wants a simpler M1, approve A only and defer B; no code required to decide. Neither view should duplicate analytical state.

**Review exercises:** select DEMO-NET-01 / TGA, inspect the synthetic trace and illustrative T5/residue; select NMR and observe “Not applicable”; select DEMO-SOL-02 / NMR for a processed synthetic curve, no automatic assignment. Toggle B and filter Measurements / Derived / Figures; verify demo lineage and explicitly empty states. Select a different specimen and verify scope changes, not batch pooling. Compare room for future methods and accessibility of main actions. All missing states are deliberate; the mock cannot establish scientific correctness.

## Scientific data contract proposal (M1, not implemented)

- Sample/batch formulation is not a specimen identity. Import requires explicit specimen, measurement technique, format and acquisition/units/method metadata; independent specimens within a batch cannot be silently pooled. Replicate aggregation, if supported, is versioned and opt-in.
- One registry owns technique IDs, display labels, capabilities, compatibility and supported quantity definitions. Replace duplicated technique switches incrementally with compatibility tests against existing DMA/DSC/tensile/rheology/stress relaxation/actuation behavior. No ambiguous “generic property” write endpoint.
- Per-format adapters accept immutable original bytes, versioned parser and explicit column/unit mapping. Preserve original digest, original file name, instrument metadata, conditions and source coordinates (rows, sheets, ranges, when applicable). Parsing or transformations do not overwrite original data. File limits, preview, unit validation and error messages are mandatory.
- Method-specific additive immutable tables for reviewed analysis snapshots / revisions; a revision pins parser, definition, input revision IDs, raw hashes and explicit conditions. Existing tables remain intact; read-only legacy adapters preserve historical meaning. Migration must be reversible in the sense of recoverable backup and old version readability, never silent reinterpretation.
- Common read-only projection, not a new generic analysis engine: technique ID; quantity and definition version; quantity value and canonical unit; original units where relevant; conditions; specimen/measurement/analysis/revision IDs; raw digest; availability reason; review state. Distinguish measured signals, derived quantities, manually entered metadata and figures. Do not label any metric “validated” by virtue of being present or reviewed.
- Availability enum: observed/available, not acquired, not applicable, invalid/missing metadata, not reviewed, unavailable under this method. Missing, invalid, unreviewed and inapplicable must not become zero or numeric comparison entries. Review state separate from availability. Compatibility checks on quantity definition, units, conditions and specimen identity; no mixing unlike quantities just because labels match.
- Publication/Material Matrix consumes pinned compatible read-model entries; no recomputation or automatic inclusion based on a display label. Review/export gate; disclose original method/conditions and input revisions. Preserve existing v1/v2 exports and snapshots.

## Staged scientific roadmap

| Gate | Deliverables proposed | Necessary method/acceptance boundaries |
|---|---|---|
| M0 (approved) | Two offline prototypes, registry design, integration proposal, Claude review | Synthetic only; owner chooses direction and authorizes next phase |
| M1 (owner approval) | Registry/read projection, adapters for existing techniques, feature-gated UI, tests | Import provenance, immutable snapshots, compatibility, existing UI/backup/export parity, explicit migration rehearsal and rollback plan |
| M2 / TGA-a | Explicit monotonic segment and mass basis; T5/T10/T50 bracketed crossings; stated-temperature residue; defined step mass loss | No extrapolation outside measured bracket, heating protocol/atmosphere/rate and normalization explicit, out-of-range or ambiguous crossings unavailable, synthetic/hand-checked fixtures |
| M3 / FTIR-a | Absorbance or %T explicit; region/baseline choices; manual peak/area methods and reviewed internal reference | Conversion policy, immutable baseline/region, no automatic assignment/conversion; reference verification before ratios; dark/saturation/missing metadata gates |
| M4 / TGA-b and XRD-a | Separately defined DTG and tangent onset with smoothing/derivative/fit rules; 1D XRD on 2θ or q with wavelength as needed, peak center/FWHM with stated background/model | No crystallinity or phase assignment claims; distinct onset definitions and validation; no conversion without axis/wavelength, no ambiguity about widths and background |
| M5 / NMR-a | Processed solution NMR: manual regions, referencing/solvent/acquisition conditions, relative integrals for explicitly eligible samples | Solubility not inferred from label; quantitative integrals require appropriate acquisition and processing, no automatic assignment or degree-of-conversion inference. No solution NMR assumed for crosslinked networks; solid-state is separate scope. |

TGA-a and FTIR-a can be independent vertical slices **after M1** with agreed schema/registry ownership; M4/M5 depend on adequate reference fixtures, independent scientific review, resource and owner priority. Raw FIDs, 2D NMR, solid-state NMR, 2D scattering/GIWAXS, crystallinity, phase identification, automated assignments and advanced chemical inference require distinct proposals. No actual methods are implemented by M0.

## Existing stack: integration proposal, not action authorization

Observed GitHub open-PR metadata on 2026-11-29; full SHA pins recorded in [PR_GRAPH.tsv](PR_GRAPH.tsv). Existing work is still a draft and separate from this design branch. #14 Claude head advanced to `37d373101b0e3f8bdc44f758bc5582bd8d9866de`; its new browser build succeeded at observation, other two workflows were running. Do not carry over earlier review or green checks automatically to the new head.

- Earlier foundation PR #1, solver #5, kinetics #7/#8 were incorporated in the #9 candidate according to #9's integration record; verify ancestry/tree inclusion and current base before integration, rather than merging each PR to main twice.
- Frozen shared precursor #12 `7eedd7e20225b11a0131b360feeae5bb0327808e` follows #9 → #10 → #11 → #12.
- Codex chain: #12 → #13 → #15 → #16 → #17 → #18 → #19 → #20 → #21 → #23. #14 is a separate Claude branch off #12, not part of the Codex stack. #22 is planning issue.
- Proposed integration candidate (after explicit approval): start *new* integration branch from the approved exact #12 SHA, integrate the Codex chain with final reviewed heads sequentially (or fast-forward when parent relation is exact), then integrate independently reviewed Claude #14. If #14 and Codex touch identical routes, serializers, specimen analysis, publication panel selection or migrations, resolve by shared contract and both agents review. Re-evaluate if base/head advances; never auto-rebase/force-push other agent's work. Do not merge the entire old draft PR series into main one-by-one.
- Keep a frozen integration manifest (heads, trees, conflict decisions, reviewer and test results). Test the combined tree itself; individual PR success is insufficient. M0 design docs may sit separately and need not be included in any runtime candidate. Before adapting architecture, verify full prior feature parity and absence of loss of old snapshots.
- #23 pinned head `3af2376c4bf30b0c9a2fff9d9bff52530ea43bf1` project checks and Windows candidate succeeded; browser-build workflow [46241909833](https://github.com/khoabui0311-dev/K-Vitrimer-Analysis/actions/runs/46241909833) failed before compilation: npm registry returned 404 for rollup-4.69.0.tgz. Local cached Rollup is 4.68.9. No tracked npm lockfile was observed. Local build success does not clear this remote gate. Investigate reproducible dependency resolution/lockfile against a clean install and supported platforms, with separate narrowly scoped review; don't suppress checks or change workflow in M0. A newer #14 browser result does not cure #23.
- Gate 1: check exact head ancestry and independent review for each remaining change, especially #19 network-mode fix in #23, #20 actuation, #21 workbook and #23 stability. Preserve old scientific method definitions and reference fixtures. Do not claim cross-review complete until comments/review for exact SHA.
- Gate 2: successful clean Python project checks and all supported OS/Python matrix jobs, clean dependency install plus TypeScript/production web build, combined UI smoke, synthetic/golden numerical regressions, import corruption/exclusion scenarios, source-pinning and backup/restore parity (including legacy snapshots), Windows candidate. Record commands and outcomes. Test against explicitly selected user reference data only with separate permission to handle it; never commit private files.
- Gate 3: owner reviews actual candidate, unresolved scientific limitations, and test/review evidence. Only then seek separate approval for production/main merge, release/installer or migration. If checks fail, remain draft.

## Decisions requested of Claude

1. Inspect both views (offline) and choose default or propose a concrete alternative; assess data status wording, measured vs derived distinction, specimen scope, source revision and missing states. Review design, not runtime code.
2. Independently inspect latest #14 vs Codex chain and flag actual shared routes/schemas/UI files that could conflict, plus proposed merge order or alternative. Confirm latest exact head and test evidence.
3. Critique registry/quantity definitions and scientific acceptance boundaries, especially TGA bracketed crossing/normalization, FTIR baseline/internal references, XRD quantity definitions and processed-NMR eligibility. Identify missing tests.
4. Review reproducible install issue and suggest minimal fix; no workflow edits, merges, releases, or M1 implementation yet. Record contested points and proposed decisions on #22 and #6.

## Owner review after Claude feedback

Approve default A, default B, or A + B (recommend A default, B optional). Separately approve launch of M1 and/or integration-candidate work in the proposed boundary. M0 approval already recorded: no need to approve it again.
