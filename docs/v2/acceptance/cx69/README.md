# CX-69 — Rheology and tensile scientific safety (Claude takeover; for independent review)

Status: **implementation candidate by Claude, not self-approved.** Codex was usage-limited and the owner authorized the takeover. Branch `claude/cx-69-rheology-tensile-safety`, based on CX-68 `6eb42d4`. No Codex CX-69 work existed: no remote branch, and the ledger records "not started". Codex's local machine state was not accessible and was not touched.

## Resolved CL-50 findings (tests `tests/test_cl50_rheology_tensile_safety.py`, 49/49 pass)

The 14 strict-xfail markers (22 parametrized cases) were removed. **No assertion was edited**: the diff is the marker lines plus one docstring line.

| CL-50 | Fix | Files |
|---|---|---|
| P1-1 frequency unit default Hz | API `frequency_unit` has no default. Missing, empty or unknown values give 422. The UI starts on "Choose unit". | `rheology_workflow.resolve_units`, `sample_api.py`, `SampleProfile.tsx` |
| P1-2 modulus unit default Pa | The same for `modulus_unit` (Pa, kPa, MPa), at the API and in `analyze_rheology_csv`. Import is gated in the UI for every rheology method. | same |
| P1-3 tensile N/mm hard-wired | `force_unit` ∈ {N, kN} and `displacement_unit` ∈ {mm, m}, converted exactly to N/mm. Config records the chosen unit, `unit_sources` and `converted_to`. At the API, a unit must be chosen **or** declared by the header (A4 imports `load_N`/`extension_mm` without fields). An undeclared header with no choice gives 422. The Python function keeps the legacy N/mm only when the header declares nothing contradictory, for internal callers. | `tensile_workflow.py` |
| P1-4 geometry pre-filled 10/2/1 | Geometry starts empty ("Measured value"). Import stays disabled until all three are positive and finite, and the API already requires them. | `SampleProfile.tsx` |
| P2-1 comparison keys caller-only | The method-defining condition is **always** compared: `frequency_hz` for amplitude sweeps and `strain_percent` for frequency sweeps. Caller keys extend this set. Output lists `method_minimum_condition_keys`. | `rheology_history.py` |
| P2-2 strain assumed percent | `strain_unit` ∈ {%, fraction}, with fraction × 100 stored as `strain_percent`. It must be chosen, or declared as % by the header (A6 uses `strain_pct`). The UI requires a choice. | `rheology_workflow.py`, `SampleProfile.tsx` |
| P2-3 frequency-sweep source rows | `results.source_rows` holds physical CSV lines (header = line 1), aligned with the ascending stored arrays, plus `source_rows_convention`. Amplitude `observations.source_rows` is in file order. | `rheology_workflow.py` |
| P2-4 header contradictions | `header_units.declared_unit` implements the CL-50 group-D oracle: case-sensitive, trailing bracket, or longest-first `_suffix`; undeclared means None and nothing is guessed. A declared unit that differs from the choice gives 422 naming the column and both units. Config stores `declared_header_units`. | `header_units.py` |
| P3-1 bool == number | `same_condition`: a boolean never equals a number. Numbers compare by value (1 == 1.0). | `rheology_history.py` |
| P3-2 compression accepted | A tensile import with no positive force gives 422. | `tensile_workflow.py` |
| P3-3 unitless reanalysis → 404 | 422, "records no modulus unit … cannot be reanalysed". It is never defaulted. | `rheology_history.py` |

## Deviations from the CL-50 proposal (forced by CL-50's own regression tests; owner review)

- **Minimum comparison keys (R3):** CL-50 §3.5 proposed adding `temperature_c` and `geometry_id` to the minimum set. Regression test A8 requires that `required_condition_keys=["frequency_hz"]` match two amplitude sweeps at different temperatures. The minimum is therefore the method-defining key only. The UI default key list still includes temperature and geometry.
- **GPa for rheology:** the owner's CX-69 brief lists Pa/kPa/MPa/GPa, but CL-50 A3 requires GPa to be **refused** for rheology. Rheometer shear moduli in GPa are implausible, and A3 guards against a 1e3 slip. A3 is kept unchanged. **Owner decision:** keep GPa refused for rheology (it remains available for DMA)?
- **Legacy strain:** records made before CX-69 have no `strain_unit`. Reanalysis reuses percent, which is the only unit the old importer applied. This reproduces the record and does not reinterpret it.

## Saved-record compatibility (CL-50 group C pass unchanged)

Existing records are read verbatim. Reanalysis uses the stored modulus unit. Network density and publication read old records unchanged. New amplitude records store `frequency_unit: null` instead of a meaningless "Hz". R1 (a notice that a unit was recorded by an earlier version) is **not** implemented; it remains an owner decision.

## Existing tests adapted (explicit units added; no assertion changed)

`test_v2_rheology_history.py`, `test_v2_rheology_manifest.py`, `test_v2_rheology_workflow.py`, `test_v2_sample_api.py` and `test_v2_tensile_api.py` previously relied on the Hz/Pa/N/mm defaults that CL-50 prohibits. Each call now passes the unit the test already assumed. Negative tests (invalid CSV, duplicate header, method mismatch) also pass units, so they still fail for their original reason.

## Evidence

- `validation/cx69_rheology_tensile_browser.py` (new): PASS. It checks the following:
  - units are unselected and geometry is empty by default;
  - Import is gated;
  - a rad/s header with an Hz choice is refused, with the message shown;
  - rad/s gives a crossover of 10 rad/s;
  - fraction strain is accepted;
  - kN tensile gives E = 1000 MPa.
- Screenshots: `rheology-frequency-units-1366x768.png`, `tensile-units-geometry-1366x768.png`.
- Full suite and existing browser gates: see the DONE comment on issue #6.
