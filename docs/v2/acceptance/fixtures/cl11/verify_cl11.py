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
