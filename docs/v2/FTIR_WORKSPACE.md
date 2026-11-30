# Experimental FTIR workspace (CX-29)

This initial integration uses exact CL-15 and CL-17B scientific cores from
Claude commit 33cd95eb8bc680676c1d84c5701e2b5b2991f785. The parser and numerical
core are unchanged. Unlike the DMA/DSC workspace, this is stateless: no record
is saved in the specimen library, no schema change or new backup format.

1. Open FTIR and choose a two-column text file. Declare encoding, separator,
   decimal mark, number of header rows, axis unit and signal type; no guessing.
2. Load the preview. The original file order, physical lines and upload
   SHA-256 are reported. Plots have a reversed wavenumber display axis;
   original row indices are unchanged. No conversion, smoothing or clipping.
3. Hover to find row indices; choose two enclosing anchor rows and a band
   with an interior extremum. Enter explicit relative tie tolerance as decimal
   text. Analyze. Wavelength files may be previewed but cannot be analyzed
   implicitly as wavenumber. Negative residuals contribute to signed area.
4. Download result JSON including exact rational values, optional finite
   binary64 projections, physical line evidence, settings and source hash.
   No standard conformance or chemical peak assignment is claimed.

Both endpoints use multipart `file` bytes and `settings` JSON:
POST /api/ftir/preview and POST /api/ftir/band (the latter additionally
takes `selection` JSON, with source_token, anchors, band, relative_tolerance).
The source token binds exact raw SHA-256 + canonical import settings; the
analysis reparses and verifies the raw source, never trusts client-provided
points or results. File or import setting changes invalidate preview and
selection; row and tolerance changes invalidate band results. The token is
a content binding, not an authentication credential. File sizes and numeric
domain limits follow the imported cores; no private data is supplied.

Validation:
- `python -m validation.ftir_workspace_smoke`: synthetic API, exact band
  results across signal units, orientations and two decimal locales; rejects
  stale bytes/settings and malformed/unsupported requests.
- `npm run build` inside vitrifit2/web.
- Optional `python -m validation.ftir_workspace_browser` after build,
  requires working Chromium/Playwright and unused local port 8000; set
  CHROMIUM_EXECUTABLE if needed.
- Later: library attachment/versioning, overlay, CL-24 band ratio/conversion
  and publication exports require separate integration and validation.

## CX-34: comparison and internal reference

- Load each spectrum with explicit settings, then pin it to the session
  comparison (up to 8 traces / 80,000 total display points). Each keeps
  its own source token, SHA-256, original row order and physical lines.
  Different grids may be displayed together without interpolation; different
  axis or signal units are refused. No automatic normalization or smoothing.
- Export display-point CSV (binary64 values; **not raw bytes**) and separate
  provenance JSON. The overlay uses a black-on-white SVG vector line plot;
  use the camera icon to export. This is a display figure, not an integration
  into the legacy publication composer. Pinned traces are temporary, not
  durable sample-library records.
- For absorbance wavenumber data, select target anchors/band as usual, then
  choose non-overlapping reference anchors/band and height or signed-area
  ratio. The server reparses the original upload and binds the selection
  to its token, using unchanged CL-24 ratio core d0bfd5e. Exact JSON includes
  both quantities and peak physical lines. No automatic chemical assignment,
  conversion time-series UI, transmittance conversion or stability claim.
- Synthetic gates: `python -m validation.ftir_comparison_smoke` (8 exact
  analyses and 11 refusals), existing FTIR smoke (18 successes/76 refusals),
  TypeScript + Vite and JS helper smoke. Optional real-browser test:
  `python -m validation.ftir_comparison_browser` (requires Chromium/Playwright).
  For the helper smoke, compile `vitrifit2/web/src/ftirComparison.ts` to
  CommonJS in a temporary directory and pass that JS file to
  `node validation/js/ftir_comparison_smoke.cjs <compiled-file>`.

## File layout options (CL-35)

Real instrument text exports often need one of these. Each is **off by default** and must be
switched on under "File layout options". Nothing is detected automatically, and rows inside the
data are never skipped.

| option | setting (API) | effect |
|---|---|---|
| Trailing delimiter | `trailing_delimiter: "ignore_one_empty"` | one **empty** cell after a final delimiter is ignored; a non-empty extra cell is still refused (not with whitespace) |
| Footer lines | `footer_rows: N` | after blank lines at the very end, the last N lines are footer (echoed as `footer_lines`); a footer line that would parse as data produces a warning |
| Column mapping | `columns: {column_count, axis, signal}` (1-based) | every data line must have exactly `column_count` cells; only the two mapped columns are parsed |
| Whitespace columns | `delimiter: "whitespace"` | runs of ASCII spaces/tabs separate cells (a no-break space does not) |
| Quoted cells | `quote: "double"` | one enclosing pair of double quotes per parsed cell; any other quote is refused |

Compatibility: an option enters the echoed settings, the source token and saved sessions **only when
switched on**. Requests and sessions without options are byte-identical to CX-35, and old sessions
still open. Validation: `tests/test_cl35_ftir_layout_optins.py`, `tests/test_cl33_ftir_format_acceptance.py`,
`node validation/js/ftir_layout_smoke.cjs <compiled-dir>` (compile `ftirLayout.ts`, `ftirSession.ts` and
`ftirComparison.ts` to CommonJS first), optional `python -m validation.ftir_layout_browser`.
