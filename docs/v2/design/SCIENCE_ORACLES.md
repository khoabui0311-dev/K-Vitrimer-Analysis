# Independent TGA and FTIR mathematical acceptance cases (CX-15)

**Proposal/QA only, no runtime or standards conformance.** Owner selected
extrapolated onset + DTG, then a distinct tangent-at-max-DTG onset, minimal
smoothing, instrument-entered initial mass as reference and FTIR. CL-14/15/17/18
implement independently. This oracle imports no Claude or production algorithm.
Passing synthetic tests does not prove scientific applicability or calibration.

Run `python validation/science_contract_oracles.py --json` for all artificial
decimal inputs, exact fractions and validity/refusal statuses. Plain execution
checks 29 expectations (8 valid, 21 refusals). Relative tie tolerance 1e-9 is
an explicit proposal parameter, not a calibrated noise threshold. No real data.

## CL-18: operational tangent at observed maximum loss rate

- Declare temperature and mass units. For percent mass, explicitly provide a
  positive instrument-entered initial mass reference; never assume the first
  acquired point is 100%. The oracle uses supplied mass as-is (no normalization,
  rescaling or smoothing). Distinguish mg/°C and %/°C. Explicit K→C conversion.
- OLS baseline over a user-selected pre-loss window (>=4 points); subsequent
  DTG window >=5 points. Require one recorded gas and strictly increasing
  temperature throughout the whole combined span **including the gap**. No overlap.
- Three-point unequal-grid gradient: weighted mean of left/right secant slopes
  with opposite interval lengths as weights. Negative unique minimum under
  explicit relative tolerance, not first/last derivative row. Tangent through
  observed (Tp, mp): m(T)=mp+d_peak*(T-Tp). Intersect with the baseline.
- Conservative proposed guard: tangent steeper than baseline, intersection
  strictly after baseline end and before peak. Refuse invalid intervals,
  nonfinite/negative mass (retain original; flag baseline/zero issue rather than
  repair), missing gas, unit or mass reference. Review these guard proposals
  especially for near-zero baseline drift. No ISO/ASTM compliance claim.
- Synthetic peak 380 °C, row 14; derivative -43/800 mg/°C; baseline slope
  -1/2000, intercept 201/20; tangent intercept 1159/40; onset 75700/213 °C
  (~355.3991 °C). Two-window loss-fit onset is 36510/103 °C: distinct
  definitions, never alias. Kelvin + explicit percent copy preserves onset
  and peak temperature; derivative magnitude rescaled by declared mass reference.

## CL-17: FTIR band baseline, observed position and signed area

Minimal operational method proposed following CL-15 import. Explicit
wavenumber cm^-1, preserve original rows and order. Absorbance, fractional
transmission (0..1), percentage transmission (0..100): distinct definitions.
Bounded transmission checks are conservative proposals, not blanket claims
about measurement validity outside ideal ranges. Reject and explain, never clip.
No implicit conversion, normalization, global baseline correction, smoothing,
ATR correction or chemical peak assignment.

- Select two observed anchor points bracketing entire band (can be band
  endpoints), and inclusive band rows (>=3). Finite positive wavenumber,
  strictly increasing or decreasing; no implicit sorting/duplicate collapse.
- Straight line through anchors. Corrected feature is signal minus baseline
  for absorbance, baseline minus signal for transmission dips; a transmission
  dip is NOT absorbance. Position = positive unique interior observed maximum
  of corrected feature, tie tolerance explicit. Signed trapezoidal area using
  absolute local wavenumber widths; preserve negative residuals and flag them,
  not clip. Area/peak may eventually have separate validity policies; this first
  combined proposal refuses ambiguous/edge extrema.
- Irregular-grid fixture: absorbance peak 1018 cm^-1, height .5, signed area
  8.5 absorbance·cm^-1; reversed trace has different original row but same
  peak/area. Fraction and percentage-point transmission dip areas 4.25 and
  425, respectively; not absorbance-equivalent. Never pool mismatched signal,
  baseline or normalization definitions.
- Real spectra may need overlapping-band fitting and baseline corrections.
  No molecular species, reaction, calibration or peak assignment inferred.

## Acceptance

Claude implements on distinct branches and runs tests; Codex crosschecks
against this independent oracle, audits provenance, finite outputs, raw row
mapping, refusal behavior and historical record reproducibility. This does
not authorize adoption of proposal defaults or integration into #26/M1,
release, schema/workflow changes, or publication of research data.
