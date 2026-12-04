# CL-62B: scientific data integrity and provenance (for independent review)

Status: **implementation candidate by Claude, not self-approved.** The branch is `claude/cl-62b-integrity-provenance`, based on CL-62A `7559acf`. Nothing is merged into main or the beta branch. Aggregation stays disabled.

## Scope

| Item | What was done | Files |
|---|---|---|
| **G4** (CL-51, P2) | Additive SQLite triggers refuse UPDATE and DELETE on `v2_measurement_files` and `v2_measurement_analyses`, using the same pattern as the thermal workspace. No table, column or row changes. The existing ensure-schema functions install the triggers, so an older library gains them on first use. | `vitrifit2/record_immutability.py`, `sample_profile.py`, `rheology_workflow.py` |
| **D-2** | Assumed relaxation units need acknowledgement on **every** import path. Before this change, only guided imports (with `request_id`) checked it. A refusal names each curve's assumptions and stores nothing. Each import record now persists `unit_assumptions`: `assumed_units` per curve, `acknowledgement_required`, `acknowledged` and `acknowledged_at`. The import panel names the assumed units beside the checkbox, and the checkbox text says it confirms them. | `vitrifit2/import_adapter.py`, `web/src/RelaxationImport.tsx` |
| **D-5** | API responses for relaxation experiments and for rheology, tensile and thermal analyses carry a derived `provenance` object: `units_status`, `units_verified` and `notices`. It is never stored. Saved records are not recalculated, changed or blocked. A notice appears beside the saved result in Sample Profile and in the curve editor. | `vitrifit2/record_provenance.py`, `api.py`, `sample_api.py`, `web/src/ProvenanceNotice.tsx`, `SampleProfile.tsx`, `App.tsx` |

## D-5: recorded markers only (nothing is inferred)

| Record | Recorded marker | Notice |
|---|---|---|
| Relaxation import | `unit_assumptions` (CL-62B) | Shown only when assumed units were not acknowledged |
| | `curve_quality[*].assumed_units` without `unit_assumptions` (CL-52 era) | "acknowledged together with the other import warnings", or "assumed without acknowledgement" |
| | `curve_quality` without `assumed_units` (pre-CL-52) | "did not check whether the file declared its units" |
| | no import audit at all | **no notice**, `units_status: not_recorded`, `units_verified: null` |
| Rheology analysis | no `declared_header_units` (pre-CX-69) | "did not require an explicit unit choice", with the recorded units |
| Tensile analysis | no `unit_sources` (pre-CX-69) | "read force as N and displacement as mm without an explicit unit choice" |
| DMA analysis | `modulus_unit` empty | "No modulus unit is recorded for this saved result." This makes no claim about the version. |
| Anything else | — | no notice |

`units_verified` is `true` only when units were declared or explicitly confirmed. The future D-3 eligibility rule should accept only `true`. That rule is not implemented here.

## Behaviour changes and adapted fixtures (assertions unchanged)

- **G4:** three test fixtures used a raw SQL UPDATE to make a legacy-shaped or tampered analysis row:
  - `test_cl50_rheology_tensile_safety.py`: b11 and `_force_legacy_shape`;
  - `test_v2_network_density.py`: the tamper test.
  
  They now step outside the app explicitly through `tests/out_of_band.py`, which drops the triggers for the edit and reinstalls them. This is how an older library or an external tool would hold such rows. No product code updates or deletes these rows, so **no intentional operation conflicts**.
- **D-2:** two fixtures imported files that declare no unit through the plain path without acknowledging: `test_v2_api.py` and `test_v2_import_adapter.py`. Each now passes `review_warnings_acknowledged`, the same way CX-69 handled explicit units. The CL-51 G4 strict-xfail marker was removed; the assertion is unchanged.

## Evidence

- `tests/test_cl62b_integrity_provenance.py` (new): **31 passed**. It covers:
  - UPDATE, no-op UPDATE and DELETE refused on both tables, with rows unchanged;
  - revisions still added as new rows;
  - an older library without triggers gains them on first use with an identical data dump;
  - backup to restore with the triggers in place and identical rows;
  - D-2 refusal on the plain and guided paths with nothing stored;
  - the acknowledgement persisting through reopen and restore;
  - declared files needing no acknowledgement, and identical numbers either way;
  - D-5 notices for each recorded shape, no claim when nothing is recorded, and reads that change nothing in the database.
- Focused integrity, migration, import, persistence and backup/restore set (33 files): **478 passed, 6 xfailed**. The xfails are the owner-deferred G3, G5 ×2, G6, WG-2 and WG-3.
- Browser gates:
  - `cl62b_provenance_browser` (new) PASS;
  - `cx69_rheology_tensile_browser`, `studio_shell_browser`, `cl56_backup_restore_browser` and `thermal_workspace_browser` PASS.
- Screenshots: `assumed-units-acknowledgement-1366x768.png` and `earlier-version-notice-1366x768.png`.

## Remaining blockers and limitations

- **D-3 and D-6** (aggregation and rheology comparison rules) are not implemented. Aggregation stays `disabled_pending_owner_criteria`.
- The G4 triggers cover only files and analyses. Parent rows (`v2_measurements`, `v2_specimens`) and the legacy `experiments` and `curves` tables are not trigger-protected. Curves change their active revision by design.
- Thermal **workspace** records and DSC analyses have no recorded unit marker suitable for a notice, so they show none.
- The CL-51 gaps G3, G5, G6, WG-2 and WG-3 remain open, deferred by the owner.
- This needs independent review. It is not self-approved.
