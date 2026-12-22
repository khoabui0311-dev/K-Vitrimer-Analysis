# FS-03: Figure Studio labels, export records and page size

Base: integration candidate #45 @ `04451494ed494c0836507bf152a77ab6e00870a2`, paired with Library #58 @ `44537cde3b648092a3e23b9284930daf204cfcf1`.
All data are simulated. Findings come from the review in issue #39. Independent acceptance is still open.

| Finding | On `0445149` | Now | Evidence |
|---|---|---|---|
| Samples `2`, then `1`, at 120 °C | Legend `120 °C`, `120 °C (2)` | `2 · 120 °C`, `1 · 120 °C` | [1](screenshots/1-numeric-names.png) |
| Two datasets named `Film`, sent together | `Film · 120 °C` twice | Each label carries part of its dataset ID | [2](screenshots/2-same-name.png) |
| Export without a save | No provenance or warnings | Data JSON holds both; each export offers its own record | [3](screenshots/3-record.png) |
| Chosen 170 × 90 mm, reopened, panel added | 170 × 180 mm | 170 × 90 mm | [4](screenshots/4-size.png) |
| Bar chart n and SD | Not stated for the caption | Caption notes beside the preview and as a text file | [5](screenshots/5-caption.png) |

## Behaviour
- **Labels:** a name counts as present only as a whole part of a label. If different datasets share a name, the label adds six characters of the dataset digest, or of the sheet ID when there is no digest. Two results of one dataset are numbered `(curve 2)`. Edited labels and styles stay.
- **Record:** `POST /api/figure-compositions/provenance` compares every curve with the library and stores nothing. Each source is `matches_library`, `not_saved`, `differs` or `not_found`, with a digest of its coordinates. The record of an export also holds the SHA-256 of that file. If a draft cannot be rendered, the record says that its sources were not checked.
- **Size:** a design records `pub_size_mode`. Only `auto` grows with the panels.
- **Caption notes:** n, SD (n − 1) and invalid specimens are read from the drawn values. Figures without group statistics give no notes.

## Verification (Linux, Python 3.13, Chromium)
| Check | Result |
|---|---|
| `validation/fs03_figure_records_browser.py` | Four parts pass. Each fails on `0445149` |
| `fs02` browser check (unsaved edits, overlays, sizes) | Pass |
| Browser checks `fs01`, `th01`, `th03`, `ftir01`, `sr01`, `mechanical_studio` | Pass |
| Review probe for unsaved edits | 20 of 20 pass |
| Four figures saved by `develop`, reopened | Design and PNG identical; size kept when a panel is added |
| 170 × 90 mm exported as SVG, PDF, PNG, TIFF | Within 0.06 mm |
| Composer, T1, T2, T4 and F4 artwork (PNG, TIFF) against `0445149` | Byte-identical |
| Focused Python tests / Node tests | 227 / 50 passed |
| Type check and production build | Pass |

`wb02_workbook_browser.py` stops at `.wb-analysis`, on `0445149` as well. The full CI was not run.

## Limits
- Exported artwork carries no warning. Keep the record with the file.
- Figures saved earlier keep their stored labels, including a misleading `(2)`. Check them by hand.
- The source chart in Stress relaxation still lists equal names twice. Relaxation code was not changed.
- An unsaved sheet is identified by its sheet ID, and by its digest after saving. The same sheet sent before and after saving therefore counts as two datasets.
- Figures saved earlier do not say whether their size was chosen, so they keep it when panels are added.
- A kept size can be too small for another panel. The preview then says so, and export stays off until the figure is enlarged.
- The draft export API still renders coordinates altered by hand. The preview and the record mark them, and saving is refused.
- The file digest needs a local or secure page.

## Reproduce
```bash
python -m pytest -q tests/test_fs03_figure_records.py tests/test_fs03_caption_notes.py
cd vitrifit2/web && npm run build && node --test --experimental-strip-types tests/*.test.mjs src/*.test.mjs && cd ../..
OUT=shots python validation/fs03_figure_records_browser.py
```
The browser script needs free ports 5173 and 8000.
