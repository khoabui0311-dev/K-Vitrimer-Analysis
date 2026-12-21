# Shared kinetic eligibility (development)
This change targets the browser workspace, not the Streamlit release. The
scientific fit equations, fitting window, original data and existing
publication styling are unchanged. It addresses S4, D1 and D3 in issue #6.

- For a given saved run selection and independent inclusive temperature
  windows, Comparison, Arrhenius/VFT and Eyring use the same eligibility
  function. Excluded IDs and reasons are returned rather than hidden.
- New fits persist the structured `tau_outside_window` reason independent
  of warning wording. For legacy fits, use the exact historical message or
  reconstruct the original any-component rule from available fit parameters
  and times; otherwise expose an unverified-eligibility warning.
- Multiple fits of the same curve are not independent observations.
- Empirical Van't Hoff uses observed reference modulus, not tau. A tau
  warning alone is not a reason to exclude a modulus observation.
- Figure Studio displays eligibility metadata alongside the unchanged
  publication artwork; saved comparison CSV retains all rows and adds
  explicit eligibility, reason and warning columns.

Use `POST /api/figures/eligibility` with a FigureDraft or
`GET /api/figures/{figure_id}/eligibility` for a saved figure; these give
the same eligibility decision used by rendering. They do not claim
that a regression is identifiable or that the minimum number of points
is sufficient for a physically meaningful fit.

The replicate-confidence-interval policy (S3), weighting and uncertainty
propagation are deferred to a separately reviewed numerical change.
