"""Deterministic synthetic laboratory project for CL-51 (three polymer systems; no real data).

Run: python docs/v2/acceptance/fixtures/cl51/make_fixtures.py
All values are generated from closed-form models, so expectations are exact:
  relaxation  G(t) = G0 exp(-t/tau),  tau(T) = tau_ref exp(Ea/R (1/T - 1/T_ref)),  T_ref = 150 C
  DMA         E'(T) sigmoid glass->rubber at Tg_dma; E'' Gaussian peak; one heating then one cooling segment
  DSC         heat-flow step with midpoint Tg_dsc; heat -> cool -> second heat
  tensile     linear E on 20 x 4 x 2 mm
  rheology    single Maxwell element (crossover omega = 1/tau_rheo)
"""
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
R = 8.314462618
SYSTEMS = {
    # id: Ea kJ/mol, tau_ref s at 150 C, Tg_dma C, Tg_dsc C, E MPa, batches -> actual hardener eq (theoretical 1.00)
    "A": {"ea": 80.0, "tau_ref": 300.0, "tg_dma": 70.0, "tg_dsc": 62.0, "e_mpa": 1200.0, "batches": {"1": 1.00, "2": 0.96}},
    "B": {"ea": 105.0, "tau_ref": 900.0, "tg_dma": 45.0, "tg_dsc": 38.0, "e_mpa": 350.0, "batches": {"1": 1.02, "2": 0.98}},
    "C": {"ea": 60.0, "tau_ref": 60.0, "tg_dma": 95.0, "tg_dsc": 88.0, "e_mpa": 2100.0, "batches": {"1": 1.00}},
}
RELAX_T = [120.0, 135.0, 150.0, 165.0]


def tau(sys, tc):
    s = SYSTEMS[sys]
    return s["tau_ref"] * math.exp(s["ea"] * 1e3 / R * (1 / (tc + 273.15) - 1 / 423.15))


def fmt(v):
    return repr(float(v))


def relaxation(sys):
    blocks = []
    for tc in RELAX_T:
        ta = tau(sys, tc)
        times = [ta * 10 ** (-2 + 4 * i / 59) for i in range(60)]
        blocks.append([tc, [(t, 2.0 * math.exp(-t / ta)) for t in times]])
    return blocks                # one file per temperature keeps the canonical layout explicit


def dma(sys, shift=0.0):
    s = SYSTEMS[sys]
    temps = [20 + i for i in range(141)] + [159 - i for i in range(140)]
    out = []
    for t in temps:
        ep = 3.0 + 2500.0 / (1 + math.exp((t - s["tg_dma"] - shift) / 6))
        epp = 0.08 * 2500.0 * math.exp(-((t - s["tg_dma"] - shift) / 12) ** 2) + 0.2
        out.append((t, ep, epp))
    return out


def dsc(sys):
    s = SYSTEMS[sys]
    heat = [0 + i for i in range(161)]
    cool = [159 - i for i in range(160)]
    reheat = [1 + i for i in range(159)]
    def q(t, sign):
        base = 0.2 + 0.001 * t
        return sign * (base + 0.15 / (1 + math.exp(-(t - s["tg_dsc"]) / 2.0)))
    return [(t, q(t, 1)) for t in heat] + [(t, q(t, -1)) for t in cool] + [(t, q(t, 1)) for t in reheat]


def tensile(sys):
    e = SYSTEMS[sys]["e_mpa"]
    disp = [0.002 * i for i in range(101)]          # 0..0.2 mm -> 0..1 % strain
    return [(d, e * 8.0 * d / 20.0) for d in disp]


def write(name, header, rows):
    (HERE / name).write_bytes((",".join(header) + "\n" + "\n".join(",".join(fmt(v) for v in r) for r in rows) + "\n").encode())


def main():
    manifest = {"synthetic": True, "systems": SYSTEMS, "relaxation_temperatures_c": RELAX_T, "files": {}}
    for sys in SYSTEMS:
        for tc, pts in relaxation(sys):
            name = f"relax_{sys}_{int(tc)}C.csv"
            body = f"{tc},\nTime (s),Modulus (MPa)\n" + "\n".join(f"{fmt(t)},{fmt(g)}" for t, g in pts) + "\n"
            (HERE / name).write_bytes(body.encode())
            manifest["files"][name] = {"system": sys, "temperature_c": tc, "tau_s": tau(sys, tc)}
        write(f"dma_{sys}.csv", ["T (C)", "Ep (MPa)", "Epp (MPa)"], dma(sys))
        write(f"dma_{sys}_repeat.csv", ["T (C)", "Ep (MPa)", "Epp (MPa)"], dma(sys, shift=1.5))
        write(f"dsc_{sys}.csv", ["T (C)", "Heat flow (mW)"], dsc(sys))
        write(f"tensile_{sys}.csv", ["extension_mm", "load_N"], tensile(sys))
    (HERE / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
