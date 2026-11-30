# CL-33 — FTIR instrument-export layout acceptance (synthetic)

Status: **QA evidence, proposal** (owner scope freeze #6 7278716762, P1/P2). It tests the integrated FTIR import
and analysis (CX-34 `1ee273e`) against common **text export layouts**. No vendor content, no real data and no
format conformance claim: only the layout is imitated. Fixtures are generated in
`tests/test_cl33_ftir_format_acceptance.py`, not committed, so Windows checkouts cannot alter line endings.

Oracle: absorbance = sloped baseline + exact triangle bands on a 4 cm⁻¹ grid (4000 → 400 cm⁻¹, 901 points).
Target band at 1720 cm⁻¹ (h = 0.6), reference at 1600 cm⁻¹ (h = 0.4). CL-17: height = h, signed area = 2h·4.
CL-24 ratio = 3/2 for height and area. Every accepted case runs **/api/ftir/preview → /band → /ratio**.

## Accepted (exact results reproduced)

| case | layout (first data line) | declared settings |
|---|---|---|
| A | no header, comma, descending: `4000,0.05` | header 0 |
| B | tab, **ascending**, 1 header: `400\t0.059` | `\t`, header 1 (row indices mirrored) |
| C | `;` + comma decimal: `4000;0,05` | `;`, `,`, header 1 |
| D | two title lines (sample name + column names) | header 2; physical line numbers offset by 2 |
| E | scientific notation `4.000000E+3`, `4.000000E+03`, `4.000000e+3` | as A |
| F | CRLF + UTF-8 BOM | `utf-8-sig` (plain `utf-8` is refused with a BOM message) |
| G | 3 trailing blank lines | as A |
| H | %T dips (baseline 90 %T, depths 30 / 20 %T) | `transmittance_percent`: band = **dip 30** exactly; ratio refused (absorbance only) |
| I | µm wavelength axis | preview OK; band refused ("wavenumber"), no conversion |

## F1–F5: refused by default, accepted with an explicit CL-35 opt-in

CL-35 (`claude/cl-35-ftir-layout-optins`) implements the suggestions below as **explicit** settings.
Without them the strict behaviour and its refusals are unchanged (still asserted). With them, every
layout reproduces the exact height, area and 3/2 ratio through the real API, including all five combined
in one file.

## Original findings (CL-33)

| id | layout | current result | suggestion (explicit setting, never automatic) |
|---|---|---|---|
| F1 | trailing delimiter `4000,0.05,` | 422 "found 3" cells | opt-in `trailing_delimiter: "ignore"` |
| F2 | metadata footer (`##END=`, `End of data`, `Resolution,4`) | 422 (blank line inside data / found 1 / not a number) | `footer_rows` counted from the end, kept in raw hash and evidence |
| F3 | 3+ columns (e.g. wavenumber, A, %T) | 422 "found 3" | same 1-based column mapping + declared width as TGA (CX-32) |
| F4 | whitespace-aligned columns (`4000  0.05`) | 422 under `,` `;` and tab | opt-in `whitespace` delimiter (runs of spaces/tabs) |
| F5 | quoted cells (`"4000","0.05"`) | 422 not a plain number | opt-in quote stripping for CSV |

## Refused on purpose (data integrity, asserted)

Repeated wavenumber, bare-CR line endings, a dot inside a comma-decimal file ("declared decimal mark"), `nan`
cells (with the line number), and a blank line inside the data.

## Not covered

Binary vendor formats and JCAMP-DX are deferred (CL-32 backlog; no new dependency during the freeze).
Real instrument files are only to be tested locally with the owner's permission, with pass/fail reported anonymously.
