# CL-11 — TGA extrapolated onset and DTG: acceptance packet v2 (proposal, docs only)

Status: **design proposal only**. VitriFit does not implement TGA. This packet follows Khoa's decision of 2026-11-29 21:14 Paris
(relayed on #6): he does **not** want T5/T10/T50; he wants the **extrapolated onset** and **DTG**. CL-04 (`2385870`) therefore stops being the
first-slice target (it remains a record of the T-x alternative). Nothing here authorizes runtime, schema or UI work.

Evidence labels: **[V]** computed by executing the script in section 7 (Python standard library, exact `Fraction` arithmetic, no project code),
**[R]** read in code at `7db445f`, **[U]** unverified / open. Standards (ISO 11358-1, ASTM E1131, ASTM E2550) are named only as places where
conventions must be checked; their content was **not** read for this packet, and no conformance is claimed.

## 1. Quantities (placeholder ids, to be confirmed by Codex/Khoa)

| Quantity | Placeholder id | Definition |
|---|---|---|
| Extrapolated onset | `tga_onset_tangent_intersection_v1` | Two user-selected row windows: a **baseline** window (before the step) and a **loss** window (on the steep part of the step). Ordinary least-squares line of mass vs temperature in each; onset = temperature where the two lines intersect. Same construction as the DMA onset `storage_modulus_tangent_intersection_v1` [R], on a linear mass axis |
| DTG | `tga_dtg_central_difference_v1` | d(mass)/dT at each interior point of a user window, d_i = (m_(i+1) − m_(i−1)) / (T_(i+1) − T_(i−1)); **no smoothing**; reported as the observed row of the unique, interior, most negative value (fastest loss) and its value in mg/°C or %/°C |

Validity rules (all refuse with a stored reason and write no number; none is a standards criterion):

- Onset: the baseline window lies at lower mean temperature than the loss window; the loss line decreases (slope < 0) and is **steeper**
  (more negative) than the baseline; the intersection lies inside [lowest T of the baseline window, highest T of the loss window]; windows do not overlap; at
  least 4 points each (the DMA values [R]). Temperature must be a single heating pass (the existing segmenter), and the temperature unit declared (°C, or K converted and recorded).
- DTG: window with at least 3 points; the minimum is **unique** (no tie), and not at the first or last interior point (the loss would still be accelerating at the
  window edge). The derivative is computed only at interior points, so the window ends are never the peak.
- **Basis invariance [V]:** onset temperature and the DTG peak temperature do not depend on the mass unit or on what 100 % refers to, because every mass is scaled by the same
  factor and the lines intersect at the same temperature. Only the **value** of the DTG changes (mg/°C vs %/°C). This is why the open mass-basis decision (CL-04 OD-1) does not
  block these two quantities for onset/Tmax, and does matter for any % value.

## 2. Main worked example — `fixtures/cl11/tga_onset_dtg_main.csv`

23 rows, temperature 100–540 °C (heating, step 20 °C, strictly increasing), mass in mg, gas N₂ on every row. Header is CSV line 1, so `csv_line = row + 2`.
Rows 0–11 (100–320 °C) lie exactly on the baseline line m = 10.05 − T/2000 (drift of 0.0005 mg/°C). Rows 12–22: 9.8800, 9.6000, 8.6000, 7.4000, 6.6000, 6.3000, 6.2000, 6.1500, 6.1400, 6.1350, 6.1300 (340–540 °C).

**Onset**, inputs `baseline_rows = 0–11`, `loss_rows = 13–15` (360, 380, 400 °C: 9.6, 8.6, 7.4 mg):

1. Baseline OLS (exact): slope m₁ = −1/2000, intercept b₁ = 201/20 = 10.05.
2. Loss OLS: three equally spaced points give slope m₂ = (7.4 − 9.6)/40 = −11/200 = −0.055; mean mass 128/15; intercept b₂ = 128/15 + 0.055·380 = 883/30 = 29.4333.
3. Intersection: 201/20 − T/2000 = 883/30 − 11T/200 → T·(11/200 − 1/2000) = 883/30 − 201/20 → T·109/2000 = 1163/60 → **T = 116300/327 = 355.6575 °C**.
4. Checks: m₂ < 0 and m₂ < m₁ ✓; baseline mean T 210 < loss mean T 380 ✓; T inside [100, 400] ✓ → valid.

**DTG**, window rows 12–21 (interior rows 13–20), central differences in mg/°C:

| row | T °C | d(mass)/dT |
|---|---|---|
| 13 | 360 | (8.6 − 9.88)/40 = −0.0320 |
| **14** | **380** | **(7.4 − 9.6)/40 = −0.0550** |
| 15 | 400 | (6.6 − 8.6)/40 = −0.0500 |
| 16 | 420 | (6.3 − 7.4)/40 = −0.0275 |

Unique minimum at **row 14, 380 °C, CSV line 16, −0.055 mg/°C = −0.55 %/°C** on a 10.000 mg basis, interior ✓. The temperature is an observed grid point (grid spacing 20 °C);
no interpolated or fitted peak is claimed, and the result reports the spacing.

## 3. Other fixtures [V]

| Fixture | Input | Expected |
|---|---|---|
| `tga_onset_dtg_percent_kelvin.csv` | same data, mass in % (100 % = first point), temperature in K | onset 4112401/6540 K = 355.6575 °C after the declared K→°C conversion; DTG −0.55 %/°C at 380 °C, row 14 — same temperatures as the mg/°C file |
| `tga_dtg_tied.csv`, window rows 2–8 | straight steep segment | four tied minima (rows 3–6, −1/20 mg/°C) → **refused**, `EXCLUDED_INVALID_RESULT` |
| `tga_dtg_edge.csv`, window rows 0–7 | loss still accelerating | minimum (−13/400) at the last interior row 6 → **refused** (not interior) |
| `tga_onset_parallel.csv`, windows 0–4 and 6–10 | no step | slopes −1/2000 and −1/2000 → **refused** (loss tangent not steeper) |
| `tga_onset_shallow.csv`, windows 0–5 and 7–11 | loss window barely steeper | intersection at −100/3 °C, outside [100, 320] → **refused** |

Golden SHA-256 values and exact rationals are in `fixtures/cl11/expected.json`. Fixtures are committed with LF line endings; any byte change changes the hash.

## 4. Provenance to record with every value (proposal)

Raw-file SHA-256; row index **and** CSV line of the DTG minimum (and of both neighbours used); both window row ranges, their OLS slopes and intercepts, n and residual scatter; the
declared mass unit and, for %, what 100 % refers to; the declared temperature unit and any conversion factor; the temperature source (sample vs furnace/program, CL-04 OD-10); heating rate
and gas per row; the placeholder definition id and an algorithm version; and the decisions OT-1…OT-8 as stored config, so a record recomputes exactly.

## 5. Interaction with other contracts

- CL-06 (`fcb65e6`): both quantities get registry entries with comparability keys atmosphere, scan rate, temperature source and — for any % value — mass basis id.
  Onset and Tmax do not need the mass basis as a key (basis invariance above); a DTG magnitude does.
- The declared temperature unit proposed in `claude/thermal-temperature-unit` (`054bb6c`) is the same mechanism needed here; this packet assumes it.

## 6. Open owner decisions (all open; proposals in italics)

- **OT-1 Onset construction.** *Two user-selected windows (as in the DMA onset).* Alternative: tangent at the point of maximum DTG, intersected with the baseline line. The
  latter may be what a standard prescribes; I have **not** read ISO 11358-1, so this is [U]. If Khoa's papers follow a standard, read it before choosing.
- **OT-2 DTG smoothing.** *Raw central difference only.* Real instrument noise usually makes an unsmoothed derivative unusable; a smoothed DTG (for example Savitzky–Golay with a declared
  window and order) is a **separate definition id** with the parameters stored. Which smoothing, if any, must Khoa choose?
- **OT-3 Derivative variable.** *d(mass)/dT.* Alternative d(mass)/dt in %/min, which needs a time column and a declared rate.
- **OT-4 Peak resolution.** *Observed row plus the reported grid spacing.* Alternative: an interpolated peak (parabolic), which adds a model.
- **OT-5 Several steps.** *One user window per peak; no automatic peak finding.*
- **OT-6 Mass basis for % values.** Still open (initial vs after drying). Not needed for onset and Tmax (section 1), needed for any percent value.
- **OT-7 Endset / more than one onset.** *Not in the first slice.*
- **OT-8 Noise guard.** *No hidden threshold;* the result reports the baseline scatter and the user judges. A threshold would be a scientific convention for Khoa to set.

Not in scope: runtime, adapters, UI, smoothing implementation, kinetics, atmosphere switches (CL-04 case C still applies), buoyancy or blank correction, and any standards claim.

## 7. Independent verification script

Run: `python3 -I verify_cl11.py docs/v2/acceptance/fixtures/cl11` (the output equals `expected.json`).

```python
# verify_cl11.py <fixtures/cl11 dir> -- stdlib only, exact rational arithmetic, no project code
import csv, hashlib, json, sys
from fractions import Fraction as F
D = sys.argv[1]
def load(n):
    with open(f"{D}/{n}", newline="") as fh:
        r = list(csv.reader(fh))
    return [(i + 2, F(a), F(b)) for i, (a, b, *_c) in enumerate(r[1:])]      # (csv_line, T, mass)
def ols(x, y):
    mx, my = sum(x) / len(x), sum(y) / len(y)
    m = sum((a - mx) * (b - my) for a, b in zip(x, y)) / sum((a - mx) ** 2 for a in x)
    return m, my - m * mx
def onset(n, base, loss):
    d = load(n); t = [r[1] for r in d]; y = [r[2] for r in d]
    (m1, b1), (m2, b2) = ols(t[base[0]:base[1] + 1], y[base[0]:base[1] + 1]), ols(t[loss[0]:loss[1] + 1], y[loss[0]:loss[1] + 1])
    c1, c2 = sum(t[base[0]:base[1] + 1]) / (base[1] - base[0] + 1), sum(t[loss[0]:loss[1] + 1]) / (loss[1] - loss[0] + 1)
    lo, hi = min(t[base[0]:base[1] + 1]), max(t[loss[0]:loss[1] + 1])
    if c1 >= c2: return {"valid": False, "reason": "baseline not below loss window"}
    if not m2 < 0: return {"valid": False, "reason": "loss tangent does not decrease"}
    if not m2 < m1: return {"valid": False, "reason": "loss tangent not steeper than baseline", "m1": str(m1), "m2": str(m2)}
    tx = (b2 - b1) / (m1 - m2)
    if not lo <= tx <= hi: return {"valid": False, "reason": "intersection outside windows", "T": str(tx), "T_float": float(tx), "range": [float(lo), float(hi)]}
    return {"valid": True, "T": str(tx), "T_float": float(tx), "m1": str(m1), "b1": str(b1), "m2": str(m2), "b2": str(b2)}
def dtg(n, win):
    d = load(n); t = [r[1] for r in d]; y = [r[2] for r in d]
    idx = range(win[0] + 1, win[1])                       # interior points only
    g = {i: (y[i + 1] - y[i - 1]) / (t[i + 1] - t[i - 1]) for i in idx}
    mn = min(g.values()); at = [i for i in idx if g[i] == mn]
    res = {"min_dtg": str(mn), "rows": at, "unique": len(at) == 1, "interior_not_edge": len(at) == 1 and at[0] not in (win[0] + 1, win[1] - 1)}
    if len(at) == 1: res.update(T=str(t[at[0]]), csv_line=d[at[0]][0])
    return res
out = {}
out["main_onset"] = onset("tga_onset_dtg_main.csv", (0, 11), (13, 15))
out["main_dtg"] = dtg("tga_onset_dtg_main.csv", (12, 21))
out["percent_kelvin_onset_K"] = onset("tga_onset_dtg_percent_kelvin.csv", (0, 11), (13, 15))
out["percent_kelvin_dtg"] = dtg("tga_onset_dtg_percent_kelvin.csv", (12, 21))
out["tied_dtg"] = dtg("tga_dtg_tied.csv", (2, 8))
out["edge_dtg"] = dtg("tga_dtg_edge.csv", (0, 7))
out["parallel_onset"] = onset("tga_onset_parallel.csv", (0, 4), (6, 10))
out["shallow_onset"] = onset("tga_onset_shallow.csv", (0, 5), (7, 11))
out["sha256"] = {n: hashlib.sha256(open(f"{D}/{n}", "rb").read()).hexdigest() for n in sorted(__import__("os").listdir(D)) if n.endswith(".csv")}
print(json.dumps(out, indent=1))
```
