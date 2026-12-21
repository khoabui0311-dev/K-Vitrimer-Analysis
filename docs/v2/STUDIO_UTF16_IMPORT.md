# Studio text import: UTF-16 (CX-64)

DMA/DSC guided text import and the stateless TGA workspace accept `utf-16`
only with a leading little-endian or big-endian byte-order mark (BOM).
Decoding is strict: missing BOM, truncated code units, unpaired surrogates,
decoded NUL characters and UTF-32 are refused. Other encoding choices cannot
reinterpret a UTF-16 BOM. UTF-8 and Windows-1252 behavior remains available.

The thermal file inspector preselects the sole valid UTF-16 encoding from the
BOM. Users still choose the numeric rows, columns and scientific units. TGA
requires the explicit `UTF-16 (BOM required)` encoding choice alongside its
existing settings. Encoding changes invalidate the current UI trace.

Original bytes, including BOM and CRLF, are stored/hashed unchanged. Decoding
and the thermal table reader's UTF-8 conversion occur only in memory. Physical
source rows are preserved. Saved thermal recipes record `encoding: utf-16`
and verify against the archived original. TGA v2 sessions retain the exact
original bytes and verify both canonical inputs and exact results.

This adds an encoding option to existing recipe JSON; it does not migrate the
database or modify scientific algorithms, legacy API unit defaults, or FTIR.
Guided UI unit confirmation remains mandatory. Existing UTF-8/Windows-1252
recipes and sessions retain their previous interpretation.

Regression coverage: `tests/test_v2_utf16_import.py` covers both byte orders,
Unicode including surrogate pairs, physical rows, raw SHA/bytes, explicit
units, saved thermal verification, TGA exact session replay and malformed
decoding. The thermal and TGA browser gates exercise actual UTF-16 imports.
The Studio browser gate separately checks the open Advanced menu and all
items at 13 widths from 320 to 1600 px, with the Data Explorer shown/hidden,
while retaining dismissal and keyboard focus checks.
