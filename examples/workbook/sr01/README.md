# SR-01 synthetic relaxation series

Open the full profile and choose **Quick Analysis → Workbook**. Select the five Arrhenius files together in **Open CSV / Excel**.
The review lists each file with what its headers and name state: the quantities, the units in row 2 and the temperature.
Check them, accept the files and import them, then choose **Stress relaxation**. The workbook never applies a filename or
header on its own: a value is used only after you accept the file, and an unclear one stays empty with the reason beside it.
A single file opens with its earlier dialog, where these proposals are used only when ticked.

1. Select the 120 °C dataset. Drag over the chart, set start to 0 s, end near 950 s, and exclude row 45.
   Apply the interval to the series. Only the time interval is copied. Verify the retained counts.
2. Choose **Fit & Overlay**, select Single KWW and fit the five datasets. Click a name for parameters and diagnostics.
   Inspect normalized and absolute values. Model lines join evaluations at a subset of the observations.
3. Choose **Use overlay in Kinetics** and calculate Arrhenius. Choose a sample through Library to save the series.
   The saved series menu can reopen the regression and its input fits in an empty workbook for that sample.
4. Use a fresh workbook for the five VFT files. Keep the full interval, select Maxwell, then VFT.
   Do not pool the two synthetic populations. The final two files are separate tests of dual-mode fitting.
   Fit Dual-KWW-160C using Dual KWW and Prony-160C using Two-Maxwell with a fitted plateau or 0.2 MPa fixed.
   Both use 160 °C. Select slow or fast explicitly. Overlay the two fits but do not regress their times together.

## Reference values

All 321 points are synthetic. Time starts at zero followed by 320 logarithmically spaced times from 0.04 to
1200 s. The initial modulus is 2 MPa. T is absolute temperature in K, t and τ are in seconds.

| Dataset | Generating equation or values |
|---|---|
| Arrhenius | G = 2 exp[−(t/τ)^0.78], τ = 45 exp[(62000/8.314462)(1/T − 1/433.15)]. Ea = 62 kJ/mol |
| VFT | G = 2 exp(−t/τ), ln(τ/s) = −3.2 + 1200/(T − 255) |
| Dual KWW | G = 2 [0.38 exp(−(t/6.5)^0.8) + 0.62 exp(−(t/125)^0.65)] |
| Prony | G = 0.2 + 1.8 [0.38 exp(−t/6.5) + 0.62 exp(−t/125)] |

The focused tests use relative tolerances of 1e-5 for activation energy and 1e-4 for VFT and dual-mode
parameters, with absolute tolerance 1e-5 MPa for the plateau. Recovery of noiseless analytic curves does
not establish physical identifiability. Arrhenius intervals are conditional on fitted times.
The VFT solver does not return parameter intervals.
