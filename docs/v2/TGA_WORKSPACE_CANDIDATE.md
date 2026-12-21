# CX-31 · Experimental TGA workspace candidate

Base: CX-29 FTIR workspace. The two scientific cores are identical to Claude CL-27B commit `6ff34ceaa14744dd27d0234b134a85e3e7592bed`; the web/API adapter and tests are new.

- Import strictly two columns (temperature, mass) or three (with gas), with explicit delimiter, decimal mark, encoding, header row count, units and declared reference mass in mg. Original order and physical line numbers are preserved; ambiguous input is refused; no automatic sorting or normalization. Preview uses declared mass units and °C. dot-decimal reference mass and tie tolerance are independent of the file locale.
- Select inclusive zero-based row intervals by hovering the plot. Mass-loss windows report signed losses against the explicit reference and reconcile outside-window loss; no interpretation of degradation mechanism.
- DTG is the unsmoothed three-point derivative with an explicitly declared relative tie tolerance. Two-window onset uses a user-chosen conservative or legacy bounds policy, reported verbatim. Neither is a standards claim. DTG in percent is percent per °C, not mg per °C.
- Analysis re-reads the uploaded original bytes and checks the SHA-256 + settings binding; exact result rationals, selection, and physical line bounds are downloadable as JSON. The displayed graph and formatted summaries are approximate projections. No project/library write, database migrations, or changes to the installer are included.
- Limitations: simple unquoted delimited text only; blank/malformed rows refused. No vendor-specific binary import, multiple traces, automatic window selection, derivative plot, fit-overlay plot or maximum-DTG-tangent onset yet. No authentic instrument-data or browser validation yet; synthetic cases only.
- Gate: `python -m validation.tga_workspace_smoke` (10 successful API analyses, 12 rejection checks); `npm run build` in `vitrifit2/web` (TypeScript + production bundle). Claude independent review and integration/Windows gates remain required.

## CX-50: Windows-1252 instrument text
TGA accepts an explicitly selected Windows-1252 encoding alongside UTF-8,
UTF-8 with BOM, and ASCII. Strict decoding rejects all five undefined
Windows-1252 bytes even in skipped headers; UTF-16/NUL and UTF-8 BOM
misdeclared as Windows-1252 are refused. No unit, gas, delimiter or
encoding is inferred. The source token binds the original byte digest
and full declared settings, so even a change between valid encodings
for ASCII-only input requires a new preview. Browser and API regression
fixtures use synthetic accented metadata, gas labels, decimal commas,
physical-row evidence, exact mass loss and invalid-source cases.
