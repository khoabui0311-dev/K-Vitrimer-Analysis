# Beta 1 — owner policy decisions (recorded after CL-61)

Status: **decided by the owner.** Each decision is implemented in its own bounded task. This file records the policy; an item is not implemented until its task is reviewed and merged.

| # | Topic | Decision | Implementation |
|---|---|---|---|
| D-2 | Assumed import units | **Require explicit acknowledgement** of assumed import units. Persist the acknowledgement and the declared assumptions. | **CL-62B — implemented** (branch `claude/cl-62b-integrity-provenance`): acknowledgement required on every import path; `unit_assumptions` persisted |
| D-3 | DMA aggregation | Aggregation is permitted **only** for compatible measurements **within the same batch**. They must match frequency, strain amplitude, deformation mode, scan role, thermal protocol and the other relevant measurement conditions. Metric definitions and the target-temperature tolerance must be explicit. **Missing required conditions block aggregation.** Independent specimens are distinguished from repeated measurements. **Beta 1:** one explicitly selected representative measurement per specimen. Report **n** and **sample SD** where applicable. | pending; aggregation stays **disabled** |
| D-4 | Rheology GPa | **Keep the current restriction** (GPa refused for rheology) for Beta 1. Explicit GPa conversion support is recorded as a **future improvement**. | in force (CX-69, CL-50 A3) |
| D-5 | Earlier-version results | Show a **non-blocking provenance notice**. Saved records are **not** recalculated or invalidated. Results whose units are **unverified are excluded from automatic aggregation**. | **CL-62B — notices implemented** (derived from recorded fields only; `units_verified` exposed for the future D-3 eligibility rule; aggregation still disabled) |
| D-6 | Rheology comparison | **Descriptive overlays** are allowed, with condition differences shown visibly. **Statistical aggregation** requires stronger condition compatibility. | pending (overlay and aggregation rules) |
| D-7 | Material and batch corrections | **Audited metadata revisions** are allowed. Stable IDs, original metadata, links and scientific records are preserved. History is never silently overwritten or deleted. | **CL-62A — implemented** (branch `claude/cl-62a-material-batch-corrections`) |
| D-8 | Cross-batch pooling | **Disabled by default.** Explicit batch-level aggregation may be allowed in future, but only after **formulation and protocol equivalence** is established. Batch-level statistics are preserved, and specimen count is distinguished from independent batch count. | in force (disabled); future |

Numbering: D-2 and D-3 keep their earlier ledger names. D-4 to D-8 are the five further questions raised in CL-61, numbered here for reference.

## Consequences for implementation order

1. D-7 (CL-62A): audited material and batch corrections, with no aggregation change.
2. D-2: an acknowledgement gate and a persisted record of assumed units.
3. D-5: a provenance notice for records from earlier versions. This is also a prerequisite for D-3, because unverified units must be excluded.
4. D-3 and D-6: aggregation eligibility (same batch, full condition match, representative measurement per specimen, n and sample SD). This needs the owner's acceptance criteria before aggregation is enabled.
5. D-8 stays disabled, and D-4 stays as is.
