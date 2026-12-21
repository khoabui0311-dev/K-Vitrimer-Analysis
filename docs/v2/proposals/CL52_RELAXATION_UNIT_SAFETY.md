# CL-52 — Relaxation unit safety and VFT boundary disclosure (handover for independent review)

Status: **implementation candidate by Claude, not self-approved.** Written while Codex was usage-limited, at the owner's direction. Branch `claude/cl-52-relaxation-unit-safety`, based on the CX-68 candidate `6eb42d4`. It includes the CL-51 test/docs commits (cherry-picked) so the CL-51 strict-xfails F1–F3 can be flipped in the same branch.

## Ownership

- CX-69 (the CL-50 rheology/tensile fixes) is Codex-owned and had not started. **None of its files are touched**: `sample_api.py` forms, `rheology_*`, `tensile_*` and `SampleProfile.tsx` are all unchanged.
- No UI, CI, schema or installer change.

## Changes

| Finding (CL-51) | File | Change | Numbers changed? |
|---|---|---|---|
| **X-P1-1** (P1): relaxation Time/Modulus without a declared unit is silently read as s/MPa | `can_relax/io/parser.py` | `_record` adds `Assumed_Units`, e.g. `{"Time": "s", "Modulus": "MPa"}`, when neither the header nor every value declares a unit. Parsing is unchanged. | No |
| | `vitrifit2/import_adapter.py` | `_curve_quality` adds `assumed_units` and a warning naming each assumed unit. Through the existing path this sets `needs_review`, so the UI's existing acknowledgement checkbox and the server's `review_warnings_acknowledged` gate (guided import) require explicit acknowledgement. The warning and the assumption are persisted in the experiment audit (`curve_quality`, `import_warnings`). | No |
| **X-P2-1** (P2): `mPa` (millipascal) lower-cased to MPa, a 1e9 error | `can_relax/io/parser.py` | Exactly `mPa` in a header (bracket, square bracket or `_suffix`) or in a value is refused, with the message "if the data are megapascal, write 'MPa'". `MPa`, `mpa`, `MPA`, `Pa`, `kPa` and `KPa` keep their existing meaning. | Refusal only |
| **X-P2-2** (P2): a VFT T0 on its bound carries no flag | `can_relax/core/kinetics.py` | `fit_vft` adds `T0_at_bound` (`"lower"`, `"upper"` or `None`, with 1e-3 K tolerance) and a `Warning` when T0 is on a bound. Parameters, R² and the fit procedure are unchanged. | No |
| | `vitrifit2/comparison.py` | VFT entries add `t0_at_bound`. The boundary warning joins the existing "< 5 temperatures" warning with `; `. | No |
| | `vitrifit2/publication_export.py` | The VFT legend caption appends "(T0 at fit bound)". | No |

## Compatibility with saved records

- Existing experiments are read verbatim. Their stored `import_warnings` are **not** recomputed, so a file imported before CL-52 shows no assumed-unit warning until it is re-imported. This is deliberate: no silent reinterpretation of historical records.
- Saved comparisons are stored results and are not recomputed. Only new comparison calculations carry `t0_at_bound`.
- The legacy Streamlit path ignores the new `Assumed_Units` key, so its behaviour is unchanged.

## Behaviour change to accept explicitly (owner decision D-2)

Files with headers like `Time,Modulus` now need **acknowledgement** before a guided import. Files that declare units are unaffected. If the owner prefers a non-blocking notice, the change is to exclude the assumed-unit warning from `needs_review` in `import_adapter.py`. The tests mark the intended choice: `test_undeclared_units_are_disclosed_and_require_review`.

## Tests

- New: `tests/test_cl52_relaxation_units_vft.py`, **25 passed**. It covers:
  - the disclosure for the triplet and pair layouts;
  - declared header units (bracket, square bracket, suffix) and inline value units carrying no assumption;
  - values that are byte-identical with and without the disclosure;
  - guided import refused without acknowledgement, and the assumption persisted;
  - `mPa` refused in 5 spellings and positions, while existing spellings keep their factors;
  - the VFT lower bound flagged with parameters unchanged, and an interior VFT not flagged;
  - an HTTP kinetics comparison reporting `t0_at_bound`.
- CL-51 `test_cl51_cross_module.py`: the F1, F2 and F3 strict-xfail markers are removed and the tests pass. No assertion was edited.
- CL-51 overall: 37 passed, 11 xfailed. The remaining xfails are G1–G6 and WG-1..3, all unrelated.
- Full suite and browser gates: see the DONE comment on issue #6 for exact counts.

## What the reviewer should check

1. That `Assumed_Units` is computed only when the header unit is `None` **and** some value lacks an inline unit. Mixed inline units are still checked against the header by the existing `_quantity`.
2. That the `mPa` regex (`(?<![A-Za-z])mPa(?![A-Za-z])`) cannot match `MPa` or `kPa`. Viscosity units are refused either way: `mPa·s` matches the regex, and `mPas` does not but was already refused as an unknown unit. Only the message differs.
3. That the 1e-3 K bound tolerance is suitable for the `trf` solver used by `curve_fit` with bounds.
4. That no saved record is rewritten. All changes are on new parse or fit paths.
