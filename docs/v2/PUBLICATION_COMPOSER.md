# Multi-panel Studio (development)

Use **Multi-panel Studio** to assemble 1–6 panels in 1–3 columns.
This is additive; the existing Figure Studio, publication presets and
Streamlit publication tab are not replaced.

- Fit-based panels: retained relaxation observations (absolute MPa or
  first-retained-reference normalization) and Arrhenius/VFT kinetics.
  The existing kinetic renderer and eligibility/replicate policy are reused.
  Optional temperature windows are independent per sample and panel.
- Advanced session panels: TTS candidate, shift factors, discrete relaxation
  spectrum and spectrum reconstruction. These plot exact persisted results;
  no interpolation across excluded raw rows or new optimization is performed.
  Source measurement revisions are pinned. TTS labels include the reference
  temperature. Spectra show nonnegative discrete weights in MPa and mark
  out-of-window bins with crosses. There is no claim of a continuous density.
- Multi-sample overlays: use one fit per measured curve. Overlay TTS sessions
  only with the same reference temperature, model/tau definition, plateau
  policy and normalization. Discrete spectra on a shared panel require the
  same measured temperature, identical grid, alpha and tail policy.
  Reconstruction overlays require the same measured temperature. If these
  conditions do not hold, place sessions in separate panels.
- Reorder, add/remove panels, choose time axis (automatic preserves zero time),
  choose legend position or hide it. Labels (a)–(f) are automatic. Source
  labels distinguish independent curves/duplicate display names; exact
  source identities are included in provenance.
- Journal-sized 85×75 mm and 170×140 mm presets or custom dimensions (1–40
  cm). The selected layout must allow at least 50×45 mm per panel. Apply
  compatible values from existing v1 style presets as a *copy*, not a
  mutation. Only the displayed common typography/marker/line/color settings
  are imported; legacy per-figure settings are not automatically mapped.
  Previews are RGB PNG. Export shares the existing Matplotlib serializer:
  TIFF/JPEG/PNG at 300/600/1200 DPI, RGB PDF/SVG vector output, CMYK TIFF/JPEG
  and rasterized PDF. Existing 40-megapixel raster cap remains; default
  double-column 1200 DPI exceeds this cap.
- The layout engine checks axes and legend bounds before saving or exporting.
  Overly crowded figures are rejected; change layout, size, legend or font.
  Best-position legends are heuristic; inspect the preview before submitting.
  Typeface availability depends on the exporting machine.
- Maximum 100,000 plotted observations per design; no silent downsampling.
  Raw data and spectra are drawn with markers, not lines across missing rows.

The saved composition contains a frozen design, exact run/session IDs,
source provenance, per-panel kinetic eligibility and advanced limitations.
SQLite foreign keys link the referenced runs and advanced sessions, and
history is separate from the active processing masks. Reopening allows
editing a **new** design; exports still use the saved one. A stale source
warning indicates trims have changed, not that the saved figure was updated.
Backups preserve these records. Rendering in the same environment reproduces
the saved composition; bytes and kinetics recomputed from pinned observations
are not guaranteed identical across new library versions.

API:
- GET /api/figure-compositions (metadata)
- POST /api/figure-compositions/preview (RGB PNG; not saved)
- POST /api/figure-compositions (validate render; save design + provenance)
- GET /api/figure-compositions/{id} (saved design/manifest/staleness)
- GET /api/figure-compositions/{id}/export?fmt=tiff&dpi=600
  (inline PNG preview uses `inline=true&fmt=png`)

The new composer allows cross-sample publication workflow without changing
scientific kernels or existing v1/v2 single-figure exports. Direct graphical
placement, shared legends, arbitrary spans, DMA/DSC/tensile panels and fully
equivalent v1 custom controls are future work.
