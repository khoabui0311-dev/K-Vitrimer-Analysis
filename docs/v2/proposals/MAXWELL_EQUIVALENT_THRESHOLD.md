# CL-22: Maxwell-equivalent (G·τ) threshold temperature

PROPOSAL / PROTOTYPE. New files only; nothing wired into the API, UI, schema or M1. Synthetic data only. No standards claim.
Implements item 2 of Codex's technical resolution (issue #6, comment 7274081218): the Maxwell-equivalent analysis is a separate, labelled method next to the integral viscosity (CL-19/CL-20), never aliased and never implied equal.

## Definition
`eta_M,i = G_i * tau_i` (G in Pa, tau in s) for single-exponential (Maxwell) characteristic times at temperatures `T_i`; OLS of `ln(eta_M)` on `1/T` (kelvin); the reported temperature is where the line reaches the caller's threshold. Fit/root arithmetic is CL-19's `viscosity_threshold_temperature` (centred root, >= 3 distinct temperatures, positive slope, extrapolation opt-in).

## API (`vitrifit2/maxwell_equivalent_threshold.py`)
`maxwell_equivalent_threshold(temperatures_c, tau_s, *, moduli, modulus_unit, modulus_kind, modulus_source, tensile_to_shear, complete_relaxation_assumed, time_unit, source_model, threshold_pa_s, allow_extrapolation, glass_transition_c)` — all required since CL-22B.
`moduli` is one value (same at every T: an explicit assumption, echoed) or one per temperature. Result `quantity = maxwell_equivalent_characteristic_viscosity`, with `per_temperature` rows, `source_model`, activation energy, R², `extrapolated`, caveats.

## Refusals (no number)
`source_model` not exactly `Maxwell` for every temperature (CX-23 F1: stretched or multimode characteristic times are not Maxwell times); time unit not `s`; modulus unit/kind undeclared; non-positive/non-finite tau or modulus; fewer than 3 distinct temperatures; `ln(eta)` not increasing with 1/T; temperature at/below absolute zero; root outside the window unless extrapolation enabled; threshold missing (no default; 1e12 Pa·s is a literature convention).

## How it differs from the integral viscosity
Identical only for one exponential mode at the loading-origin modulus (tested). For a stretched exponential with beta = 0.5 the integral viscosity is `G·tau·Gamma(3) = 2·G·tau`, so the same data reach 1e12 Pa·s at a higher temperature (tested: ~162 C vs 150 C on the synthetic series). Which one the lab calls Tv remains an owner decision.

## Verification (local, executed)
`python3 -I -m pytest tests/test_cl19_integral_viscosity.py tests/test_cl22_maxwell_equivalent_threshold.py -q` -> 117 passed. Oracles: `can_relax.core.extrapolation.maxwell_equivalent_tv` (noisy data, three moduli, tolerance 1e-9 C), exact Arrhenius input (root and Ea to 1e-9/1e-12), CL-19 integral viscosity identity.

## CL-22B — owner conventions (#6 7275269041 §1–2A)

| declaration | values | rule |
|---|---|---|
| `complete_relaxation_assumed` | must be `True` | G·τ is a viscosity only for a fully relaxing (zero-plateau) single Maxwell mode; an explicit physical assumption |
| `modulus_source` | `loading_origin_amplitude` · `declared_storage_modulus_proxy` | proxy labelled PROXY in `modulus_basis` and warnings |
| `tensile_to_shear` | `None` · `isotropic_incompressible_E_over_3` | tensile only (`double_conversion` for shear); without it the quantity is `maxwell_equivalent_tensile_type_characteristic_viscosity` |
| `glass_transition_c` | `None` · Tg °C | `tg_check`, below-Tg warning |
| `allow_extrapolation` | bool, no default | distance outside window reported |

Every refusal is a `MaxwellEquivalentError` (a `ViscosityError`) with a `code`. Per temperature,
`log10_tau_target_s = log10(threshold / G_Pa)` is reported (owner: G = 1 MPa → τ_target = 1e6 s).

Owner fixture as test: E'_p = 3 MPa + E/3 ≡ shear 1 MPa ≡ 1e6 Pa → 150.000 °C, τ_target 1e6 s.
Tensile 3 MPa **without** conversion → ≈ 169 °C under the tensile-type label (labelling it shear would
overstate Tv by ≈ 19 °C in this fixture).
