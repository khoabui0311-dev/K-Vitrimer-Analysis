# CL-11 R2 — TGA extrapolated onset and DTG: revision answering CX-12 (proposal, docs only)

Status: **design proposal only**; VitriFit does not implement TGA. This file revises CL-11 (`a77d7f0`, `TGA_ONSET_DTG_PACKET.md`) after
Codex's numerical review CX-12 (#6 comment 7262143255). Where the two disagree, **this file wins**. The CL-11 file stays unchanged as history.
The R2 fixtures are in `fixtures/cl11r2/`. Two of them are byte-identical copies of the CL-11 main and Kelvin files.

Evidence: **[V]** computed by the script in section 6 (stdlib, exact `Fraction`, no project code) and cross-checked with NumPy `polyfit`/`gradient`
(onset 354.25742574257407 °C, DTG row 14; irregular-grid derivative −0.04 at t = 2); **[U]** open. No standard was read and no conformance is claimed.

## 1. What changed and why (CX-12 → R2)

| CX-12 | Finding | R2 resolution |
|---|---|---|
| (1) | The valid fixture used loss rows 13–15 (3 points), but the rule requires ≥ 4. The verifier did not enforce minimum points, overlap, strict heating or gas | The rule is **kept at ≥ 4** (CL-11 already stated it). The valid input becomes **loss rows 13–16** and the golden values are recomputed. The old 3-row input is now a **refusal fixture**. The verifier enforces: ≥ 4 points per onset window, no overlap (baseline ends before loss starts), strictly increasing temperature inside each window, and one non-empty gas value constant across both windows |
| (2) | The interior non-edge rule implies ≥ 5 points. A non-negative minimum and float near-ties must be refused | DTG window **≥ 5 points**. Refuse when the minimum derivative is **≥ 0** (no loss). A tie is decided with a **declared relative tolerance** (proposal OT-9), not by accidental float equality |
| (3) | The central secant across unequal spacings is not the derivative at the observed row (t = [0,1,2,4,7], m = 10 − 0.01t²: secant −0.05 vs exact −0.04) | `tga_dtg_central_difference_v1` **refuses irregular grids** (proposal OT-10 tolerance). A **separate** id `tga_dtg_three_point_unequal_v1` uses the unequal-spacing three-point formula. It is exact for quadratics and equals the central difference on a uniform grid. Owner choice which (if any) ships |
| (4) | Basis invariance holds only under positive constant scaling with unchanged windows and no mass correction or cropping | Statement narrowed (section 3). Unit and basis are always reported; the DTG magnitude is a distinct quantity from the peak temperature |

## 2. Rules (refuse with a stored reason, write no number)

**Onset** `tga_onset_tangent_intersection_v1`: two windows, each ≥ 4 points, with temperature strictly increasing inside the window and one constant
non-empty gas. Baseline last row < loss first row, and the gas is the same in both windows. OLS line in each window. The loss slope is < 0 and
steeper (more negative) than the baseline. The intersection lies in [first baseline T, last loss T]. The temperature unit is declared; K is converted
by −273.15 and recorded.

**DTG** (both ids): window ≥ 5 points, strictly increasing temperature, constant gas. Derivatives are computed only at interior rows. Refuse if the
minimum is ≥ 0. Refuse if more than one interior row lies within `tie_rel_tol·|min|` of the minimum. Refuse if the minimum is at the first or last
interior row.
- `tga_dtg_central_difference_v1`: d_i = (m_{i+1} − m_{i−1}) / (T_{i+1} − T_{i−1}). The id **refuses** when max spacing / min spacing − 1 > `grid_rel_tol`.
- `tga_dtg_three_point_unequal_v1` (new, proposed): with h₋ = T_i − T_{i−1} and h₊ = T_{i+1} − T_i,
  d_i = (h₋²·m_{i+1} − h₊²·m_{i−1} − (h₋² − h₊²)·m_i) / (h₋·h₊·(h₋ + h₊)). No grid-uniformity requirement. Neither id smooths (OT-2 is still open).

Report: the observed row, its CSV line and both neighbour CSV lines, the temperature, the derivative value with its unit, the grid spacing range, the id, and both tolerances.

## 3. Basis and unit invariance (narrowed, [V] on these fixtures only)

The onset temperature and the DTG peak **temperature/row** are unchanged when every mass is multiplied by the **same positive constant** (mg ↔ %
of a fixed reference), with **the same selected rows**, and with no mass correction, blank subtraction, cropping or re-basing that changes
individual points or the windows. They are not invariant under a buoyancy/blank correction, a drying-step re-basing that drops rows, or a
different window choice. The DTG **value** scales with the basis (mg/°C vs %/°C) and is a separate quantity that needs the mass basis id
(OT-6). A declared K→°C shift leaves differences and therefore DTG values unchanged per kelvin = per °C.

## 4. Golden results [V] (`fixtures/cl11r2/expected.json`)

| Case | Input | Expected |
|---|---|---|
| main onset | `tga_onset_dtg_main.csv`, baseline 0–11, **loss 13–16** | valid. Baseline −1/2000 mg/°C, b 201/20. Loss −51/1000, b 1397/50. **T = 35780/101 = 354.2574 °C** (was 355.6575 with 3 rows) |
| main onset, 3 loss rows | loss 13–15 | **refused**: 3 points < 4 |
| main onset, overlap | baseline 0–13, loss 13–16 | **refused**: overlap |
| main DTG (both ids) | window 12–21 | valid: −11/200 mg/°C at **row 14, 380 °C, CSV line 16**, neighbours lines 15/17. Both ids agree (uniform grid) |
| Kelvin/% copy | `tga_onset_dtg_percent_kelvin.csv`, same windows, declared K | onset 35780/101 °C (identical); DTG −11/20 %/°C at row 14 |
| gas switch | `tga_onset_gas_switch.csv` (Air from row 14) | onset **refused**: gas not constant in rows 13–16 |
| non-monotonic | `tga_nonmonotonic.csv` (row 15 repeats 380 °C) | DTG **refused**: temperature not strictly increasing |
| short | `tga_dtg_short.csv`, 4 points | DTG **refused**: < 5 points |
| no loss | `tga_dtg_no_loss.csv` | DTG **refused**: minimum ≥ 0 |
| near tie | `tga_dtg_near_tie.csv` | exact derivatives −1/20 and −49999999999/10¹² (relative gap 2·10⁻¹¹) → **refused** as a tie under tie_rel_tol = 10⁻⁹ |
| irregular, central id | `tga_dtg_irregular.csv` (T 300,301,302,304,307; m = 10 − 0.01(T−300)²) | **refused**: spacing 1..3 °C |
| irregular, unequal id | same | derivatives −1/50, **−1/25** (row 2; the secant would give −1/20), −2/25 = exact −0.02(T−300); minimum at the last interior row → **refused** (edge) |

The SHA-256 of every CSV is in `expected.json`. The fixtures are committed with LF line endings.

## 5. Open owner decisions added by R2 (proposals in italics)

- **OT-9 Tie tolerance.** *Relative 10⁻⁹, stored in config; it only absorbs representation noise.* A larger value (for example 1 %) would be a scientific convention about real peak ambiguity and needs Khoa.
- **OT-10 Grid uniformity / derivative id.** *Ship `tga_dtg_three_point_unequal_v1` as the default, because real TGA temperature spacing is rarely exactly uniform.* Keep the central-difference id only for uniform grids within grid_rel_tol = 10⁻⁹, or drop it. Choosing between them is Khoa's call. Neither smooths; noisy data still depends on OT-2.
- OT-1…OT-8 of CL-11 are unchanged and still open.

## 6. Verification script

Run: `python3 -I verify_cl11r2.py docs/v2/acceptance/fixtures/cl11r2`. The output equals the `expected` object of `expected.json`.
The script is kept here as documentation; it is not a committed `.py` file.

```python
# verify_cl11r2.py <fixtures/cl11r2 dir> -- stdlib only, exact Fraction arithmetic, no project code
import csv, hashlib, json, os, sys
from fractions import Fraction as F
D = sys.argv[1]
TIE_REL_TOL = F(1, 10**9)    # OT-9 proposal: |g - g_min| <= TIE_REL_TOL*|g_min| counts as a tie
GRID_REL_TOL = F(1, 10**9)   # OT-10 proposal: max/min spacing - 1 <= GRID_REL_TOL is "uniform"
def load(n, unit):
    with open(f"{D}/{n}", newline="") as fh:
        r = list(csv.reader(fh))
    off = F(-27315, 100) if unit == "K" else F(0)                    # declared K -> C, recorded
    return [(i + 2, F(a) + off, F(b), g) for i, (a, b, g) in enumerate(r[1:])]   # (csv_line, T_C, mass, gas)
def window_ok(d, w, min_pts):
    s = d[w[0]:w[1] + 1]
    if len(s) < min_pts: return f"window rows {w[0]}-{w[1]} has {len(s)} points < {min_pts}"
    if any(b[1] <= a[1] for a, b in zip(s, s[1:])): return f"temperature not strictly increasing in rows {w[0]}-{w[1]}"
    if len({r[3] for r in s}) != 1 or not s[0][3]: return f"gas not constant in rows {w[0]}-{w[1]}"
    return None
def ols(x, y):
    mx, my = sum(x) / len(x), sum(y) / len(y)
    m = sum((a - mx) * (b - my) for a, b in zip(x, y)) / sum((a - mx) ** 2 for a in x)
    return m, my - m * mx
def onset(n, base, loss, unit="C"):
    d = load(n, unit)
    for w in (base, loss):
        e = window_ok(d, w, 4)
        if e: return {"valid": False, "reason": e}
    if not base[1] < loss[0]: return {"valid": False, "reason": "windows overlap or baseline not before loss"}
    if d[loss[0]][3] != d[base[0]][3]: return {"valid": False, "reason": "gas differs between windows"}
    tb, yb = [r[1] for r in d[base[0]:base[1] + 1]], [r[2] for r in d[base[0]:base[1] + 1]]
    tl, yl = [r[1] for r in d[loss[0]:loss[1] + 1]], [r[2] for r in d[loss[0]:loss[1] + 1]]
    (m1, b1), (m2, b2) = ols(tb, yb), ols(tl, yl)
    if not m2 < 0: return {"valid": False, "reason": "loss tangent does not decrease"}
    if not m2 < m1: return {"valid": False, "reason": "loss tangent not steeper than baseline"}
    tx = (b2 - b1) / (m1 - m2)
    if not tb[0] <= tx <= tl[-1]: return {"valid": False, "reason": "intersection outside windows", "T_c": str(tx)}
    return {"valid": True, "T_c_exact": str(tx), "T_c": float(tx), "m1": str(m1), "b1": str(b1), "m2": str(m2), "b2": str(b2)}
def deriv(d, i, method):
    (_, t0, y0, _), (_, t1, y1, _), (_, t2, y2, _) = d[i - 1], d[i], d[i + 1]
    if method == "central": return (y2 - y0) / (t2 - t0)
    hm, hp = t1 - t0, t2 - t1                                          # unequal-spacing three-point formula
    return (hm * hm * y2 - hp * hp * y0 - (hm * hm - hp * hp) * y1) / (hm * hp * (hm + hp))
def dtg(n, w, method="central", unit="C"):
    d = load(n, unit)
    e = window_ok(d, w, 5)
    if e: return {"valid": False, "reason": e}
    h = [d[i + 1][1] - d[i][1] for i in range(w[0], w[1])]
    if method == "central" and max(h) / min(h) - 1 > GRID_REL_TOL:
        return {"valid": False, "reason": f"irregular grid (spacing {min(h)}..{max(h)}); central-difference id refuses"}
    idx = range(w[0] + 1, w[1])
    g = {i: deriv(d, i, method) for i in idx}
    mn = min(g.values()); vals = {i: str(v) for i, v in g.items()}
    if mn >= 0: return {"valid": False, "reason": "no mass loss (minimum derivative >= 0)", "values": vals}
    at = [i for i in idx if abs(g[i] - mn) <= TIE_REL_TOL * abs(mn)]
    if len(at) > 1: return {"valid": False, "reason": f"tie within declared tolerance at rows {at}", "values": vals}
    if at[0] in (w[0] + 1, w[1] - 1): return {"valid": False, "reason": f"minimum at window-edge interior row {at[0]}", "values": vals}
    i = at[0]
    return {"valid": True, "min_exact": str(mn), "row": i, "csv_line": d[i][0], "T_c": float(d[i][1]), "neighbour_csv_lines": [d[i - 1][0], d[i + 1][0]]}
M, K = "tga_onset_dtg_main.csv", "tga_onset_dtg_percent_kelvin.csv"
out = {
 "main_onset": onset(M, (0, 11), (13, 16)),
 "main_onset_three_loss_rows": onset(M, (0, 11), (13, 15)),
 "main_onset_overlap": onset(M, (0, 13), (13, 16)),
 "main_dtg_central": dtg(M, (12, 21)),
 "main_dtg_unequal": dtg(M, (12, 21), "unequal"),
 "kelvin_onset": onset(K, (0, 11), (13, 16), "K"),
 "kelvin_dtg_central": dtg(K, (12, 21), "central", "K"),
 "gas_switch_onset": onset("tga_onset_gas_switch.csv", (0, 11), (13, 16)),
 "nonmonotonic_dtg": dtg("tga_nonmonotonic.csv", (12, 21)),
 "short_dtg": dtg("tga_dtg_short.csv", (0, 3)),
 "no_loss_dtg": dtg("tga_dtg_no_loss.csv", (0, 5)),
 "near_tie_dtg": dtg("tga_dtg_near_tie.csv", (0, 5)),
 "irregular_dtg_central": dtg("tga_dtg_irregular.csv", (0, 4)),
 "irregular_dtg_unequal": dtg("tga_dtg_irregular.csv", (0, 4), "unequal"),
}
out["sha256"] = {n: hashlib.sha256(open(f"{D}/{n}", "rb").read()).hexdigest() for n in sorted(os.listdir(D)) if n.endswith(".csv")}
print(json.dumps(out, indent=1))
```
