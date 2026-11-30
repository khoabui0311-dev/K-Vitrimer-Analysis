# TGA exact results: strict API serialization plan (CL-18B)

PROPOSAL only. Nothing here is wired into the API, schema, UI or M1.
Answers QA-CL18 (issue #6, comment 7273976363): "add strict API serialization plan for Fraction outputs (don't silently quantize)".

## Problem
`tga_onset_core` and `tga_maxdtg_onset` return exact `fractions.Fraction` values
(onset temperature, DTG, baseline OLS fit, residual sum of squares, spacings).
JSON has no rational type, and a JSON number is read as an IEEE-754 double by most
clients, which would silently round e.g. `75700/213`.

## Plan
1. **Canonical wire form = exact text.** Every Fraction is emitted as the string
   `"num/den"` (or `"num"` when the denominator is 1), exactly what
   `vitrifit2.tga_onset_core.to_jsonable` produces today (`str(Fraction)`).
   It is lossless: `Fraction(text)` recovers the identical value. Strict JSON
   (`allow_nan=False`) holds; no float appears anywhere in a result.
2. **Display values are separate, labelled, and never fed back.** If a UI wants a
   decimal, the API adds a sibling object, e.g.
   `{"exact": "75700/213", "display": {"decimals": 3, "text": "355.399", "rounding": "half_even", "lossy": true}}`.
   `display` is derived from `exact`, always flagged `lossy: true`, and is
   ignored on input. Rounding mode and digit count are declared, never implied.
3. **No quantization before storage.** A stored record keeps the exact text; the
   inputs (decimal text of each observation) are stored verbatim next to it, so the
   result is reproducible by re-running the pinned `algorithm_version`.
4. **Size bound.** Numerator/denominator are bounded by the input bounds already
   enforced (decimal exponent, text length, row count); a serializer should still
   refuse a numerator or denominator with more than a documented number of digits
   rather than truncate (proposed: 4 000 digits; owner/Codex to confirm).
5. **Digest.** If a result is hashed, hash the canonical JSON of the exact-text form
   (sorted keys, no whitespace), never the display form.
6. **Refusals** stay structured dicts (`valid: false`, `code`, `reason`); they carry
   no numeric result, and `onset_candidate_c` (outside-bounds refusals) uses the same
   exact-text form.

## Not decided here
Digit limit in item 4, display precision defaults, and whether M1 stores the
display object at all. No scientific definition changes.
