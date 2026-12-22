# CP4: Four-panel composition

Status: complete with a workaround for tensile. **All data are simulated**: repository DMA, DSC and relaxation fixtures, and the app's synthetic tensile generator. No instrument file was used.

Figure: [PNG](figures/simulated_four_panel.png), [PDF](figures/simulated_four_panel.pdf), [SVG](figures/simulated_four_panel.svg), [TIFF](figures/simulated_four_panel.tiff).

| Check | Result |
|---|---|
| (a) DMA, (b) stress relaxation, (c) tensile, (d) DSC in one figure | Works, but tensile had to be imported as a CSV through the Workbook |
| DMA & Tensile Studio → Figure Studio | **Not possible**: no send button ([screenshot 5](screenshots/05_mechanical_figure.png)) |
| Saved tensile analysis beside transferred plots | **Refused**: "Keep frozen plots separate from panels calculated on demand" |
| Adding a panel to a 170 × 140 mm double-column figure | **Size changed** to Custom 170 × 90 mm |
| Reordering panels | Works |
| Independent curve styles per panel | Works; text sizes are global |
| Panel alignment | 0.000 mm spread between rows and columns |
| Shared legend, linked axes | Not available |
| Save, reload, reopen | Design identical; PNG byte-identical |
| Panel names | Technique only; "(c) workbook" does not name the sample ([screenshot 4](screenshots/04_four_panel.png)) |

In panel (b) the default markers are dense enough to hide the fit lines. A user must reduce or hide the markers.

Untested: real instrument data, more than four panels, unequal panel sizes (no control exists).
Artifacts: `scripts/cp4_four_panel.py`, `evidence/cp4_observations.json`, `evidence/four_panel_design.json`. Unresolved: P1-1, P1-2, P2-6, P2-7. Next action: CP5.
