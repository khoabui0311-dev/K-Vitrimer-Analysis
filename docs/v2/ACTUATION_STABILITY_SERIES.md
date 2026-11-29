# LCE thermal stability across pinned analyses

This is an additive extension to the existing LCE Actuation workspace,
not a navigation redesign or expansion into new characterization techniques.

## Workflow

1. Analyze and save the continuous thermal cycles and independent hot-hold
   measurements using the existing LCE Actuation workflow. They can use
   different raw uploads and independent time origins, or disjoint reviewed
   regions of the same multi-sheet workbook. Confirm specimen metadata.
2. Within the Actuation tab, open **Thermal stability across saved reports**.
   Select an explicitly reviewed included original cycle (e.g. 19 or 20) as
   the zero-exposure reference, and add later cycles in protocol chronology.
   They must refer to the **same physical specimen**, not nominally identical
   samples/replicates. Distinct specimen series must be reported separately.
3. Choose incremental dwell or already cumulative dwell, and s/min/h.
   For example, incremental minutes 0, 10, 30, 60 become 0, 10, 40, 100 min.
   Cumulative input 0, 10, 40, 100 stays unchanged. The first value must be
   zero, later exposures positive and strictly increasing after conversion.
   These are real protocol-recorded **hot dwell durations**, not the
   instrument time, summed ramp, or automatic phase segmentation.
4. Entry exclusion must have a reason and never erases its measured values
   or exposure time from the axis. A cycle excluded in its source report
   cannot be re-included by an aggregate. Include the baseline and at least
   one post-exposure observation.
5. Inspect endpoints and source conditions in the preview before saving.
   All changes to cycle selection/order, unit, time interpretation,
   exclusion or reason invalidate the previous confirmation.

The software does not infer chronological order between independent
acquisitions or assume that an endpoint represents a stable plateau. Confirm
the actual protocol order. Duplicate report/number selections are blocked.
The same raw SHA + source sheet and row ranges cannot overlap across
different reports/revisions (a shared non-singleton cold boundary is allowed
in the forward acquisition order). Across different sheets of the same
raw workbook, the aggregate rejects reversed cycles when a pinned reviewed
multi-sheet mapping (or overlapping mappings) establishes their order via
strictly increasing global time. Separate single-sheet mappings with no
evidence of a common ordered trace still require operator-confirmed
chronology; sheet labels alone are not chronological evidence. Excluded
entries also obey the proven acquisition order. No raw data concatenation is
performed. Existing immutable snapshots are not rewritten.

## Scientific definitions and guardrails

Saved, reviewed cold-reference contraction is 100 (Lc − Lh) / Lc.
Retention = 100 × this cycle's contraction / the explicitly selected
zero-exposure baseline contraction, only for included entries and a positive
reference. Hot-reference amplitude is reported separately; a negative signed
value is not clamped. Cold-start length change = 100 (Lc_i − Lc_ref) / Lc_ref,
which is distinct from within-cycle cold-end drift.

The comparison raises review warnings for baseline/current measured endpoint
temperature differences >2 °C (heuristic, not protocol standard), differing
recorded measurement conditions, absent baseline conditions, or a difference
between aggregate dwell and the source report's originally recorded
cumulative dwell. Acknowledge warnings and explicitly confirm same specimen,
gauge marks, actual load/direction, reference, order and protocol dwell.
Retention and length change are descriptive; neither proves specific
chemical degradation, relaxation mechanism, or equilibrium.

## Provenance, memory and exports

Preview independently verifies frozen source reports and original raw bytes,
then extracts compact cycle evidence (not complete traces for every report
in memory). Each row records original cycle number, source report + snapshot
digest, source IDs and SHA, conditions and mapping, measured endpoints and
exact raw sheet/row ranges, originally recorded dwell, explicit input and
normalized cumulative hours, exclusion and both contraction conventions.
The aggregate is bound to a preview digest and immutable SQLite snapshot.
Reopen/export checks aggregate snapshot and every pinned source report
digest/raw integrity. CSV contains per-row source references and descriptive
metrics; full JSON contains all frozen metadata including mappings. Source
raw blobs and saved reports remain in regular verified backups.
No automatic lifetime fits, cross-specimen pooling, or guessed dwell times.

The preview and saved-series viewer show an advisory **consecutive transition
evidence** panel. It distinguishes source-supported forward row/sheet ranges
from transitions requiring manual protocol chronology (independent raw
digests, disjoint sheet mappings or missing legacy evidence), and flags
apparent reversed/overlapping consecutive ranges. Byte-identical sources
share evidence only through explicit pinned sheet mappings; excluded entries
are included in the display. This diagnostic does not verify actual hot
dwell, certify chronology across independent acquisitions, replace the
server-side all-entry guard, change the saved snapshot, or revalidate older
reports. The operator must still confirm the actual protocol order.

API: GET /api/actuation/stability/sources/{report_id},
POST /preview, POST /series, GET /series, /series/{id},
/series/{id}/export.{csv,json}.
