# CL-45 — FTIR numeric-block suggestion: acceptance contract (prepares CX-66)

Test and documentation only. This note does not change any production code. It is based on accepted CX-64 `6363653d`, with CL-44 cherry-picked so its fixtures can be reused.

- **Tests:** `tests/test_cl45_ftir_numeric_block_contract.py`
- **Fixtures:** the 32 CL-44 files (unchanged) and 14 new CL-45 files in `docs/v2/acceptance/fixtures/cl45/`, all synthetic.

**What it addresses.** CL-44 found that a plain CSV/TXT/TSV, the most common export, gets no suggestion today: only XYDATA files do. CX-66 should propose the import **layout** of any plain numeric table. It must never propose **meaning**, such as units or the signal type.

## 1. What a suggestion may and may not contain

| May propose (layout only) | Never proposes |
|---|---|
| `encoding` (from the bytes) | `axis_unit`, `signal_type` or any other unit |
| `delimiter`, `decimal_mark` | which column is the signal when more than one is possible |
| `header_rows`, `layout.footer_rows` | swapping columns: the axis must be column 1 |
| `layout.column_count`, `axis_column = 1` | removing, reordering, editing or resampling rows |

**Output shape.** The output extends today's XYDATA suggestion, so the existing UI keeps working:

```text
{settings: {encoding, delimiter, decimal_mark, header_rows,
            layout: {footer_rows, column_count, axis_column, signal_column}},
 point_count, first_line, last_line, first_axis, last_axis, warnings: [str],
 signal_column_choices?: [int]}   # present only when signal_column is null
```

**A refusal** is an `FtirImportError`, which the HTTP layer returns as 422. Where the table below cites physical lines, the message must contain those line numbers.

## 2. Rules (in order)

1. **Encoding** is decided from the bytes only:
   - a UTF-8 BOM → `utf-8-sig`;
   - valid UTF-8 → `utf-8`;
   - otherwise valid Windows-1252 → `windows-1252`;
   - otherwise refuse.

   A UTF-16 BOM gives a `utf-16` proposal only once FTIR accepts `utf-16`; until then it is refused. NUL bytes without a BOM, UTF-32 and bare CR are refused.
2. **Numeric row** for a given locale (one of the five delimiter/decimal pairs the importer allows):
   - The line has at least 2 cells and every cell is a plain number in that locale. Cells are trimmed exactly as `parse_ftir_text` trims them.
   - One empty trailing cell (`x,y,`) is allowed. It counts in `column_count` but is never a signal choice.
3. **Block:** a maximal run of consecutive numeric rows with the same cell count. A blank or non-numeric line ends a block.
4. **Spectral candidate:** a block with **at least 10 rows** whose column 1 is positive and strictly monotonic, in exact decimals.
   - No candidate → refuse. If a long block exists but its column 1 fails the axis check, cite the first line where the axis fails.
   - More than one candidate over the same lines (for example, integers only, so the decimal mark cannot be determined) → refuse as ambiguous.
   - More than one candidate over different lines (for example, sample + background, or a log table + spectrum) → refuse and cite the first line of each candidate.
5. **Safety around the chosen block.** Each of these refuses the suggestion:
   - a comma delimiter where no cell contains `.` (`1800,5` might be one decimal-comma number);
   - any other block of the **same shape** anywhere in the file. This is fragmented data (NaN, an empty cell, a blank line, text or a mixed decimal mark inside the spectrum) or a numeric pair in the header. Cite the first line of each block.
   - a non-blank line **directly** before or after the block whose first token is a number, splitting on `,`, `;`, tab **or space** (a truncated or partial row, or a last row written with another separator). Cite that line. Revised after the CX-65 review: the first version split only on the chosen delimiter, so `1695.0 0.0600` after a comma block became a "footer".
6. **Proposal:**
   - `header_rows` = the lines before the block;
   - `footer_rows` = the lines after the block, up to the last non-blank line (the importer's own definition);
   - `signal_column = 2` only when the block has exactly 2 numeric columns. Otherwise it is `null`, with `signal_column_choices`.
   - The proposal must parse with `parse_ftir_text` (placeholder units are used only for this check and never returned).
7. **Warnings:**
   - a footer is proposed → a warning that mentions "footer";
   - numeric rows of another shape outside the block → a warning that cites the first such line.

## 3. Expected results (all 46 fixtures)

**Proposed:**

| File | Proposal / notes |
|---|---|
| plain_header, crlf_header, trailing_blank_lines, scientific_negative | utf-8, `,` `.`, header 1, lines 2–22 |
| headerless_point_table | header 0, lines 1–21 |
| tab_ascending | tab, lines 2–22, 1700 → 1800 (file order kept) |
| semicolon_decimal_comma, tab_decimal_comma | `;` or tab + `,` decimal |
| semicolon_dot (CL-45) | `;` + `.` |
| utf8_bom | utf-8-sig |
| cp1252_percent_t | windows-1252, header 2. The %T header is ignored and the signal type is left for the user. |
| um_axis | lines 2–22, 5.882353 → 5.555556. No unit is inferred from "(um)". |
| multi_column | width 4, `signal_column: null`, choices [2, 3, 4] |
| trailing_delimiter | width 3, signal 2 |
| xydata_metadata_footer | **identical to today's XYDATA suggestion** (tab, header 17, footer 3) |
| metadata_key_value (CL-45) | header 5: `Scans,32` is metadata because its first cell is text |
| metadata_cp1252_tab_comma (CL-45) | windows-1252, tab + `,`, header 4 |
| text_footer (CL-45) | footer 2, with a footer warning |
| other_shape_table_in_header (CL-45) | header 6. A warning cites the 3-column table at line 2. |

**Refused:**

| File | Expected refusal |
|---|---|
| utf16le/be_bom | refused until FTIR accepts `utf-16`; afterwards, proposed as tab, header 1 |
| space_aligned, quoted_fields, jcamp_affn, thousands_separator, short_block (CL-45) | no spectral block |
| shift_jis_header, utf16le_no_bom | encoding |
| bare_cr | bare CR |
| duplicate_axis / non_monotonic / signal_first_column (CL-45) | axis; cites line **7** / **8** / **13**. Columns are never swapped. |
| nan_cell, empty_cell, blank_line_inside, mixed_decimal_marks, text_in_data | fragmented; cites **2** and **8**. A shorter "clean" block is **not** silently imported. |
| same_shape_pair_in_header (CL-45) | fragmented; cites **3** and **6** |
| two_spectra_same_shape / two_blocks_two_shapes (CL-45) | multiple blocks; cites **3, 27** / **3, 17** |
| truncated_row / leading_partial_row / trailing_row_other_separator (CL-45) | adjacent partial row; cites **23** / **2** / **23** |
| comma_comma, integer_only_comma (CL-45) | ambiguous comma |
| integer_only_tab (CL-45) | ambiguous decimal mark |

## 4. Invariants (tested for every proposal)

1. The output contains no unit or signal-type key, and the settings contain only the layout fields.
2. The output is deterministic and JSON-safe.
3. Applying the proposal **after the user declares units**:
   - re-verifies with `verify_ftir_probe`;
   - the raw SHA-256 equals the file's own hash;
   - physical lines run `first_line..last_line` consecutively in file order;
   - `first_axis`/`last_axis` match the parsed points.
4. `/api/ftir/preview` with a proposal but without `axis_unit` or `signal_type` returns **422**. A suggestion is never a confirmation.
5. Changing only the header words (for example "Wavelength (um), Transmittance (%)") gives the identical proposal.
6. Dot and decimal-comma versions of the same data import identical exact decimals.

## 5. How the tests work

- **`oracle_suggest`:** an independent reference implementation of the rules above. It is checked against the hand-written `EXPECT` table and against today's `suggest_xydata_settings`.
  - Mutation evidence: 9 of 9 oracle mutants were killed (including splitting the adjacent row only on the chosen delimiter) (the minimum of 10 rows, the fragmented rule, the adjacency rule, the comma rule, locale ambiguity, picking the first of several blocks, assigning the signal column automatically, and the trailing-delimiter rule).
- **Adapters** (70 tests, skipped today). They run the same table, the invariants and the `/api/ftir/suggest` endpoint against the production code once either of these exists:
  - `ftir_import_probe.suggest_ftir_import_settings`; or
  - a generalised `suggest_xydata_settings` that accepts `plain_header.csv`.

  The adapters accept any refusal wording, provided the cited line numbers appear. Checked with a stand-in: an implementation that wraps the oracle passes all adapter tests, and one that drops the line numbers fails on all 13 cited refusals.

## 6. Integration instructions (CX-66)

1. Cherry-pick CL-44 `ff4a697b` (if it is not already in) and then the CL-45 commit. Both only add tests, fixtures and docs.
2. Implement the rules in `ftir_import_probe.py`, either as `suggest_ftir_import_settings(raw)` (preferred) or by generalising `suggest_xydata_settings`. Keep the existing XYDATA result unchanged; the `xydata_metadata_footer` row checks this. Reuse `_number_pattern`, `parse_ftir_text` and the importer's cell trimming.
3. Make `/api/ftir/suggest` use it. In the UI:
   - rename the button from "Suggest XYDATA file settings" to a general wording;
   - when `signal_column` is `null`, require the user to pick from `signal_column_choices` before applying;
   - keep axis unit and signal type unset until the user picks them;
   - show the warnings and the proposed line range.
4. When the CL-45 adapters are no longer skipped, they must pass with **0 skips**. Then update the CL-44 `SUGGEST` rows for `plain_header`, `semicolon_decimal_comma` and `headerless_point_table` from refusal to the CL-45 proposal. Those CL-44 rows fail deliberately once a generic suggestion exists.
5. If UTF-16 lands for FTIR, the two `utf16*_bom` rows switch to proposals automatically (through `"utf-16" in ENCODINGS`).
6. **Any deviation from a rule** (for example, a different minimum than 10 rows, or proposing the longest block instead of refusing several) is a contract change. Post it on #6, with the changed `EXPECT` rows, before merging.
