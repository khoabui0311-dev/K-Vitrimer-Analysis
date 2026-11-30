# CL-19 — Integral viscosity core (proposal, isolated)

Status: **prototype, new files only, not wired into the API, UI, schema or M1.** Mathematical definitions with
tests on synthetic numbers. No standards claim. It does **not** decide which viscosity or threshold defines a
laboratory's "Tv" (open owner decision); CX-23's Maxwell-equivalent threshold is a different, separately labelled
quantity.

Files: `vitrifit2/integral_viscosity.py`, `tests/test_cl19_integral_viscosity.py`. Ids: `integral_viscosity_v1`,
`observed_window_trapezoid_v1`, `arrhenius_viscosity_threshold_v1`; algorithm version `cl19-visc-1`.

## Definitions

For a liquid-like relaxation modulus (G(∞) = 0): **η = ∫₀^∞ G(t) dt**.

| Model | η (Pa·s) |
|---|---|
| Maxwell mode G₀·exp(−t/τ) | G₀·τ |
| Sum of Maxwell modes | Σ Gᵢ·τᵢ |
| Stretched exponential G₀·exp(−(t/τ)^β) | G₀·τ·Γ(1 + 1/β) = G₀·⟨τ⟩ (⟨τ⟩ = τΓ(1/β)/β) |
| Sum of components | sum of the above |

- A finite plateau (G(∞) > 0, solid-like) refuses: the integral diverges.
- Modulus unit (`Pa` or `MPa`) and kind (`shear` or `tensile`) are explicit with no default; kind is echoed and **no
  E = 3G or Poisson conversion is applied**. A tensile-modulus η is a tensile-type quantity.
- `β` is limited to (0, 2]; results that overflow are refused (for example β ≈ 0.004).
- `observed_window_integral`: trapezoid of the raw observed G(t) over its own window. **Not η and not a bound**: the
  trapezoid over-estimates a convex decay and head/tail are unobserved. It reports window start/end and
  `last_over_first` so a reader can see whether the decay is contained in the window.
- `viscosity_threshold_temperature`: OLS of ln η on 1/T (K) over ≥ 3 distinct temperatures; slope must be positive;
  temperature where the line reaches an **explicit** threshold; outside the measured window it is refused unless
  `allow_extrapolation=True`, and then it is flagged. No uncertainty interval is claimed; replicates must be averaged
  explicitly beforehand.

## CL-19B changes (answering QA-CL19, 7273562557)

- **Typed refusals only.** Overflow in any accumulation, integers too large for a float, and a non-string unit/kind raise
  `ViscosityError`; no `OverflowError`/`TypeError` escapes. Every returned scalar is checked finite, so
  `json.dumps(result, allow_nan=False)` always works. `last_over_first` is `null` with a warning when the first modulus
  is not positive or the ratio overflows.
- **Plateau evidence is required.** `plateau_modulus` and `plateau_evidence` (1–200 characters naming where the zero
  plateau comes from) have no default; a missing plateau is never assumed to be zero.
- **Distinct quantities.** A shear modulus gives `zero_shear_viscosity`; a tensile modulus gives
  `tensile_type_integral_viscosity`. `viscosity_threshold_temperature` has a required `quantity` argument and refuses
  any result dict whose quantity differs (no mixing, no E = 3G). Plain-number inputs are the caller's explicit assertion.
- **Threshold root.** Computed in centred form `1/T = mean(1/T) + (ln η_v − mean(ln η)) / slope`. A root within 1e-9 of
  the window width (in 1/T) of an endpoint is accepted as that endpoint (flag `endpoint_within_rounding`); a root beyond
  that is still extrapolation and is refused unless opted in. Tested at both endpoints and just beyond both.
- **Replicates.** Duplicate temperatures refuse; the caller averages explicitly (and decides how) beforehand.
- **Raw integration is never a bound** (restated): the trapezoid is descriptive, head and tail are unobserved.

## CL-19C change

A non-zero plateau that underflows to 0.0 when cast to a float (for example `Fraction(1, 10**400)`) is refused: the
plateau is compared with 0 on the exact value before any conversion, and `_num` refuses any non-zero real that casts to
zero. Only an exact 0 is accepted.

## Requirements for any future runtime bridge (not implemented here)

- **Evidence must be pinned, not caller text.** `plateau_evidence` here is a label; the bridge must take the zero plateau
  from the verified saved model (pinned revision and parameters), refuse a tiny non-zero plateau explicitly before any
  JSON/float conversion, and never accept a generic client dict as a verified result (the quantity guard is a caller
  assertion, not authenticated provenance).

- A saved fit's reference modulus is a *conditional* value at the reference time, so the loading-origin amplitude G(0)
  must be recovered from it: for a zero plateau and a single normalized kernel F(t), **G0 = G_ref / F(t_ref)**; for
  mixtures use each model's own normalized component. `G_ref` must not be used as `G0` when `t_ref > 0`. Unrepresentable
  or missing evidence refuses.
- Zero-shear viscosity only from a shear modulus; tensile-type integrals stay a separate quantity. No Tv promotion
  without the owner's convention.

## Open decisions (Khoa / Codex)

- Which η definition the lab calls Tv: integral viscosity vs Maxwell-equivalent `G·τ`; the threshold value (1e12 Pa·s
  is a literature convention, not a standard) and whether shear or tensile modulus is the reference.
- Whether to add an uncertainty interval for the threshold temperature (CX-23 has one for its own fit).
- How fitted components with a non-zero plateau (solid-like networks) should be presented: this core refuses.
