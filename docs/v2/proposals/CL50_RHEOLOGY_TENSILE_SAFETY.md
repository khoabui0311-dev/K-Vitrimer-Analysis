# CL-50 — Rheology and Tensile Scientific Safety: audit, findings and acceptance contract

Status: independent audit, test/docs only. Base `9a0310a` (CX-66 DONE). Synthetic data only. No runtime, UI, CI or schema changes.

- Tests: `tests/test_cl50_rheology_tensile_safety.py` — 27 passed and 22 strict-xfail at base.
- Fixtures: `docs/v2/acceptance/fixtures/cl50/`. All are analytic, so expected values do not depend on VitriFit code. Regenerate with `python docs/v2/acceptance/fixtures/cl50/make_fixtures.py`.
  - A Maxwell element with G = 1e5 Pa and τ = 0.1 s has its crossover at exactly **10 rad/s = 1.5915 Hz**.
  - An LVR sweep G′ = 1e5/(1+(γ/20 %)²) departs by 5 % at **γ = 4.588 %**.
  - A linear tensile specimen of 20 × 4 × 2 mm with E = **1000 MPa** reaches a maximum stress of 10 MPa.
  - Unit and geometry variants: rad/s, Hz, plain `freq`, descending order, up/down sweep, kPa, an MPa header, percent and fraction strain, kN, m, plain headers, compression.

Scope audited:
- `rheology_workflow.py`, `frequency_sweep.py`, `lvr_screening.py`, `rheology_history.py` (re-analysis, comparison, LVR evidence);
- `tensile_workflow.py`, `tensile_analysis.py`;
- the `sample_api.py` routes;
- `web/src/SampleProfile.tsx` (the only UI for these imports);
- downstream consumers `network_density.py`, `material_matrix.py`, `material_publication.py`.

## 1. What is already safe (group A, must not regress)

| | Behaviour | Test |
|---|---|---|
| ✔ | Hz and rad/s inputs give the identical analytic crossover (10 rad/s, 1.5915 Hz). Arrays are stored in SI with unit-named keys. | A1 |
| ✔ | kPa input is stored as Pa exactly. | A2 |
| ✔ | Unknown or miscased units are refused before any file is saved: `kHz`, `hz`, `rad/sec`, `GPa` (rheology), `mpa`, `mPa`. | A3 |
| ✔ | Tensile geometry is mandatory at the API. 0, negative, NaN and ∞ are refused, with no record left behind. The config records geometry and N/mm. | A4, A5 |
| ✔ | LVR departure equals the analytic strain (in percent). | A6 |
| ✔ | Re-analysis appends a new record on the same immutable file and never rewrites the original. | A7 |
| ✔ | Missing condition keys are never treated as equal, and every source is retained in a comparison. | A8 |
| ✔ | Up/down sweeps with repeated frequencies are refused, not merged or averaged. | A9 |
| ✔ | LVR evidence for a frequency sweep is restricted to a single frequency point and returns `not_directly_verified` when metadata is missing (existing tests). | — |

## 2. Findings (P0–P3)

No P0: nothing corrupts raw data or saved records. All findings concern **new** analyses that are wrong by a fixed factor without any signal to the user.

### P1-1 — Frequency unit silently defaults to Hz (UI and API)
- **Evidence:**
  - `sample_api.py:176` declares `frequency_unit: str = Form("Hz")`;
  - in `SampleProfile.tsx`, `useState("Hz")` sets the default and the select has **no "Choose unit" option**;
  - an empty field also becomes Hz, because FastAPI treats `""` as missing.
- **Reproduction:** `freq_maxwell_rad_s.csv` (header `omega_rad_s`) imported without a unit saves a crossover at **62.83 rad/s instead of 10**. |η\*| is off by the same 2π factor. The network-density window axis is mislabelled by 2π.
- **Tests:** B1, B2, B3b, B13.

### P1-2 — Rheology modulus unit silently defaults to Pa
- **Evidence:**
  - `sample_api.py:177` declares `modulus_unit: str = Form("Pa")`;
  - the UI shows "Choose unit", but the Import button is gated on the modulus unit **only for DMA** (`SampleProfile.tsx:294`);
  - leaving the placeholder sends `""`, which becomes **Pa**.
  - `tests/test_v2_sample_api.py` itself imports without `modulus_unit`.
- **Reproduction:** `Gp_MPa` data saved as Pa gives G′ **1e6 too low**. This propagates unchanged to the network-density ν (∝ G′) and to M_c (∝ 1/ν).
- **Tests:** B3, B3b, B4.

### P1-3 — Tensile force and displacement units are hard-wired to N and mm; headers are not checked
- **Evidence:** `tensile_workflow.py` stores `force_unit: "N"` and `displacement_unit: "mm"` as constants. There is no selector and no header check.
- **Reproduction:**
  - a `load_kN` column gives stress **1000× low** (0.01 vs 10 MPa) and E 1000× low;
  - an `extension_m` column gives strain 1000× low, so **Young's modulus silently becomes `None`** (no points fall in the fit window). The result looks like a fit failure, not a unit error.
- **Tests:** B5.

### P1-4 — Tensile geometry is pre-filled in the UI
- **Evidence:** `SampleProfile.tsx` uses `useState(10)`, `useState(2)` and `useState(1)` for gauge length, width and thickness, and always sends them.
  - The API requirement (A5) is therefore satisfied by placeholders.
  - The saved config cannot distinguish entered geometry from untouched defaults.
  - Stress and E scale with 1/(w·t) and gauge length.
- **Tests:** B12 (a static check of the initial UI state; re-point it if the form moves).

### P2-1 — Comparison "conditions_matched" depends only on caller-chosen keys
- **Evidence:** `compare_rheology_analyses` checks only `required_condition_keys`. The UI default is `temperature_c, geometry_id, material_state_id`.
- **Reproduction:** amplitude sweeps at 1 Hz vs 10 Hz, and frequency sweeps at 0.1 % vs 50 % strain, are both reported as **`conditions_matched`**. One key alone (`["temperature_c"]`) is also enough to "match".
- **Tests:** B7.

### P2-2 — Strain is assumed to be percent
- **Evidence:** there is no strain-unit choice. The label "Strain (%)" is the only cue.
- **Reproduction:** `strain_fraction` data imported as percent gives an LVR departure **100× too low**. Applying that to later step-strain checks (`lvr_compatibility`) is wrong by the same factor.
- **Tests:** B6.

### P2-3 — Frequency-sweep results are re-sorted with no physical source-row references
- **Evidence:** `frequency_sweep.py` uses `argsort`, and the stored arrays carry no row map. The amplitude sweep keeps file order in `observations`, and thermal keeps physical rows.
- **Reproduction:** for a descending file, the stored point 0 is the last CSV row, and nothing records that.
- **Tests:** B9.

### P2-4 — Header unit contradictions are never checked (rheology and tensile)
- This is the shared root of B2, B4, B5 and B6.
- **Proposal:** a declared header unit that contradicts the user's choice is refused. An undeclared header (`freq`, `Gp`, `load`) requires an explicit choice and is never guessed.
- The reference oracle (group D) defines the token rules:
  - only declared units count: a bracket `(unit)`/`[unit]` or an underscore suffix `_unit`;
  - matching is **case-sensitive** (`mPa` ≠ `MPa`);
  - matching is longest-first with an underscore boundary (`freq_kHz` → kHz, not Hz).
- Three mutants are killed.

### P3-1 — Condition equality uses Python `==`
`True == 1 == 1.0`, so a boolean `frequency_hz: true` matches `1`. Conditions are also unvalidated at creation: `frequency_hz: -5` is accepted. CL-48 already defines the typed rules. **Test:** B8.

### P3-2 — Compression data are accepted as a tensile test
All non-positive force and displacement values give `max_engineering_stress_mpa = 0` at the first point. **Test:** B10.

### P3-3 — Re-analysis of a record lacking `modulus_unit` raises KeyError, mapped to **HTTP 404**
- Every record in the visible history stores the unit, so this is hardening, not a live break.
- It must become a clear 422 that names the missing unit, and never default to Pa.
- **Test:** B11.

### P3-4 — Disclosed limitations, no change requested now
- The tensile modulus fit window (0.05–0.5 % strain) is not exposed in the UI. It is recorded in config and results.
- The material matrix places tensile values with different fit windows side by side. The window is shown in the detail text.
- `frequency_hz` in conditions cannot be checked against what the user meant.

## 3. Acceptance criteria for the fix (Codex)

1. **Explicit units, no defaults.**
   - Rheology `frequency_unit` ∈ {Hz, rad/s} and `modulus_unit` ∈ {Pa, kPa, MPa} are required. The API declares no default, and empty, missing or unknown values give 422.
   - The UI starts with no selection and blocks Import until each unit is chosen (as for DMA).
2. **Tensile units.** Either offer force ∈ {N, kN} and displacement ∈ {mm, m}, with exact conversion recorded in config (B5 accepts this), or keep N/mm and refuse a contradicting declared header.
3. **Tensile geometry** starts empty in the UI and must be entered. Optionally the config records `geometry_entered: true`. Plausibility warnings (for example, thickness > width) are allowed, but silent correction is not.
4. **Header contradictions:** a declared header unit that differs from the chosen unit gives 422, with a message that names the column and both units. Undeclared headers never infer a unit.
5. **Comparison** always includes a method-specific minimum key set:
   - amplitude sweep: `frequency_hz`, `temperature_c`, `geometry_id`;
   - frequency sweep: `strain_percent`, `temperature_c`, `geometry_id`.
   - Caller keys extend this set but never replace it. Equality is type-strict (bool ≠ number).
6. **Source rows:** frequency-sweep results carry `source_rows`, aligned with the stored arrays. The convention is the same as thermal physical rows; B9 accepts any single consistent convention.
7. **Errors:** a missing stored unit gives 422, never KeyError/404, and never a default.

## 4. Saved-record compatibility rules (group C guards)

- Existing records are **read verbatim**. `config` and `results` are byte-identical on read (C1, C3). Units are never re-derived or reinterpreted, and existing records are not migrated.
- Re-analysis uses the **stored** unit (C1: a kPa record re-analyses in kPa) and never a new default.
- Network density and publication consume existing records unchanged (C2, C3).
- Records created before the fix may carry a defaulted Hz/Pa that the user never chose, and this **cannot be detected** from the record. Recommendation (owner decision R1): show a non-blocking notice, "Unit recorded by an earlier version; confirm before comparison", based on created-at relative to the fix. Do not change or block the record. This needs no schema change: it is a display rule.

## 5. Owner decisions

- **R1:** whether to show the earlier-version unit notice described in section 4.
- **R2:** tensile unit selectors (N/kN, mm/m) or refuse-only.
- **R3:** the minimum comparison key sets in criterion 5. They should align with the CL-48 DMA condition rules.

## 6. CL-49 D1 (recorded as directed)

Non-positive values on a log axis keep **visible warnings and gaps** (`null` placeholders plus per-series counts) in the Studio. Any export must **disclose the hidden-point count** per series (caption or manifest), or **refuse**. Silent omission in an export is not acceptable.
