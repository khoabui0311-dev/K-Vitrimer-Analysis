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

## CX-35 / CX-36: portable comparison session and packaging gate

Save FTIR session downloads a private JSON file containing the pinned raw
bytes and explicit import settings (1–8 spectra, 16 MiB per spectrum,
32 MiB total raw, 45 MiB session input). Open saved FTIR session reparses
each raw file using the local API and replaces the pinned group only when
all SHA-256 digests, settings-bound tokens and overlay limits agree.
Use a restored trace for analysis; selection/results are not restored.
Trace IDs are regenerated on reopen. This is a portable file, not a
specimen-library record. The digests detect inconsistency, not authenticity
or confidentiality: keep the session private, as it contains raw data.

Run `npm run test:ftir` from vitrifit2/web to compile and execute both
TypeScript helper smoke tests without new dependencies. Both browser-build
CI and Windows preview CI run this gate. The Windows workflow for
codex/v2-windows-ftir-gate additionally tests both the portable and installed
executables with exact band and height/area ratios, raw SHA, physical
line evidence, changed-byte refusal, TGA, local-only networking and
project persistence. The artifact is a preview candidate, not a release
or a claim of compatibility with all managed PCs.
