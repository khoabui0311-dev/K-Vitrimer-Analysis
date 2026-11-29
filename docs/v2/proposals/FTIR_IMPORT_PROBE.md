# CL-15 — FTIR import probe (isolated proposal)

Status: proposal for Codex scientific review. Not wired into the API, UI,
schema, M1 registry or any integrated runtime. Synthetic data only.

Code: `vitrifit2/ftir_import_probe.py` (`ftir_import_probe_v1`).
Tests: `tests/test_cl15_ftir_import_probe.py` (fixtures are built in memory
as bytes, so their SHA-256 pins do not depend on git line-ending conversion).

## What the caller must declare (no defaults)

| Setting | Allowed values | Notes |
|---|---|---|
| `encoding` | `utf-8`, `utf-8-sig`, `ascii` | A UTF-8 BOM is refused unless `utf-8-sig` is declared. UTF-16 and NUL bytes are refused. |
| `delimiter` | `,` `;` tab | |
| `decimal_mark` | `.` `,` | `,` + `,` is refused as ambiguous. |
| `header_rows` | integer >= 0 | Header lines are kept verbatim and never interpreted. |
| `axis_unit` | `cm-1`, `um` | Recorded only. No wavenumber/wavelength conversion. |
| `signal_type` | `absorbance`, `transmittance_fraction`, `transmittance_percent` | Recorded only. No absorbance/transmittance conversion and no %/fraction rescaling. |

Omitting any of them is a `TypeError`; an undeclared value is refused.

## Accepted input

Exactly two cells per data line: axis, signal. Each cell must be a plain
decimal number in the declared locale (optional sign, optional exponent).
The axis must be positive and strictly ascending or strictly descending.
The orientation is recorded and the file order is kept, so row identity
(physical line number) survives. Final trailing blank lines are allowed and
counted. `\n` and `\r\n` line endings are accepted.

## Refused input (with the physical line number)

Empty cells; `nan`/`inf` words; numbers that overflow to a nonfinite float;
the other decimal mark inside a cell (mixed locale or a thousands
separator); space or underscore digit grouping; hex or other non-decimal
text; ragged rows or a trailing delimiter; a blank line inside the data; an
undeclared header line; repeated axis values (also when spelled differently,
e.g. `1100` and `1100.00`); non-monotonic axis; axis values that are
distinct as decimals but identical as floats; zero or negative axis values;
fewer than 2 data rows; bare `\r` line endings; undecodable bytes;
non-ASCII digits (e.g. Arabic-Indic or full-width); a nonzero value that
underflows to float zero in either column (e.g. `1e-999`; an exact zero and a
representable subnormal are kept); an axis that is not positive as a float.

Size bounds (resource guards, not scientific limits, checked before parsing):
raw input ≤ 16 MiB, `header_rows` ≤ 1000, data rows ≤ 200 000, cell text ≤
64 characters.

## What is never done

No smoothing, baseline correction, clipping, normalization, spectral
rescaling, unit or signal-type conversion, interpolation, re-sorting, peak
detection or chemical band assignment. Transmittance outside its nominal
range ([0, 1] or [0, 100]) is kept unchanged and only produces a warning
count with the first line number. Negative absorbance is kept without a
warning.

## Provenance

The result records the SHA-256 and byte length of the raw input, the
declared settings, the header lines, and for every point: line number, raw
cell text, exact decimal text and the float value. `verify_ftir_probe(raw,
result)` re-parses the bytes with the recorded settings and returns True only
if the digest and the whole re-parsed result match exactly, including the
float values bit-for-bit. `as_dict()` records each point's exact decimal text
and its floats as `axis_float_hex` / `signal_float_hex` (`float.hex`), so a
forged float with unchanged decimal text, a non-float value or a truncated
point list fails verification (Codex review 7263225249).

## Open points for review (not decided here)

1. Should `nm` be added as an axis unit, and should `ascii` stay separate
   from `utf-8`?
2. Is a 2-row minimum enough for an import probe (peak analysis, CL-17, will
   set its own minimum)?
3. Should out-of-range transmittance stay a warning, or be refused?
4. Multi-column (several spectra) files and vendor binary formats are out of
   scope; they would need their own adapter.

No ISO, ASTM, JCAMP-DX or instrument-format conformity is claimed.
