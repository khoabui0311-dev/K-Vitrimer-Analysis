# Material panels in Multi-panel Studio

This workstream is an additive renderer/catalog, not a new thermal or tensile
algorithm. It reads the stable existing specimen-analysis manifest interface
and validates original file SHA256. The supported initial versions are
`thermal_csv_v1` (DMA temperature ramp and DSC calorimetry) and
`tensile_csv_v1`. A new scientific algorithm version must be reviewed before
its results are interpreted by this renderer.

From Sample Profile, import and analyze the measurements. Then open
Multi-panel Studio, select a panel kind and select saved specimen analysis
IDs. Reorder alongside stress relaxation, kinetics, TTS and spectra.

| Panel | Stored value and display unit |
| --- | --- |
| DMA storage | E' in Pa → MPa |
| DMA loss | E'' in Pa → MPa |
| DMA tan delta | Stored dimensionless tan delta |
| DSC heat flow | W → mW; mW unchanged; W/g and mW/mg equivalent |
| Engineering stress–strain | strain ratio → %, stress in MPa |
| Estimated true stress–strain | stored conditional estimates, strain ratio → %, stress in MPa |

No source is normalized or recalculated beyond explicit unit conversion;
no automatic Tg, baseline, enthalpy, fracture or molecular mechanism is
assigned. Heat-flow sign is preserved and absolute heat flow cannot share
one axis with mass-normalized heat flow. DMA auto Y-scale is log for
strictly positive modulus, otherwise linear. A user-requested log axis
rejects any non-positive value rather than hiding it. X-axis is measured
temperature/strain (linear); no sorting or interpolation.

Compare one saved analysis per measurement in a panel. Equal names are
disambiguated; exact sample, specimen, source file, measurement conditions,
algorithm/config, unit conversions and source hash are recorded in the
manifest. Similar-looking curves do not establish comparable conditions.
Check heating rate, frequencies, strain and measurement metadata. True stress
is a conditional estimate based on homogeneous incompressible deformation.
The panel labels explicitly say "Estimated". Existing heating-only v1
thermal analyses are supported; cooling/cycle selection and new thermal
algorithm versions belong to the separate Claude-owned scientific workstream.

The lightweight catalog GET /api/figure-compositions/material-sources
returns supported saved analyses without full numerical arrays. Select them
via `measurement_analysis_ids` (max 20 per panel) and optional
`material_yscale` (auto/linear/log). Old figures with only run/session IDs
continue to load/export. New figure compositions have separate foreign-key
associations to immutable specimen analysis IDs. Reimports cannot change old
saved figures; source corruption causes export failure. Complete backups
carry original blobs, measurement analyses and composition records.
