# CL-35B — FTIR guided import: proposal and synthetic fixtures

Status: **proposal + QA evidence, docs only**. Requested in #6 7281739228 and 7281819326 (owner beta feedback, P0: instrument import + UX).
Base: CX-37 `2ca469c` (`codex/ftir-explicit-layout`). No runtime code changes here. Any implementation is for Codex, or for a Claude session that the owner has authorized for runtime work.
Everything below is synthetic. The fixtures imitate a common "XYDATA" text-export *layout* only: no vendor content, no real data, no format-conformity claim.

## Fixtures (`ftir_guided_import_fixtures/`)

All three files contain the same spectrum. It has 37 points on a 100 cm⁻¹ grid from 4000 to 400 cm⁻¹ (descending), an absorbance baseline of 0.05 and one triangle band at 1700 cm⁻¹ with height 0.6 (max 0.65). Data lines are `x;y` with a decimal comma. Line endings are LF. `manifest.json` lists the SHA-256, byte length, marker/data line numbers and the explicit settings that reproduce the oracle.

| file | encoding | header (incl. `XYDATA`) | footer (from last nonblank line) | purpose |
|---|---|---|---|---|
| `synthetic_xydata_utf8_semicolon_comma.csv` | UTF-8 (ASCII bytes) | 17 | 8 (blank, `#####`, `[Comments]` …) | long metadata header, sectioned footer |
| `synthetic_xydata_cp1252_accented.csv` | **Windows-1252** | 9 | 4 | accented single-byte metadata (`É`, `é`, `°`) |
| `synthetic_xydata_short_header_numeric_footer.csv` | UTF-8 | 4 | 4 (footer lines `4;16`, `8;32`) | header/footer length varies; the footer looks like data |

If these fixtures are copied into tests, the test should check each file's SHA against the manifest first. A Windows checkout with `core.autocrlf` would rewrite the line endings, and the SHA check catches that. CL-33 avoided the problem by generating its fixtures inside the test.

## What CX-37 does today (executed, `python3 -I`, parser `vitrifit2/ftir_import_probe.py` at `2ca469c`)

- [V] **UTF-8 XYDATA files work with explicit settings.** Both UTF-8 fixtures need `;`, `,`, `header_rows` = marker line, cm⁻¹/absorbance and layout `{footer_rows, column_count: 2, axis_column: 1, signal_column: 2}`. With those settings the parser gives all 37 points, the first point at the physical line after `XYDATA`, max 0.65, and the raw SHA matches the file bytes. This agrees with the owner's local diagnosis (7281819326).
- [V] **Without a declared footer, the parser refuses**: "line 55: blank line inside data" (line 42 in the short file). The same refusal comes back when `footer_rows` is 2 too low. The message is correct, but it does not tell the user to declare a footer.
- [V] **The Windows-1252 file cannot be imported.** UTF-8 and ASCII refuse it at byte `0xC9`. `windows-1252` is rejected because `ENCODINGS` = `ascii`, `utf-8`, `utf-8-sig`. A simulated path (strict cp1252 decode, then the unchanged parser) gives the oracle: 37 points, max 0.65. The only thing missing is the encoding option.
- [V] **Data-integrity gap (new).** Suppose a numeric-looking footer line directly follows the data, with no blank separator and no marker line (example: `4;16` after `400;0,05`), and `footer_rows` is 0. The parser then **accepts it as a 38th data point**: axis 4 cm⁻¹ continues the descending order and the value is positive. Today only a blank line or a non-numeric cell protects against this.

## Proposal

**P1. Explicit `windows-1252` encoding with strict decoding (smallest useful change).**
- Add `"windows-1252"` to `ENCODINGS` and decode with `errors="strict"`.
- [V] Python's cp1252 codec refuses the five undefined bytes `0x81 0x8D 0x8F 0x90 0x9D`. Do **not** use `latin-1` as a substitute, because it accepts every byte.
- The SHA stays over the original bytes, and the source token includes the encoding so a session reopen detects a changed encoding.
- [V] UTF-8 bytes declared as cp1252 decode **without error** into mojibake (`Ã‰chantillon`). So when the declared encoding is `windows-1252` and the bytes are also valid UTF-8 containing multibyte sequences, the parser should return a **warning** ("this file is also valid UTF-8; check the encoding"). It should not silently switch encodings.
- Only header/footer text is affected. The numeric cells are ASCII under any of these encodings.

**P2. Opt-in import suggestion (preview only, never applied silently).** A "Suggest settings" button posts the raw bytes and gets back *candidate* settings, each with the evidence behind it:
- `header_rows` = physical line of the first line that is exactly `XYDATA` (after strip). Its evidence is the line number and the line text. If the marker is missing or appears more than once, there is no suggestion.
- `footer_rows` = number of nonblank-terminated lines after the first non-data line that follows the marker block. Its evidence is the first footer line.
- `delimiter` / `decimal_mark` are suggested only if *every* line in the proposed data block splits into exactly two cells under exactly one candidate pair. If more than one pair fits, there is no suggestion. The comma/comma pair remains refused.
- `encoding` = `utf-8` if the bytes decode strictly as UTF-8. Otherwise `windows-1252` if they decode strictly as cp1252, flagged "please confirm". Otherwise no suggestion.
- **Never suggested:** `axis_unit` and `signal_type`. Header words such as `XUNITS;1/CM` or `YUNITS;ABSORBANCE` can be *displayed* next to the fields as "the file says …", but the user must pick the value. This keeps the existing rule that headers are not interpreted.
- The suggestion is shown as a diff against the current form. Clicking "Use these settings" only fills the form, and the normal explicit preview then runs. Tokens and the stored settings stay the explicit ones, and the existing settings schema gets no extra "auto" flag.

**P3. Data-like footer warning (QA proposal, see gap above).** In explicit-layout mode, warn (not refuse) when one of these holds:
- the last accepted data row's axis step differs from the median step by more than a factor of 10, or
- the header contains `NPOINTS;n` and n ≠ the number of accepted points. The parser should compare the number but not use it.

Either case adds a warning such as "the last rows may be footer metadata; check footer_rows". A strict variant would refuse; the owner decides which.

**P4. Better refusal text (no semantic change).** When the "blank line inside data" refusal occurs after at least `MIN_POINTS` valid rows, append: "if the remaining lines are metadata, enable Explicit file layout and declare footer_rows = N". N is the count of lines from that blank line to the last nonblank line, given as a hint only.

**F1/F4/F5 (trailing delimiter, whitespace columns, quoted cells)** from CL-33 are still open. They are not needed for these XYDATA fixtures. They should extend CX-37's layout object as separate opt-in keys, so the legacy six-key settings and the four-key layout token stay byte-identical when the new keys are off.

## Suggested acceptance for an implementation

- **Fixture 1:** oracle reproduced (37 points, max 0.65, first line 18).
- **Fixture 2 under `windows-1252`:** oracle reproduced, with header text round-tripping `Échantillon synthétique B` and `25 °C`. Under `utf-8` it is still refused.
- **Fixture 3:** oracle reproduced with `footer_rows` 4. With the in-memory variant (numeric footer, no separator, `footer_rows` 0), the P3 warning is present.
- **Bytes `0x81`/`0x8D`/`0x8F`/`0x90`/`0x9D` in a header under `windows-1252`:** refused with the byte position.
- **Suggestion endpoint on each fixture:** suggests the encoding, delimiter, decimal mark, header and footer counts listed in the manifest, and returns **no** axis unit or signal type.
- **CX-37 regressions:** the legacy tokens and the existing layout tokens are unchanged.

No ISO/ASTM or instrument-format conformity is claimed. Real files are tested only locally by the owner, and results are reported anonymously.
