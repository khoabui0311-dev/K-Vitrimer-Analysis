"""CL-46: synthetic inputs for the Studio pilot walkthroughs (stdlib only, no lab data).

    python make_synthetic_inputs.py <out dir>

* synthetic_dma_ramp.txt  - UTF-16 LE (BOM), tab, metadata header and 3 segments
  (equilibration / heating 20->145 C / cooling), shaped like the Import mockup.
  By construction tan d = E''/E' peaks at exactly 70.00 C with tan d = 0.850.
* synthetic_ftir_A.csv, _B.csv - 701 points, 4000->500 cm-1 step 5, Gaussian bands;
  the 1720 cm-1 band of A has height 0.43 above a 0.1 baseline and sigma-like width 12,
  so its analytic area is 0.43 * 12 * sqrt(pi) = 9.1458 signal*cm-1.
* legacy_mpa_values.csv  - T,Ep,Epp header with modulus values in MPa (unit check).
"""
import math
import sys
from pathlib import Path

out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")


def dma_row(t, temp):
    ep = 1800 / (1 + math.exp((temp - 75) / 6)) + 5
    epp = ep * (0.05 + 0.8 * math.exp(-((temp - 70) / 8) ** 2))
    return f"{t:.2f}\t{temp:.2f}\t{ep:.2f}\t{epp:.2f}\t{epp / ep:.4f}"


lines = ["Instrument\tsynthetic DMA", "Sample\tsynthetic", "Mode\tTension", "Frequency\t1 Hz", "Rate\t3 °C/min", "",
         "Time [s]\tTemp [°C]\tE' [MPa]\tE'' [MPa]\tTan Delta", "# segment 1: equilibration"]
t = 0
for _ in range(28):
    lines.append(dma_row(t, 20.0)); t += 10
lines += ["", "# segment 2: heating 3 C/min"]
for i in range(251):
    lines.append(dma_row(t, 20 + 0.5 * i)); t += 10
lines += ["", "# segment 3: cooling"]
for i in range(164):
    lines.append(dma_row(t, 145 - 0.75 * i)); t += 10
(out / "synthetic_dma_ramp.txt").write_bytes(b"\xff\xfe" + ("\r\n".join(lines) + "\r\n").encode("utf-16-le"))

for name, scale in (("A", 1.0), ("B", 0.72)):
    rows = ["Wavenumber (cm-1),Absorbance"]
    for i in range(701):
        x = 4000 - 5 * i
        y = (0.1 + 0.12 * math.exp(-((x - 3350) / 150) ** 2) + 0.25 * math.exp(-((x - 2920) / 15) ** 2)
             + scale * 0.43 * math.exp(-((x - 1720) / 12) ** 2) + 0.3 * math.exp(-((x - 1100) / 25) ** 2))
        rows.append(f"{x}.0,{y:.5f}")
    (out / f"synthetic_ftir_{name}.csv").write_text("\n".join(rows) + "\n")

legacy = ["T,Ep,Epp"]
for temp in range(20, 146):
    ep = 1800 / (1 + math.exp((temp - 75) / 6)) + 5
    legacy.append(f"{temp},{ep:.4f},{ep * (0.05 + 0.8 * math.exp(-((temp - 70) / 8) ** 2)):.4f}")
(out / "legacy_mpa_values.csv").write_text("\n".join(legacy) + "\n")
print("wrote synthetic inputs to", out)
