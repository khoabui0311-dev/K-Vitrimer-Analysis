# Studio FTIR workspace (CX-65)

CX-65 integrates Claude CL-43 (`efd8921b`) and CL-44 (`ff4a697b`) on accepted
CX-64. Their implementation, independent oracle and byte-preserving synthetic
fixtures are reused. Numerical band/ratio algorithms and session schema remain unchanged.

FTIR analysis starts in the Workbook, where results can be saved. This page describes the
older file viewer. It is in no menu: open **FTIR** in the Workbook, then **Open the older FTIR viewer**.

1. Open the older viewer and choose a text export. The picker includes `.csv`, `.txt`,
   `.tsv`, `.dat`, `.dpt`, `.prn` and `.asc`; content validation still decides support.
2. **Suggest file settings** proposes encoding, separator, decimal mark, header/footer
   and two-column layout for XYDATA or one unambiguous ordinary numeric block.
   Review the extent and mapping, then apply. Axis unit and signal type stay blank.
   Multiple blocks, integer-only ambiguous locale (including comma-separated integers), numeric-looking excluded rows and
   unsupported formats require manual settings. Numeric-looking boundary rows are refused with their physical line, including rows
   that change separator or add quotes. Adjacent lines with multiple numeric fragments
   are also refused conservatively; ambiguous metadata can require manual settings.
   Labelled `##...=` records are not suggested as plain tables because scale factors
   may apply. Ordinary `##` comments without a labelled record remain allowed.
   A numeric footer is never silently dropped. Suggestions do not import data, assign units or write to the library.
3. Choose axis unit and signal type, then **Confirm units & preview**. Raw file order,
   physical lines and SHA-256 remain visible. Explicit multi-column mapping remains
   available. Wavelength files can be previewed; no conversion is performed.
4. For cm⁻¹ data, enter target anchor and band wavenumbers in either order. The CL-43
   helper selects existing measured points, reports actual wavenumbers and physical
   lines, and sends file-order indices to the unchanged backend. Nearest distances use
   exact decimal comparisons of the preview numbers; midpoint ties select inward.
   A request outside the measured axis is refused unless within half an end step,
   which is explicitly labelled. Anchors need two distinct points; bands need at least
   three. Backend bracketing/unique-feature/refusal rules still apply.
5. Enter relative tie tolerance explicitly and analyze. For absorbance, reference
   anchors/band use the same cm⁻¹ controls. Changing a bound clears the affected result;
   changing source/import settings clears the preview and selections. Downloaded exact
   JSON still records the original row indices and source evidence.

**UTF-16:** choose `UTF-16 (BOM required)`, or review its BOM-derived suggestion.
Both byte orders are decoded strictly. No BOM, malformed code units, unpaired
surrogates, NUL or UTF-32 are refused. FTIR's old UTF-8 BOM rule is retained: a
UTF-8 BOM requires `utf-8-sig`. Only the new UTF-16 branch uses the shared decoder.
Original bytes, BOM and line endings are never replaced with decoded text.

**Sessions:** the existing `vitrifit-ftir-session-v1` structure, token domain and old
settings remain unchanged. The encoding whitelist now permits `utf-16`. Original
bytes and settings are reparsed and verified before replacing pins. As before,
sessions reopen spectra for fresh analysis; they do not restore analysis results
or selections. This is not a database/schema migration or library attachment.

**Acceptance:** CL-43's 327 shared golden cases plus JS-specific refusals run in
`npm run test:ftir`; CL-44's fixture/probe cases remain in pytest, with UTF-16 cases
explicitly promoted to supported. `test_v2_ftir_studio_import.py` covers strict
encoding, exact results, raw binding, ordinary suggestions and ambiguous refusals.
Real browser gates exercise cm⁻¹ controls on both axis orders, midpoint mapping,
UTF-16 explicit units, reference ratios, exact JSON, unchanged v1 session reopening
and stale-state clearing. The portable/installed API smoke checks BOM-marked UTF-16
suggestion, raw SHA/physical lines, exact band result and wrong-encoding refusal.

## Earlier integration history

### CX-29

This initial integration uses exact CL-15 and CL-17B scientific cores from
Claude commit 33cd95eb8bc680676c1d84c5701e2b5b2991f785. The parser and numerical
core are unchanged. Unlike the DMA/DSC workspace, this is stateless: no record
is saved in the specimen library, no schema change or new backup format.

1. Open FTIR and choose a two-column text file. Declare encoding, separator,
   decimal mark, number of header rows, axis unit and signal type; no guessing.
2. Load the preview. The original file order, physical lines and upload
   SHA-256 are reported. Plots have a reversed wavenumber display axis;
   original row indices are unchanged. No conversion, smoothing or clipping.
3. In the initial CX-29 UI, users selected two enclosing anchor rows and a band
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

## CX-37: explicit instrument text layout

For an export with additional columns or a metadata footer, enable Explicit
file layout and declare the exact physical data-row column count (2–64),
one-based distinct axis and signal columns, and number of footer rows (0–1000).
Footer rows are counted backwards from the last nonblank physical line,
after the existing trailing-blank rule. Header and footer lines are never
interpreted; selected numeric cells retain existing decimal validation,
while unmapped cells are not analyzed. Every retained row must match the
declared width, and interior blank rows and quoted fields are refused.
No automatic footer, column, locale or unit inference is performed.
The entire original file, including ignored columns and footer, remains
in the raw SHA. Layout settings are bound to the source token and validated
when restoring sessions. Legacy six-key settings and tokens remain unchanged
when layout is off. Explicit identity mapping intentionally has a distinct
token. The user must verify that the declared header/footer counts and
column mapping correspond to their experiment.

Synthetic API acceptance: `PYTHONPATH=. python tests/test_v2_ftir_explicit_layout.py`
(or `pytest tests/test_v2_ftir_explicit_layout.py`); `npm run test:ftir`
includes mapped session roundtrip and invalid mapping refusals. Quotes,
arbitrary whitespace separation, and automatic trailing delimiter handling
remain out of scope in this increment.

## CX-42: raw-axis metadata diagnostics

When the header contains XYDATA, explicit FIRSTX/LASTX are compared against
the first/last observed raw axis (tolerance max(1e-6 raw axis units, 1 ppm
of the declared value)); signed DELTAX is compared against each observed
step (tolerance max(1e-6 raw axis units, 0.1% of the declared step)).
CX-45 adds half the last printed decimal quantum of each participating
coordinate and metadata value to these tolerances, assuming nearest rounding.
Coarsely printed values can make discrepancies ambiguous. XFACTOR and other
metadata scaling are not applied; the comparison is against the raw axis.
Metadata use the declared decimal mark. Repeated, invalid or unavailable
LASTX fields cannot establish the endpoint. The suggested layout displays
both observed endpoints and warns about discrepancies; these are
diagnostics, not conformity criteria. No rows are excluded, re-scaled or
assigned physical units from metadata. Numeric footer lines that agree
with metadata may still go undetected: the user must inspect the source.

## CX-43: publication comparison

Pin up to eight spectra with identical declared axis/signal units. Edit each
figure label and reorder the list with the arrows (the first row is unshifted).
Choose Unshifted overlay or Vertical offset; in offset mode the entered step
is added in signal units, with offset = zero-based trace index × step. Signed
steps are permitted. The y-axis and hover identify the offset explicitly.
Invalid or overflowing offsets block figure generation. Source arrays,
raw SHA-256, source tokens, and band/ratio calculations are unchanged.

Figure points CSV distinguishes unshifted signal, vertical offset and shifted
signal for each original physical line; figure provenance JSON records labels,
order, colors, offsets, settings and source digests. Both original unshifted
exports remain available. The plot camera exports SVG. Session v1 saves labels
and order with the original bytes; it does not persist the display offset
or band calculations. Reopening resets the view to unshifted. The default
0.2-unit step is a display convenience, not a scientific normalization.

CX-45: offset table values are rounded to eight significant digits for readability;
figure exports retain full floating-point precision, including signed zero in CSV.
Labels replace angle brackets, ampersands and control characters with underscores.

CX-46 distinguishes an endpoint mismatch outside the full rounding allowance
from an endpoint difference absorbed by printed precision alone. The latter
is reported as ambiguous, including when DELTAX is absent. Neither diagnostic
drops or modifies points.
