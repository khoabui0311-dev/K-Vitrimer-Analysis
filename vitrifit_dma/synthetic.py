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


# --------------------------------------------------------------------------- tensile
def tensile(*, e_mpa=50.0, yield_mpa=None, kink_strain=0.04, hardening_mpa=5.0, strain_break=1.5, step=0.002,
            tail_rows=6, rate_mm_min=50.0, gauge_mm=20.0, noise=0.0, seed=0):
    """Synthetic stress–strain to break (strain in mm/mm, stress in MPa).

    yield_mpa None: piecewise linear, slope e_mpa up to kink_strain, then hardening_mpa (exact known answers).
    yield_mpa set:  σ = σy·tanh(E·ε/σy) + H·ε (a smooth, realistic curve).
    After the break row, `tail_rows` rows of falling stress follow (the specimen has broken).
    """
    n = int(round(strain_break / step))
    e = np.round(np.arange(n + 1) * step, 12)
    if yield_mpa is None:
        s = np.where(e <= kink_strain, e_mpa * e, e_mpa * kink_strain + hardening_mpa * (e - kink_strain))
    else:
        s = yield_mpa * np.tanh(e_mpa * e / yield_mpa) + hardening_mpa * e
    if noise:
        rng = np.random.default_rng(seed)
        s = s + noise * rng.standard_normal(len(s))
        s[0] = 0.0
    tail_e = e[-1] + step * np.arange(1, tail_rows + 1) * 0.2
    tail_s = s[-1] * np.geomspace(0.25, 0.005, tail_rows)
    strain = np.concatenate([e, tail_e])
    stress = np.concatenate([s, tail_s])
    time_s = strain * gauge_mm / rate_mm_min * 60.0
    return {"time_s": time_s, "strain": strain, "stress_mpa": stress, "break_index": n}


def tensile_to_csv(data, *, columns="stress_strain", width_mm=5.0, thickness_mm=0.5, gauge_mm=20.0,
                   delimiter=",", decimal=".", preamble=()):
    if columns == "stress_strain":
        names = ["Time (s)", "Strain (%)", "Stress (MPa)"]
        cols = [data["time_s"], data["strain"] * 100.0, data["stress_mpa"]]
    elif columns == "force_displacement":
        names = ["Time (s)", "Displacement (mm)", "Force (N)"]
        cols = [data["time_s"], data["strain"] * gauge_mm, data["stress_mpa"] * width_mm * thickness_mm]
    else:  # "full": what a universal testing machine typically exports
        names = ["Time (s)", "Force (N)", "Length (mm)", "Displacement (mm)", "Stress (MPa)", "Strain (%)"]
        cols = [data["time_s"], data["stress_mpa"] * width_mm * thickness_mm, gauge_mm + data["strain"] * gauge_mm,
                data["strain"] * gauge_mm, data["stress_mpa"], data["strain"] * 100.0]
    lines = list(preamble) + [delimiter.join(names)]
    for i in range(len(cols[0])):
        cells = [repr(float(c[i])) for c in cols]
        if decimal == ",":
            cells = [c.replace(".", ",") for c in cells]
        lines.append(delimiter.join(cells))
    return "\n".join(lines) + "\n"
