# CL-11 — TGA extrapolated onset, max-DTG onset and DTG: acceptance packet v3 (proposal, docs only)

Status: **design proposal only**. VitriFit does not implement TGA. This packet follows Khoa's decision of 2026-11-29 21:14 Paris
(relayed on #6, 7261929347): he does **not** want T5/T10/T50; he wants the **extrapolated onset** and **DTG**. CL-04 (`2385870`) is therefore not the
first-slice target (it remains a record of the T-x alternative). Nothing here authorizes runtime, schema or UI work.
Revision v3 follows Khoa's decisions of 2026-11-29 21:49-21:50 Paris (#6, 7262389290 and 7262405788): add a second, **standard-style onset** (tangent at the maximum-DTG point) as a separate definition; smoothing stays minimal (none by default); the mass basis is the instrument-entered initial mass [R, awaiting his confirmation]. v2 answered the independent review CX-12 (7262143255) of the first head `a77d7f0`: four findings, all addressed below.

Evidence labels: **[V]** computed by executing the script in section 7 (Python standard library, exact `Fraction` arithmetic, no project code) and
cross-checked with NumPy; **[R]** read in code at `7db445f`; **[U]** unverified / open. Standards (ISO 11358-1, ASTM E1131, ASTM E2550) are named only as places
where conventions must be checked; their content was **not** read, and no conformance is claimed.

## 1. Quantities (placeholder ids, to be confirmed by Codex/Khoa)

| Quantity | Placeholder id | Definition |
|---|---|---|
| Extrapolated onset | `tga_onset_tangent_intersection_v1` | Two user-selected row windows: a **baseline** window (before the step) and a **loss** window (on the steep part of the step). Ordinary least-squares line of mass vs temperature in each; onset = temperature where the two lines intersect. Same construction as the DMA onset `storage_modulus_tangent_intersection_v1` [R], on a linear mass axis |
| Onset at max DTG | `tga_onset_tangent_at_max_dtg_v1` | **Separate definition, not a replacement.** Baseline window (OLS line, ≥ 4 points) strictly before a DTG window (≥ 5 points). Take the unique, interior, negative DTG minimum row p of `tga_dtg_three_point_v1`; the tangent has the DTG value as slope s and passes through the **observed** mass of row p (no fitted peak value). Onset = temperature where this tangent meets the baseline line, T = T_p + (m_p − b₁ − m₁T_p)/(m₁ − s). Operational name only: I have not read ISO 11358-1, so no conformance is claimed [U] |
| DTG | `tga_dtg_three_point_v1` | d(mass)/dT at each interior point of a user window by the **three-point formula for unequal spacing**, with h₁ = T_i − T_(i−1), h₂ = T_(i+1) − T_i: d_i = −h₂/(h₁(h₁+h₂))·m_(i−1) + (h₂−h₁)/(h₁h₂)·m_i + h₁/(h₂(h₁+h₂))·m_(i+1). Exact for quadratics, reduces to the central difference (m_(i+1) − m_(i−1))/(T_(i+1) − T_(i−1)) on a uniform grid. **No smoothing.** Reported as the observed row of the unique, interior, most negative value (fastest loss), in mg/°C or %/°C |

Validity rules (all refuse with a stored reason and write no number; none is a standards criterion). Changes from the first head are marked **new**:

- Onset: baseline and loss windows each have **at least 4 points** (CX-12 finding 1: the first fixture used 3; the main fixture now uses 4 and the golden values are recomputed);
  the windows do not overlap and the loss window follows the baseline; baseline mean temperature below loss mean temperature; loss slope < 0 and steeper than baseline; the
  intersection lies inside [lowest T of the baseline window, highest T of the loss window].
- Onset at max DTG (**new in v3**): baseline window strictly before the DTG window; every DTG refusal (fewer than 5 points, no negative minimum, tie, minimum not interior) propagates and writes no number; tangent slope strictly more negative than the baseline slope; the intersection must lie in [lowest baseline T, T_p) — an intersection at or after the peak, or below the baseline window, is refused. The tangent through an *observed* mass makes this onset sensitive to noise at row p; the result reports the baseline scatter and the user judges (OT-8).
- Both quantities: temperature strictly increasing (single heating pass) **inside the selected rows**; **one gas** across the selected rows; declared temperature unit (°C, or K converted and recorded). **new:** the verifier enforces these (CX-12 finding 1).
- DTG: window with **at least 5 points** (3 interior points are needed so the minimum can be interior, **new**, finding 2); the minimum must be **negative**
  (an all-gain or no-loss window is refused, **new**); the minimum is **unique** within a declared relative tolerance of **1e-9** stored in the config (two interior values are tied if
  |a − b| ≤ 1e-9·max(|a|, |b|), **new**; the value is an owner decision, OT-9); the minimum must not be at the first or last interior point.
- **new (finding 3): unequal spacing.** The first head used a secant (m_(i+1) − m_(i−1))/(T_(i+1) − T_(i−1)), which is not a derivative at the observed row when neighbour spacings differ.
  Worked case [V]: T = 0, 1, 2, 4, 7 and m = 10 − T²/100; at T = 2 the secant is −1/20 while the exact derivative is −1/25 = the three-point value. The definition above is exact for this case and
  equals the central difference on the uniform grid used by the fixtures, so the golden values do not change for that reason.
- **new (finding 4): basis invariance holds only under stated conditions.** Onset temperature and DTG peak temperature are unchanged **only if** every selected mass is multiplied by the same
  positive constant (unit change, or % with one fixed reference), the selected windows are unchanged, and no mass correction, cropping or offset is applied. A basis that subtracts a constant
  (for example a residue or a blank) or changes the selected rows is a different input, not a rescaling. A DTG *value* always carries its unit and basis (mg/°C or %/°C with the reference stated).

## 2. Main worked example — `fixtures/cl11/tga_onset_dtg_main.csv`

23 rows, temperature 100–540 °C (heating, step 20 °C), mass in mg, gas N₂ on every row. Header is CSV line 1, so `csv_line = row + 2`.
Rows 0–11 (100–320 °C) lie exactly on the baseline line m = 10.05 − T/2000. Rows 12–22: 9.8800, 9.6000, 8.5500, 7.4500, 6.5000, 6.3000, 6.2000, 6.1500, 6.1400, 6.1350, 6.1300 (340–540 °C).

**Onset**, inputs `baseline_rows = 0–11`, `loss_rows = 13–16` (360, 380, 400, 420 °C: 9.60, 8.55, 7.45, 6.50 mg; four points):

1. Baseline OLS (exact): slope m₁ = −1/2000, intercept b₁ = 201/20 = 10.05.
2. Loss OLS: mean T = 390, deviations −30, −10, 10, 30 (Sxx = 2000); Σ dx·m = −104 → slope m₂ = −104/2000 = −13/250 = −0.052; mean mass 8.025; intercept b₂ = 8.025 + 0.052·390 = 28.305.
3. Intersection: 10.05 − T/2000 = 28.305 − 0.052·T → 0.0515·T = 18.255 → **T = 36510/103 = 354.4660 °C**.
4. Checks: ≥ 4 points each ✓; m₂ < 0 and m₂ < m₁ ✓; baseline mean T 210 < loss mean T 390 ✓; T inside [100, 420] ✓ → valid. Using only rows 13–15 (three points) is refused by the rule.

**DTG**, window rows 12–21 (interior rows 13–20), uniform 20 °C grid so the three-point value equals the central difference, mg/°C:

| row | T °C | d(mass)/dT |
|---|---|---|
| 13 | 360 | (8.55 − 9.88)/40 = −0.03325 |
| **14** | **380** | **(7.45 − 9.60)/40 = −0.05375** |
| 15 | 400 | (6.50 − 8.55)/40 = −0.05125 |
| 16 | 420 | (6.30 − 7.45)/40 = −0.02875 |

Unique minimum at **row 14, 380 °C, CSV line 16, −0.05375 mg/°C = −0.5375 %/°C** on a 10.000 mg basis, negative ✓, interior ✓. The temperature is an observed grid point (spacing 20 °C);
no interpolated or fitted peak is claimed, and the result reports the spacing.

### 2b. Max-DTG onset on the same file [V]

Inputs `baseline_rows = 0–11`, `dtg_window_rows = 12–21`. DTG minimum: row 14 (380 °C, CSV line 16), slope s = −43/800 = −0.05375 mg/°C, observed mass 8.55 mg. Baseline from section 2: m₁ = −1/2000, b₁ = 201/20.
Intersection: 10.05 − T/2000 = 8.55 − 0.05375·(T − 380) → 0.05325·T = 18.925 → **T = 75700/213 = 355.3991 °C**. It lies inside [100, 380) ✓; s < m₁ ✓.
For comparison the two-window onset of section 2 is 354.4660 °C on the same file; the ≈ 0.9 °C difference is a property of the two constructions on this synthetic data, not a statement about real curves.
NumPy cross-check of the same arithmetic: 355.39906103286… °C. Kelvin/percent file: 2677619/4260 K → 355.3991 °C after the declared conversion.

## 3. Other fixtures [V]

| Fixture | Input | Expected |
|---|---|---|
| `tga_onset_dtg_percent_kelvin.csv` | same data, mass in % (100 % = first point), temperature in K | onset 1292889/2060 K = 354.4660 °C after the declared K→°C conversion; DTG −0.5375 %/°C at 380 °C, row 14 — same temperatures as the mg/°C file |
| `tga_dtg_tied.csv`, window rows 2–8 | straight steep segment | four tied minima (rows 3–6, −1/20 mg/°C) → **refused** |
| `tga_dtg_edge.csv`, window rows 0–7 | loss still accelerating | minimum (−13/400) at the last interior row 6 → **refused** (not interior) |
| `tga_dtg_no_loss.csv`, window rows 0–6 | mass only rises | minimum derivative +1/2000 mg/°C, not negative → **refused** (no loss) |
| `tga_onset_parallel.csv`, windows 0–4 and 6–10 | no step | slopes −1/2000 and −1/2000 → **refused** (loss tangent not steeper) |
| `tga_onset_shallow.csv`, windows 0–5 and 7–11 | loss window barely steeper | intersection at −100/3 °C, outside [100, 320] → **refused** |
| `tga_onset_dtg_main.csv`, loss rows 13–15 | three-point loss window | **refused** (needs at least 4 points) |
| max-DTG onset, main file, baseline rows 9–11 | three-point baseline | **refused** (needs at least 4 points) |
| max-DTG onset, main file, baseline 0–12 vs DTG window 12–21 | overlapping windows | **refused** (baseline must end before the DTG window) |
| max-DTG onset, `tga_dtg_tied.csv`, baseline 0–3, window 4–9 | tied minima | **refused** (DTG refusal propagates) |
| `tga_onset_maxdtg_gentle.csv`, baseline 0–5, window 6–12 | baseline slope −1/100, tangent slope −11/2000 | **refused** (tangent not steeper than baseline) |
| `tga_onset_maxdtg_outside_low.csv`, same windows | mass jump before the window, small DTG minimum | **refused** (intersection −2180/3 °C, below the baseline window) |
| `tga_onset_maxdtg_after_peak.csv`, same windows | opposite jump | **refused** (intersection 3820/3 °C, after the peak) |

`tga_dtg_edge.csv` and `tga_dtg_no_loss.csv` have only 8 and 7 rows, too short for 4 baseline + 5 window rows; their refusals reach the new onset through the shared DTG rule and an implementation must test them with longer inputs (stated, not claimed as run).

Golden SHA-256 values, exact rationals and the irregular-grid example are in `fixtures/cl11/expected.json`. Fixtures are committed with LF line endings; any byte change changes the hash.

## 4. Provenance to record with every value (proposal)

Raw-file SHA-256; row index **and** CSV line of the DTG minimum (and of both neighbours used; for the max-DTG onset also the observed mass at that row and the tangent slope); both window row ranges, their OLS slopes and intercepts, n and residual scatter; the
declared mass unit and, for %, what 100 % refers to; the declared temperature unit and any conversion factor; the temperature source (sample vs furnace/program, CL-04 OD-10); heating rate
and gas per row; the DTG tie tolerance; the placeholder definition id and an algorithm version; and the decisions OT-1…OT-9 as stored config, so a record recomputes exactly.

## 5. Interaction with other contracts

- CL-06 (`fcb65e6`) and Codex's reconciled M1 contract (CX-11): both quantities get registry entries with comparability keys atmosphere, scan rate, temperature source and, for a % value, mass basis id.
  Onset and Tmax do not need the mass basis as a key under the conditions in section 1; a DTG magnitude does.
- The declared temperature unit (`claude/thermal-temperature-unit`, `054bb6c`, and Codex's candidate CX-13) is the mechanism needed here; this packet assumes it.

## 6. Open owner decisions (all open; proposals in italics)

- **OT-1 Onset construction. DECIDED (21:50):** both definitions are offered as **separate ids**: `tga_onset_tangent_intersection_v1` (two user windows) and `tga_onset_tangent_at_max_dtg_v1` (tangent at max DTG). Neither is claimed to be a standard; ISO 11358-1 unread [U]. Still open: which one the UI shows first.
- **OT-2 DTG smoothing. DECIDED (21:50): do not smooth heavily.** *Raw three-point derivative only* (default, no smoothing, M1 scope). Real instrument noise usually makes an unsmoothed derivative unusable; a smoothed DTG (for example Savitzky–Golay with a declared window and order) is a **separate definition id** with the parameters stored.
- **OT-3 Derivative variable.** *d(mass)/dT.* Alternative d(mass)/dt in %/min, which needs a time column and a declared rate.
- **OT-4 Peak resolution.** *Observed row plus the reported local grid spacing.* Alternative: an interpolated peak, which adds a model.
- **OT-5 Several steps.** *One user window per peak; no automatic peak finding.*
- **OT-6 Mass basis for % values.** Khoa (21:49): the mass entered into the instrument; read as the **initial entered mass = 100 %, stored as provenance** [R, to confirm]; dried-mass re-basing is not offered. Not needed for onset and Tmax under the section 1 conditions, needed for any percent value.
- **OT-7 Endset / more than one onset.** *Not in the first slice.*
- **OT-8 Noise guard.** *No hidden threshold;* the result reports the baseline scatter and the user judges.
- **OT-9 DTG tie tolerance.** *1e-9 relative, stored with the record* (finding 2). A looser tolerance is a scientific choice for Khoa.

Not in scope: runtime, adapters, UI, smoothing implementation, kinetics, atmosphere switches (CL-04 case C still applies), buoyancy or blank correction, and any standards claim.

## 7. Independent verification script

Run: `python3 -I docs/v2/acceptance/fixtures/cl11/verify_cl11.py docs/v2/acceptance/fixtures/cl11` (the output reproduces `expected.json`).

```python
# verify_cl11.py <fixtures/cl11 dir> -- stdlib only, exact rational arithmetic, no project code.
# Enforces the packet's validity rules: >=4 points per onset window, >=5 points in a DTG window, strictly increasing
# temperature, one gas across the selected rows, non-overlapping onset windows, DTG tie tolerance 1e-9 (relative).
# v3 adds tga_onset_tangent_at_max_dtg_v1: baseline OLS line (>=4 points, strictly before the DTG window) intersected with the tangent
# at the unique interior negative DTG minimum (slope = three-point derivative, through the OBSERVED mass of that row).
import csv, hashlib, json, os, sys
from fractions import Fraction as F
D = sys.argv[1]
RTOL = F(1, 10**9)
def load(n):
    with open(f"{D}/{n}", newline="") as fh:
        r = list(csv.reader(fh))
    return [(i + 2, F(a), F(b), g) for i, (a, b, g) in enumerate(r[1:])]      # (csv_line, T, mass, gas)
def screen(d, lo, hi, what, minpts):
    sel = d[lo:hi + 1]
    if len(sel) < minpts: return f"{what}: needs at least {minpts} points"
    if any(b[1] <= a[1] for a, b in zip(sel, sel[1:])): return f"{what}: temperature must strictly increase (heating)"
    if len({r[3] for r in sel}) > 1: return f"{what}: gas changes inside the window"
    return None
def ols(x, y):
    mx, my = sum(x) / len(x), sum(y) / len(y)
    m = sum((a - mx) * (b - my) for a, b in zip(x, y)) / sum((a - mx) ** 2 for a in x)
    return m, my - m * mx
def onset(n, base, loss):
    d = load(n)
    if not base[1] < loss[0]: return {"valid": False, "reason": "windows overlap or loss window not after baseline"}
    for nm, w in (("baseline", base), ("loss", loss)):
        e = screen(d, w[0], w[1], nm, 4)
        if e: return {"valid": False, "reason": e}
    t = [r[1] for r in d]; y = [r[2] for r in d]
    (m1, b1), (m2, b2) = ols(t[base[0]:base[1] + 1], y[base[0]:base[1] + 1]), ols(t[loss[0]:loss[1] + 1], y[loss[0]:loss[1] + 1])
    lo, hi = min(t[base[0]:base[1] + 1]), max(t[loss[0]:loss[1] + 1])
    if not m2 < 0: return {"valid": False, "reason": "loss tangent does not decrease"}
    if not m2 < m1: return {"valid": False, "reason": "loss tangent not steeper than baseline", "m1": str(m1), "m2": str(m2)}
    tx = (b2 - b1) / (m1 - m2)
    if not lo <= tx <= hi: return {"valid": False, "reason": "intersection outside windows", "T": str(tx), "T_float": float(tx), "range": [float(lo), float(hi)]}
    return {"valid": True, "T": str(tx), "T_float": float(tx), "m1": str(m1), "b1": str(b1), "m2": str(m2), "b2": str(b2)}
def d3(t, y, i):                                           # three-point derivative, exact for quadratics, any spacing
    h1, h2 = t[i] - t[i - 1], t[i + 1] - t[i]
    return -h2 / (h1 * (h1 + h2)) * y[i - 1] + (h2 - h1) / (h1 * h2) * y[i] + h1 / (h2 * (h1 + h2)) * y[i + 1]
def dtg(n, win):
    d = load(n)
    e = screen(d, win[0], win[1], "DTG window", 5)
    if e: return {"valid": False, "reason": e}
    t = [r[1] for r in d]; y = [r[2] for r in d]
    idx = range(win[0] + 1, win[1]); g = {i: d3(t, y, i) for i in idx}
    mn = min(g.values())
    if mn >= 0: return {"valid": False, "reason": "no mass loss: minimum derivative is not negative", "min_dtg": str(mn)}
    at = [i for i in idx if abs(g[i] - mn) <= RTOL * abs(mn)]
    res = {"min_dtg": str(mn), "rows": at, "unique": len(at) == 1}
    if len(at) != 1: return {**res, "valid": False, "reason": "tied minima"}
    if at[0] in (win[0] + 1, win[1] - 1): return {**res, "valid": False, "reason": "minimum at the first/last interior row (not interior)"}
    return {**res, "valid": True, "T": str(t[at[0]]), "csv_line": d[at[0]][0]}
def onset_maxdtg(n, base, win):
    d = load(n)
    if not base[1] < win[0]: return {"valid": False, "reason": "baseline window must end before the DTG window starts"}
    e = screen(d, base[0], base[1], "baseline", 4) or screen(d, win[0], win[1], "DTG window", 5)
    if e: return {"valid": False, "reason": e}
    if len({r[3] for r in d[base[0]:base[1] + 1] + d[win[0]:win[1] + 1]}) > 1: return {"valid": False, "reason": "gas changes between baseline and DTG window"}
    r = dtg(n, win)
    if not r["valid"]: return {"valid": False, "reason": "DTG refused: " + r["reason"]}
    t = [x[1] for x in d]; y = [x[2] for x in d]; p = r["rows"][0]
    s = d3(t, y, p); m1, b1 = ols(t[base[0]:base[1] + 1], y[base[0]:base[1] + 1])
    if not s < m1: return {"valid": False, "reason": "tangent at the DTG minimum not steeper than baseline", "slope": str(s), "m1": str(m1)}
    tx = t[p] + (y[p] - (b1 + m1 * t[p])) / (m1 - s)         # solve y_p + s(T - T_p) = b1 + m1 T
    lo = min(t[base[0]:base[1] + 1])
    if not lo <= tx < t[p]: return {"valid": False, "reason": "intersection outside [lowest baseline T, peak T)", "T_float": float(tx), "range": [float(lo), float(t[p])]}
    return {"valid": True, "T": str(tx), "T_float": float(tx), "tangent_slope": str(s), "peak_row": p, "peak_csv_line": d[p][0], "peak_T": str(t[p]), "m1": str(m1), "b1": str(b1)}
out = {}
out["main_onset"] = onset("tga_onset_dtg_main.csv", (0, 11), (13, 16))
out["main_dtg"] = dtg("tga_onset_dtg_main.csv", (12, 21))
out["percent_kelvin_onset_K"] = onset("tga_onset_dtg_percent_kelvin.csv", (0, 11), (13, 16))
out["percent_kelvin_dtg"] = dtg("tga_onset_dtg_percent_kelvin.csv", (12, 21))
out["tied_dtg"] = dtg("tga_dtg_tied.csv", (2, 8))
out["edge_dtg"] = dtg("tga_dtg_edge.csv", (0, 7))
out["no_loss_dtg"] = dtg("tga_dtg_no_loss.csv", (0, 6))
out["parallel_onset"] = onset("tga_onset_parallel.csv", (0, 4), (6, 10))
out["shallow_onset"] = onset("tga_onset_shallow.csv", (0, 5), (7, 11))
out["main_onset_three_point_loss_window"] = onset("tga_onset_dtg_main.csv", (0, 11), (13, 15))     # too few points: refused
out["maxdtg_main"] = onset_maxdtg("tga_onset_dtg_main.csv", (0, 11), (12, 21))
out["maxdtg_percent_kelvin_K"] = onset_maxdtg("tga_onset_dtg_percent_kelvin.csv", (0, 11), (12, 21))
out["maxdtg_main_short_baseline"] = onset_maxdtg("tga_onset_dtg_main.csv", (9, 11), (12, 21))
out["maxdtg_main_overlap"] = onset_maxdtg("tga_onset_dtg_main.csv", (0, 12), (12, 21))
out["maxdtg_tied_dtg"] = onset_maxdtg("tga_dtg_tied.csv", (0, 3), (4, 9))       # DTG refusals propagate (edge/no-loss fixtures are too short for 4+5 rows)
out["maxdtg_gentle"] = onset_maxdtg("tga_onset_maxdtg_gentle.csv", (0, 5), (6, 12))
out["maxdtg_outside_low"] = onset_maxdtg("tga_onset_maxdtg_outside_low.csv", (0, 5), (6, 12))
out["maxdtg_after_peak"] = onset_maxdtg("tga_onset_maxdtg_after_peak.csv", (0, 5), (6, 12))
t = [F(x) for x in (0, 1, 2, 4, 7)]; m = [F(10) - F(1, 100) * x * x for x in t]
out["irregular_grid_example"] = {"t": [str(x) for x in t], "mass": "10 - t^2/100", "at_t2": {
    "secant": str((m[3] - m[1]) / (t[3] - t[1])), "three_point": str(d3(t, m, 2)), "exact_derivative": "-1/25"}}
out["sha256"] = {n: hashlib.sha256(open(f"{D}/{n}", "rb").read()).hexdigest() for n in sorted(os.listdir(D)) if n.endswith(".csv")}
print(json.dumps(out, indent=1))
```
