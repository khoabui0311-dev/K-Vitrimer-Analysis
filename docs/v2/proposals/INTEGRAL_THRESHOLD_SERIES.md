# CL-25 — integral-viscosity threshold series from per-temperature fits

Status: **proposal / isolated prototype**. New files only; not wired into API, UI, schema or M1.
No standards claim, no Tv convention, no shear/tensile conversion. Synthetic data only.

## Pipeline (`vitrifit2/integral_threshold_series.py`)

`integral_threshold_from_fits(rows, *, modulus_unit, modulus_kind, modulus_source, tensile_to_shear,
time_unit, min_reference_shape, threshold_pa_s, allow_mixed_models, allow_extrapolation,
glass_transition_c)` — every keyword required (`None` is an explicit value where allowed).

1. Each row `{temperature_c, model, params, reference_time_s, reference_modulus}` (exact key set;
   caller eta values are never accepted) → CL-20 `viscosity_from_fit`: `G0 = G_ref / F(t_ref)`,
   loading-origin components → CL-19 integral eta.
2. All rows → CL-19 `viscosity_threshold_temperature` (Arrhenius OLS of ln eta on 1/T) with result
   dicts, so CL-19 re-checks the quantity of every row.
3. Per-row ln residuals to the line, `max_abs_ln_residual`, `rms_ln_residual`.

This is the **integral** analysis of Codex item 2 (7274081218). The Maxwell-equivalent `G·τ`
analysis is CL-22; the two are never presented as equal.

## What the tests show (synthetic, exact Arrhenius: root 150 °C, Ea 90 kJ/mol at 1e12 Pa·s)

| case | threshold T |
|---|---|
| Maxwell rows, t_ref = 0 | 150.000 °C, Ea 90.000 kJ/mol, residuals < 1e-10 |
| Single_KWW β = 0.5, t_ref = 2000 s, loading-origin (this module) | 150.000 °C |
| same rows, naive `G_ref` used as `G0` | 148.90 °C (each eta low by exactly F(t_ref)) |
| same rows, Maxwell-equivalent `G0·τ` (no Γ(1+1/β) = 2) | 138.84 °C |

## Rules

- One modulus unit/kind/time unit/`min_reference_shape` for the whole series; tensile → tensile-type quantity.
- `allow_mixed_models` (bool, no default): mixing model forms across temperatures changes what τ
  means and can create an artificial break in ln eta vs 1/T; mixed series are flagged even when allowed.
- `threshold_pa_s` required (1e12 Pa·s is a convention only). Extrapolation opt-in and flagged.
- Arrhenius only; residuals expose curvature, no WLF/VFT fitted.

## CL-25B — owner conventions (7275269041)

| declaration | values | rule |
|---|---|---|
| `modulus_source` | `relaxation_fit_reference` · `declared_storage_modulus_proxy` | proxy = loading-origin amplitude, every `reference_time_s` must be 0, labelled PROXY in result and warnings |
| `tensile_to_shear` | `None` · `isotropic_incompressible_E_over_3` | only with `modulus_kind="tensile"`; shear is never converted again (`double_conversion`); without it a tensile series stays `tensile_type_integral_viscosity` |
| `glass_transition_c` | `None` (not declared) · Tg in °C | `tg_check` = `not_declared` / `at_or_above_tg` / `below_tg` (warning) |

Also reported: `distance_outside_window_c` (0 inside), `declared_modulus` per row.

Owner fixtures as tests: E'_p = 3 MPa + E/3 ≡ direct shear 1 MPa ≡ 1e6 Pa → Maxwell τ_target = 1e6 s at 150 °C;
KWW β = 0.5 reaches the threshold at τ = 5e5 s; KWW β = 1 ≡ Maxwell (rel 1e-15); Tv = m/(ln 1e12 − b)
matches CL-19 (rel 1e-13) and an independent `brentq` root (1e-9 K).

## Open (owner/Codex)

Threshold-T confidence interval is CL-26 (separate branch `claude/cl-26-threshold-confidence-interval`);
whether mixed model forms should ever be allowed in the UI; saved-fit provenance is a runtime-bridge duty.
