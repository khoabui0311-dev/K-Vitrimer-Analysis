# Rheology extensions: amplitude sweeps, LVR and frequency sweeps

**RHEO-01 development build.** Open **Workbook → Rheology** from Quick Analysis
or from a selected sample in Research Workspace. Sample Profile → Rheology
still opens existing CSV analyses and their original instrument files. Scientific
qualification is pending.

### Using the workbook

1. Import a table, then map the shear amplitude or frequency and both shear
   moduli. Declare the original units. Use one specimen, temperature and
   geometry per sweep. Keep any instrument channels in the source workbook.
2. Drag to select a row interval and click a point to mask or restore its
   original workbook row. For amplitude screening, choose a reference with
   at least three points and leave higher test amplitudes. An empty selection
   uses the lowest five amplitudes. The optional G′ slope is an unweighted
   descriptive fit and leaves the median reference unchanged.
3. Save a revision to the sample, or pin a temporary result for comparison.
   Open another sweep to overlay matching axes. Check a frequency sweep
   against a pinned or saved strain sweep at individual measured frequencies.
   Missing conditions and stress-only evidence cannot verify applied strain.
4. Choose display units and axis scales, then send the curves to Figure Studio.
   Saved revisions retain original workbook rows, masks, canonical values,
   thresholds and engine identity. Figure Studio saves the displayed settings
   separately and checks project curves against their source revisions.

[Library pins](../vitrifit2/rheology_vendor/pins.json) identify the exact
single-file copies. The workbook uses the shared WB-IMPORT-01 snapshot contract,
KPA-NUMERIC-01 cell parsing, optional ANA-OLS-01 reference slope, GI-GEOMETRY-01
and GI-PICK-01 interaction, PUB-FIGURE-01 sizing and PUB-PREFLIGHT-01 advisory.
RHEO-01 owns both sweep calculations and condition matching. Changes to vendor
code belong upstream, followed by regeneration, exact copying and a pin update.

### Scope of the specification

The broader requirements below include future work. RHEO-01 uses manual
condition declarations and quality flags. It adds no instrument-specific
metadata parser, shift model or time-domain transform.

## Amplitude/strain sweep (LVR)

Import strain or stress amplitude, frequency (Hz or rad/s), temperature,
G', G'', tan(delta), torque/force, instrument geometry, normal force,
equilibration time, acquisition direction and repeat number. Distinguish
shear strain gamma from tensile strain epsilon; do not silently interchange
G' and E'. Record frequency and geometry for every sweep.

Compute a candidate initial plateau from a user-reviewable strain range.
Flag insufficient plateau points, noise floor, instrument limits, slippage,
nonmonotonicity, damage, and drift. Define configurable LVR departure
threshold (e.g. 5% deviation of G' from the low-amplitude reference);
this is a convention, not a universal physical boundary. Record threshold,
baseline selection, uncertainty and all user overrides. Optionally assess
G'' and tan(delta) changes.

Store LVR as a function of temperature **and frequency** and of the
specific specimen/geometry, not just a single scalar per sample.

## Temperature validation

If a relaxation or oscillatory experiment uses a specified strain, compare
it to LVR measured under compatible conditions. States:
- `verified_oscillatory_lvr`: matched temperature, frequency, strain mode,
  geometry and specimen/material state, with sufficient data quality.
- `outside_measured_lvr`: matched conditions and amplitude above boundary.
- `not_directly_verified`: missing/incompatible evidence, including
  unmeasured intermediate temperatures.

Two endpoint sweeps at 40 C and 180 C do **not** prove that the same
amplitude is in the LVR for all intermediate temperatures; boundaries can
be nonmonotonic near Tg, Talpha, Tni, physical transitions and exchange.
Interpolation can be displayed as exploratory only, with an explicit
unverified label. Step-strain stress relaxation is not identical to
oscillatory amplitude sweeps; report oscillatory LVR as supporting
evidence, not proof of linear step-strain response.

## Frequency sweep

Import angular frequency omega (rad/s) or f (Hz), convert using
omega=2*pi*f, temperature, strain/stress amplitude, G', G'', tan(delta),
complex viscosity, geometry and metadata. Preserve original units.
Compute tan(delta)=G''/G' only where physically/numerically valid.
Compute |eta*|=sqrt(G'^2+G''^2)/omega only for omega>0.
Detect G'=G'' crossover only within the observed domain; never
extrapolate an unseen crossover without explicit model and warning.

Provide log-frequency and log-modulus plots, temperature overlays,
replicate comparison, and publication figure presets. Cross-check
frequency-sweep strain against compatible LVR evidence.

## TTS and time-domain comparison

Offer horizontal/vertical shifting with user-reviewed reference
temperature, shift factors, overlap metrics, provenance and
thermorheological-simplicity warnings. CANs, LCEs and multiphase
systems may violate simple TTS. Compare frequency-domain moduli to
time-domain relaxation only with an explicitly defined linear
viscoelastic transform, consistent units, strain mode, and documented
regularization; never equate E(t) with G(t) without constitutive
assumptions.

## Required tests

1. Known-plateau synthetic strain sweep with 5% threshold and noise.
2. No plateau / noisy low-strain data -> indeterminate, not false LVR.
3. 40 C and 180 C pass but 100 C missing -> not directly verified.
4. Matched temperature but different oscillatory frequency -> not directly verified.
5. Step-strain relaxation -> advisory oscillatory LVR only.
6. Hz/rad/s conversion, Pa/kPa/MPa conversion and invalid zero omega.
7. Frequency-domain crossover interpolation only within observed bracket.
8. Round-trip raw files, preprocessing metadata, publication figure style.
