"""Deterministic synthetic fixtures for CL-50 (rheology and tensile unit/geometry safety).

Run:  python docs/v2/acceptance/fixtures/cl50/make_fixtures.py
Every file is analytic, so expected values are exact and independent of VitriFit code:
  * Single Maxwell element, G = 1e5 Pa, tau = 0.1 s  ->  G' = G'' at omega = 1/tau = 10 rad/s (f = 1.5915 Hz).
  * LVR amplitude sweep: G'(gamma) = 1e5 / (1 + (gamma/20 %)^2)  ->  5 % departure at gamma = 4.588 %.
  * Linear tensile specimen: gauge 20 mm, width 4 mm, thickness 2 mm (A = 8 mm^2), E = 1000 MPa
    ->  F[N] = 400 * d[mm] in the linear region.
"""
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
G0, TAU = 1e5, 0.1
OMEGA = [10 ** (-1 + 3 * i / 12) for i in range(13)]          # 0.1 .. 100 rad/s, 13 points
STRAIN = [10 ** (-2 + 4 * i / 16) for i in range(17)]         # 0.01 .. 100 %
GAUGE, WIDTH, THICK, E_MPA = 20.0, 4.0, 2.0, 1000.0
DISP = [round(0.01 * i, 4) for i in range(21)]                # 0 .. 0.2 mm (0 .. 1 % strain)


def maxwell(w):
    x = w * TAU
    return G0 * x * x / (1 + x * x), G0 * x / (1 + x * x)


def write(name, header, rows):
    text = ",".join(header) + "\n" + "\n".join(",".join(repr(float(v)) for v in r) for r in rows) + "\n"
    (HERE / name).write_bytes(text.encode("utf-8"))


def main():
    gp_gpp = [maxwell(w) for w in OMEGA]
    write("freq_maxwell_rad_s.csv", ["omega_rad_s", "Gp", "Gpp"], [(w, a, b) for w, (a, b) in zip(OMEGA, gp_gpp)])
    write("freq_maxwell_hz.csv", ["f_Hz", "Gp", "Gpp"], [(w / (2 * math.pi), a, b) for w, (a, b) in zip(OMEGA, gp_gpp)])
    write("freq_maxwell_plain.csv", ["freq", "Gp", "Gpp"], [(w / (2 * math.pi), a, b) for w, (a, b) in zip(OMEGA, gp_gpp)])
    write("freq_maxwell_descending_hz.csv", ["f_Hz", "Gp", "Gpp"],
          [(w / (2 * math.pi), a, b) for w, (a, b) in reversed(list(zip(OMEGA, gp_gpp)))])
    write("freq_maxwell_kpa.csv", ["f_Hz", "Gp_kPa", "Gpp_kPa"],
          [(w / (2 * math.pi), a / 1e3, b / 1e3) for w, (a, b) in zip(OMEGA, gp_gpp)])
    write("freq_maxwell_mpa_header.csv", ["f_Hz", "Gp_MPa", "Gpp_MPa"],
          [(w / (2 * math.pi), a / 1e6, b / 1e6) for w, (a, b) in zip(OMEGA, gp_gpp)])
    write("freq_updown_hz.csv", ["f_Hz", "Gp", "Gpp"],
          [(w / (2 * math.pi), a, b) for w, (a, b) in list(zip(OMEGA, gp_gpp)) + list(reversed(list(zip(OMEGA, gp_gpp))))[1:]])
    lvr = [G0 / (1 + (g / 20) ** 2) for g in STRAIN]
    write("amp_lvr_percent.csv", ["strain_pct", "Gp"], list(zip(STRAIN, lvr)))
    write("amp_lvr_fraction.csv", ["strain_fraction", "Gp"], [(g / 100, v) for g, v in zip(STRAIN, lvr)])
    write("amp_lvr_mpa_header.csv", ["strain_pct", "Gp_MPa"], [(g, v / 1e6) for g, v in zip(STRAIN, lvr)])
    area = WIDTH * THICK
    force_n = [E_MPA * area * d / GAUGE for d in DISP]
    write("tensile_linear_n_mm.csv", ["extension_mm", "load_N"], list(zip(DISP, force_n)))
    write("tensile_linear_kn_mm.csv", ["extension_mm", "load_kN"], [(d, f / 1e3) for d, f in zip(DISP, force_n)])
    write("tensile_linear_n_m.csv", ["extension_m", "load_N"], [(d / 1e3, f) for d, f in zip(DISP, force_n)])
    write("tensile_plain_headers.csv", ["extension", "load"], list(zip(DISP, force_n)))
    write("tensile_compression.csv", ["extension_mm", "load_N"], [(-d, -f) for d, f in zip(DISP, force_n)])
    manifest = {
        "generator": "make_fixtures.py", "synthetic": True,
        "maxwell": {"G_pa": G0, "tau_s": TAU, "crossover_rad_s": 1 / TAU, "crossover_hz": 1 / TAU / (2 * math.pi)},
        "lvr": {"plateau_pa": G0, "gamma_c_percent": 20.0,
                "departure_5pct_percent": 20.0 * math.sqrt(1 / 0.95 - 1)},
        "tensile": {"gauge_length_mm": GAUGE, "width_mm": WIDTH, "thickness_mm": THICK, "youngs_modulus_mpa": E_MPA,
                    "max_engineering_stress_mpa": E_MPA * DISP[-1] / GAUGE},
        "files": sorted(p.name for p in HERE.glob("*.csv")),
    }
    (HERE / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
