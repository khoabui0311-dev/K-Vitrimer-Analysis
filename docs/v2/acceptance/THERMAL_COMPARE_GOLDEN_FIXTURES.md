# CL-03 — Thermal Compare / publication golden fixtures (specification, proposal)

Status: **design proposal only**. Nothing here is implemented. It defines synthetic input files, expected
numbers and expected refusals that a future read-only thermal Compare / publication view must reproduce.
It does not change `thermal_workspace_v1`, the legacy `thermal_csv_v1` path, or any scientific definition.

Evidence labels: **[V]** computed by executing a script, **[R]** read in code/docs at base
`7db445fd5bce5e1cdcd96e12d3a920a156c68919` (`claude/v2-thermal-workspace`, draft #14), **[U]** unverified / open.

Files: `fixtures/cl03/*.csv` (inputs), `fixtures/cl03/expected.json` (machine-readable golden values).

## 1. Two observables, two definition IDs — never pooled

| Quantity | Definition ID [R] | Technique | What it is |
|---|---|---|---|
| DSC T<sub>g</sub> (midpoint) | `dsc_midpoint_half_step_height_v1` | DSC, heat flow | Temperature where measured heat flow equals the mean of the two extrapolated user baselines (half step height) |
| DMA T<sub>α</sub> | `dma_tan_delta_peak_v1` | DMA, E′ and E″ | Temperature of the observed, unique, interior maximum of tan δ = E″/E′ |

Rules (proposal):

- C1. A Compare view may show both values **side by side**, each labelled with its own name and definition ID.
  It must never label T<sub>α</sub> as "Tg", never place both in one series, and never compute a mean, SD,
  replicate count or "agreement" across the two IDs.
- C2. Pooling (mean/SD/replicate count, one trend line) is allowed only within one definition ID **and** compatible
  metadata (section 4).
- C3. A numeric difference between a DSC midpoint and a DMA T<sub>α</sub> is **not** a measurement error or offset
  and is not shown by default. Whether it may be shown at all, as an explicitly labelled "difference between
  different observables", is an open owner decision (O1).

In the golden fixtures below, DSC midpoint = 70.667 °C and DMA T<sub>α</sub> = 90.0 °C. The expected Compare output is
two separate rows; a request to pool them returns `POOL_DEFINITION_MISMATCH` (case R1).

## 2. DSC fixtures

`dsc_midpoint_main.csv`: 21 rows, T = 50, 52, …, 90 °C (heating, strictly increasing), heat flow in W/g.
Header is CSV line 1 and there are no blank lines, so `csv_line = row_index + 2`.

Construction: pre baseline q = 0.010·T − 1.00 (rows 0–5, T 50–60); post baseline q = 0.010·T − 1.20
(rows 15–20, T 80–90); in between q = 0.010·T − 1.00 + d(T) with
d = −0.005, −0.015, −0.035, −0.070, −0.090, −0.120, −0.160, −0.185, −0.195 at T = 62…78.
Inputs: `midpoint_windows = {pre: rows 0–5, post: rows 15–20}`, analysis window rows 0–20, `heating`.

Hand calculation [V]:

1. The baseline points lie exactly on their lines, so OLS returns them exactly: m₁ = m₂ = 0.01, b₁ = −1.00, b₂ = −1.20
   (exact rational arithmetic: `1/100`, `-1`, `-6/5`).
2. Half-step line: h(T) = ½[(m₁+m₂)T + (b₁+b₂)] = 0.010·T − 1.10.
3. f = q − h. Rows 5…15 searched (last pre row to first post row). f(70) = −0.390 − (−0.400) = +0.010;
   f(72) = −0.400 − (−0.380) = −0.020. Only one sign change.
4. Linear interpolation: T<sub>mid</sub> = 70 + 2 · 0.010 / (0.010 + 0.020) = 70 + 2/3 = **212/3 = 70.6667 °C**.
5. Step height at T<sub>mid</sub>: (m₂−m₁)T + (b₂−b₁) = **−0.20 W/g** (sign kept; no sign convention applied).
   Half-step value h(T<sub>mid</sub>) = 0.70667 − 1.10 = **−0.39333 W/g**.
6. Bracketing rows **10, 11** → CSV lines **12, 13**. `midpoint_on_observed_row = null`.

| Fixture | Expected | Note |
|---|---|---|
| `dsc_midpoint_main.csv` | valid, 70.666 666 666 666 67 °C, step −0.2 W/g, rows [10, 11] | [V] |
| `dsc_midpoint_on_row.csv` | valid, **70.0 °C**, step −0.5, `crossing_between_rows` [9, 11], `midpoint_on_observed_row` 10 (CSV line 12) | [V]. Flat baselines 0 and −0.5 and dyadic values (−0.25 is exact in binary), so the exact-zero test is not at the mercy of rounding |
| `dsc_midpoint_three_crossings.csv` | **invalid**, no number; three crossings at 212/3, 368/5 (73.6) and 667/9 (74.111) °C | [V]. Same as main except d(74) = −0.095. Compare: `EXCLUDED_INVALID_RESULT`, shown as "no midpoint (3 crossings)", never as a number |
| `dsc_invalid_cells.csv` | import refused with CSV line and column: line 3 `nan`, line 4 `1_0` | Refusal behaviour [R] (THERMAL_WORKSPACE.md); which cell is reported first is [U] |

## 3. DMA fixture

`dma_tan_delta_main.csv`: 13 rows, T = 60, 65, …, 120 °C, E′ and E″ in MPa. **One blank line after data row 2**,
so rows 0–2 are CSV lines 2–4 and rows 3–12 are CSV lines 6–15 (blank lines are skipped, not renumbered [R]).

| row | CSV line | T °C | E′ MPa | E″ MPa | tan δ (exact) | tan δ |
|---|---|---|---|---|---|---|
| 0 | 2 | 60 | 2000 | 40 | 1/50 | 0.020000 |
| 1 | 3 | 65 | 1900 | 50 | 1/38 | 0.026316 |
| 2 | 4 | 70 | 1700 | 80 | 4/85 | 0.047059 |
| 3 | 6 | 75 | 1300 | 150 | 3/26 | 0.115385 |
| 4 | 7 | 80 | 700 | 200 | 2/7 | 0.285714 |
| 5 | 8 | 85 | 250 | 120 | 12/25 | 0.480000 |
| 6 | 9 | **90** | 80 | 40 | **1/2** | **0.500000** |
| 7 | 10 | 95 | 30 | 12 | 2/5 | 0.400000 |
| 8 | 11 | 100 | 15 | 4 | 4/15 | 0.266667 |
| 9 | 12 | 105 | 10 | 2 | 1/5 | 0.200000 |
| 10 | 13 | 110 | 8 | 1.2 | 3/20 | 0.150000 |
| 11 | 14 | 115 | 7 | 0.9 | 9/70 | 0.128571 |
| 12 | 15 | 120 | 6.5 | 0.8 | 8/65 | 0.123077 |

Expected [V]: T<sub>α</sub> (`dma_tan_delta_peak_v1`) = **90.0 °C**, tan δ = 0.5, row 6, CSV line 9, unique, interior.
The E″ peak is a *different* observable at **80.0 °C** (2.0 × 10⁸ Pa, row 4, CSV line 7); it must not be substituted for
T<sub>α</sub>. The modulus unit conversion (MPa → Pa) does not change tan δ.

`dma_tan_delta_tied_peak.csv` (no blank line; E″ at 85 °C = 125 so tan δ = 0.5 at both 85 and 90 °C):
expected **no T<sub>α</sub>** (`is_unique = false`) [V] → Compare `EXCLUDED_INVALID_RESULT`.
A peak on the first or last window row is likewise excluded (`is_interior = false`) [R].

Assumed Compare metadata for this fixture: 1 Hz, 3 °C/min heating. The workspace does **not** read frequency or rate
for DMA [R]; this metadata would have to be entered by the user and is part of the proposal, not of current behaviour.

## 4. Metadata compatibility and refusal cases (pooling within one definition ID)

Proposed outcome codes (names are placeholders for Codex/Khoa to accept or rename).

| Case | Input pair (derived from the fixtures) | Expected |
|---|---|---|
| R1 | DSC midpoint 70.667 °C + DMA T<sub>α</sub> 90.0 °C, request "pool" | `POOL_DEFINITION_MISMATCH`; side-by-side allowed (C1) |
| R2 | two DSC midpoints, 10 vs 20 °C/min | `RATE_MISMATCH` (no rate correction exists [R]) |
| R3 | two DMA T<sub>α</sub>, 1 Hz vs 10 Hz | `FREQUENCY_MISMATCH` |
| R4 | heating vs cooling window (same file, same ID) | `DIRECTION_MISMATCH` |
| R5 | a temperature recorded in K (343.817 K) vs °C (70.667 °C) | `UNIT_MISMATCH` unless an explicit, recorded conversion exists (O3) |
| R6 | heat-flow unit W/g vs mW | midpoint temperatures may be compared; **step heights** refused `UNIT_MISMATCH` (no mass normalization) (O3) |
| R7 | rate or frequency missing (`null`) on either side | `METADATA_UNKNOWN`; unknown is never treated as equal to a value or to another unknown (O2) |
| R8 | `dsc_midpoint_three_crossings.csv` or `dma_tan_delta_tied_peak.csv` | `EXCLUDED_INVALID_RESULT`, with the stored reason; no number plotted |
| R9 | the same analysis (same file SHA-256, same window, same config) listed twice | `DUPLICATE_SOURCE`: counted once, n = 1 |
| R10 | same SHA-256, different windows (e.g. two heating passes of one run) | not independent replicates; `SAME_SOURCE_NOT_REPLICATE` (O4) |
| R11 | different `algorithm_version` or legacy `thermal_csv_v1` value vs workspace value | `ALGORITHM_VERSION_MISMATCH`; legacy outputs shown unchanged, never re-labelled or re-derived |
| R12 | `dsc_invalid_cells.csv` | nothing reaches Compare: import refused at file level |
| R13 | stored record whose raw bytes no longer match its SHA-256 (`verify` fails) | `SOURCE_INTEGRITY_FAILED`; value hidden from Compare and export |

## 5. Expected provenance attached to every Compare/publication value

Each displayed or exported value carries, at minimum: `definition_id`; `algorithm` and `algorithm_version`
(`thermal_workspace_v1`, numpy version, as stored in the record's config [R]); `source_sha256` of the raw bytes;
`analysis_id` and `parent_id`; the analysis window (`row_start`, `row_end`, `direction`, `reversal_threshold_c`);
the definition inputs (DSC: pre/post baseline row windows; DMA: none beyond the window); the reported row index
**and** CSV line (DSC: the two bracketing rows and, if any, `midpoint_on_observed_row`; DMA: the peak row);
units (temperature °C, heat-flow or modulus unit as declared); rate/frequency/direction metadata with
"unknown" where absent; and the `verify` status at export time.

Golden SHA-256 values for every fixture are in `expected.json` [V]. Any byte change to a fixture (line endings
included) changes the hash; the fixtures are committed with LF line endings.

## 6. How the numbers were checked

- [V] An independent script (Python standard library, `fractions.Fraction` exact arithmetic, `hashlib`; no project code)
  recomputed OLS baselines, the half-step line, all crossings, step height, bracketing rows and CSV lines, tan δ,
  the tan δ and E″ maxima with uniqueness/interior flags, and every SHA-256. Its output equals `expected.json`.
  The script is reproduced below so Codex can rerun it.
- [V] As a consistency check only, the same fixtures were run through `analyze_dsc_window` / `analyze_dma_window` at
  base `7db445f`: midpoint 70.66666666666666 °C (differs from the exact 212/3 by 1.4 × 10⁻¹⁴, inside the 1e-9 tolerance),
  step −0.20000000000000007, rows [10, 11]; on-row fixture 70.0 °C, rows [9, 11], on-row 10; three-crossings refused
  with "3 crossings"; DMA peak 90.0 °C row 6 CSV line 9 (with the CSV-line mapping passed in), tied fixture `is_unique=false`.
  This shows the fixtures are consistent with current code; it is not evidence that any Compare view exists.

```python
# verify_cl03.py <fixtures/cl03 dir> — stdlib only
import csv, hashlib, sys
from fractions import Fraction as F
D = sys.argv[1]
def rows(n):
    out = []
    with open(f"{D}/{n}", newline="") as fh:
        for ln, rec in enumerate(csv.reader(fh), 1):
            if ln > 1 and rec: out.append((ln, rec))
    return out
def ols(x, y):
    mx, my = sum(x)/len(x), sum(y)/len(y)
    m = sum((a-mx)*(b-my) for a, b in zip(x, y)) / sum((a-mx)**2 for a in x)
    return m, my - m*mx
def midpoint(n, pre=(0, 5), post=(15, 20)):
    r = rows(n); t = [F(v[1][0]) for v in r]; q = [F(v[1][1]) for v in r]
    m1, b1 = ols(t[pre[0]:pre[1]+1], q[pre[0]:pre[1]+1]); m2, b2 = ols(t[post[0]:post[1]+1], q[post[0]:post[1]+1])
    f = {i: q[i] - (m1+m2)/2*t[i] - (b1+b2)/2 for i in range(pre[1], post[0]+1)}
    nz = [i for i in f if f[i] != 0]; cr = []
    for i, j in zip(nz, nz[1:]):
        if f[i]*f[j] < 0:
            cr.append((i, j, t[i] + (t[j]-t[i])*f[i]/(f[i]-f[j]) if j == i+1 else t[i+1] if j == i+2 else None))
    print(n, [(i, j, r[i][0], r[j][0], v) for i, j, v in cr], "step", (m2-m1)*cr[0][2] + (b2-b1) if len(cr) == 1 else None)
def dma(n):
    r = rows(n); tan = [F(v[1][2])/F(v[1][1]) for v in r]; k = tan.index(max(tan))
    print(n, "T", r[k][1][0], "row", k, "line", r[k][0], "unique", tan.count(max(tan)) == 1, "interior", 0 < k < len(r)-1)
for n in ["dsc_midpoint_main.csv", "dsc_midpoint_on_row.csv", "dsc_midpoint_three_crossings.csv"]: midpoint(n)
for n in ["dma_tan_delta_main.csv", "dma_tan_delta_tied_peak.csv"]: dma(n)
for n in ["dsc_midpoint_main.csv", "dsc_midpoint_on_row.csv", "dsc_midpoint_three_crossings.csv",
          "dma_tan_delta_main.csv", "dma_tan_delta_tied_peak.csv", "dsc_invalid_cells.csv"]:
    print(n, hashlib.sha256(open(f"{D}/{n}", "rb").read()).hexdigest())
```

## 7. Open conventions — owner decisions (Khoa)

- **O1** May a Compare view display the difference T<sub>α</sub> − T<sub>g,mid</sub> at all? Proposal: not by default; if enabled, labelled
  "difference between two different observables (not an error)".
- **O2** Missing rate/frequency: refuse pooling (proposal) or allow with a visible "metadata unknown" warning?
- **O3** Tolerances for "same" rate, frequency and units: exact equality (proposal) or a stated tolerance; is any temperature-unit
  conversion allowed in Compare, and must it be recorded in provenance?
- **O4** Two windows from the same raw file (e.g. 1st and 2nd heating): separate series (proposal), never replicates?
- **O5** Numerical tolerance for golden comparisons: 1e-9 °C proposed (float results differ from the exact rationals at ~1e-14).
- **O6** Outcome code names in section 4 are placeholders.

Not in scope: any runtime registry, adapter, Compare implementation, TGA (see CL-04), thermal-lag/rate/frequency correction,
or a claim of conformance to any standard.
