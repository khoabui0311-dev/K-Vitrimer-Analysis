# Saved kinetics plot CSV (CX-19)

In **Comparison → Kinetics**, calculate and save an Arrhenius or VFT
comparison, then select the saved comparison and click **Download saved kinetics
plot CSV**. The existing summary CSV and curve-point CSV remain distinct.

Import the UTF-8 comma-separated file into Origin or Excel, group by
`sample_id`, and filter `row_kind`:

| Row kind | x | y | Meaning |
| --- | --- | --- | --- |
| observation (included) | x_1000_per_k | ln_tau | Saved fitted relaxation-time observation used in the kinetic analysis |
| observation (excluded) | x_1000_per_k | ln_tau | Saved observation excluded by the temperature window or eligibility rule; never a fit input |
| temperature_mean | x_1000_per_k | ln_tau | Equal-weight Arrhenius regression input: arithmetic mean of log-times at an exactly equal measured temperature |
| model_line | x_1000_per_k | ln_tau | Computed model prediction, not a measurement; only inside each sample's retained measured range |

The x coordinate is 1000/T with T in kelvin; y is ln(τ / s). The plotted
quantity for an observation is an analysis-derived tau, not raw instrument
data. The `observed_tau_s` column is blank on means and model predictions.
Excluded observations with no positive finite tau have blank y/tau
rather than an invented value. A blank field is not zero.

The selected session's exact run IDs, revision IDs, tau definition, kinetic
model, temperature windows and Arrhenius weighting policy are used. The
existing kinetic comparison engine is re-evaluated on those inputs (no new
relaxation fits, no new fitting method, no inference or extrapolation).
This is not a frozen historical kinetic solver output; an engine-version
change could change a recalculated result. Stale relaxation analyses,
inconsistent selections, wrong mode and exports exceeding 100,000 total
rows are refused, with no partial CSV. The existing summary CSV remains
available for historical/stale provenance.

Sample fit diagnostics accompany its rows: retained window, fit/warning status,
counts, Arrhenius slope/intercept/Ea, available CI/df and R² basis, or VFT
A/B/T0. The uncertainty limitations are explicit; tau-fit uncertainty is
not propagated, and the historical all-observation CI is provisional.
Two distinct Arrhenius temperatures give only a two-point slope; R² and CI
are blank. An unsuccessful fit gives no model-line rows. VFT does not
produce Arrhenius means or activation energy. Values are conditional on
the selected inputs and eligibility rules, not evidence that one mechanism
is physically correct. Retain the conditions and source records locally;
no private experimental data are included in the repository tests.

Endpoint: GET /api/comparisons/{comparison_id}/kinetics.csv (UTF-8 BOM,
attachment, no-store, spreadsheet formula guard). Run:

```sh
python validation/kinetic_plot_export_smoke.py
python validation/comparison_curve_points_smoke.py
python validation/comparison_absolute_overlay_smoke.py
cd vitrifit2/web && npm run build
```

Validation uses only synthetic observations and an isolated temporary store.
Actual integrated browser acceptance remains a separate gate.
