# CL-04 — TGA scientific acceptance packet (proposal, docs only)

Status: **proposal only**. VitriFit does **not** implement TGA. This packet defines quantities, conventions and
synthetic worked examples that a future TGA feature would have to reproduce *after* Khoa has decided the open
conventions below. It authorizes no runtime, schema or UI work.

Evidence labels: **[V]** computed by executing the independent script in section 7 (Python standard library, exact
rational arithmetic, no project code); **[U]** unverified / open. Every **OD-n** is an owner decision for Khoa.

Standards are cited **by number only**, as places where conventions must be checked before implementation:
ISO 11358-1 (thermogravimetry, general principles), ASTM E1131 (compositional analysis by thermogravimetry),
ASTM E2550 (thermal stability by thermogravimetry). Their content was **not** read for this packet, nothing here
is quoted from them, and no conformance is claimed.

Files: `fixtures/cl04/*.csv`. Golden SHA-256 values are in section 6.

## 1. Quantities (proposed definitions)

| Quantity | Proposed definition | Basis |
|---|---|---|
| Mass fraction w(T) | m(T) / m<sub>basis</sub> × 100 % | OD-1 |
| T<sub>x</sub> (x = 5, 10, 50) | Temperature at which w first falls to (100 − x) %, i.e. m = (1 − x/100)·m<sub>basis</sub>; linear interpolation in **temperature** between the two bracketing observations (section 3) | OD-1, OD-3 |
| Residue at T<sub>r</sub> | w at a **stated** temperature and atmosphere (e.g. "30.0 % at 600 °C, N₂"); never "residue" without T<sub>r</sub> and gas | OD-5 |
| Step loss | (m(T<sub>a</sub>) − m(T<sub>b</sub>)) / m<sub>basis</sub> × 100 % between two user-chosen limits; limits are reported | OD-6 |
| Volatile/moisture loss | Step loss from the first point to the end of the drying region/hold | OD-1 |

## 2. Main worked example — `tga_main.csv`

10 °C/min, sample temperature in °C, mass in mg, purge gas column. N₂ to 600 °C, gas switch to air at 600 °C
(rows 17 → 18: same temperature, one minute apart), heating continues in air to 800 °C.

| row | T °C | m mg | gas | | row | T °C | m mg | gas |
|---|---|---|---|---|---|---|---|---|
| 0 | 30 | 10.000 | N₂ | | 12 | 400 | 4.200 | N₂ |
| 1 | 60 | 9.950 | N₂ | | 13 | 425 | 3.400 | N₂ |
| 2 | 90 | 9.860 | N₂ | | 14 | 450 | 3.100 | N₂ |
| 3 | 120 | 9.800 | N₂ | | 15 | 500 | 3.020 | N₂ |
| 4 | 150 | 9.800 | N₂ | | 16 | 550 | 3.005 | N₂ |
| 5 | 200 | 9.795 | N₂ | | 17 | 600 | 3.000 | N₂ |
| 6 | 250 | 9.780 | N₂ | | 18 | 600 | 3.000 | air |
| 7 | 275 | 9.600 | N₂ | | 19 | 650 | 2.400 | air |
| 8 | 300 | 9.200 | N₂ | | 20 | 700 | 1.500 | air |
| 9 | 325 | 8.400 | N₂ | | 21 | 750 | 1.050 | air |
| 10 | 350 | 7.000 | N₂ | | 22 | 800 | 1.000 | air |
| 11 | 375 | 5.400 | N₂ | | | | | |

**Initial-mass basis** (m<sub>basis</sub> = m(row 0) = 10.000 mg) [V]:

- T5: threshold 9.500 mg, bracketed by rows 7–8: 275 + 25·(9.600 − 9.500)/(9.600 − 9.200) = 275 + 6.25 = **281.25 °C**
- T10: threshold 9.000 mg, rows 8–9: 300 + 25·0.200/0.800 = **306.25 °C**
- T50: threshold 5.000 mg, rows 11–12: 375 + 25·0.400/1.200 = 1150/3 = **383.333 °C**
- Residue 600 °C N₂ = 3.000/10.000 = **30.000 %**; residue 800 °C air = **10.000 %**
- Volatile loss 30 → 150 °C = **2.000 %**; step loss 250 → 450 °C = (9.780 − 3.100)/10 = **66.800 %**;
  oxidative step 600 → 800 °C in air = **20.000 %**

**Dry basis** (m<sub>basis</sub> = m at 150 °C = 9.800 mg, after the volatile loss) [V]:

- T5: threshold 9.310 mg, rows 7–8: 275 + 25·0.290/0.400 = **293.125 °C**
- T10: threshold 8.820 mg, rows 8–9: 300 + 25·0.380/0.800 = **311.875 °C**
- T50: threshold 4.900 mg, rows 11–12: 375 + 25·0.500/1.200 = 4625/12 = **385.417 °C**
- Residue 600 °C N₂ = 3.000/9.800 = 1500/49 = **30.612 %**; residue 800 °C air = **10.204 %**; step 250 → 450 °C = **68.163 %**

The same data give T5 = 281.25 °C or 293.125 °C depending only on the basis (11.9 °C apart). This is why the
basis is mandatory metadata on every reported T<sub>x</sub> and why values with different bases must never be pooled (OD-1).

## 3. Interpolation rule (proposal, OD-3)

Linear interpolation of mass against **temperature** between the last row above and the first row at/below the threshold;
the result reports both bracketing row indices and CSV lines. If an observation equals the threshold exactly, that row is
reported (`on_row`). No smoothing, no fitted curve, no extrapolation beyond the data: if the threshold is never reached,
T<sub>x</sub> is `null` with the reason "not reached by <last T>". The rule is only meaningful while temperature strictly increases;
inside an isothermal segment see case E.

## 4. Edge cases with expected outcomes

**A. Noise / multiple crossings — `tga_noisy_t5.csv`** [V]. Around 5 % loss the mass goes 9.520 → 9.490 → 9.510 → 9.450 mg
(275–290 °C), crossing 9.500 mg three times: **278.333, 282.5, 285.833 °C**. Proposed outcome: T5 refused as ambiguous with all
crossings listed (consistent with the DSC midpoint rule). Alternatives for Khoa: first crossing (278.333 °C) or last crossing
(285.833 °C) (**OD-4**).

**B. Apparent mass gain / non-monotone start — `tga_buoyancy_gain.csv`** [V]. Mass rises from 10.000 to 10.050 mg (80 °C) before
falling (buoyancy or adsorption; cause unknown). Results depend on the basis:

| basis | T5 | T10 | T50 |
|---|---|---|---|
| first point (10.000 mg) | 1850/7 = **264.286 °C** | **300.0 °C** (on row 6) | **375.0 °C** |
| maximum mass (10.050 mg) | **260.893 °C** | **296.786 °C** | **374.375 °C** |

Proposed: first point by default, with a visible warning "mass exceeds the basis by 0.50 %" (**OD-2**). No buoyancy correction is
applied; whether a blank-run correction is required before T<sub>x</sub> is accepted is **OD-7**.

**C. Gas switch — `tga_main.csv` rows 17/18.** Residue is reported per atmosphere. A step-loss window spanning the switch
(e.g. 450 → 700 °C) is proposed to be refused unless the user splits it at the switch (**OD-5**). A T<sub>x</sub> crossing that falls
after a switch is reported with the gas at the crossing.

**D. Units — `tga_percent_kelvin.csv`** [V]. Same data as rows 0–12 of the main file, temperature in K (T + 273.15) and mass in
percent. After K → °C conversion (−273.15, recorded in provenance) T5/T10/T50 = **281.25 / 306.25 / 383.333 °C**, identical to the
mg/°C file. A percent column is accepted only if the user states what 100 % refers to (instrument initial mass, or other);
without that, conversion to a dry basis is refused (**OD-8**). Absolute residue in mg cannot be derived from percent without m₀.

**E. Isothermal holds — `tga_isothermal_hold.csv`** [V]. Ramp to 120 °C, 10 min hold (9.850 → 9.800 mg), ramp to 300 °C,
20 min hold at 300 °C (9.700 → 8.600 mg), ramp to 400 °C (4.000 mg).

| basis | T5 | T10 | T50 |
|---|---|---|---|
| initial (10.000 mg) | 300 °C **during hold**, t = 121/3 = 40.333 min | 300 °C during hold, t = 49.0 min | 8700/23 = **378.261 °C** |
| end of 120 °C hold (9.800 mg) | 300 °C during hold, t = 43.5 min | 300 °C during hold, t = 52.6 min | 8750/23 = **380.435 °C** |

When temperature is constant across the bracket, "temperature at x % loss" is just the hold temperature and carries no
information; proposed outcome: T<sub>x</sub> not reported, replaced by "reached during the 300 °C hold at t = … min" (time
interpolated) (**OD-9**). The "end of drying hold" is a natural dry-basis reference, but which point defines it is **OD-1**.

**F. Temperature reversal or cooling segment.** T<sub>x</sub> is evaluated only on a heating segment with strictly increasing temperature
(apart from declared holds); a reversal refuses the analysis with its row, as in the thermal workspace (proposal).

**G. Invalid cells.** Same strict numeric rule as `thermal_workspace_v1` is proposed (refuse `nan`, `inf`, `1_0` with CSV line and column).

## 5. Provenance required on every TGA value (proposal)

Raw-file SHA-256; row index and CSV line of both bracketing points (and `on_row` if any); basis definition and its value
(mg, row); threshold mass; unit conversions applied; temperature source (sample vs furnace/program temperature, **OD-10**);
heating rate and holds as segments; purge gas per row and switch rows; algorithm/definition id and version
(e.g. placeholder `tga_tx_linear_interp_v1`); and the decisions OD-1…OD-10 as stored config, so a record recomputes exactly.

## 6. Fixture hashes [V]

| file | SHA-256 |
|---|---|
| `tga_main.csv` | `b55c284281109aa8753c79a685bac8d485cf4203b71cbe6264112dffcc1cc93c` |
| `tga_noisy_t5.csv` | `32201a3a6480da106c491826f2743d113f95f857da356237acc0d1540bf87fa5` |
| `tga_buoyancy_gain.csv` | `ba2781ffd7f97c24c89978c056e47462094819da37012a20b08cbe04aae5ab77` |
| `tga_isothermal_hold.csv` | `d13e2061feb2eb76e1340949f032052659c474003fd5e31bf57652feb78925f5` |
| `tga_percent_kelvin.csv` | `0d012aa556e15bbe066cc1036a8425ec84c0895b672d3649fc88bac435ed7806` |

## 7. Verification script (independent, stdlib only)

Run `python3 -I verify_cl04.py docs/v2/acceptance/fixtures/cl04`. Every number marked [V] above was printed by this script.

```python
import csv, hashlib, sys
from fractions import Fraction as F
D = sys.argv[1]
def load(n):
    r = list(csv.reader(open(f"{D}/{n}", newline=""))); rows = [dict(zip(r[0], x)) for x in r[1:] if x]
    for x in rows:
        x["T"] = F(x["temperature_c"]) if "temperature_c" in x else F(x["temperature_k"]) - F("273.15")
        x["t"] = F(x["time_min"]); x["m"] = F(x.get("mass_mg") or x["mass_percent"])
    return rows
def tx(rows, basis, pct):
    thr = basis * (1 - F(pct, 100)); g = [x["m"] - thr for x in rows]; out = []
    for i in range(len(rows) - 1):
        if g[i] == 0 and 0 < i and g[i - 1] > 0 > g[i + 1]: out.append(("on_row", i, rows[i]["T"], rows[i]["t"]))
        if g[i] * g[i + 1] < 0:
            fr = g[i] / (g[i] - g[i + 1]); a, b = rows[i], rows[i + 1]
            out.append(("isothermal" if a["T"] == b["T"] else "interp", i,
                        a["T"] + (b["T"] - a["T"]) * fr, a["t"] + (b["t"] - a["t"]) * fr))
    return [(k, i, float(T), float(t)) for k, i, T, t in out]
r = load("tga_main.csv")
for basis in (r[0]["m"], r[4]["m"]):
    print([tx(r, basis, p) for p in (5, 10, 50)], float(r[17]["m"] / basis * 100), float(r[22]["m"] / basis * 100),
          float((r[6]["m"] - r[14]["m"]) / basis * 100))
r = load("tga_noisy_t5.csv"); print(tx(r, r[0]["m"], 5))
r = load("tga_buoyancy_gain.csv")
for basis in (r[0]["m"], max(x["m"] for x in r)): print([tx(r, basis, p) for p in (5, 10, 50)])
r = load("tga_isothermal_hold.csv")
for basis in (r[0]["m"], r[2]["m"]): print([tx(r, basis, p) for p in (5, 10, 50)])
r = load("tga_percent_kelvin.csv"); print([tx(r, r[0]["m"], p) for p in (5, 10, 50)])
for n in ("tga_main.csv", "tga_noisy_t5.csv", "tga_buoyancy_gain.csv", "tga_isothermal_hold.csv", "tga_percent_kelvin.csv"):
    print(n, hashlib.sha256(open(f"{D}/{n}", "rb").read()).hexdigest())
```

## 8. Owner decisions (Khoa) — all open

- **OD-1** Mass basis: initial mass (first point), mass after a drying step/hold (which point exactly), or both reported side by side.
- **OD-2** Basis when the curve first gains mass: first point (proposal, with warning) or maximum mass.
- **OD-3** Interpolation: linear in temperature (proposal) vs in time; on-row handling.
- **OD-4** Multiple crossings: refuse (proposal), first or last crossing.
- **OD-5** Residue: reference temperature(s) and atmosphere; step windows across a gas switch refused (proposal) or allowed.
- **OD-6** Step-loss limits: user-chosen temperatures (proposal) or derivative (DTG) minima — the latter is not specified here.
- **OD-7** Whether a blank/buoyancy correction is required before T<sub>x</sub> is accepted.
- **OD-8** Accepted mass units (mg, µg, g, %) and what 100 % means for percent files.
- **OD-9** T<sub>x</sub> reached during an isothermal hold: replace by time-at-hold (proposal) or report hold temperature with a flag.
- **OD-10** Temperature source (sample thermocouple vs program/furnace) and whether any calibration/lag correction is required.

Not in scope: any TGA runtime, parser, DTG peak definition, kinetics (e.g. Ozawa/Kissinger), or a claim of standards conformance.
