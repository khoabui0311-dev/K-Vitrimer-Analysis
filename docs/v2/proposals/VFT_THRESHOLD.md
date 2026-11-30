# CL-28 — VFT viscosity-threshold analysis

Status: **proposal / isolated prototype** (owner spec #6 7275269041 §3). New files only; not wired into
API, UI, schema or M1. Synthetic data only. The threshold (1e12 Pa·s by the owner's historical
convention) is an explicit argument and a conventional crossover, not a measured transition.

## Form (`vitrifit2/vft_threshold.py`)

`ln(eta / Pa·s) = A + B/(T − T0)`, T in K; `Tv = T0 + B/(ln eta* − A)`.
Requires `B > 0`, `T0 < min T`, `ln eta* > A` (root above T0), finite root.

`vft_threshold_temperature(temperatures_c, viscosities, *, quantity, threshold_pa_s, t0_mode, t0_k,
min_gap_k, allow_extrapolation, glass_transition_c)`:

| `t0_mode` | how T0 is set | minimum temperatures |
|---|---|---|
| `declared` | given `t0_k`; A, B by OLS of ln eta on 1/(T − T0) | 3 |
| `fitted` | profile least squares over T0 ∈ (0 K, min T − `min_gap_k`), 400-point log grid + golden section | 4 |

An optimum at either end of the search (typically T0 → 0 K, the Arrhenius limit) → `t0_not_identifiable`,
never a reported T0. Declared `T0 = 0` reduces exactly to Arrhenius.

Reported: A, B, T0, Tv (K, °C), window, extrapolation flag and distance, Tg check, VFT and Arrhenius
residual sums (no automatic model choice). Quantity guard as CL-19 (kinds never mixed).

## Oracles (tests)

- Exact VFT (A = −12, B = 3000 K, T0 = 300 K): declared T0 → Tv = closed form (1e-9 K); fitted T0
  recovers 300 K (1e-4 K) and Tv (1e-5 K).
- Noisy VFT: fitted T0, B, Tv agree with `scipy.optimize.curve_fit` + `brentq` (1e-3 K).
- Arrhenius data: fitted mode refused (`t0_not_identifiable`); declared T0 = 0 gives the Arrhenius root.

## Open (owner/Codex)

Admissible T0 range in the UI (`min_gap_k`); uncertainty for T0/Tv (not claimed); whether to show
VFT and Arrhenius side by side by default.
