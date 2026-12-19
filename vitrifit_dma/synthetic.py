"""Synthetic DMA ramps with known answers (no laboratory data).

E′(T) = Er + (Eg − Er) / (1 + exp((T − Tm)/w))        [MPa]
tan δ(T) = Σ h_k · exp(−((T − Tα_k)/s_k)²)  (+ base)
E″ = tan δ · E′
"""
from __future__ import annotations

import numpy as np


def ramp(*, t_start=20.0, t_end=200.0, step=0.5, rate_c_min=3.0, eg=2500.0, er=8.0, tm=95.0, w=6.0,
         peaks=((105.0, 1.0, 9.0),), base=0.0, noise=0.0, seed=0):
    t = np.round(np.arange(t_start, t_end + step / 2, step), 10)
    e1 = er + (eg - er) / (1.0 + np.exp((t - tm) / w))
    tan = np.full_like(t, base)
    for ta, h, s in peaks:
        tan = tan + h * np.exp(-((t - ta) / s) ** 2)
    if noise:
        rng = np.random.default_rng(seed)
        tan = tan * (1 + noise * rng.standard_normal(len(t)))
        e1 = e1 * (1 + noise * rng.standard_normal(len(t)))
    e2 = tan * e1
    time_min = (t - t_start) / rate_c_min
    return {"time_min": time_min, "temperature_c": t, "storage_mpa": e1, "loss_mpa": e2, "tan_delta": tan}


def heat_cool_heat(**kw):
    up = ramp(**kw)
    down = {k: v[::-1][1:] for k, v in up.items()}
    t_end = up["time_min"][-1]
    down["time_min"] = t_end + (up["time_min"][-1] - up["time_min"][::-1][1:])
    up2 = {k: v[1:] for k, v in up.items()}
    up2["time_min"] = down["time_min"][-1] + up["time_min"][1:]
    return {k: np.concatenate([up[k], down[k], up2[k]]) for k in up}


def to_csv(data, *, delimiter=",", decimal=".", header=True, preamble=()):
    cols = ["time_min", "temperature_c", "storage_mpa", "loss_mpa", "tan_delta"]
    names = ["Time (min)", "Temperature (°C)", "Storage modulus E' (MPa)", "Loss modulus E'' (MPa)", "Tan delta"]
    lines = list(preamble)
    if header:
        lines.append(delimiter.join(names))
    for i in range(len(data["temperature_c"])):
        cells = []
        for c in cols:
            s = repr(float(data[c][i]))
            if decimal == ",":
                s = s.replace(".", ",")
            cells.append(s)
        lines.append(delimiter.join(cells))
    return "\n".join(lines) + "\n"
