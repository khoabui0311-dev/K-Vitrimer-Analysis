# Synthetic workbook examples (WB-01)

All values are generated, not measured. They exist to demonstrate the Workbook Workspace.

| File | Use |
|---|---|
| `stress_relaxation_160C_paste.txt` | Tab-separated Time/Modulus with a names row and a units row. Open it in a text editor or Excel, copy all, then **Paste data…** in the workbook. |
| `stress_relaxation_180C.csv` | Second relaxation curve; units are written in the headers (`Time (s)`). Tick “Take units from names” in the import step. |
| `dma_temperature_sweep.xlsx` | Two sheets (`Info`, `DMA sweep`); choose **DMA sweep**. Temperature, storage modulus, loss modulus, tan delta with a units row. |
| `dma_temperature_sweep.csv` | The same DMA data as CSV. |

## WB-02 · Equivalent relaxation inputs

Open each CSV, confirm rows 1 and 2 as names and units, and set quantities A to **Time** and B to
**Relaxation modulus**. Leave Notes unassigned. Open **Analysis** below the plot. Keep rows 1–31 and
select the inclusive 0–150 s window. Both files describe the same synthetic 60 s decay.

| File | Time | Modulus | Temperature to enter |
|---|---|---|---|
| `wb02_seconds_mpa.csv` | s | MPa | 160 °C |
| `wb02_minutes_pa.csv` | min | Pa | 433.15 K |

The selected 26 points must agree within 1e-12 relative or absolute tolerance in s and MPa.
For each of Single KWW and Maxwell, compare fitted τ between inputs at 1e-6 relative tolerance,
and with the synthetic 60 s reference at 1e-3 relative tolerance. No measurements are interpolated.
The window uses seconds regardless of the display unit. Missing time needs an explicit row exclusion
or correction. Missing modulus inside the window blocks fitting.

Save the dataset to a sample, then save the fit. Reopen through **Library** and **Saved fits**.
The original upload is available separately. Dataset JSON retains quantities and gaps, while
CSV v1 requires complete numeric columns. Fit JSON includes the exact row IDs and conversion rules.
