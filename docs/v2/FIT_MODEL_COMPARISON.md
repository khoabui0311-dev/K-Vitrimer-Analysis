# Compare saved relaxation models (CX-20)

In **Reliability**, select a saved analysis, select other saved models fitted
on the exact same curve revision (using Analysis first), and click **Compare
selected fits**. Compare 2–12 distinct run IDs. Models may differ in their tau
definition or plateau policy because this is a model diagnostic, **not** a
kinetic comparison. No optimizer is run and no primary analysis, result,
processing mask or stored score is changed.

Validation first requires versioned fit and engine provenance, the same
curve/revision, the original measured reference, and identical sampled
observation vectors in identical order. Each sampled row must match an
actual retained row in the pinned revision (downsampled data are supported).
The saved predictions are checked against the saved model parameters and
plateau using the existing conditional model equation, without optimizing.
Saved residual vectors must match observations minus predictions. The same
engine identity is required. No legacy evidence is invented. Historical
fits on the same exact revision can be inspected after retrimming; fits
from different revisions or specimens cannot be compared here.

Plots show the identical sampled normalized observations, each saved
prediction and each residual vector. The UI identifies raw retained versus
sampled row counts and reports fit flags and parameters. The displayed
scores are **new conditional diagnostics**, not the stored fitter scores:

- Omit the first normalization anchor (G/G_ref = 1) from scoring: it is
  fixed by construction, not an independently observed model error.
- Let n be the remaining number of sampled observations; RSS is their sum
  of squared normalized residuals; RMSE (MPa) = G_ref × sqrt(RSS/n).
  R² uses the mean of those same observations; undefined for constant data.
- Conditional Gaussian log-likelihood up to a common additive constant:
  n ln(RSS/n). k = number of free mean-model parameters + one fitted
  residual variance. A plateau fitted from the data adds one mean parameter;
  an externally fixed plateau adds none. A user-chosen plateau based on the
  same data is not accounted for by this simple count.
- Conditional AICc = n ln(RSS/n) + 2k + 2k(k+1)/(n-k-1), only if n > k+1.
  BIC = n ln(RSS/n) + k ln(n).
- If RSS is at or below the existing numerical floor (1e-15), likelihood
  scores are unavailable rather than spuriously finite. ΔAICc is computed
  only when every selected run has a valid score. No automatic winner.

These criteria assume a conditional independent homoscedastic Gaussian
residual model. The shared measured normalization anchor, correlated
errors, bounded or unidentifiable parameters and data-driven model choice
can violate the assumptions. Hence this is descriptive model assessment,
not calibrated model probability, proof of a physical mechanism, or
permission to pool different tau definitions in kinetics. No new model,
change to existing information-criterion conventions or automatic refit.

Endpoint: POST /api/analyses/model-comparison with JSON run_ids. It is a
read-only calculation despite POST, and refuses incompatible evidence
instead of resampling or mutating records.

Run from repository root:

```sh
python validation/fit_model_comparison_smoke.py
cd vitrifit2/web && npm run build
```

Synthetic acceptance exercises actual Maxwell, single/dual KWW and
Two-Maxwell saved fits, plateau counting, exact downsampled evidence,
independent score formulas, numerical and small-sample refusal, modified
evidence and historical revisions. Browser integration remains separate.
