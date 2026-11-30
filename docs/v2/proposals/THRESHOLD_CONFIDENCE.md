# CL-26 — confidence interval for the Arrhenius viscosity-threshold temperature

Status: **proposal / isolated prototype**. New files only; not wired into API, UI, schema or M1.
No standards claim, no Tv convention. Synthetic data only.

## Function (`vitrifit2/threshold_confidence.py`)

`threshold_confidence_interval(temperatures_c, viscosities, *, quantity, threshold_pa_s, confidence,
allow_extrapolation)` — the CL-19 point estimate (delegated, asserted identical) plus a two-sided
Fieller / inverse-regression interval. Works for any CL-19 quantity, so it serves the integral
(CL-19/CL-25) and Maxwell-equivalent (CL-22) series alike.

With `x = 1/T`, OLS `ln eta = a + b x`, `s² = SSres/(n−2)`, `q = t_{(1+c)/2, n−2}`,
`d = x0 − x̄`, `g = q² s² / (b² Sxx)`:

    x_lo,hi = x̄ + [d ∓ (q s / b) √((1 − g)/n + d²/Sxx)] / (1 − g),   T = 1/x

- `g ≥ 1` → confidence set unbounded → **refused** (`interval_unbounded`), never a finite fake.
- A bound with `x ≤ 0` (T infinite) → refused.
- Interval is asymmetric in T; parts outside the measured window are flagged.
- Student-t quantile implemented with the stdlib (incomplete beta + bisection), checked against SciPy.

## Synthetic results (root 150 °C, Ea 90 kJ/mol; 6 temperatures 130–170 °C)

| case | point | 95 % interval |
|---|---|---|
| ln-noise ±0.15 (fixed) | 149.99 °C | 147.91 – 152.11 °C |
| 3 temperatures (df = 1) | 150.27 °C | 138.66 – 163.67 °C (flagged) |
| Monte-Carlo coverage, σ = 0.25, 3000 trials | — | **0.948** |

## Not covered (stated in caveats)

Per-temperature fit uncertainty of eta, model-form error, temperature calibration error,
non-Arrhenius curvature; residuals assumed independent with equal variance.

## Open (owner/Codex)

Default confidence level shown in the UI (none here); whether to propagate per-eta fit uncertainty
(weighted regression) in a later step.
