# CP2: Scientific integrity

Status: complete. All inputs are generated with known answers. Coordinates were read back from exported SVG files, not from the app's own state.

**Result: no plotted value was wrong.** The five failures are missing disclosures or a missing server check.

## Transferred and computed panels (paths A and B)
| Check | Expected | Actual | Verdict | Note |
|---|---|---|---|---|
| Linear axes with s→min and MPa→GPa | error < 1e-4 of span | 1.8e-09 | PASS |  |
| Render leaves stored coordinates unchanged | same canonical JSON | same | PASS |  |
| Log–log power law, MPa→kPa | error < 1e-4 of span | 2.5e-09 | PASS | 13 of 13 vertices kept |
| Reversed X with manual limits, W→mW | error < 1e-4 of span | 1.8e-09 | PASS |  |
| Right-axis tan δ over log E′ | error < 1e-4 of span | 2.3e-09 | PASS |  |
| Zero, negative and missing values are gaps, never joined | one joined pair (10→30 s) and 3 gaps noted | segments [2]; ['c · 3 gap(s) on the displayed axes. Source data retained.'] | PASS |  |
| Dense curve (20,001 points): export thinning stays below line width | < 0.25 pt on paper | 0.164 pt; 2171 vertices | PASS | Matplotlib path.simplify is on; not disclosed in UI |
| Computed panel: G/Gref uses first retained point | exp(-(t-t0)/50) | match | PASS |  |
| Scale/modulus display edits leave the saved fit unchanged | same record | same | PASS |  |
| Pinned workbook plot saves | accepted | accepted | PASS |  |
| 2 % change to one pinned coordinate is refused on save | refused | refused: Plotted column differs from the saved dataset | PASS |  |
| …and refused on draft export | refused | exported | FAIL | export route renders with store=None; needs edited request, not reachable from UI controls |
| Unsaved-workbook source is marked as unverified in provenance | a limitation/flag | accepted; limitations=none | FAIL |  |
| Unit suffix is always the plotted unit | title ends with (MPa) | E′ (GPa) (MPa) | PASS |  |
| Undeclared unit is disclosed on the figure or in its notes | warning | label 'Storage' without unit; limitations=[] | FAIL |  |
| Points outside manual limits are disclosed | note of 1 point outside | limitations=[] | FAIL |  |

## DMA & Tensile Studio (path D)
| Check | Expected | Actual | Verdict | Note |
|---|---|---|---|---|
| F1: E′ log axis (exported SVG) | error < 0.2 % of span | 5.6e-09 | PASS |  |
| F1: tan δ right axis = E″/E′ | error < 0.2 % of span | 1.4e-08 | PASS |  |
| Export leaves the trace unchanged | same | same | PASS |  |
| T4: bar height = mean | [13.0, 20.0] | [13.0, 20.0] | PASS |  |
| T4: error bar = sample SD (n−1) | 3.605551 | [3.605551, 0.0] | PASS |  |
| T4: single specimen shows no invented error bar | none, 0 or NaN | [0.0] | PASS |  |
| T4: n or error definition appears on the figure or in the export notes | n / SD stated | neither on artwork | FAIL | caption must state mean ± SD and n; CSV has it |

## View versus analysis (browser, `evidence/cp3_zoom_overlay.json`)
| Check | Result |
|---|---|
| Zooming the source plot to 59.8–109.9 °C | Selection stayed at rows 16–131 (35–150 °C, 116 points); no analysis request was sent |
| Peak calculated after zooming | 85.0 °C, tan δ 0.635 (the known values) |
| Transfer after zooming | All 116 points transferred; the figure range returned to Auto |

The composer has no solver call, so visual edits cannot change a fit (verified by the unchanged saved record and by source inspection).

## Untested here
Trimming relaxation rows by mouse and then transferring them. Existing tests cover the mask and source pins; this audit did not repeat it in the browser.

Artifacts: `scripts/cp2_probe.py`, `scripts/cp2_probe_mech.py`, `evidence/cp2_matrix*.json`.
Unresolved: backlog items P1-6, P2-11, P2-12 in `README.md`. Next action: CP3.
