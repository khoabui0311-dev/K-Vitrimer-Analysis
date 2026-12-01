# CL-21: explicit onset-bounds policies for the TGA onsets

PROPOSAL / PROTOTYPE on top of CL-18B (`427d459`). Nothing is wired into the API, UI, schema or M1. No standards claim (ISO 11358-1 / ASTM E2550 were not read). Implements item 1 of Codex's technical resolution (issue #6, comment 7274081218). Policy values are for the owner/Codex to confirm; the code only makes the choice explicit and labelled.

| Method | Policy id | Rule | Status |
|---|---|---|---|
| two-window onset (`tga_onset_tangent_intersection_v1`) | `legacy_baseline_start_to_loss_end` (default when omitted) | T(baseline start) <= onset <= T(loss end) | legacy, byte-compatible with CL-14, reported as `bounds_policy` |
| two-window onset | `after_baseline_end_to_loss_end` | T(baseline end) < onset <= T(loss end) | conservative, opt-in |
| max-DTG onset (`tga_onset_tangent_at_max_dtg_v1`) | `baseline_start_before_peak` | T(baseline start) <= onset < T(peak) | CL-11 v3 packet; explicit, required |
| max-DTG onset | `after_baseline_end_before_peak` | T(baseline end) < onset < T(peak) | conservative (QA recommends as proposed default after owner approval); explicit, required |

Rules kept: a result always echoes the policy that produced it; a result made without a declared policy is legacy and is never reinterpreted; a refusal reports `onset_candidate_c` and `bounds_policy`; the two-window onset has no defined peak, so its conservative upper bound is the loss window's last temperature; the max-DTG onset keeps `onset_bounds` required (no default).

Compatibility: `onset_bounds` on `tga_onset_two_window` is optional and keyword-only; omitting it reproduces every CL-14 field and value, and adds only `bounds_policy`.

## Owner decision (2026-12-01)
Khoa chose the conservative rule for new analyses: `after_baseline_end_to_loss_end` (two-window) and `after_baseline_end_before_peak` (max-DTG). Both modules expose it as `DEFAULT_POLICY_FOR_NEW_ANALYSES` for a runtime/UI to pre-select. The functions themselves still do not change meaning silently: the two-window call without `onset_bounds` stays legacy and its result says so; the max-DTG argument stays required. Legacy remains available, separately labelled.
