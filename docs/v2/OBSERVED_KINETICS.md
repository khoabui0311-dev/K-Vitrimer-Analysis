# Observed-only threshold kinetics (CX-27)

Open a saved kinetics comparison, then **Observed-only threshold kinetics (Arrhenius)**. Load the source selection, choose one sample, choose 1/e, 2/e, half or 10% remaining normalized modulus, and define one to six inclusive temperature windows within the parent's selected temperature range. Confirm comparable specimen, measurement protocol and retained-reference convention. The default first window is the full parent range; split windows explicitly. Thresholds are analyzed separately, never pooled.

## Definition and independence

The selected source run IDs serve only to locate unique current measured curve revisions. The parent temperature windows remain binding. No saved fitted tau value, modeled crossing, fit eligibility flag, plateau estimate or other fit parameter enters the observed result or regression. A valid raw crossing can therefore be used even if a fitted time was unavailable or flagged outside the measured interval. This does not change any previous fit or comparison settings.

The interval is from the first retained measured modulus (not extrapolated G(0)) to the chosen fraction of that modulus. CX-26's raw crossing method is used directly, with linear interpolation between consecutive original rows, original elapsed time, and exact bracket/time/modulus evidence. No plateau subtraction. Missing/not-reached, rebound/multiple crossings, invalid observations and a masked crossing bracket are excluded. No extrapolation or substitution of the end-of-window duration. Other internal mask gaps and differing retained reference times warn. Censored outcomes are explicit in membership; this is a complete-case descriptive regression, not a survival model, and missing crossings may bias the slope.

## Regression

For each exact stored temperature T in Kelvin, mean the **ln(observed interval/s)** across its included replicates. Use one equally weighted mean per distinct temperature. Fit a centered OLS straight line against x = 1000/T. Apparent Ea (kJ/mol) = R (J/mol/K) × slope against x; the response is the natural logarithm of a reference-relative threshold interval, not a fitted characteristic time. R² for the means and descriptive R² for individual observations are reported separately. With two distinct temperatures only report the slope (no R² or CI). With three or more, use the conditional Student t interval from residual degrees of freedom n_distinct − 2 and the centered predictor sum of squares. Nearly exact/zero-residual lines do not provide a calibrated CI. No propagation of observation/interpolation errors, unequal variance, replica variability, selection or model/window uncertainty. Nonpositive slopes warn rather than being forced positive.

Curves are drawn only across actual included measured endpoints; no line outside a window's measured range. Overlap lists shared runs and counts. No automatic change point, mechanism assignment, model ranking/significant slope difference, viscosity or Tv.

## API and exports

GET `/api/comparisons/{id}/observed-kinetics-catalog` lists sample identities, parent-selected temperatures (these are not necessarily valid crossings) and supported threshold IDs.

POST `/api/comparisons/{id}/observed-kinetics`:

```json
{
  "sample_id": "<saved sample ID>",
  "threshold": "one_over_e",
  "windows": [{"min_c": 50, "max_c": 80}, {"min_c": 100, "max_c": 140}],
  "confirmed_comparable": true
}
```

Bounds are illustrative synthetic values; not prescribed experimental ranges. IDs: `one_over_e`, `two_over_e`, `half`, `ten_percent`. A maximum of 500 saved runs and 500,000 original rows for the chosen sample; any selected stale revision, including another sample or a parent-excluded run, refuses. Raw parsed revisions and masks are read, not the instrument file byte hash.

Same POST body to `/observed-kinetics.csv` produces spreadsheet-safe UTF-8 BOM CSV with separate `window_summary`, `source`, `temperature_mean`, and `fit_line` row kinds, exact IDs and brackets, inclusion/exclusion reason, and parent windows. The displayed JSON contains all source evidence and overlap details. CSV revalidates the source revisions and recomputes rather than reusing potentially stale data.

Run `python -m validation.observed_kinetics_smoke`: synthetic exact crossing brackets and independent centered OLS/covariance/R², unequal replicates, two regimes and all thresholds, missing or flagged fitted tau, near-exact and nonpositive slope, censor/mask/rebound/invalid/overlap/empty/one/two-T outcomes, CSV parity, wrong-mode/bounds/duplicate/stale refusals, read-only immutability.
