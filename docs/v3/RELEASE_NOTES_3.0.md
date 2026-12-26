# VitriFit 3.0

Open data, analyse, save the analysis as one file, export a figure. Everything runs on your own computer.

**Methods:** stress relaxation, DMA, tensile, rheology, DSC, TGA, IR and LCE actuation.

## Install

Windows 10 or 11, 64-bit. Download `VitriFit3_Setup_x64.exe` below and run it. Python and Node.js are not needed.

- The program is **not signed**, so Windows may warn about an unknown publisher. Compare the SHA-256 of the file with
  `VitriFit3_Setup_x64.exe.sha256` before you install it.
- It opens in your browser. Use Chrome or Edge to save back to the same file. Firefox and Safari were not tested.
- It installs beside VitriFit 2 and does not change it.

## In stress relaxation

- One curve can be opened alone, so removing points from it does not touch the others.
- Each curve has one tick for the plot and one for the kinetics. Curves left out of the kinetics are named beside the result.
- You choose t₀, the fit window, the model and the plateau. A result is marked stale when its settings change.

## Not checked independently yet

Please check these results in another way before you use them in a publication, and keep your original data files.

- **Blocking force** in LCE actuation is a new calculation.
- **TA `.tri` files:** the format is not published. The columns were identified from a few DMA850 and DSC25 files.
- **The analysis file (`.vitrifit`)** is a new format.
- **DMA hold and tensile methods** taken over from the 2.1 preview were reviewed with synthetic data only, not with real measurements.

The other calculations are those of the 2.1 engine. Passing software tests does not establish a physical mechanism.

## Known limits

The full fit-reliability review and the table of DSC and TGA differences exist only in VitriFit 2.1.

## Licence

Free for non-commercial academic and research use. See `LICENSE`. Please name the software and its version in published work.
