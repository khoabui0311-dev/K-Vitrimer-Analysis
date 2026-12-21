# CL-47 — Thermal import safety and pilot readiness (prepares CX-66)

Test and documentation only. Base: accepted CX-64 `6363653d`. The tests give the same result on CX-65 `fc372d3`, because CX-65 changes only FTIR code. All data are synthetic.

- **Tests:** `tests/test_cl47_thermal_import_safety.py`
- **Fixtures:** `docs/v2/acceptance/fixtures/cl47/`. There are 18 files plus `manifest.json`, produced by `make_fixtures.py`, which is byte-reproducible.
- **Acceptance baseline:** CL-46 (P1-1, P1-4, mockup errors M1–M3) and the approved Import & Data Mapping mockup ("Data blocks", column mapping, units).

## 1. Findings

Each finding was verified by a test in this branch. The test group is given in brackets.

| ID | P | Finding |
|---|---|---|
| **P1-1** (CL-46, confirmed and widened) | P1 | **Thermal units have defaults at every layer, not only in the UI.** See the "Where the defaults are" table below. Evidence: [B4] `POST /thermal/import` with **no unit** returns **201** and stores an analysis in Pa or mW; [B5] the workspace endpoint does the same. Any client or script that omits the unit silently gets Pa or mW. |
| P2-a | P2 | **The temperature unit is implicit (°C).** The legacy path says nothing; only the guided path has a hint, "must be in °C". A `T [K]` column analyses to "tan δ peak 343.15 °C" [A13]. |
| P2-b | P2 | **A DSC heating rate is invented.** The legacy page pre-fills 5 °C/min (`SampleProfile.tsx`, `useState(5)`) and always sends it, so it is stored as a measured condition in `config.heating_rate_c_min`. |
| P2-c | P2 | **Same pattern outside thermal (not in CL-47 scope; recorded for a separate task):** <ul><li>rheology frequency unit defaults to `Hz` (`SampleProfile.tsx:52`): a rad/s file would be wrong by a factor of 2π;</li><li>rheology modulus defaults to `Pa` (`sample_api.py:170`, `Form("Pa")`);</li><li>tensile geometry is pre-filled at 10 / 2 / 1 mm and feeds stress and strain.</li></ul> |
| P3 | P3 | There is no block or segment suggestion (CL-46 P1-4) and no column-role hint. Imported tan δ is compared with E″/E′ only in the legacy path; the workspace ignores it. |

**Where the defaults are (P1-1):**

| Layer | Location | Default |
|---|---|---|
| UI | `ThermalWorkspace.tsx:44–45` | `Pa`, `mW` |
| UI | `ThermalWorkspace.tsx:251` | resets to `Pa` / `mW` when switching to the legacy path |
| UI | `SampleProfile.tsx:53–54` | `Pa`, `mW` |
| UI | `thermalBinding.ts:21` | `??"Pa"`, `??"mW"` |
| API | `sample_api.py:90–91` (`ThermalWorkspaceInput`) | `Pa`, `mW` |
| API | `sample_api.py:290–291` | `Form("Pa")`, `Form("mW")` |
| Workflow | `thermal_workflow.py:28–29, 395–396` | `Pa`, `mW` |
| Analysis | `thermal_analysis.py:24, 63` | `Pa`, `mW` |

**Checked and correct today** (group A, which must stay green):
- **DMA units:** Pa, kPa, MPa and GPa scale to identical SI values (relative difference ≤ 1e-12), with the same Tα of 70.0 °C.
- **Wrong declared unit:** gives an error of exactly the scale factor, while tan δ and Tα are unchanged. A wrong unit is therefore undetectable from the result.
- **DSC units:** mW, W, W/g and mW/mg are stored verbatim, with no conversion or normalisation.
- **Misspelled or unsupported units** are refused: `mpa`, `MPa␠`, `psi`, `mW/g`, `J/g` and others.
- **Heat / cool / reheat** blocks give the constructed tan δ peaks of 70.0, 66.0 and 74.0 °C. The cited physical line holds the peak row, confirmed by an independent line split of the UTF-16 CRLF file.
- **Ranges are not stitched:** a row range across a blank or comment separator is refused, citing its physical row. A truncated row is refused, citing its line. A window that spans a reversal is refused.
- **Decimal comma / Windows-1252:** the `;` + `,` file gives results **bit-identical** to the dot version.
- **Raw data:** the raw bytes (UTF-16 BOM, CRLF) and SHA-256 are preserved. Re-analysis creates a new immutable record with identical results, a DB `UPDATE` is rejected, and `verify` reproduces the result.

## 2. Contract: block detection and simplified column mapping (CX-66)

This is the thermal analogue of CL-45, with one deliberate difference. **Several blocks are normal** in thermal files, because each block is a segment. So blocks are listed for the user to choose from; they are not refused.

1. **Encoding** is decided from the bytes:
   - a UTF-16 BOM → `utf-16`;
   - valid UTF-8 → `utf-8-sig` (warn if there is non-ASCII text, because Windows-1252 is also possible);
   - otherwise → `windows-1252`.

   This matches today's `attach_thermal_workspace_file` encodings.
2. **Locale:** one of the five pairs (`,` `.`), (`;` `.`), (`;` `,`), (tab `.`), (tab `,`).
   - Choose the locale whose qualifying blocks cover the most rows.
   - If two locales tie, refuse ("decimal mark/separator ambiguous").
   - If the delimiter is a comma and the blocks contain no `.`, refuse.
3. **Block:**
   - a maximal run of consecutive rows with the same width, where every cell is a plain number (at least 2 cells; one empty trailing cell is allowed);
   - a blank, comment or text line ends a block;
   - at least **10 rows**; shorter runs are reported only as a warning with their line.
4. **Listed, never merged:**
   - each block has `first_line`, `last_line` (1-based physical lines), `n_rows` and `column_count`;
   - two blocks are never joined across a separator;
   - nothing is selected silently. The UI may preselect a block only when exactly one exists.
5. **Header:**
   - Walk upwards from a block, skipping blank lines and lines of a different width. The first text line with the block's width is its header.
   - If the walk reaches the previous block first, the block **inherits** that block's header (`header_inherited: true`).
   - Header cells are shown verbatim.
6. **Issues:** a non-blank line directly before or after a block that is numeric, or whose first token is a number, is cited in `issues`. A block with issues needs explicit confirmation; for example, a truncated row splits a segment into two flagged blocks.
7. **Column roles (simplified mapping):**
   - a header cell, with its bracketed unit text removed, may suggest `temperature_c`, `storage_modulus`, `loss_modulus` or `heat_flow`;
   - a role that matches more than one column → `null`;
   - unknown words → no suggestion, and the user maps the column;
   - `tan δ` is **compare-only** and never an input (M2).
8. **Never proposed:**
   - Units: no `modulus_unit`, `heat_flow_unit` or `temperature_unit` key anywhere. The bracketed text (`MPa`, `°C`, `K`) is returned only as `header_unit_text`, for display as "header says [MPa]" (M1).
   - A unit conversion.
   - A segment window. Segments come from today's `propose_segments` after a block is chosen.
9. **Applying a proposal** is today's guided path with `layout.first_row/last_row` = the block lines. Every block in the table analyses to the constructed answer with **today's engine** [C2], so the contract needs no schema or engine change.

**Output shape:**

```text
{encoding, delimiter, decimal_mark, warnings: [str],
 blocks: [{first_line, last_line, n_rows, column_count, header_line|null, header_inherited,
           header_cells: [str], header_unit_text: [str|null], role_suggestions: {role: col|null},
           compare_only_columns: [col], issues: [line]}]}
```

## 3. Acceptance criteria for CX-66

**Units (U).** These close P1-1.
- **U1:** remove every unit default in the API, the workflow and the analysis functions. A missing unit gives **422**, and nothing is stored: neither a file nor an analysis [B1–B5].
- **U2:** every unit select starts at "Choose unit" in the guided, legacy and SampleProfile paths. Store/Analyse stays disabled until a unit is chosen. Switching paths clears the unit and never sets it [B6].
- **U3:** a stored record is never restored with a fallback unit (`thermalBinding.ts`). A record with no unit fails loudly.
- **U4:** the confirmed unit is visible next to every result and in exports. The header text is shown as a hint. If the chosen unit differs from the header text, show a warning; do not block. Never green-tick a suggested unit.
- **U5 (optional, P3):** a plausibility note when the glassy E′ is outside 10⁵–10¹¹ Pa, worded as a check and never as a correction.

**Temperature (T).**
- **T1:** the user confirms the temperature column is in °C, or chooses K, which is converted exactly by −273.15 with the conversion recorded. A header containing `[K]` or `°F` shows a blocking warning until the user decides.
- **T2:** the DSC heating rate is "not recorded" unless the user enters it (P2-b).

**Blocks and segments (S).**
- **S1:** the §2 contract, checked by the adapters [D1–D2] with **0 skips**.
- **S2:** a multi-segment file shows one row per block: physical lines, n, temperature range and direction (from `propose_segments`).
  - One click selects a block.
  - The window can never cross a block separator; this is already enforced [A7].
- **S3:** heating 1, cooling and heating 2 each analyse separately to the constructed values [A6, A8]. The UI labels repeated heating as "heating 2", never merged with heating 1.

**Mapping (M).**
- **M1:** role suggestions are pre-selected only when unambiguous, and the user confirms them.
- **M2:** an imported tan δ column is offered only as "compare with E″/E′", reporting the maximum absolute difference.
- **M3:** a header-word change never changes the layout [C3].

**Raw data and reproducibility (R).** These are already true; keep them [A6, A12].
- The stored bytes equal the original bytes, and the SHA-256 is shown.
- `csv_line` = the physical file line, including for UTF-16, CRLF and Windows-1252.
- Records are immutable, and `verify` reproduces them.

**Pilot UI (from the mockup).** The Import screen shows:
- the "Data blocks" list;
- the column mapping with header text verbatim;
- units **empty**;
- a summary that turns green only after every unit is confirmed.

Target: from file to first Tα in at most 8 interactions on the CL-46 synthetic 3-segment file (today it takes 21).

## 4. Expected results (oracle table)

| File | Expected |
|---|---|
| `dma_heat_cool_reheat_utf16.txt` | utf-16, tab `.`. Blocks 9–20, 23–283, 286–546 and 549–809. Header line 7; blocks 2–4 inherit it. Roles T=2, E′=3, E″=4. Tan δ column 5 is compare-only. Unit text `°C`, `MPa`, `MPa`. |
| `dma_continuous_cycle.csv` | one block, lines 2–788. Segments are heating 0–260 (Tα 70), cooling 261–526 (66) and heating 527–786 (74). |
| `dma_semicolon_decimal_comma_cp1252.csv` | windows-1252, `;` `,`, lines 3–263, header 2 |
| `dma_repeated_headers.csv` | blocks 2–262 (header 1) and 265–525 (header 264) |
| `dma_truncated_row.txt` | blocks 2–121 and 123–262. Both cite issue line **122**; the second inherits header 1. |
| `dma_ramp_MPa.csv`, `dma_kelvin.csv` | lines 2–262, header 1. Kelvin: unit text `K` (T1 applies). |
| `dsc_heat_cool_reheat.csv` | lines 2–782, roles T=1, heat flow=2 |
| `dma_integer_only.csv` | **refused**: comma-separated integers |
| `dma_integer_only_tab.txt` | **refused**: decimal mark/separator ambiguous |
| `dma_short_fragment.csv` | **refused**: no block of at least 10 rows |

Mutation evidence: all 7 oracle mutants are killed [C4]. The mutants are:
- a minimum of 5 rows;
- no header inheritance;
- dropped issues;
- tan δ treated as an input;
- no refusal for tied locales;
- no refusal for comma integers;
- dot-only locales.

## 5. Running

```bash
python -m pytest tests/test_cl47_thermal_import_safety.py -q
```

**Result today:** 63 passed, 17 xfailed (P1-1, strict), 19 skipped (adapters). The full suite gives 1555 passed, 19 skipped, 17 xfailed, with 47 subtests passed.

## 6. Integration instructions (CX-66)

1. Cherry-pick the CL-47 commit. It only adds tests, fixtures and docs.
2. **P1-1 first.**
   - Remove the unit defaults (U1–U3).
   - Delete the `@P1` (`xfail(strict=True)`) markers in the same change; they XPASS and fail until you do.
   - About 19 existing test calls in 5 files rely on the defaults:
     - `test_v2_dma_numerical_guards.py`
     - `test_v2_dsc_numerical_guards.py`
     - `test_v2_nonfinite_imports.py`
     - `test_v2_thermal_workflow.py`
     - `test_v2_thermal_workspace.py`

     Add the explicit unit they meant (`"Pa"` or `"mW"`). **Do not change any expected value.**
3. Implement `thermal_workflow.suggest_thermal_layout(raw: bytes) -> dict` (the preferred name; `propose_thermal_blocks` is also detected) to the §2 contract, plus an endpoint over a stored `file_id`. The D-group adapters must then pass with **0 skips**.
4. Replace `test_a13_kelvin_column…` with a T1 contract test once the temperature decision exists.
5. Any rule change is a contract change: for example, a different minimum than 10 rows, or picking a block automatically when several exist. Post it on #6, with the changed `EXPECT` rows, before merging.
6. P2-c (rheology frequency/modulus defaults, tensile geometry) belongs in a separate task. Do not fold it silently into CX-66.
