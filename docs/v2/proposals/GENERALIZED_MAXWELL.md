# CL-20: generalized-Maxwell core with loading-origin amplitudes

PROPOSAL / PROTOTYPE. New files only; nothing is wired into the API, UI, schema or M1. Synthetic data only. No standards claim.

## Problem
A saved `can_relax` fit is a normalized, conditional shape (`conditional_relaxation` predicts `G(t)/G(t_ref)` from
loading-origin decays). A modulus read at `t_ref > 0` is `G_ref = G0 * F(t_ref)`, so using `G_ref` as the amplitude
under-states every component (and the integral viscosity) by `F(t_ref)`.

## Definition
`F(t) = sum a_i exp(-(t/tau_i)^beta_i)`, `sum a_i = 1`; `G0 = G_ref / F(t_ref)`; `G_i = G0 * a_i`.
Supported forms (positional parameters exactly as in `can_relax.core.models`): `Maxwell(tau)`, `Single_KWW(tau, beta)`,
`Dual_KWW(A, tau1, beta1, tau2, beta2)`, `Two-Maxwell (Prony)(fraction, tau_fast, tau_slow)`.
Then `integral_viscosity` (CL-19) gives `eta = sum G_i tau_i Gamma(1 + 1/beta_i)`.

## API (`vitrifit2/generalized_maxwell.py`, stdlib + CL-19 only)
- `loading_origin_components(model, params, *, reference_time_s, reference_modulus, modulus_unit, modulus_kind, time_unit, min_reference_shape)`
- `relaxation_modulus(fit, t_s)` descriptive `G(t)` from a result of this module
- `viscosity_from_fit(...)` same arguments; plateau modulus (exactly 0) and its evidence text are generated from the model form

## Refusals (typed `ViscosityError`/`MaxwellFitError`, no number)
`t_ref < 0`; `G_ref` not a positive finite real; time unit other than `"s"` (no implicit conversion); unknown model or wrong
parameter count; `beta` outside (0, 2]; weight outside [0, 1]; `F(t_ref)` underflowing to 0 or below the caller's
`min_reference_shape` (required, no default); component amplitude overflow/underflow; rebuilt `G(t_ref)` not reproducing
`G_ref` (rtol 1e-9); malformed or array-like selectors. Zero-weight components are dropped only after all parameters validated.

## Decisions left open (owner / Codex)
- The value of `min_reference_shape` (how deep in the decay a reference may sit; a UI default would be a policy choice).
- Whether `beta` up to 2 is allowed in the app (CL-19 math allows it; current fit bounds stop at 1).
- A zero plateau here is a property of the model form, not evidence about the data. A runtime bridge must still verify the
  saved model revision and parameters, must not trust generic client dicts, and must keep the data-level plateau check
  separate. Shear vs tensile is echoed, never converted (no `E = 3G`). No Tv convention is selected.

## Verification (local, executed)
`python3 -I -m pytest tests/test_cl19_integral_viscosity.py tests/test_cl20_generalized_maxwell.py -q` -> 138 passed.
Oracles: hand arithmetic, `can_relax.core.models.conditional_relaxation` (all four forms), SciPy `quad` of `G(t)` (four forms).
