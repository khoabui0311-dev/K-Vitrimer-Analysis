# Absolute stress-relaxation overlays (isolated CX-17 candidate)

Existing Comparison → curve overlay gains a display-only choice between
normalized G/G(ref) (unchanged default) and original modulus in MPa. This
is not the pending M1 registry or a new scientific definition. The saved
comparison settings optionally store `curve_display: "absolute_mpa"`;
older sessions default to normalized. This does not change selected analyses,
their time origin, fit, individual masks, kinetics or publication figures.

The API keeps existing normalized arrays and retained `modulus_mpa`; it
also returns excluded dimensional observations, the actual first-retained
reference time and modulus, and an optional dimensional fitted prediction.
Only multiply a stored normalized prediction by its **own** saved reference
modulus when revision ID, positive reference modulus, time origin, and every saved fit time and normalized observation
agree with the pinned retained revision. CX-21 supports the fitter’s
explicitly downsampled subset: exact increasing row identity, reference and
endpoint, known sampling policy/counts, and matching residual evidence are
required before a partial saved fit can be converted. All retained raw
observations are plotted; saved predictions occur only at saved fit times. Otherwise retain measured data and provide an explicit
`fit_absolute_status`, with no dimensional fit. Nothing is estimated from
a filename, current live form or another sample. Existing normalized saved
fit output is not recomputed. Retained/excluded observations use separate
markers; fit lines are model predictions, not measured interpolation.

Comparing absolute values does not establish experimental comparability:
check DMA vs rheology (E vs G), geometry, strain, acquisition conditions and
units. No conversion between modulus definitions, normalization of geometry,
aggregation, or automatic scientific conclusion. A fitted line represents a
saved model, not proof of the material physics.

Validation:
- `python validation/comparison_absolute_overlay_smoke.py` — actual FastAPI
  requests on temporary synthetic samples with distinct MPa and individual
  leading/interior trimming; nine inconsistent or absent fit pins refused;
  three saved display roundtrips; unchanged records and fixed-temperature
  comparison.
- `node --test vitrifit2/web/src/comparisonCurveDisplay.test.mjs` — six
  display-logic regression tests.
- `python validation/comparison_downsample_smoke.py` — actual two long curves
  (linear/logarithmic sampling), exact retained subset indices and dimensional
  predictions, 12 refusal scenarios, point CSV regression and historical reopen.
- Web production build compiles; real Chromium browser acceptance remains
  outstanding. No private research data, workflow, migration or main change.
