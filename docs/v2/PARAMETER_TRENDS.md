# Revision-verified relaxation parameter trends

In **Comparison**, open a saved kinetics comparison, then choose **Relaxation parameters vs temperature — Load verified parameters**. This read-only diagnostic uses the same explicit saved run selection, tau definition, eligibility policy and per-sample temperature windows as the parent. It does not run a relaxation fit or a kinetic regression. It is intentionally on demand because it verifies the saved fit and pinned revision rather than merely plotting stored scalar fields.

## What is plotted

- Selected characteristic/fast/slow tau (s) from the verified model vector; the chosen component must agree with the stored tau and definition.
- Single KWW beta, dual KWW beta-fast/beta-slow, fast and slow characteristic times and the fast branch fraction at the **model time origin**. Maxwell and Prony have no fitted KWW beta; unavailable parameters stay null.
- Reference modulus (MPa) at the first retained observation, declared/fitted plateau modulus (MPa), and plateau/reference ratio. Reference time is reported; the reference modulus is not necessarily an instantaneous or rubbery plateau modulus. Fixed and zero plateau are model assumptions.
- Descriptive R² and normalized RMSE excluding the fixed normalization-reference observation, computed on the saved sampled fit data rather than the full retained curve.

Choose temperature (°C) or inverse temperature (1000/T in K⁻¹). Log parameter axes are allowed for strictly positive time and reference-modulus metrics. Independent markers preserve replicates at identical temperatures; no connecting curves, smoothing, temperature grouping/averaging, scientific model ranking or new fit uncertainty. Separate series by sample ID, model, plateau mode and declared fixed plateau value. Open diamonds identify recorded fit or eligibility warnings. Fast/slow ordering does not identify branches across temperatures, and does not establish a molecular mechanism.

## Verification and eligibility

Only sources retained under the parent's **tau** eligibility rules are candidates. Consequently this plot does not represent an unbiased set of all possible beta or modulus measurements. Parent-excluded fits remain explicit rows with null plotted metrics. Current revision checks include all selected runs, even excluded or unverified ones.

A candidate must satisfy the existing same-revision saved-fit evidence verifier: correct version/engine identity, mask, normalization references, sampled observations and predictions, residuals, plateau convention, and parameter names. The saved tau definition, selected component/value, KWW bounds, and fast/slow ordering are then checked explicitly. Inconsistent or historical evidence is withheld with a reason. The stored parent tau is audit-only if a candidate cannot be verified. Raw instrument file hashes are not independently re-read by this diagnostic; it checks parsed pinned revisions and saved fit evidence. Fit verification is not physical validity or identifiability.

## Export

GET `/api/comparisons/{id}/parameter-trends` returns the versioned report, parent settings, metric catalog, plot groups, and exactly one row per selected run. The row includes run/curve/revision IDs, specimen identity, model, temperature, reference time, status, reasons, recorded flags, stored parent tau (when eligible), and verified values. GET `/api/comparisons/{id}/parameter-trends.csv` re-verifies the source selection and writes UTF-8 BOM CSV (blank unavailable values, spreadsheet-safe text). Browser JSON exports the displayed report. A stale selected revision refuses both endpoints; no source data or comparison settings are modified.

## Synthetic acceptance

`python -m validation.parameter_trends_smoke` exercises the actual FastAPI, persistence and four relaxation models. It checks mixed plateau groups and replicate retention, model-specific parameters, independent reference/RMSE/R² checks, tampered or missing evidence, excluded source runs, empty/all-unverified reports, exact CSV rows, immutable snapshots and stale refusals. It uses generated data only.
