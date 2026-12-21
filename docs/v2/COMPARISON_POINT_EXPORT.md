# Saved curve points CSV (CX-18)

In **Comparison**, save a curve comparison and select its saved name, then
click **Download saved curve points CSV**. Import the UTF-8 comma-separated
file into Origin or Excel. The existing summary CSV is unchanged and still
contains per-run results and configuration JSON.

- Every canonical parsed measurement is exported in saved series order,
  including excluded points. `series_ordinal` is 1-based; `original_row_index`
  is 0-based within the parsed curve, not a physical spreadsheet/file line.
  Filter or group by series ordinal and `included` to reproduce each plot.
- `time_s` retains the instrument time origin, `observed_modulus_mpa` is
  in MPa, and `normalized_modulus` is dimensionless G/G_ref, where G_ref
  is the first retained measurement of that saved revision (also used for
  excluded points). No interpolation, re-fitting or pooled normalization.
- For a verified fit, prediction columns contain the saved normalized
  prediction and its dimensional counterpart only at the exact saved fit
  sampling rows. For long curves, CX-21 requires verified sampling evidence
  (policy, counts, reference and endpoint, normalized observations and
  residuals); retained but unsampled points have blank predictions, as do
  excluded rows. `fit_absolute_status=available` with `included=True` and
  blank prediction cells indicates a retained but unsampled row. Matching is
  by exact retained-row ordinal, even when an excluded row shares a time.
  If fit references, sampling evidence, observed vector or times are
  missing/inconsistent, both fit columns are
  blank with an explicit `fit_absolute_status` explaining why; observations
  remain exportable. A blank field is not zero.
- Source/sample/run/revision IDs and the verified original-file SHA-256
  identify local source provenance. This verifies the original stored upload;
  it is not a new parse or independent certification of instrument accuracy.
  `is_current` reports whether the pinned revision was active when the
  analysis catalog was read during export; historical observations and fit
  are not replaced after retrimming.
- Export refuses invalid observations/reference, missing or corrupt source,
  non-curve mode, or more than 100,000 total rows rather than truncating data.
  Split large exports into smaller saved sessions. Text that might be read
  as a spreadsheet formula is prefixed with an apostrophe; negative numeric
  measurements remain numeric.
- Endpoint: `GET /api/comparisons/{comparison_id}/points.csv`; UTF-8 BOM,
  CSV attachment, no-store. It is local to the existing application. Do not
  publish private source names, hashes or measured values from a local export.

Synthetic acceptance (from repository root):

```sh
python validation/comparison_curve_points_smoke.py
python validation/comparison_downsample_smoke.py
python validation/comparison_absolute_overlay_smoke.py
cd vitrifit2/web && npm run build
```

The acceptance uses temporary stores and checks row-level dimensional and
normalized values, historical revision re-open, fit refusal, exact saved order,
formula guard, original-source integrity and absence of changes to the old
summary CSV. Full integrated Chromium smoke is a separate gate.
