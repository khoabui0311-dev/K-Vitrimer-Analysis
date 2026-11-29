# Same-sample kinetic temperature-window comparison

Open a saved kinetics comparison in Comparison and choose **Same-sample kinetic temperature windows**. Select one sample with at least two distinct retained temperatures; enter 2–6 explicit inclusive intervals, with Arrhenius or VFT per interval. The same interval may be fitted by different models; duplicate interval/model pairs are refused. All bounds must lie within the parent's retained measured range. A parent exclusion cannot be recovered by a new window; reopen/save a different comparison if a larger source selection is required.

## Evidence and scientific policy

- The saved source selection is reopened under its recorded settings; stale selected fit revisions (including excluded runs) refuse the request. The current comparison engine is reused; saved stress-relaxation curves are **not refitted**, changed, or overwritten. Each included run records its immutable analysis and revision IDs. These are fit snapshots, not independently re-read raw file hashes.
- Arrhenius independently fits ln(tau/s) vs 1/T(K) with equal weight per exact stored temperature mean, even if the parent's historical policy used individual observations. Apparent Ea = slope × R / 1000 in kJ/mol. Replicate counts are reported; the observations diagnostic and regression R² have different bases. Two distinct temperatures provide a slope only; no R² or CI. With three temperatures there is only one residual degree of freedom. Near-exact lines have no estimated CI. Conditional Ea CI does not propagate relaxation-fit uncertainty, heteroscedasticity, replicate spread or window-selection uncertainty.
- VFT uses the existing per-observation log-time least-squares engine, requires at least four distinct temperatures, and warns when fewer than five. Its A is dimensionless (ln(tau/s)), B and T0 are Kelvin. No VFT parameter CI or apparent Ea is computed here.
- All retained parent tau points are shown as open circles (including ones outside every new interval), exact temperature means as window-colored diamonds, fitted curves only across each window's actual retained endpoints. No extrapolation or invented measurements. An empty or insufficient-data window has explicit status and no fitted curve.
- Intervals are inclusive, including a shared boundary temperature. All geometrically overlapping pairs are reported, with exact shared source IDs and counts. Even disjoint windows need not be statistically independent experiments. No automatic breakpoint, significant slope difference, model ranking, transition temperature or molecular mechanism is inferred. R² is not a model-selection score, especially when the data or weights differ.

## API

POST `/api/comparisons/{id}/kinetic-windows` with:

```json
{
  "sample_id": "<saved sample ID>",
  "windows": [
    {"model": "Arrhenius", "min_c": 50, "max_c": 80},
    {"model": "Arrhenius", "min_c": 100, "max_c": 140}
  ]
}
```

Bounds above are illustrative synthetic temperatures, not recommended physical regimes. The JSON response is versioned and includes parent settings, source observations, parent exclusions/warnings, per-window membership and revision IDs, distinct temperature counts/means, status, fit parameters/conditional Ea interval, diagnostics and fitted coordinates. POST the same request to `/api/comparisons/{id}/kinetic-windows.csv` for UTF-8 BOM long-format CSV. `row_kind` separates window summaries, parent-excluded fits, source membership, Arrhenius temperature means and fitted lines; model coordinates never masquerade as source observations. CSV recalculates the same request (stale refusal), while browser JSON exports the displayed report.

## Validation

`python -m validation.kinetic_windows_smoke` uses only generated synthetic relaxation curves, actual v2 persistence, and the FastAPI TestClient. Independent centered least-squares covariance verifies each Arrhenius slope/CI and endpoints; known synthetic VFT parameters, overlap boundaries, empty/one/two-temperature windows, legacy-parent policy, missing parent VFT fit, invalid input, CSV parity, and stale/immutability guards are tested.
