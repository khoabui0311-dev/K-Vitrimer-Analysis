# Rubbery Network Density (conditional estimate)

The new **Network Density** tab is a read-only analysis adapter for reviewed,
saved `thermal_csv_v1` DMA temperature ramps (extensional E′) and
`rheology_csv_v2` isothermal frequency sweeps (shear G′). Select one
experiment, visually inspect storage and loss moduli, then box-select or enter
a measured coordinate window. No transition is located automatically.
Recorded contradictory deformation modes are rejected using case-insensitive physics-bearing words (e.g. DMA shear sandwich, torsion rectangular, uniaxial tension), not exact free-text labels. Mixed labels containing an incompatible deformation family are conservatively rejected. Unrecognized or missing mode metadata requires operator review; this is not an automatic instrument-geometry classifier. Previously saved estimates with incompatible modes cannot reopen as verified results.

## Equations and units

For each measured observation, the ideal affine rubber-elasticity relation is
`ν_app = G′/(RT)` for shear, or `ν_app = E′/(3RT)` for extensional data under
the isotropic, approximately incompressible assumption. T is in kelvin,
modulus in Pa, R = 8.31446261815324 J mol⁻¹ K⁻¹, ν in mol m⁻³.
DMA uses each measured temperature rather than an arbitrary nominal T.
Frequency sweeps use the recorded isothermal measurement temperature;
if absent, the operator must explicitly supply it, and the provenance records
that origin. Existing recorded temperatures cannot be overwritten.
Frequency is displayed in Hz after conversion from the saved rad/s array;
indices refer to the ordered saved analysis, not original CSV line numbers.

If the operator supplies bulk density of the same specimen/state in g cm⁻³,
the apparent mass per effective strand in g/mol is
`M_c,app = 10^6 ρ_g/cm³ / ν_app`. No mass density is assumed.
Report the median of the pointwise ν and M_c estimates independently, and the
observed min–max ranges. These are descriptive window sensitivity, not
replicate statistics or confidence intervals. No interpolation is used.

Scientific grounding (primary research):
- [Gelation of PU elastomers: rheological characterization for liquid additive manufacturing](https://doi.org/10.1007/s00397-024-01451-1), equations 11–13.
- [Polycarbonate Vitrimers and Dynamic Co-Networks From Epoxide/Carbon Dioxide Copolymerization](https://doi.org/10.1002/marc.70330), rubber elasticity relation for E′, density and M_x.
- [Effect of Chain Polydispersity on the Elasticity of Disordered Polymer Networks](https://doi.org/10.1021/acs.macromol.1c00176), limitations of identifying elastic modulus with structural strand density.

## Screening, not proof of a rubbery plateau

The fixed conservative workflow screen requires at least four measured
observations, tan δ < 1 at each, and (maximum ν − minimum ν)/median ν ≤ 20%.
These are **application heuristics**, not standards, universal rheological
criteria, or sufficient proof of an entropic plateau. A rejected window can
be inspected as diagnostic only and cannot be saved as an estimate. A
window starting at or below an observed tan δ peak, or a trace without a
unique interior peak, gets a warning, not an automatic Tg assignment. Confirm correct modulus type, physical state,
linear viscoelastic conditions, approximately incompressible/isotropic
response for E′ conversion, and no known degradation, slip or unsuitable
phase transition. Review instrument, strain, frequency, heating rate and
sample history separately. For LCEs, direction and mesogen phase matter;
for semi-IPNs/PEDOT:PSS materials, stiff phases and fillers may contribute.
Never present this estimate as the chemical crosslink-junction count; in
vitrimers a transient intermediate-time plateau is not an equilibrium modulus.

## Immutable estimates and exports

Preview is read-only. Save requires exact preview digest (including source,
selection and density), operator confirmation and warning acknowledgement.
Changing a draft clears all confirmations. The snapshot stores the full
selected observed values, equation and settings, explicit source and
condition metadata, raw SHA-256 and complete source digest. Reopen/export
verifies original bytes and saved analysis; source changes fail explicitly.
Saved reports can be compared individually in the UI (no pooling or
assumption of matched test conditions), and exported as long-format CSV
with per-observation and summary values or full JSON. The snapshot is included
in normal SQLite + raw file backups. This release deliberately does not
integrate the newer Claude-owned thermal workspace or add network density
rows to existing Material Matrix snapshots.

Routes: GET /api/network-estimates/sources and /sources/{analysis_id},
POST /preview and POST /api/network-estimates; GET /api/network-estimates,
GET /{estimate_id}, /{estimate_id}/export.csv and /export.json.
