# Fit Reliability in the VitriFit 2 workspace

From Analysis, select **Inspect fit reliability**, or use the Reliability
tab to open any saved fit. The workspace shows residuals, optimizer
evidence, parameter local standard errors, full covariance and plateau
information. For Two-Maxwell, every starting guess and its outcome is
retained, including the lowest RSS solution and near-best time spread.

New runs persist `results.reliability` (schema v2-fit-evidence-1) with
algorithm identity, software and numerical library versions, explicit
mask preprocessing, normalized residuals, covariance parameter ordering
and optimizer results. Non-finite covariance/SE is represented by null
(unavailable), not zero. Local uncertainty is conditional on fit model
and error assumptions; the optimizer spread is not a confidence interval.

Two-Maxwell sensitivity compares the **original saved primary fit**
with all retained points before downsampling and the first 80%/60%
of the primary fit time span. Original loading origin, reference modulus,
pinned mask and plateau policy stay fixed. This is descriptive sensitivity;
20% is a review threshold, not a pass/fail test. The checks never change
the primary fit, trimming state, or kinetics selection. Historical fits
without evidence cannot acquire retrospectively invented evidence; create
a new fit explicitly instead. A historical fit with valid saved evidence
can still be reviewed: the original revision, not the current mask, is used.

Each review creates a separate, append-only record in
`fit_reliability_reviews` with its original run/revision ID. This table
is added on opening existing databases; old results are not rewritten.
The backup includes the new table in the SQLite snapshot. Reopen past
reviews using the selector and download their evidence as JSON.
Baseline and review engine identities are explicit.

API:
- GET /api/analyses/{run_id}: primary evidence in results.reliability
- GET /api/analyses/{run_id}/reliability: saved reviews newest-first
- POST /api/analyses/{run_id}/reliability: compute and append a review

Sensitivity is limited to Two-Maxwell in this milestone. No new fitting
model, Arrhenius policy, or automatic trim behavior is introduced.
