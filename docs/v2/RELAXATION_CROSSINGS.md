# Observed and modeled relaxation-threshold comparison

Open a saved kinetics comparison, then use **Observed vs modeled relaxation threshold time**. Select an explicit remaining normalized modulus fraction: 1/e, 2/e, 1/2 or 1/10. The fraction multiplies the **first retained measured modulus**; there is no plateau subtraction. This is a diagnostic comparison, not a new kinetic fit or a saved tau-definition change.

## Observed, modeled and intrinsic time are different

- For retained measurements beginning at original elapsed time t_ref with modulus G_ref, a threshold is f G_ref. An observation-based interval is t_cross − t_ref, with linear interpolation on modulus vs elapsed time between the two adjacent original rows. The exact bracket indices, times and moduli are reported. The reported crossing is interpolated, not a direct observation at that exact time.
- For multiple downward crossings or a later rebound above threshold, return **ambiguous**. When a crossing bracket spans even one excluded original row, return **masked_bracket** (conservative even if a bracket endpoint equals the threshold). Other internal gaps remain counted and may hide unobserved behavior. Nonfinite/nonpositive modulus, nonfinite/negative or non-increasing retained time, or fewer than two retained observations are invalid.
- **not_reached** means all retained observations exceed the threshold. A separate plot marker at the retained-window duration is an observation-end marker, not a measured tau or a universal physical lower bound. No extrapolation fills a missing value.
- For verified saved model parameters, solve q + (1−q) F(t)/F(t_ref) = f in the retained elapsed-time span, where q = G_plateau/G_ref and F is the relaxation model decay. This is a full-curve model root, not a time parameter of one branch. For a zero-plateau KWW, t_cross = (t_ref^β − τ^β ln(f))^(1/β); the interval differs from the characteristic τ when β differs from 1 and t_ref is nonzero. A nonzero plateau changes the target. A model at or above the threshold in its asymptote has no finite crossing. A model root within a masked gap is labeled separately. Numerical or out-of-span roots are withheld.
- Intrinsic selected τ is a verified model parameter. It can be optionally shown as a distinct symbol, but it is not an observed threshold interval. No model ranking, regression, component identification, extrapolation, integral viscosity or Tv is inferred.

## Eligibility, provenance and display

The comparison uses the parent's selected run IDs and temperature bounds. A parent temperature-window exclusion withholds both observation and model outcomes. A fitted-tau eligibility exclusion (e.g. unresolved component time) withholds the model root and intrinsic tau, **but not the independent raw crossing**. A historical/unverified fit can likewise have an observed crossing; its modeled values remain unavailable.

Model evidence must agree with the pinned parsed revision, normalization reference, original elapsed-time coordinate, fit vector, ordered components, versioned optimizer evidence and claimed selected tau. This does not re-read the original instrument byte hash or establish physical validity. Every selected revision is checked for staleness, including excluded runs. Maximum 500 fits and 500,000 original rows processed; oversize requests refuse, not truncate.

The plot uses individual markers by sample and outcome; no connected curves. Switch Celsius / inverse Kelvin, linear / log time, and optionally show intrinsic tau. Table lists every run, status, time origin, threshold, fit plateau convention, bracket evidence and recorded warnings.

## HTTP/export

GET `/api/comparisons/{id}/relaxation-crossings?threshold=one_over_e`

Valid threshold IDs: `one_over_e`, `two_over_e`, `half`, `ten_percent`. JSON report is versioned and includes exact run/curve/revision IDs, parent settings and all outcomes. GET `/api/comparisons/{id}/relaxation-crossings.csv?threshold=...` gives one row per source with distinct observed/model/parameter columns, explicit status/reason, blank unavailable values, zero-based bracket rows and spreadsheet-safe strings. CSV rechecks the same threshold and current source revisions; browser JSON exports the displayed report. No persistence is changed.

## Validation

Run `python -m validation.observed_crossings_smoke`. Generated fixtures exercise the actual API, four model types, independent analytical KWW and Maxwell roots with truncated references, mixture roots substituted into independent decay functions, plateau-dependent refusal, masked gaps, rebound/recrossing, window-end outcome, legacy and tampered fit evidence, unresolved fit with observed crossing, CSV parity, stale and immutability guards.
