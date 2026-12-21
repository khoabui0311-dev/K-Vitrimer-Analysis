# CL-63: specimen-scoped stress relaxation (CL-51 G6, WG-3), for independent review

Status: **implementation candidate by Claude, not self-approved.** The branch is `claude/cl-63-specimen-relaxation`, based on CL-62B `163a032`. Nothing is merged. Aggregation stays disabled.

## Design (additive schema, owner-authorised for development and synthetic testing)

- **New table `v2_relaxation_specimen_links`.** It holds append-only link revisions **per curve**: the specimen (or NULL for an explicit unassignment), revision, parent, `multi_curve_confirmed`, a note and a timestamp.
  - It is created on the **first link**, so libraries without links gain no table.
  - Triggers refuse UPDATE and DELETE, refuse non-sequential revisions, and refuse a specimen from a different sample than the curve's experiment. The last rule is checked in code as well.
- **Explicit only.** The server never proposes a specimen, and nothing is derived from file names, curve ids or temperatures. Legacy curves stay "Unassigned (sample-level relaxation)" until a user links them.
- **Several curves on one specimen require confirmation.** If a link would leave a specimen with more than one relaxation curve, counting curves from any run, `confirm_multiple_curves` must be true. The confirmation is stored on each row.
- **Stale screens are refused.** Every request carries `expected_revisions` for each curve; a stale revision gives 409, and so does a link that already exists.
- **Read-only context.** Linking never touches curves, processing revisions, fits, kinetics or raw blobs. Links only provide context.

## API (`/api/v2`)

| Method | Path | Purpose |
|---|---|---|
| GET/POST | `/experiments/{id}/specimen-links` | Per-curve current link and history, plus the sample's specimens. POST appends revisions. |
| GET | `/specimens/{id}/relaxation` | The specimen's currently linked curves (any run), with their fit run ids. `aggregation: disabled_pending_owner_criteria`. |
| GET | `/curves/{id}/context` | Specimen, sample, batch and material of a curve, for display. |
| GET | `/api/analyses/{run_id}` | Adds `specimen_context` (WG-3). It is null when unassigned. |

## UI (existing workflow, compact)

- **Relaxation source** (Prepare relaxation curves and Relaxation fitting):
  - a context line: Specimen · Sample · Batch;
  - a folded "Link curves to a specimen" panel. No specimen is preselected, and only the open curve is ticked. A confirmation checkbox appears when a specimen would hold more than one curve. It also offers an "Unassigned" option and the link history.
- **Sample Profile:** the selected specimen shows "Stress relaxation (n)" beside its other measurements.

## CL-51 acceptance

The G6 and WG-3 strict-xfail markers were removed; their assertions are unchanged. The WG-3 assertion only checks that the run response has a specimen key. `tests/test_cl63_specimen_relaxation.py` adds the stronger check: a linked run resolves to its own specimen, and two specimens at the same temperature stay distinct.

## Evidence

- **`tests/test_cl63_specimen_relaxation.py`: 21 passed.** It covers:
  - legacy curves unassigned, and reads that create no table;
  - no inference from the file name or temperature;
  - context for specimen, sample, batch and material;
  - cross-sample refusal in code and in the DB trigger;
  - confirmation for several curves within one run and across runs;
  - 8 malformed requests refused with nothing saved;
  - curves from another run and unknown specimens refused;
  - reassignment and unassignment as audited revisions with stale 409s;
  - curves, fits, Arrhenius Ea, raw file and every pre-existing table identical before and after linking;
  - independent specimens distinguishable and overlaid as separate series, not pooled;
  - several samples of one batch keeping their own specimens;
  - append-only, sequential and same-sample triggers;
  - reopen and backup → verify → restore identical.
- **Focused set (41 files):** relaxation, kinetics, comparison, fit reliability, advanced relaxation, import, backup/restore, persistence, and CL-50/51/52/54/57/58/61/62A/62B. Result: **497 passed, 4 xfailed**. The xfails are G3, G5 ×2 and WG-2, deferred by the owner.
- **Browser:**
  - `cl63_specimen_relaxation_browser` (new): PASS. The run file is deliberately named after another specimen, and nothing is preselected.
  - `studio_shell_browser`, `cl59_material_batch_explorer_browser`, `cx69_rheology_tensile_browser` and `cl62b_provenance_browser`: PASS.
- **Screenshots:** `link-two-curves-confirmation-1366x768.png` and `specimen-relaxation-in-sample-profile-1366x768.png`.

## Limitations

- Import is still sample-scoped. Linking happens after import, and import does not ask for a specimen.
- Advanced relaxation, the Material Matrix and figures do not yet show specimen context. They read runs unchanged.
- A curve links to one specimen at a time. Pooled specimens are not modelled.
- Aggregation across specimens or batches is not implemented (D-3, D-8).
