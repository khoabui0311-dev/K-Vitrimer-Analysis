# Forecast relaxation time and Maxwell-equivalent Tv (CX-23)

In Comparison, save a kinetics selection (Arrhenius or VFT) with independent
temperature windows, select that saved comparison, then select one sample
and enter 1–100 distinct target temperatures. The saved selection, fit IDs,
revision IDs, tau definition, regression policy and exclusions remain
explicit. The current regression engine recalculates the saved comparison;
it does not refit relaxation curves, alter records, or claim a frozen
historical kinetic regression. Stale fits are refused, as in Comparison.
No experimental observations are synthesized at missing temperatures.

The forecast is evaluated in absolute temperature:
- Arrhenius: ln(tau/s) = m/T + b, where m is in kelvin, not the
  slope of a plot against 1000/T.
- VFT: ln(tau/s) = A + B/(T − T0), available only for T > T0.
- The retained **eligible** measured range determines whether evaluation
  is within the measured window or extrapolated. Explicit permission is
  required outside it; VFT singularities are refused regardless of
  permission. Nonrepresentable positive times remain blank rather than
  converting to zero/infinity; a representable log-time is retained.

For equal-temperature-mean Arrhenius only, with n > 2 and numerically
resolved residual variance, the conditional confidence interval for the
fitted **mean log time** is

  m x + b ± t_(0.975,n−2) s sqrt(1/n + (x−xbar)^2/Sxx),

where x = 1/T, Sxx = sum((x_i−xbar)^2), and s² = SSE/(n−2) on
exact-stored-temperature mean ln(tau) observations. Exponentiating the
endpoints gives the geometric-mean relation on the time scale, not an
individual-specimen prediction interval. It omits fitted-tau uncertainty,
replicate variance, heteroscedasticity, and model selection. Three
temperatures give one residual degree of freedom. Exactly/near-exact
lines, two temperatures, historical all-observation policy and VFT have
no interval in this version. A zero-width floating-point interval is not
certainty. All extrapolation uncertainty is conditional on the model
remaining valid, even far outside the measurement range.

## Explicit Maxwell-equivalent Tv, not integral viscosity

The operator may additionally enter a constant rubbery shear modulus G
in MPa, or a constant rubbery tensile E′ with explicit isotropic
incompressible G ≈ E′/3 approximation. The operator must confirm the
modulus is appropriate and no persistent equilibrium plateau is present.
As of the v2 prediction report (CX-25, Claude review F1), only
`fit:Maxwell:characteristic` with Maxwell source models is supported
for Tv. Single KWW, dual KWW, Prony component and other tau definitions
continue to support forecasts but withhold Tv; no observed 1/e opt-in
is implemented. Included saved fits with known nonzero or unverified plateau policies
are refused for the Tv proxy; zero-model policy does not establish that
relaxation is physically complete. A finite dynamic storage modulus is
not automatically the relaxation modulus. Nothing is inferred from
measurement frequency, metadata or sample identity.

Threshold: G(Pa) tau(Tv) = 10^12 Pa s, so
ln(tau_v/s) = ln(10^12) − ln(10^6) − ln(G/MPa).
For a positive slowing-on-cooling slope, solve
Tv(K) = m/(ln(tau_v/s)−b) (Arrhenius) or
Tv(K) = T0+B/(ln(tau_v/s)−A) (VFT).
Require a positive physical denominator and root, above the VFT singularity;
out-of-window values require explicit extrapolation permission. Report no
uncertainty interval for Tv and do not infer topology transitions.
This is the same explicitly labelled Maxwell-equivalent convention as
V1 for Arrhenius; VFT extends the algebra of the same proxy, not a
new validated physical criterion. The integral viscosity of KWW,
multimode, or plateau models requires a separate method and is not
computed here. Glass transition, degradation, temperature-dependent
modulus and mechanism changes can invalidate the extrapolation.

Primary examples of the conventional Maxwell proxy:
- *Design, Synthesis and Characterization of Vitrimers with Low Topology
  Freezing Transition Temperature*, Polymers 14 (2022) 2456,
  https://doi.org/10.3390/polym14122456 (Methods section 2.2).
- *Vitrimer ionogels towards sustainable solid-state electrolytes*,
  RSC Advances (2023), https://doi.org/10.1039/D2RA06829J
  (rubbery tensile/shear conversion in Maxwell proxy).

JSON export includes the displayed forecast, declared basis, original
source IDs, exclusions and definitions. CSV recalculates the same bound
request and refuses stale fits; forecast and Tv proxy have distinct row
kinds. Missing, withheld and unrepresentable values are blank. No data
are written into the database. Run the synthetic real-API smoke:
`python -m validation.kinetic_prediction_smoke`.
