# Claude scientific cores — integration contract (CL-29)

Status: **docs only, proposal**. Written for the Codex runtime lane (issue #6). It lists every isolated
Claude core, where it lives, what it needs, how it refuses and how far it has been checked.
Nothing here merges anything, and nothing here is wired into the API, UI, schema or M1. Merge and release
need the owner's explicit gate.

Snapshot: 2026-11-30 (exact SHAs below). Every core is new files only on its own `claude/...` branch,
synthetic tests only, stdlib arithmetic (plus imports of the cores below it), with no edits to runtime files.

## 1. Inventory

Legend: **CI** = GitHub Actions on that exact head (ubuntu/windows × py3.11/3.13).
**QA** = Codex independent review verdict on #6 (comment id), or *pending*.

### TGA

| core | branch / head | stacks on | public API | CI | QA |
|---|---|---|---|---|---|
| CL-14B two-window onset + DTG | `claude/cl-14-tga-numerical-core` `2d694c4` | — | `tga_onset_two_window`, `tga_dtg_three_point`, `exact_number`, `to_jsonable` | success | PASS 7274081218 |
| CL-18B max-DTG tangent onset | `claude/cl-18-tga-maxdtg-onset` `427d459` | CL-14B | `tga_onset_at_max_dtg` | success | science PASS 7273976363 (on `74fd630`); CL-18B selector fix *pending* |
| CL-21 labelled two-window bounds policy | `claude/cl-21-tga-onset-bounds-policy` `7e97a6d` | CL-18B | `onset_bounds=` on `tga_onset_two_window` (`None` = legacy) | success | *pending* |
| CL-27B multi-step mass-loss summary | `claude/cl-27-tga-multistep-mass-loss` `6ff34ce` | CL-21 | `tga_mass_loss_steps` | success | *pending* |

### FTIR

| core | branch / head | stacks on | public API | CI | QA |
|---|---|---|---|---|---|
| CL-15 parser + CL-17B band | `claude/cl-17-ftir-band-analysis` `33cd95e` | CL-15 | `parse_ftir_text`, `verify_ftir_probe`, `analyze_band`, `analyze_probe_band` | success | PASS 7273942523; **already integrated by CX-29** `6623226` (blob-identical) |
| CL-24 band ratio + conversion | `claude/cl-24-ftir-band-ratio-conversion` `d0bfd5e` | CL-17B | `band_ratio`, `conversion_series` | success | *pending* |

### Relaxation → viscosity → threshold temperature

| core | branch / head | stacks on | public API | CI | QA |
|---|---|---|---|---|---|
| CL-19C integral viscosity + Arrhenius threshold | `claude/cl-19-integral-viscosity-core` `7c47dce` | — | `integral_viscosity`, `observed_window_integral`, `viscosity_threshold_temperature` | success | PASS 7274081218 |
| CL-20 generalized Maxwell, loading-origin amplitudes | `claude/cl-20-generalized-maxwell-core` `aa86a8d` | CL-19C | `loading_origin_components`, `relaxation_modulus`, `viscosity_from_fit` | success | *pending* |
| CL-22B Maxwell-equivalent G·τ threshold | `claude/cl-22-maxwell-equivalent-threshold` `28d3697` | CL-19C | `maxwell_equivalent_threshold` | *new head* | *pending* |
| CL-23 discrete spectrum → η with window split | `claude/cl-23-spectrum-integral-viscosity` `d5ceebb` | CL-20 | `spectrum_integral_viscosity` | success | *pending* |
| CL-25B integral threshold from per-T fits | `claude/cl-25-integral-threshold-from-fits` `6994ae2` | CL-20 | `integral_threshold_from_fits` | success | *pending* |
| CL-26 Fieller interval for the threshold T | `claude/cl-26-threshold-confidence-interval` `dd03702` | CL-19C | `threshold_confidence_interval`, `student_t_quantile`, `student_t_cdf` | success | *pending* |
| CL-28 VFT threshold | `claude/cl-28-vft-threshold` `3ac5adc` | CL-19C | `vft_threshold_temperature` | success | *pending* |

Thermal-conditions store fix CL-13B (`983a599`, QA PASS 7274081218) touches the store service and is a
different kind of change. Its red CI is only the known Windows flake in the Codex-owned
`test_spectrum_mpa_reconstruction_nonnegative_and_regularization`.

## 2. Merge order and conflicts

All branches add **distinct new files** (module, test, proposal doc). No two cores edit the same file.
The order is fixed only by imports:

```
TGA:        CL-14B → CL-18B → CL-21 → CL-27B
FTIR:       CL-15 → CL-17B (in CX-29) → CL-24
Viscosity:  CL-19C → CL-20 → { CL-23, CL-25B }
            CL-19C → { CL-22B, CL-26, CL-28 }     (independent siblings)
```

The viscosity siblings were cut from the same CL-19C commit, so they combine without conflict. The
three stacks do not import each other.

## 3. Calling conventions the runtime must preserve

| family | how a refusal arrives | what to show |
|---|---|---|
| TGA (CL-14/18/21/27) | **returned** dict `{"valid": False, "code", "reason", ...}`; never raises | `reason`; keep `code` for tests |
| FTIR CL-15/17 | raises `FtirImportError` / `FtirBandError` (`ValueError`), message only | message (CX-29 maps it to HTTP 422) |
| FTIR CL-24 | raises `FtirRatioError` (subclass of `FtirBandError`) with `.code` | message; `.code` |
| CL-19 / CL-20 | raises `ViscosityError` / `MaxwellFitError` (`ValueError`), message only | message |
| CL-22B, 23, 25B, 26, 28 | raise subclasses of `ViscosityError` with `.code` | message; `.code` |

All of these are `ValueError` subclasses, so the existing API handler (`ValueError` → 422) already covers
them. Never convert a refusal into a number, a default or a silent fallback.

Exactness: TGA and FTIR results carry exact rationals. TGA uses `Fraction` (serialize with
`tga_onset_core.to_jsonable`); FTIR uses `{"exact": "p/q", "float": ...}` with `float` possibly `null`.
Viscosity cores return finite binary64 floats and are strict-JSON-checked.

## 4. Declarations with no default (the UI must ask; never pre-fill silently)

| core | required declarations |
|---|---|
| TGA all | `temperature_unit` (C/K), `mass_unit` (mg/percent), gas per row, row windows; percent needs the instrument-entered reference mass |
| CL-14/18/21 | `tie_relative_tolerance` (DTG); `onset_bounds` (legacy vs labelled policy) |
| CL-27B | `reference_mass_mg` (never the first row) |
| FTIR | encoding, delimiter, decimal mark, header rows, axis unit, signal type, anchors, band, `relative_tolerance` |
| CL-24 | `quantity` (height/area), absorbance only, `direction`, `reference_index` (+`end_index` for formation), `time_unit` |
| CL-19/20 | `modulus_unit`, `modulus_kind`, plateau evidence (CL-19), `min_reference_shape` (CL-20) |
| CL-22B | `complete_relaxation_assumed=True`, `modulus_source`, `tensile_to_shear`, `allow_extrapolation`, `glass_transition_c` |
| CL-23 | `weight_basis`, `equilibrium_source`, `observed_window_s`, `max_extrapolated_fraction` |
| CL-25B | `modulus_source`, `tensile_to_shear`, `allow_mixed_models`, `allow_extrapolation`, `glass_transition_c` |
| CL-26 | `confidence`, `allow_extrapolation` |
| CL-28 | `t0_mode` (+`t0_k` or `min_gap_k`), `allow_extrapolation`, `glass_transition_c` |
| thresholds | `threshold_pa_s` everywhere; the owner's historical convention is 1e12 Pa·s and the UI may propose it, visibly |

## 5. Owner conventions these cores implement (#6 7275269041)

- Two labelled Tv outputs, never aliased: **Maxwell-equivalent** (CL-22B: `G0·τ`, single Maxwell, explicit
  complete-relaxation assumption) and **integral** (CL-19/20/25B: η per temperature before regression;
  KWW β = 1 ≡ Maxwell is tested). CL-28 VFT and CL-26 interval apply to either series by quantity.
- There is no automatic E→G conversion. E/3 is an explicit, labelled assumption for tensile only and is
  never applied to shear. A tensile series without conversion keeps a tensile-type label.
- Loading-origin `G0 = G_ref / F(t_ref)` (CL-20) is distinct from a labelled storage-modulus proxy.
- A positive or unresolved plateau gives no finite η. A zero heuristic spectrum offset is not proof
  (CL-23 refuses extrapolation-dominated η; CX-28 exposes the 90 % reset).
- Extrapolation needs explicit consent and the distance is reported. A Tv below a declared Tg is flagged.

## 6. Suggested runtime acceptance per core (minimum)

1. **Blob parity:** byte-identical module and test files with the head above (as CX-29 did for CL-17B).
2. **Run the core's own test file** plus the parents' test files on the integration branch.
3. **One HTTP roundtrip per public function:** a valid synthetic case equals the core's direct call
   exactly, and at least one refusal per required declaration comes back as 422 with the same message.
4. **No defaults injected by the API layer**, verified by omitting each required field.
5. **Provenance in saved results:** core `method` / `algorithm_version` / definition id, head SHA,
   declarations echoed.

## 7. Open owner decisions (not blocking integration of the cores themselves)

TGA OD-5 (gas-switch windows), OD-7 (blank/buoyancy correction); FTIR reference band per chemistry;
CL-23 `max_extrapolated_fraction` value; CL-28 admissible T0 range; whether the UI shows VFT and Arrhenius
side by side; per-η fit uncertainty (CL-26 covers scatter about the Arrhenius line only).
