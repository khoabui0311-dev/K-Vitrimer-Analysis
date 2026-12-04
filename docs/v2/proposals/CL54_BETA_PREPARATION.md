# CL-54 — Beta preparation: Material/Batch/Formulation design, Data Explorer hierarchy, backup/restore, priorities

Status: **proposal and acceptance tests only.** No runtime change, no schema change, no migration. Prepared by Claude while Codex was usage-limited. Branch `claude/cl-54-beta-preparation`, based on the CX-69 candidate `ab483f2`.

No earlier CL-54 work existed: no branch, commit or ledger entry. This document starts it. Everything that adds tables waits for **owner decision D-1**.

## 1. Material / Batch / Formulation (CL-51 G1, G2, G3) — implementation design for approval

**CL-57 status (owner-authorised for development and synthetic testing):** materials, batches and sample-batch links are implemented in `vitrifit2/material_batches.py` with tests in `tests/test_cl57_material_batches.py`. Differences from the sketch below:
- Batch notes are a column named `notes`, not `operator_note`.
- Links carry an explicit `revision` that is UNIQUE per sample, and a note.
- Materials and batches are immutable after creation; there is no UPDATE.
- Names are unique per parent: material name per project, batch label per material.
- A database trigger also refuses cross-project links.

**CL-58 status:** formulations are implemented in `vitrifit2/formulations.py` with tests in `tests/test_cl58_formulations.py`. Changes from the sketch:
- Each revision carries an explicit `revision`, UNIQUE per batch and kind.
- `parent_id` must be the current head of the same batch and kind. A stale head gives 409, and another kind or batch gives 422. A trigger enforces this in the database too.
- Roles come from a closed list: monomer, crosslinker, hardener, catalyst, initiator, solvent, filler, additive, other.
- `basis` is required for `eq`, `wt%`, `mol%` and `phr`, and refused for absolute units.
- Percentages may not exceed 100, individually or summed on the same basis.

`v2_note_revisions` is **not** implemented.

### 1.1 Principles
1. **Additive only.**
   - New tables are created with `CREATE TABLE IF NOT EXISTS`.
   - Nothing existing is altered, renamed, re-keyed or back-filled automatically.
2. **Existing samples are not reinterpreted.**
   - A sample stays a sample.
   - It is *linked* to a batch only by an explicit user action, and the link is itself an append-only record.
   - Unlinked samples show as "Unassigned (legacy sample)".
3. **Append-only scientific records.**
   - Formulations and links are never updated in place.
   - A correction is a new row with `parent_id`.
   - DB triggers refuse UPDATE/DELETE, as for `v2_thermal_workspace_analyses` (this also answers G4 for the new tables).
4. **Units are explicit** in every formulation component, with no defaults.
5. **Backups need no change.** The DB snapshot carries the new tables. No new raw blobs.

### 1.2 Proposed tables (DDL sketch; not applied)
```sql
CREATE TABLE IF NOT EXISTS v2_materials (            -- a chemical system, e.g. "System A"
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
  name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v2_batches (              -- one synthesis of a material
  id TEXT PRIMARY KEY, material_id TEXT NOT NULL REFERENCES v2_materials(id),
  label TEXT NOT NULL, synthesis_date TEXT, operator_note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v2_formulations (         -- append-only; kind theoretical | actual
  id TEXT PRIMARY KEY, batch_id TEXT NOT NULL REFERENCES v2_batches(id),
  kind TEXT NOT NULL CHECK (kind IN ('theoretical','actual')),
  components_json TEXT NOT NULL,                     -- [{name, role, amount, unit, basis}] unit required
  parent_id TEXT REFERENCES v2_formulations(id), note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v2_sample_batch_links (   -- append-only; newest row is current
  id TEXT PRIMARY KEY, sample_id TEXT NOT NULL REFERENCES samples(id),
  batch_id TEXT REFERENCES v2_batches(id),           -- NULL = explicitly unlinked
  parent_id TEXT REFERENCES v2_sample_batch_links(id), created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v2_note_revisions (       -- G3: sample notes history, appended on every save
  id TEXT PRIMARY KEY, sample_id TEXT NOT NULL REFERENCES samples(id),
  text TEXT NOT NULL, revision INTEGER NOT NULL, created_at TEXT NOT NULL);
-- plus BEFORE UPDATE / BEFORE DELETE triggers raising ABORT on v2_formulations,
-- v2_sample_batch_links and v2_note_revisions
```
Formulation component units are restricted to a closed list: `g`, `mg`, `mol`, `mmol`, `eq`, `wt%`, `mol%`, `phr`. `basis` is required for `eq` and percentages, e.g. "eq relative to epoxide".

### 1.3 API sketch
- `POST /api/v2/projects/{pid}/materials`, `POST /api/v2/materials/{mid}/batches`
- `POST /api/v2/batches/{bid}/formulations`: a new row. A correction passes `parent_id`.
- `POST /api/v2/samples/{sid}/batch-link {batch_id|null}`: a new link row. `GET` returns the current link and its history.
- `GET /api/v2/projects/{pid}/hierarchy`: the read model for the Data Explorer (§2).

### 1.4 Acceptance criteria for the implementation (CX-71)
1. CL-51 G1 and G2 strict-xfails flip. G3 flips through `v2_note_revisions`. No CL-51 assertion is edited.
2. After migration, every pre-existing row reads byte-identical: projects, samples, specimens, measurements, files, analyses. Backup verify still reports `verified`, and the old backup format v2 remains accepted.
3. A legacy library with no materials opens with every sample under "Unassigned (legacy sample)". Nothing is moved automatically.
4. Formulation edits create new rows. Triggers refuse UPDATE and DELETE. Units are required, and a missing unit gives 422.
5. Batch comparison (DMA CX-68, material matrix) uses batch ids only after an explicit link. The current "cross_batch_requires_material" block remains until material equivalence is declared.
6. No replicate aggregation is introduced (CL-48 D-3 stays open).

## 2. Data Explorer hierarchy (CL-51 U-1) — improved proposal

**Implemented today:** Project and Sample dropdowns. Specimens and measurements appear only inside the Sample Profile.

**Proposal A (no schema; can ship before D-1):** a read-only tree built from existing endpoints (`/api/projects`, `/api/projects/{id}/samples`, `/api/v2/samples/{id}/profile`).
- **Shape:** Project ▸ Sample ▸ Specimen ▸ Measurement, plus a per-sample "Sample-level relaxation (legacy)" node.
- **Counts:** each node shows a measurement count and technique chips. A technique that was never measured is *absent* rather than shown as 0 (CL-51 H4).
- **Accessibility:** the WAI-ARIA tree pattern: `role=tree/treeitem/group`, ↑↓ to move, → and ← to expand or collapse, Enter to open, Home/End, and typeahead. Focus is visible (CL-51 keyboard audit: 29/29 today).
- **Loading:** lazy, so profiles load on expand. Up to 200 nodes are rendered at once, with a filter box (name contains) above the tree.
- **Selection:** the selected node drives the existing pages. A Measurement opens its workspace, and with CL-53 the newest saved result is shown.
- **Layout:** the sidebar stays 248 px at 1366×768. Long names are truncated with a full-name tooltip. The sidebar background spans the full height (CL-51 U-5).

**Proposal B (after D-1):** Project ▸ Material ▸ Batch ▸ Sample/Specimen ▸ Measurement, with an "Unassigned (legacy sample)" group. It uses `GET /hierarchy` (§1.3).

**Acceptance (UI):**
- every level is reachable by keyboard alone;
- the tree never shows a level the data do not have;
- no horizontal overflow at 1366×768 @150 %;
- opening a measurement from the tree matches opening it from the Sample Profile (same record and same provenance).

## 3. Backup and restore — tests and restore design

`tests/test_cl54_backup_restore.py`: 12 passed and 4 strict-xfail at `ab483f2`. **CL-55 implements restore** (`vitrifit2/backup_restore.py`, `POST /api/v2/backup/restore`): R1–R3 now pass unchanged, plus R4 (byte-identical copy). 17 passed.

| ID | Guard | Status |
|---|---|---|
| B1 | Every DB column whose name contains `sha256`, in any table, is covered by the backup. This future-proofs the backup for persisted TGA/FTIR in CX-71. | pass |
| B2 | The backup verifies, and verification writes nothing to the library. | pass |
| B3 | Verify refuses a tampered blob, a missing blob, a `../` path entry, an extra entry, a declared but unreferenced hash, a corrupt DB, a missing manifest, or an unknown format. The API gives 422 for each. | pass (8 cases) |
| B4 | Export refuses a library whose original file is corrupt, so no backup is produced. | pass |
| B5 | The DB snapshot opens read-only, with identical counts in all core tables. | pass |
| R1 | **Proposed:** `POST /api/v2/backup/restore` (`file`, `target_dir`) creates a new library that verifies and has identical original-file hashes. | pass (CL-55) |
| R2 | Restore refuses the current library or any non-empty directory (409), and nothing changes. | pass (CL-55) |
| R3 | A damaged archive is verified first and refused (422), and the target directory is never created. | pass (CL-55) |

**Restore design:**
1. Verify with the existing `verify_backup_bytes`.
2. Create `target_dir`, which must not exist or must be empty and must not be the current library.
3. Write the files to a temporary sibling, check each SHA, then rename atomically.
4. Report the new path. Switching the app to it is an explicit user action on restart.

It never overwrites, and it never merges into an existing library. The manual round trip is already covered by CL-51 w12.

## 4. Remaining CL-51 findings — status and priority (after CL-52, CL-53, CX-69 candidates)

| CL-51 | Status | Next |
|---|---|---|
| CL-50 P1-1..4, P2-1..4, P3-1..3 | **fixed in the CX-69 candidate `ab483f2`** (49/49) | Codex review |
| X-P1-1, X-P2-1, X-P2-2 | **fixed in the CL-52 candidate `10edb6b`** | Codex review, owner D-2 |
| U-2, U-3 | **fixed in the CL-53 candidate `d3558a8`** | Codex review |
| G4 DB triggers on files/analyses | open: needs schema approval (triggers only) | CX-70 after D-1 |
| U-1 hierarchy tree | Proposal A ready (no schema) | **CX-70, highest UX priority** |
| G1, G2, G3 | design §1 | CX-71 after D-1 |
| G5 TGA/FTIR persistence, G6/WG-3 specimen-scoped relaxation | open | CX-71; B1 guards their backups |
| WG-1 restore | contract R1–R3 + design §3 | CX-71 |
| WG-2 rheology/tensile parent links | open, P3 | CX-71 |
| U-5..U-9, CX-68 P3-1..7, CL-53 axis-panel P3 | open P3 | CX-72 polish |

**No P0 or P1 remains open in code** once the CL-52 and CX-69 candidates are accepted. Beta readiness then depends on: Codex review of CL-52, CL-53 and CX-69; owner decisions D-1, D-2, D-3 and the CX-69 GPa/R1/R3 questions; and the CL-51 §8 lab UAT.
