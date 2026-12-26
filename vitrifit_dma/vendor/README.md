# Vendored Library tools

Unmodified single-file copies from the KPA Library toolbox
(`github.com/khoabui0311-dev/Library`, `toolbox/`, commit `35f4fb289c465569432caa860de152a3ffbf57c1`).

| File | Library ID | Used for |
|---|---|---|
| `kpa_table_import.py` | WB-IMPORT-01 | CSV/XLSX import with explicit mapping, row IDs, source SHA-256 |
| `kpa_ols.py` | ANA-OLS-01 | Tangent lines for the E′ onset; tensile Young's modulus |
| `kpa_peak_area.py` | ANA-PEAK-AREA-01 | tan δ peak height and FWHM |
| `kpa_pub_figure.py` | PUB-FIGURE-01 (experimental) | Exact-size publication figures |
| `kpa_journal_preflight.py` | PUB-PREFLIGHT-01 (experimental) | ACS artwork checks |
| `kpa_tensile_mech.py` | MECH-TENSILE-01 (experimental; Library PR #69 at `256244236aae17645baef3b618c29299989c0cc4`, pinned in `mechanics_pins.json`) | Cyclic tensile loops, secant/tangent modulus, offset/observed yield, explicit corrections |
| `kpa_sciplot.py` | SCIPLOT-01 (MIT, SciPlotStudio by Lê Hoài Phong; license in header) | Material mean ± SD bar charts (tensile T4) |

Do not edit these files. A fix goes into the Library first; then copy the regenerated file again
and update the commit above.

Browser module (served by the app, same rules):

| File | Library ID | Used for |
|---|---|---|
| `../static/vendor/kpa_plot_geometry.mjs` | GI-GEOMETRY-01 (experimental, MIT notice inside) | Pixel ↔ data mapping on linear/log axes in the interactive graph |
| `../static/vendor/kpa_curve_picking.mjs` | GI-PICK-01 (experimental, Zlib notice inside) | Picking the measured break point on the tensile curve |

Protocol workflows (isothermal hold, cycles, multifrequency) pin a separate copy, recorded in
`protocol_pins.json` because it comes from a Library draft PR, not from the commit above:

| File | Library ID | Used for |
|---|---|---|
| `kpa_dma_protocols.py` | DMA-PROTO-01 (experimental, Library PR #69 at `256244236aae17645baef3b618c29299989c0cc4`) | Gap-aware value lookup, isothermal-hold metrics, frequency Arrhenius line |
