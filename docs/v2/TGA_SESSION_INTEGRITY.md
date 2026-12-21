# Portable TGA session integrity (CX-63)

This is a stateless file interchange contract, not a database migration. Numerical
algorithms, raw bytes and scientific unit/selection rules are unchanged. Session
operations do not save anything to a project. UI session controls remain separate work.

## Version 2

`POST /api/tga/session/export` accepts the same original file, explicit settings and
preview-bound selection as live analysis. It computes a fresh valid analysis and emits
`schema: "vitrifit-tga-session-v2"`, original bytes in canonical base64, their SHA-256,
the normalized settings/selection, definition/version, and two required digests:

- `input_sha256`: canonical object containing **schema, raw_sha256, settings,
  selection, definition_id, algorithm_version**, under domain
  `vitrifit-tga-session-v2:input`. Settings and selection are the validated model dumps
  (including defaults), so omitted optional defaults and explicit defaults mean the same
  thing. Explicit string parameters retain their exact representation.
- `result_sha256`: the complete exact `result` object returned by live analysis, under
  domain `vitrifit-tga-session-v2:result`. Rational values retain their fraction strings;
  selected rows, policies, units, warnings and version fields in that object are covered.
  Display-only `plot` and `plot_warnings` are excluded.

For either digest: serialize JSON with sorted object keys, compact `,`/`:` separators,
ASCII Unicode escapes (`ensure_ascii=True`), and no NaN/Infinity; encode as ASCII; hash
`ASCII(domain) + NUL byte + serialized bytes` with SHA-256. Arrays retain order.
File whitespace/key ordering does not affect the digest. Original source bytes are
never normalized (including BOM, CRLF and unmapped columns).

`POST /api/tga/session/restore` validates the strict schema, source bytes/digest and
canonical input digest, reparses the original source, reruns the recorded analysis,
checks definition/version, then compares the recomputed exact-result digest. Only a
matching v2 file returns the normal live-analysis response. Changed inputs/results or
missing/malformed digests are refused with HTTP 422; no fallback to unchecked replay.
An extra stored `result` object is also refused, never trusted.

These are unsigned integrity checks, **not authentication**. Someone deliberately
editing the contents and recomputing all applicable digests can create a new consistent
bundle. The checks detect accidental changes and computational drift, including drift
without an algorithm-version bump and exact differences smaller than plot precision.

## Older version 1 files

The strict v1 source/recipe remains readable. Ordinary restore returns HTTP 422 with
`detail.code: "legacy_session_requires_reanalysis"` and an explicit explanation:
the file has no exact-result digest, so its original result cannot be verified.

For deliberate recovery, send the original v1 file to
`POST /api/tga/session/reanalyze-legacy` with multipart form field
`confirmation=reanalyze-with-current-algorithm`.
No confirmation, another value, malformed source/settings or invalid windows are refused.
This endpoint accepts **only v1**; it cannot bypass failed v2 integrity checks.

It verifies original raw SHA/base64 and the source token, then computes using today's
algorithms and all current scientific refusal rules. A successful response contains:

- `replay_verified: false` and a visible-use warning that the old result cannot be verified;
- `previous_definition_id` and `previous_algorithm_version` from the old recipe;
- `analysis`: the newly computed analysis;
- `session`: a new v2 bundle binding that new result, with identical original bytes.

The new bundle can subsequently be verified normally. This does not retroactively
verify the historical result. No old file is overwritten. To revise an invalid v2
recipe, review its original source/settings and use the ordinary preview/analyze/export
workflow to create a new analysis; do not strip digests to relabel it as restored.

## Acceptance evidence

`tests/test_v2_tga_session.py` exercises all four methods and both onset policies,
valid changed selections, changed settings with a fresh source token, exact numeric
drift, display-only changes, malformed digests and explicit legacy recovery/refusal.
The packaged portable/installed API smoke in `desktop_v2/smoke.py` also exercises v2
export/restore, changed-policy/result-digest refusal and confirmed v1 recovery.
