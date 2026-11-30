# Advanced Relaxation workspace (development)

In VitriFit 2, fit individually reviewed relaxation curves in **Analysis**,
then open **Advanced Relaxation**. There are two append-only analyses; saved
results, source IDs, engine versions and settings are frozen. Existing fits and
processing revisions are never modified. Historical sources are explicitly
marked when their active masks have changed; reopening a result uses its
original data rather than silently recomputing it.

## Time–temperature superposition candidate

Select one sample, 2–40 distinct measured curves at two or more distinct
temperatures, using the same fitted model, tau component and plateau policy.
Replicates are allowed and remain separate. Select an explicit reference fit —
even where more than one replicate exists at the reference temperature.
Ineligible tau values (including unresolved legacy eligibility), duplicated
curves and unmatched fit observations are rejected; no curves are dropped.

Existing v1 TTSEngine convention: a_T = tau(T)/tau(ref), and t_reduced = t/a_T.
The data are **all retained measured points** from the original pinned masks,
not the fitter's downsampled predictions. The observed normalization is
G(t)/first retained G, not an extrapolated zero-time modulus. Absolute
mode keeps measured MPa (no vertical shift). Different reference times can
affect apparent overlap. Shift factors are model-derived; this initial workflow
does not optimize them against measured overlap or assume thermorheological
simplicity. In particular, changing KWW beta or relative multimode contributions
can disprove superposition even if fitted characteristic times align.

Every pair of shifted curves is evaluated on 128 equally spaced log-time grid
points over their common positive-time envelope; interpolation is linear in
log time, restricted to contiguous source rows, without extrapolation or
bridging excluded rows. Supported fraction reports the fraction of that
grid where both interpolations exist. With fewer than 2 supported grid
points, RMSE is unavailable (not zero). Relative RMSE divides by the largest
absolute supported modulus in either curve. These are descriptive metrics:
there is no universal threshold for validating a master curve. Zero-time
observations are retained in data and CSV; plots use a linear axis if
necessary. The sorted point collection is not a smoothed or averaged curve.

## Relaxation spectrum

Select a saved fit as an immutable measurement revision anchor; its model
parameters are not used in the inversion. The full measured absolute modulus
in MPa is used, without hidden preprocessing or resampling. The v2 solver computes a nonnegative, discrete ridge-regularized set of
weights on a logarithmic tau grid from half the shortest positive time to
five times the maximum time. Reconstruction is G(t) = G_eq + sum(w_j
exp(-t/tau_j)). Alpha is explicit (1e-6–100), 10–100 bins, tail offset disabled
by default. If enabled, the legacy tail-offset estimate is a heuristic
(last 5% of measured points subject to the kernel guard), not equilibrium
proof. With fixed alpha, the solver minimizes ||A w − y||² + alpha ||w||²
over nonnegative normalized weights by directly solving the augmented
least-squares system [A; sqrt(alpha) I] w ≈ [y; 0]. The grid, normalization
and objective are unchanged from the earlier solver. It independently checks
the stationarity/bound constraints (relative KKT violation ≤ 1e-9, scaled by
max(1, ||Aᵀy||∞)) and saves the solver identifier, objective and certificate
in each new result. Failed numerical certification is an explicit error,
not a regularization change or relaxation of reconstruction tolerance.
The certificate establishes numerical optimization, not validity of a physical
model. Earlier saved results remain unchanged and reopen without these new
diagnostics; v1's legacy SpectrumAnalyzer is unchanged. The spectrum weights
are in MPa, **not a density per log-time**. The weighted geometric mean is
not the peak relaxation time or the 1/e crossing. Out-of-window bins are
marked; neither regularized peaks nor a good reconstruction alone identifies
independent molecular mechanisms. Vary alpha and bin count via separate saved
sessions to assess sensitivity. Alpha is a discrete objective penalty, not normalized
against the count of retained points: the same numerical alpha need not imply
the same effective regularization for traces with different sample counts.

Both analyses support 8–20,000 retained points per curve, a deliberate
first-version resource limit. TTS also has a cumulative limit of 100,000
retained points per session, checked before computing pairwise overlap. Both require strictly increasing nonnegative
time and positive modulus. If the limit is exceeded, no silent subsampling is
performed. API routes:
- POST /api/advanced-relaxation/tts
- POST /api/advanced-relaxation/spectrum
- GET /api/advanced-relaxation (metadata only)
- GET /api/advanced-relaxation/{id} (saved results, source revisions, staleness)
- GET /api/advanced-relaxation/{id}/csv?section=points|overlap|weights (kind-specific)

The workspace exports complete JSON plus measured points and diagnostic
CSV tables. SQLite backups include both sessions and source associations.
This is an additive prototype, not a replacement for v1 or its publication
figure formats. Publication-quality export and master-curve spectrum
inversion require further validation.

### Tail-decision provenance (CX-28)

New saved spectra record the mean of the final max(1, floor(n/20)) retained
observations as a fraction of the first retained modulus, the number of those
points, the actual applied fraction, and the heuristic decision. A requested
tail offset strictly above 90% is **ignored** by the existing estimator; the
spectrum then assigns the residual response to decaying modes. At 90% the
heuristic is applied. Disabled subtraction is a separate decision. Neither a
zero offset nor a good reconstruction establishes zero equilibrium modulus.
The fraction of modal weight in bins beyond the last observed elapsed time
is descriptive, not an integral-viscosity fraction. No inference of viscosity
or Tv is implemented. Existing numerical fit convention is retained.

The saved JSON and new Tail diagnostics CSV expose the recorded decision.
Historical sessions lacking these fields remain readable, explicitly report
that provenance was not recorded, and are not recalculated or modified.
Run `python -m validation.spectrum_tail_smoke` for synthetic checks.
