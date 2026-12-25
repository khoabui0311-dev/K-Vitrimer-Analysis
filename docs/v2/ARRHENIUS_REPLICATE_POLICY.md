# Arrhenius regression in VitriFit 2

## Current policy: equal_temperature_mean_ln_tau_v1

After eligibility and the chosen per-sample temperature window, group
individual fitted relaxation times by **exact stored temperature in °C**.
No rounding, interpolation, or grouping tolerance is applied. A temperature
of 140.01 °C is not the same as 140.00 °C; validate nominal setpoints before
analysis. A future tolerance policy requires an explicit scientific decision.

For each temperature, compute its mean ln(tau/s) and fit an equally weighted
line versus 1/T in kelvin. Individual measurements are not replaced; they
remain visible and are exported alongside the mean and replicate count.
The standard error and 95% Student-t interval use the same regression
and n_distinct - 2 degrees of freedom. Two temperatures provide a slope only.
With three temperatures, df=1; even an exact line and zero-width interval do
not establish certainty. The interval is conditional on fitted tau and does
not propagate tau-fit uncertainty, unequal variances or residual correlation.

R² (means) is the regression coefficient of determination on the temperature
means. The separate R² (individual observations) measures 1 - SSE/SST of
the *same fitted line* against every eligible log-time; it is not a
second regression, may be negative, and is undefined when SST is zero.
Neither R² is shown with only two distinct temperatures. The CSV includes
the policy, grouping, R² basis, scores, replicate counts and degrees of freedom.
The publication legend names the fit policy when legends are enabled.

## Historical policy: legacy_all_observations_v0

Saved settings without an Arrhenius policy resolve to the historical
all-observation regression without a database rewrite. Historical
Comparison intervals use a different residual and quantile df, reproducing
old numerical behavior, and are explicitly labelled provisional. The UI
supports explicitly switching to the current policy before saving a new
comparison or figure. The default for new/API unpinned Arrhenius requests is
the current policy; external API consumers should pin arrhenius_policy
explicitly for reproducibility.

This change applies only to v2 Arrhenius. VFT, Eyring, empirical Van't Hoff
and the v1 engine are unchanged. In eligibility reporting, each run has
one primary exclusion reason; the temperature-window check precedes the
out-of-time-window tau check.

## Which fits may share one line

`vitrifit2/kinetic_rules.py` holds one rule set for the Workbook, the Kinetics step, Compare, kinetic windows
and new kinetic figures. It applies per sample and to new calculations only.

| Selection | Result |
|---|---|
| Zero, Fit and Fixed plateau policies in one line | Refused |
| Two fits of one workbook dataset, also from earlier revisions | Refused, also in the Material Matrix |
| Fixed plateau with different values | Calculated, with a note beside the result |

A regression saved before these rules is never recalculated or rewritten. Compare opens it with a note.

A test temperature entered in K in the Workbook is converted by decimal subtraction, so 393.25 K and 120.1 °C
are one temperature group. Fits saved earlier keep the temperature that was stored with them.

The Material Matrix groups by fit method and recorded conditions. Dataset IDs, digests, column mappings and the
time at which assumed units were acknowledged identify a source and do not separate groups.
