# CL-23 — discrete spectrum (generalized Maxwell) → integral viscosity

Status: **proposal / isolated prototype**. New files only; not wired into API, UI, schema or M1.
No standards claim, no Tv convention, no shear/tensile conversion. Synthetic data only.

## What it does

`vitrifit2.spectrum_viscosity.spectrum_integral_viscosity(tau_s, weights, ...)` takes the discrete
spectrum returned by `can_relax.core.spectrum.SpectrumAnalyzer.compute_continuous_spectrum`
(`G(t) = G_eq + Σ w_j exp(-t/τ_j)`, weights in the input modulus unit) and returns the CL-19
integral viscosity `η = Σ w_j τ_j` together with its exact closed-form split over the observed
window `[t_first, t_last]`:

| part | formula |
|---|---|
| head (before data) | `Σ w_j τ_j (1 − e^{−t_first/τ_j})` |
| observed | `Σ w_j τ_j (e^{−t_first/τ_j} − e^{−t_last/τ_j})` |
| tail (after data) | `Σ w_j τ_j e^{−t_last/τ_j}` |

`extrapolated_fraction = (head + tail) / η` is refused above the caller's explicit
`max_extrapolated_fraction` (required, **no default** — policy for owner/Codex).

## Why

1. The spectrum's τ grid runs to `5 · t_max`. Modes with `τ > t_last` are seen by the data only as a
   nearly constant level, yet each contributes `w τ` to η. A small weight at the grid end can dominate η.
2. `subtract_G_eq=True` estimates `G_eq` from the tail mean, but **resets it to 0 when the tail exceeds
   90 % of G(0)**. A solid-like curve is then fitted entirely by modes. Synthetic example (in tests):
   `G = 9.5e5 + 5e4 e^{−t/10}` Pa on 0.05–100 s → heuristic `G_eq = 0`, naive `Σ w τ ≈ 5.3e8 Pa·s`,
   82 % of it after the last point. This module refuses it (`extrapolation_dominated`).
   A plateau the heuristic does keep (`G_eq > 0`) is refused as divergent (`nonzero_equilibrium_modulus`).

## Required declarations (no scientific defaults)

`weight_basis="absolute_modulus"` (normalized G/G0 weights refused), `time_unit="s"`,
`modulus_unit` ∈ {Pa, MPa}, `modulus_kind` ∈ {shear, tensile} (tensile gives the CL-19
tensile-type quantity, never "zero-shear"), `equilibrium_modulus` exactly 0,
`equilibrium_source` ∈ {`model_form_without_plateau`, `subtracted_tail_estimate`} — the plateau
evidence text is generated from this enum, never from caller text — `observed_window_s`,
`max_extrapolated_fraction` ∈ [0, 1].

## Reported diagnostics

`eta_head/observed/tail_pa_s`, `extrapolated_fraction`, `fraction_from_modes_beyond_window`
(share of η from τ_j > t_last), `residual_modulus_fraction_at_t_last` (G_fit(t_last)/G_fit(0)),
mode counts, loading-origin modulus Σw.

## Not claimed / open

- η of a regularized inversion depends on α and the τ grid; no uncertainty interval.
- The extrapolation limit value is an owner/Codex policy choice.
- Data-level plateau evidence and saved-spectrum provenance are runtime-bridge duties.
- `spectrum.py` itself is unchanged; its 90 % reset is reported, not modified (not my file).
