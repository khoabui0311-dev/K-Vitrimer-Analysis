"""CL-47 synthetic thermal fixtures (stdlib only; no laboratory data).

    python make_fixtures.py            # (re)writes the fixtures next to this file

Every fixture is deterministic and byte-reproducible. Physics by construction:

* DMA: tan d = 0.05 + 0.8*exp(-((T - Tp)/8)^2) exactly, E' = 1800/(1 + exp((T - Tp - 5)/6)) + 5 MPa,
  E'' = E' * tan d. tan d therefore peaks exactly at Tp, which lies on the 0.5 degC grid:
  first heating Tp = 70.0, cooling Tp = 66.0, second heating Tp = 74.0.
* DSC: heat flow (mW) = -0.5 - 0.004*(T - 20) - 0.3/(1 + exp(-(T - Tg)/2)), Tg = 60 (heat 1), 64 (reheat).

MANIFEST (written as manifest.json) records the physical 1-based line ranges of each data block,
so tests never re-derive them from the production parser.
"""
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCALE = {"Pa": 1e6, "kPa": 1e3, "MPa": 1.0, "GPa": 1e-3}   # multiply MPa values by this


def g(v):
    return format(v, ".10g")


def dma(temp, tp):
    tan = 0.05 + 0.8 * math.exp(-((temp - tp) / 8) ** 2)
    ep = 1800 / (1 + math.exp((temp - tp - 5) / 6)) + 5
    return ep, ep * tan, tan


def ramp(a, b, step=0.5):
    n = int(round(abs(b - a) / step))
    s = step if b > a else -step
    return [round(a + s * i, 4) for i in range(n + 1)]


HEAT1, COOL, REHEAT = ramp(20, 150), ramp(150, 20), ramp(20, 150)
files, manifest = {}, {}


def lines_to(name, lines, *, encoding="utf-8", newline="\n", bom=b""):
    data = bom + (newline.join(lines) + newline).encode(encoding)
    files[name] = data


# 1. UTF-16 LE, tab, CRLF, metadata, one header, 4 blocks separated by blank + comment lines.
lines = ["Instrument\tsynthetic DMA", "Sample\tsynthetic film", "Mode\tTension", "Frequency\t1 Hz",
         "Rate\t3 °C/min", "", "Time [s]\tTemp [°C]\tE' [MPa]\tE'' [MPa]\tTan Delta"]
blocks, t = [], 0
for label, temps, tp in (("equilibration", [20.0] * 12, 70.0), ("heating 1", HEAT1, 70.0),
                         ("cooling", COOL, 66.0), ("heating 2", REHEAT, 74.0)):
    if blocks:
        lines.append("")
    lines.append(f"# segment {len(blocks) + 1}: {label}")
    first = len(lines) + 1
    for temp in temps:
        ep, epp, tan = dma(temp, tp)
        lines.append(f"{t}\t{g(temp)}\t{g(ep)}\t{g(epp)}\t{tan:.6f}"); t += 10
    blocks.append({"label": label, "first_line": first, "last_line": len(lines), "n_rows": len(temps),
                   "tp_c": None if label == "equilibration" else tp,
                   "direction": {"equilibration": None, "cooling": "cooling"}.get(label, "heating")})
lines_to("dma_heat_cool_reheat_utf16.txt", lines, encoding="utf-16-le", newline="\r\n", bom=b"\xff\xfe")
manifest["dma_heat_cool_reheat_utf16.txt"] = {"encoding": "utf-16", "delimiter": "\t", "decimal_mark": ".",
                                              "header_line": 7, "columns": {"temperature_c": 2, "storage_modulus": 3,
                                              "loss_modulus": 4}, "tan_delta_column": 5, "unit_text": "MPa",
                                              "blocks": blocks}

# 2. UTF-8, comma, a single continuous cycle (segments only detectable from temperature).
temps = HEAT1 + [150.0] * 6 + COOL[1:] + REHEAT[1:]
tps = [70.0] * (len(HEAT1) + 6) + [66.0] * (len(COOL) - 1) + [74.0] * (len(REHEAT) - 1)
lines = ["Temperature (°C),Storage modulus (MPa),Loss modulus (MPa)"]
for temp, tp in zip(temps, tps):
    ep, epp, _ = dma(temp, tp)
    lines.append(f"{g(temp)},{g(ep)},{g(epp)}")
lines_to("dma_continuous_cycle.csv", lines)
h, c = len(HEAT1), len(COOL) - 1
manifest["dma_continuous_cycle.csv"] = {
    "encoding": "utf-8-sig", "delimiter": ",", "decimal_mark": ".", "header_line": 1,
    "columns": {"temperature_c": 1, "storage_modulus": 2, "loss_modulus": 3}, "unit_text": "MPa",
    "blocks": [{"label": "cycle", "first_line": 2, "last_line": len(lines), "n_rows": len(temps)}],
    # 0-based data rows by construction: first 150 degC point ends heating 1; the hold belongs to cooling.
    "segments": [["heating", 0, h - 1, 70.0], ["cooling", h, h + 6 + c - 1, 66.0],
                 ["heating", h + 6 + c, len(temps) - 1, 74.0]]}

# 3. Windows-1252, semicolon + decimal comma, single heating ramp, degree sign as byte 0xB0.
lines = ["Probe;synthetisch", "Temp. [°C];E' [MPa];E'' [MPa]"]
for temp in HEAT1:
    ep, epp, _ = dma(temp, 70.0)
    lines.append(";".join(g(v).replace(".", ",") for v in (temp, ep, epp)))
lines_to("dma_semicolon_decimal_comma_cp1252.csv", lines, encoding="cp1252", newline="\r\n")
manifest["dma_semicolon_decimal_comma_cp1252.csv"] = {
    "encoding": "windows-1252", "delimiter": ";", "decimal_mark": ",", "header_line": 2,
    "columns": {"temperature_c": 1, "storage_modulus": 2, "loss_modulus": 3}, "unit_text": "MPa",
    "blocks": [{"label": "heating 1", "first_line": 3, "last_line": len(lines), "n_rows": len(HEAT1),
                "tp_c": 70.0, "direction": "heating"}]}

# 4. Same physical heating ramp in Pa / kPa / MPa / GPa with the legacy "T,Ep,Epp" header.
for unit, k in SCALE.items():
    lines = ["T,Ep,Epp"]
    for temp in HEAT1:
        ep, epp, _ = dma(temp, 70.0)
        lines.append(f"{g(temp)},{g(ep * k)},{g(epp * k)}")
    lines_to(f"dma_ramp_{unit}.csv", lines)
    manifest[f"dma_ramp_{unit}.csv"] = {"unit": unit, "tp_c": 70.0, "first_line": 2, "last_line": len(lines)}

# 5. Kelvin temperature column (must never be analysed as degC without an explicit decision).
lines = ["T [K],E' [MPa],E'' [MPa]"]
for temp in HEAT1:
    ep, epp, _ = dma(temp, 70.0)
    lines.append(f"{g(round(temp + 273.15, 4))},{g(ep)},{g(epp)}")
lines_to("dma_kelvin.csv", lines)
manifest["dma_kelvin.csv"] = {"temperature_unit_text": "K", "tp_k": 343.15}

# 6. Truncated row inside heating 1 (instrument interruption): physical line 9 + 60 lacks E''.
lines = ["Temp [°C]\tE' [MPa]\tE'' [MPa]"]
for i, temp in enumerate(HEAT1):
    ep, epp, _ = dma(temp, 70.0)
    lines.append(f"{g(temp)}\t{g(ep)}" + ("" if i == 120 else f"\t{g(epp)}"))
lines_to("dma_truncated_row.txt", lines)
manifest["dma_truncated_row.txt"] = {"truncated_line": 122, "blocks": [[2, 121], [123, len(lines)]]}

# 7. Segments each with a repeated header (some exports restart the table per segment).
lines = ["Temp [°C],E' [MPa],E'' [MPa]"]
rblocks = []
for temps, tp in ((HEAT1, 70.0), (COOL, 66.0)):
    if rblocks:
        lines += ["", "Temp [°C],E' [MPa],E'' [MPa]"]
    first = len(lines) + 1
    for temp in temps:
        ep, epp, _ = dma(temp, tp)
        lines.append(f"{g(temp)},{g(ep)},{g(epp)}")
    rblocks.append({"first_line": first, "last_line": len(lines), "header_line": first - 1, "tp_c": tp})
lines_to("dma_repeated_headers.csv", lines)
manifest["dma_repeated_headers.csv"] = {"blocks": rblocks}

# 8. DSC heat / cool / reheat in mW, and the same heating trace written in each supported unit.
def dsc(temp, tg):
    return -0.5 - 0.004 * (temp - 20) - 0.3 / (1 + math.exp(-(temp - tg) / 2))


temps = HEAT1 + COOL[1:] + REHEAT[1:]
tgs = [60.0] * len(HEAT1) + [60.0] * (len(COOL) - 1) + [64.0] * (len(REHEAT) - 1)
lines = ["Temperature [°C],Heat Flow [mW]"] + [f"{g(a)},{g(dsc(a, b))}" for a, b in zip(temps, tgs)]
lines_to("dsc_heat_cool_reheat.csv", lines)
manifest["dsc_heat_cool_reheat.csv"] = {"segments": [["heating", 0, len(HEAT1) - 1],
                                                     ["cooling", len(HEAT1), len(HEAT1) + len(COOL) - 2],
                                                     ["heating", len(HEAT1) + len(COOL) - 1, len(temps) - 1]]}
for unit, k in (("mW", 1.0), ("W", 1e-3), ("W_g", 0.1), ("mW_mg", 0.1)):    # 10 mg specimen for W/g == mW/mg
    lines = ["T,heat"] + [f"{g(a)},{g(dsc(a, 60.0) * k)}" for a in HEAT1]
    lines_to(f"dsc_ramp_{unit}.csv", lines)
    manifest[f"dsc_ramp_{unit}.csv"] = {"unit": unit.replace("_", "/")}

# 9. Integer-only comma table (decimal mark cannot be determined) and a short fragment only.
lines = ["T,Ep,Epp"] + [f"{a},{1800 - 10 * i},{90 + i}" for i, a in enumerate(range(20, 80))]
lines_to("dma_integer_only.csv", lines)
lines_to("dma_integer_only_tab.txt", [x.replace(",", "\t") for x in lines])
lines = ["T,Ep,Epp"] + [f"{g(a)},{g(dma(a, 70)[0])},{g(dma(a, 70)[1])}" for a in HEAT1[:6]]
lines_to("dma_short_fragment.csv", lines)

if __name__ == "__main__":
    for name, data in files.items():
        (HERE / name).write_bytes(data)
    (HERE / "manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")
    print(f"wrote {len(files)} fixtures and manifest.json to {HERE}")
