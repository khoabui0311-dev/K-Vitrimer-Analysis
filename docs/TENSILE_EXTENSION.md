# Tensile Studio extension: cyclic tests, methods, corrections, comparison

Status: **experimental**, for independent review. It builds on the accepted 2.0 Tensile Studio (#45 at
`4338d906aeef3bde4b0a269a039f1cb22b4c2870`) without changing its engine (`vitrifit_dma/tensile.py`), recipes,
results table or `.vdma` fields. Everything new is additive and opt-in.

## What it adds

| Area | What the user does | What the app reports |
| --- | --- | --- |
| Cyclic tests | Imports ordered rows (time optional) with measured geometry; enters or confirms start/peak/end rows per cycle. *Propose* only fills a suggestion and changes nothing. | Loading, unloading and net work per cycle (signed trapezoid ∮σ dε in record order, J/m³ = Pa; positive = dissipated), residual strain at a declared reference stress, peak stress/strain, retention and softening vs cycle 1, stress at a user-matched strain, open/closed/incomplete status with Δε/Δσ, rests (holds), drift, and sampling notes. |
| Methods | Selects secant (two strains, from origin or chord), tangent (OLS over ε ± half width), offset yield (user offset, E window of the Tensile tab), observed yield (first maximum followed by a declared drop). | Each value with its rows and definition id, or *unavailable* with the reason. The fit lines and selected points are drawn on the curve. Peak strength and break stay the accepted quantities. |
| Corrections | Declares any of: machine compliance C (crosshead displacement only), zero strain, zero stress, toe compensation. | A corrected curve beside the raw one, before/after values, the formula of each step and its parameters, and a full corrected result table. Raw rows are never edited or removed. |
| Comparison | Chooses a strain window, basis (raw/corrected), specimens (via *included*) and opt-in averaging; for cycles, a cycle number and a matched peak strain ± tolerance. | Per-specimen values, group mean ± SD with the n actually used, and every excluded specimen with its reason (insufficient coverage, user exclusion, unmatched condition, no corrections declared). CSV export with source hashes, geometry, basis, corrections and rows. |
| Batch recipe | Takes the E window and/or methods/corrections of one specimen, selects targets, previews. | Nothing changes until *Apply*; apply is refused if any target or the recipe changed after the preview. Break points stay per specimen; each specimen can still be adjusted afterwards. |
| Figure Studio | *Send to Figure Studio* on the monotonic or cyclic plot. | The curves exactly as displayed (to the selected break, no extension) through the existing `workbook` snapshot contract (`vitrifit2/snapshot_panel.prepare_snapshot`). Refused if the results changed since they were displayed. |

## Numerical source

All new numerical functions come from the Library tool **MECH-TENSILE-01**
(`toolbox/kpa_tensile_mech.py`, repository `khoabui0311-dev/Library`, branch `claude/mech-tensile-01`). It is
vendored here unmodified and pinned by commit and git blob in `vitrifit_dma/vendor/mechanics_pins.json`
(`tests/test_tensile_extension.py::test_library_tool_is_pinned_unmodified`). References, closed-form tests and
provenance are in the Library component README.

## Definitions and order

* Corrections run on the **engineering** curve, at most once each, in this fixed order:
  1. compliance: δ_s = δ − C·F, with F = σ·w·t (ε' = ε − C·σ·w·t / L0);
  2. zero strain ε' = ε − ε0;
  3. zero stress σ' = σ − σ0;
  4. toe: ε' = ε − ε_toe, with E and b fitted by the user's E window on the curve after steps 1–3.
  True strain/stress are then recomputed from the corrected engineering values (ln(1+ε), σ(1+ε)).
* True stress is a **constant-volume estimate**; no necking correction is applied or claimed.
* Net cycle work equals the enclosed loop area only when the closing chord does no work (Δε = 0, or the start and
  end stresses are both 0). This is reported per cycle.

## Refused or unavailable (on purpose)

* Compliance on extensometer strain or on a strain column; compliance declared as already applied; negative or
  non-finite references; unknown units (accepted: Pa/kPa/MPa, mm/mm and %, mm/N, µm/N, mm/kN). Conversions are
  explicit and listed in the history.
* Toe compensation under true measures, without an E window, or when the fit is not positive.
* Offset yield without an E window, when the offset line does not cross, or when it crosses more than once and
  the user has not chosen a crossing. Observed yield without a declared drop.
* Cycles not confirmed by the user, a cycle without an end (reported *incomplete*, no work), a residual strain whose
  reference stress is not reached in the unloading branch (no extrapolation), a matched strain outside a branch.
* Comparison over a window a specimen does not fully cover; a corrected-basis comparison for specimens without
  corrections.
* No smoothing, filtering, resampling, invented closure or extrapolation anywhere.

This extension does **not** claim conformity with ISO 527, ASTM D638, ASTM D412, ISO 37 or any other standard.
These specify specimen preparation, speeds and particular strain ranges that the app does not check.

## Projects

New per-specimen fields `mechanics` (tensile samples) and `tensile.cyclic` are added to `.vdma`. Projects saved by
the accepted 2.0 baseline open with identical data hashes and identical results; missing fields take the defaults
(no methods, no corrections, no cyclic specimens). See `tests/fixtures/tensile_v45_*`, created with commit
`4338d906` in a separate checkout.

## Shared wiring (for a later integration)

These are the only edits outside new files, each marked in the code:

* `vitrifit_dma/server.py`: one dispatch call at the start of `_tensile` (new routes live in `tensile_routes.py`).
* `vitrifit_dma/tensile_workspace.py`: `mechanics` per sample, `cyclic` set, project/state fields.
* `vitrifit_dma/static/app.js`, `index.html`, `app.css`: the *Tensile methods* tab, cyclic import path, styles.
* `vitrifit2/web/src/App.tsx`: three lines connecting `studioTransfer.ts` (iframe → existing `sendPlot`).

No change to the DMA engine, Figure Studio rendering, `snapshot_panel.py` or `figureTransfer.tsx`.

## Checks

```bash
python -m pytest -q tests/test_tensile_extension.py tests/test_tensile.py tests/test_mechanical_studio_integration.py
```

```bash
cd vitrifit2/web && npm ci && npm run build
```

```bash
CHROMIUM_EXECUTABLE=/path/to/chrome python -m validation.tensile_extension_browser
```
