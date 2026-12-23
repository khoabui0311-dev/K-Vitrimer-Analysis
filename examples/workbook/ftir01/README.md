# Synthetic FTIR spectra

Generated triangles, 100 cm⁻¹ wide. No measurement, no chemical meaning.

| File | Background | Band at 1700 | Band at 1200 | Expected area 1700 / 1200 | Height ratio |
|---|---|---|---|---|---|
| `Before.csv`, descending, AU | constant 0.1 | height 2 | height 1 | 100 / 50 AU·cm⁻¹ | 2 |
| `After.csv`, ascending, AU | linear | height 0.75 | height 1.5 | 37.5 / 75 AU·cm⁻¹ | 0.5 |
| `Instrument-export.csv`, ascending, %T | above 100 %T | absorbance 0.8 | absorbance 0.4 | 40 / 20 AU·cm⁻¹ | 2 |

Use anchors 1630–1770 and 1130–1270 cm⁻¹, integration limits 1640–1760 and 1140–1260 cm⁻¹, reference band 1200.
From Before to After, the height ratio changes by −75 %.

`Instrument-export.csv` has a metadata block, semicolons, decimal commas, Windows-1252 text and a trailing
information block. Import it with decimal comma, first data row 11 and last data row 1011.
