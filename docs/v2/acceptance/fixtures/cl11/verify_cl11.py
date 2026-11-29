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
