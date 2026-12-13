# TH-02 synthetic examples

Open **Quick Analysis → Workbook**. Use **Open CSV / Excel** for these CSVs. The first two rows are names and units. Set the quantities explicitly. The **TGA** and **FTIR** buttons in the workbook toolbar use these sheets directly.

Drag across the curve to select a span. Click a dashed boundary, then drag it to fine-tune the selection. Workbook row numbers start at the first observation. All examples are artificial.

## TGA

Open TGA-One.csv and TGA-Two.csv. Assign A to Temperature (°C), B to Time (min), C to Mass (mg) and D to DTG (mg/°C). Select N₂ by entering it as the constant atmosphere. Confirm the basis explicitly. A 10 mg specimen was used in both examples.

| Task | Selection | Expected value |
|---|---|---|
| Mass, residue & thresholds | TGA-One, full pass, first row as the 100% reference. Click the curve at 300 °C. | 60% remaining there and 20% at 500 °C. T5, T10 and T50 are 272.172, 277.674 and 306.734 °C. |
| Calculated DTG | TGA-One, full temperature range | Maximum loss rate 0.149875 mg/°C at 300 °C. Choosing elapsed time gives 0.0249792 mg/s. |
| Supplied DTG | TGA-One, signed derivative | Maximum loss rate 0.150000 mg/°C at 300 °C. This column contains the analytic derivative. |
| Onset · DTG tangent | TGA-One, baseline 120–200 °C and DTG window 250–350 °C | Extrapolated onset 273.311 °C. The two-line method fits a separate user-selected loss line and has a different definition. |
| Compare | Pin the full calculated DTG result, then select TGA-Two and repeat with the same settings. | Fastest loss at 300 and 420 °C, respectively. |
| Mass-loss steps | TGA-Two, 10 mg reference, 220–300 °C, then **+ Add step** at 380–460 °C | 3 mg (30% of reference) and 5 mg (50%). |

The ramp is 10 °C/min with observations every 2 °C. Each loss of height h and centre c follows h × (3z² − 2z³) where z = (T − c + 40)/80 bounded to [0,1]. The single step has h = 8 mg and c = 300 °C. The double step uses (3 mg, 260 °C) and (5 mg, 420 °C).

TGA requires one strictly increasing pass with one operator-declared atmosphere. Split holds, reversals and atmosphere changes before analysis. Relative mass requires the mass defining the instrument's 100%. A drop from 85% to 70% is 15 percentage points of the original reference. No new normalization is applied. Tx uses a unique downward bracket and linear interpolation in temperature. Ambiguous or missing crossings are flagged. Calculated DTG uses an unsmoothed three-point derivative. Supplied rates keep their sign convention and temperature or time basis. Neither a step nor an onset identifies a chemical process.

## FTIR

Open FTIR-A.csv and FTIR-B.csv. Declare A as Wavenumber (cm⁻¹), B as Absorbance (AU), and C as Transmittance (%). Choose B as the signal for both spectra.

1. Select anchors at 1760 and 1640 cm⁻¹. Use **Integration** to narrow the band to 1750–1650 cm⁻¹. Click the observed peak at 1700 cm⁻¹ to check its position.
2. Choose **+ Add band** and drag from 1250 to 1150 cm⁻¹. Select **Band 2** as the reference for height and area.
3. Analyze, pin the result and repeat on the other sheet. The original observation order runs from 2000 to 900 cm⁻¹.

| Signal | Position (cm⁻¹) | Height (AU) | Area (AU·cm⁻¹) | Height ratio | Area ratio |
|---|---:|---:|---:|---:|---:|
| A target | 1700 | 0.60 | 24 | 2 | 8/3 |
| B target | 1700 | 0.45 | 18 | 1.5 | 2 |
| Reference in both | 1200 | 0.30 | 9 | 1 | 1 |

The straight baseline is 0.1 + 0.00004 × (wavenumber − 900) AU. Triangle widths are 80 and 60 cm⁻¹. Each reference area is half the product of width and height. The measured position uses the largest signed departure from the line between the two anchors. Signed trapezoids use absolute spacing. The whole supplied spectrum must be valid and strictly monotone.

Choose C to analyze transmittance dips directly. Ratios require absorbance and separate target/reference anchor intervals. For explicit conversion, A = −log₁₀(T) with T as a positive fraction, or A = −log₁₀(%T/100). The reverse uses %T = 100 × 10^(−A). The sheet remains unchanged. No deconvolution, functional-group assignment, concentration or reaction conversion is inferred.

## Save and export

Use **Library** to choose a project and sample. Choose a specimen and **Save result** before sending a revision-linked figure. **Saved revisions** reopens the stored analysis. Research Workspace also lists the measurement under the sample overview. Open the desired revision there. **Send to Figure Studio** transfers curves, anchors, constructions and markers without importing files again. Save the figure separately, or export SVG, PDF and Data JSON. **Result JSON** in the workbook includes the full numerical record.

## Reference provenance

The three CL-04 CSVs under `tests/fixtures/th02/` were recovered unchanged from `docs/v2/acceptance/fixtures/cl04/` at `23858700e3c39960d59e7bf56fa4a3f559d0aaaf`. The heating segment of the original example gives 281.25, 306.25 and 383.333 °C on a 10 mg basis. The noisy example is ambiguous. These checks and the CL-14/18/27 and CL-17/24 numerical tests establish synthetic behavior only. Experimental applicability and calibration require separate judgment.
