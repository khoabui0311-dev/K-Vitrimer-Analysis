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

## Open decisions (Khoa / Codex)

- Which η definition the lab calls Tv: integral viscosity vs Maxwell-equivalent `G·τ`; the threshold value (1e12 Pa·s
  is a literature convention, not a standard) and whether shear or tensile modulus is the reference.
- Whether to add an uncertainty interval for the threshold temperature (CX-23 has one for its own fit).
- How fitted components with a non-zero plateau (solid-like networks) should be presented: this core refuses.
