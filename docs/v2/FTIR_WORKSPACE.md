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
