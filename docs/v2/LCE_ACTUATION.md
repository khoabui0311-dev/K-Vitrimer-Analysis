# LCE thermal actuation — measured length cycles

The **LCE Actuation** tab is a specimen-linked, separate analysis workspace.
It handles length versus measured temperature and time (e.g. DMA controlled
force tests), not modulus ramps or DSC. Create the sample and specimen in
Sample Profile, then a **DMA / other** measurement. Record actual load,
direction relative to the director, gauge marks, preload, heating/cooling
rates, dwell schedule and test atmosphere in its conditions. The software
cannot determine these from length alone. The "other" method remains a
metadata category; this workspace does not reinterpret existing DMA ramps.

## Raw input and explicit mapping

Attach an original UTF-8 CSV/TSV (comma, semicolon, or tab delimiter), genuine
BIFF Excel .xls, or .xlsx. Inspect sheet/header/footers and source row/column
numbers (1-based); select the exact inclusive first and last data rows and
three distinct columns for time, measured temperature and **absolute specimen
gauge length**. Time units s/min/h, temperature °C/K, length mm/cm/µm; numeric
text uses a selected decimal point or comma without thousands separators.
Excel values are used as saved; formulas are not evaluated (cached numeric
results must be verified or export measured values instead). No automatic
vendor-detection, header guessing, displacement-to-length conversion,
sorting or repair of time resets. A text file merely named .xls is not a
genuine workbook; export it as correctly delimited UTF-8 text. Supported
range: 25 MiB file, 50,000 source rows, 100 columns, 500 defined cycles; .xlsx
expanded archive size at most 150 MiB. Only completely blank source rows
inside the selected range are skipped and recorded. Missing mapped cells,
nonfinite/invalid readings, duplicate or decreasing time are errors. All
normalized time (s), temperature (°C), and length (mm) plus original row
number and observation index are retained in acquisition order.

## Define cycles before calculation

Inspect the time trace and hover to identify observations. Each cycle is an
explicit triplet of indices, cold start < hot endpoint < cold end, with both
cold endpoints cooler than the hot reading. Successive cycles must not
overlap, but can share a cold boundary. A threshold helper proposes last cold
reading before reaching the hot threshold, last hot reading before returning
to cold, first cold return. It does not locate equilibrium, identify phase
transitions, find length extrema, or split excursions that never return to
the cold threshold. Incomplete last excursions are not proposed. Adjust
every endpoint to your experimental definition before accepting. Temperature
mismatch (>2 °C between cold endpoints) and hot endpoint >2 °C below the
measured cycle maximum are **review heuristics, not standards**. Gaps between
cycles are also flagged. Inspect the actual time/temperature history yourself.

Keep original cycle numbers. Explicitly exclude conditioning or unusable
cycles with a reason; their observations and metrics remain in the audit
report but do not enter summary/retention calculations. No automatic removal
of cycle 1, 11, outliers, or smoothing. Repeat measurements of one specimen
are not independent replicates.

## Definitions, signs and units

Let Lc = measured absolute length at the cold start of the selected cycle,
Lh = measured length at its chosen hot endpoint, Le = length at the cold
end. Report **both** clearly labelled conventions:

- Cold-reference contraction (%) = 100 (Lc − Lh) / Lc.
- Hot-reference amplitude (%) = 100 (Lc − Lh) / Lh.
- Cold-end drift (%) = 100 (Le − Lc) / Lc.
- Each cycle's plotted contraction curve = 100 (Lc − L(t)) / Lc.
- Retention (%) = 100 × current cold-reference contraction / first included
  cycle cold-reference contraction, only when the baseline is positive.
  Excluded cycles have no retention. Negative values indicate extension or
  negative signed retention, not a positive recovery result. No clamping.
- Duration = measured end time minus measured start time, not dwell.

For example 20 → 16 → 20 mm yields 20% cold-reference contraction,
25% hot-reference amplitude, zero cold-end drift. If the next cycle is
20 → 17 → 20.2 mm, cold-reference contraction = 15%, retention = 75%,
cold drift = +1%. Report includes actual endpoint temperatures, lengths,
times and row indices. Measured cold reference resets for each cycle; cold
end drift must be inspected separately. Mean/min/max among included cycles
are descriptive only; do not represent a cross-specimen confidence interval.

Primary studies illustrate why denominators must remain explicit:
[Pluralizing actuation behavior of 3D printable liquid crystal elastomers
via polymerization sequence control](https://pmc.ncbi.nlm.nih.gov/articles/PMC11313953/)
uses initial-length engineering strain (the contraction convention reverses
its sign).
[Programming actuation onset of a liquid crystalline elastomer via
isomerization of network topology](https://www.nature.com/articles/s41467-023-42594-8)
reports a hot-length-reference amplitude. These definitions are not numerically
interchangeable. [Enabling liquid crystal elastomers with tunable actuation
temperature](https://www.nature.com/articles/s41467-023-39238-2) demonstrates
separate repeated heating/cooling and thermal actuation protocols. The
current adapter does not infer T_NI, shape fixity, programming strain,
blocking stress, work/energy density, hysteresis area, or chemical stability.

## Distinct series definitions

Continuous cycling uses the original cycle number as abscissa. Thermal
stability uses explicitly entered nonnegative, strictly increasing
cumulative dwell hours **before** each cycle, recorded by the operator
from the protocol. These are not computed from acquisition time and exclude
ramps by definition. Both axes are never pooled. This implementation operates
on one source with uninterrupted, increasing timestamps per report; repeated
independent thermal-stability files or instrument time resets must be analyzed
separately. Cross-file thermal stability aggregation is a future extension.

## Save and reproduce

Inspect normalized trace and cycle results before saving. Trace digest
binds source record, raw SHA-256, complete mapping, all normalized values
and skipped rows. Changing the source/mapping/cycle windows invalidates
confirmation. The backend independently reparses and recalculates; exact
preview digest, explicit operator confirmation and any warning acknowledgement
are required. Frozen SQLite snapshot is protected by update/delete triggers.
Reopen verifies snapshot checksum and raw bytes; later metadata changes
do not silently rewrite historical conditions. Raw attachments and frozen
snapshots enter the normal verified backup. CSV cycle summary and full trace
CSV have original indices and metadata; full JSON includes all provenance,
conditions, warnings and confirmations. CSV protects formula-like text;
use JSON for exact strings. Neither raw data nor analysis is uploaded to
a cloud service by these local API endpoints.

API: GET /api/actuation/measurements, POST /measurements/{id}/files,
GET /files/{id}/inspect, POST /trace, /propose, /preview and /reports,
GET /reports, /reports/{id}, /reports/{id}/export.{csv,trace.csv,json}.
