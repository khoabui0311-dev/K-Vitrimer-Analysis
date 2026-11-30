# CX-51 — Backup and publication recovery acceptance

Scope: test-only checkpoint atop exact Preview 50 runtime
`449a4003c6fe77421ec942848625194319b99344`. Adapted and expanded the
reviewed CX-07 restore regression (`613041e28ab5796b69b9eacb92884f9e8ea3fffa`).
All acquisitions are synthetic; no production workspace is opened or
altered. No new installer, scientific algorithms or database migrations.

Reproduce with:

    python -m pytest -q tests/test_v2_integrated_restore.py

The regression builds a mixed library, exports the ZIP through the local
API, verifies it read-only, and recovers into a new temporary directory.

- Legacy DSC and guided DSC definitions can reference identical original
  bytes without losing their respective analysis definitions.
- Explicit Windows-1252 DMA bytes, modulus unit conversion, child window
  lineage and physical source rows survive recovery; native DSC workbook
  sheet identity, physical rows and the exact synthetic midpoint survive.
  Recompute saved guided analyses and compare the stored records.
- Multi-sheet actuation order, stability results, notes, exact raw
  uploads, curve revisions, fitting records, comparison, style preset
  and data-free layout template survive.
- The saved two-panel legacy DSC/relaxation figure retains its pinned
  source IDs and stale-fit indication. Compare its original and restored
  PNG pixels both directly and through the saved-figure export API.
  This is same-runtime frozen-export equivalence, not proof of v1 visual
  parity or cross-platform font/render equivalence.
- Verify five unique original blobs (shared upload deduplicated),
  database foreign keys and a newly exported recovery backup. Reject a
  tampered ZIP before extraction; detect corrupted restored blobs on
  dependent reads/render/export; preserve unrelated records and the
  untouched original workspace.

## Known product boundaries at CX-51

CX-52 extends the integrated recovery test to cover tagged guided windows; see
[CX-52 guided thermal publication](CX52_GUIDED_PUBLICATION.md).

- Library ZIP verification does not perform restore; [local recovery
  instructions](LOCAL_START.md#data-safety) require a new, empty directory.
- Figure Studio's existing material-source adapter lists legacy analyses
  only. Guided DMA/DSC analysis IDs are deliberately **not** interpreted
  as legacy IDs. Supporting their explicitly pinned windows is a
  separate runtime change requiring scientific and UI acceptance.
- FTIR's portable session contains pinned raw bytes and settings, not
  previous result/selection state. TGA provides stateless result export.
  Neither is currently a saved library analysis; back them up separately.
- Synthetic recovery checks do not replace authentic instrument-file
  validation, Windows installer verification or v1 publication parity.
