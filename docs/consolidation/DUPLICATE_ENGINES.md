# Duplicate scientific engines

Scope: the baseline `consolidation/m2-r` (`7b1631b`), the Claude branch `claude/awesome-hypatia-ultkzm`
(`vitrifit_dma`, option (a)), and `feature/th-02-tga-ftir`. Every finding below cites a file and was read from
those commits. No engine was modified.

"Duplicate" here means two implementations that produce the same kind of scientific result. Some duplicates
share a definition ID, others do not. Shared code (one implementation called from two places) is not a duplicate.

## Summary

| # | Area | Implementations | Risk | Recommendation |
|---|---|---|---|---|
| D1 | DMA temperature ramp | `vitrifit2/thermal_analysis.py` (`analyze_dma_ramp`, `analyze_dma_window`) and `vitrifit_dma/engine.py` | **High**: two implementations publish the same definition IDs | Parity test, then rename or retire one ID set |
| D2 | Rubber-elasticity network density | `vitrifit2/network_density.py` and `vitrifit_dma` `rubber_elasticity_affine_v1` | Medium: different estimators, similar labels | Keep both under distinct IDs; label the estimator |
| D3 | Tensile | `vitrifit2/tensile_analysis.py` + `tensile_workflow.py` and `vitrifit_dma/tensile.py` | Medium: different rules (default E window, break point) | Option (a) now; choose one engine later |
| D4 | Relaxation spectrum | `can_relax/core/spectrum.py` (v1 GUI) and `vitrifit2/spectrum_solver.py` (`scipy_nnls_augmented_v1`) | Medium: same convention, different optimiser | Keep v2 solver; v1 path retires with the Streamlit app |
| D5 | Maxwell-equivalent Tv | `can_relax/core/extrapolation.maxwell_equivalent_tv` (v1 tabs) and `vitrifit2/maxwell_equivalent_threshold.py` (CL-22, used by `tv_workspace.py`) | Medium: two formulas for one quantity | Parity test; one core |
| D6 | TGA onset/DTG | `tga_onset_core.py` + `tga_maxdtg_onset.py` (baseline) and TH-02 `numeric_tga.py`, which edits `tga_maxdtg_onset._dtg_minimum` | Medium: refactor of a validated core | Validate TH-02 against CL-14/18/21 tests and the oracles |
| D7 | FTIR band | `ftir_band_analysis.py`, `ftir_band_ratio.py`, `linear_peak.py` (baseline) and TH-02 `numeric_ftir.py` | Low: TH-02 imports the baseline cores | Keep; check the wrapper only |
| D8 | Data import | `can_relax/io/parser.py` (wrapped by `vitrifit2/import_adapter.py`), `numeric_dataset.py` (workbook), `thermal_import_probe.py`, `ftir_import_probe.py`, `tensile_workflow.py`, `vitrifit_dma/dataio.py` (Library WB-IMPORT-01) | Medium: many parsers, different locale and unit rules | Workbook import (WB-01/02) as the single entry point long term |
| D9 | Publication figures | `can_relax` Publication tab, `vitrifit2/publication_export.py`, `figure_composer.py`, `snapshot_panel.py`, `kinetic_plot_export.py`, `thermodynamic_figures.py`, `material_publication.py`, `vitrifit_dma/figures.py` (PUB-FIGURE-01) | Low–medium: different style rules and sizes | Figure Composer (FS-01) as the single publication path long term |

**Not duplicates:**
- **Relaxation fitting and kinetics.** `vitrifit2/science.py`, `comparison.py`, `arrhenius_policy.py`, `advanced_relaxation.py`, `fit_reliability.py` and `model_comparison.py` import the `can_relax.core` analyzer, models, kinetics and TTS engines. This is one engine with two front-ends; keep it.
- **Observed-interval kinetics.** `vitrifit2/observed_kinetics.py` is a separate, differently named method, not a second fit.

## Details

### D1 DMA temperature ramp (high)

Both implementations publish the same IDs:
- `turning_point_hysteresis_v1`: `vitrifit2/thermal_analysis.py:95` and `vitrifit_dma/engine.py:40`.
- `storage_modulus_tangent_intersection_v1`: `thermal_analysis.py:97` and `engine.py:47, 373`.

`vitrifit_dma` was written to match TH-01. It has no shared regression test with `thermal_analysis.py`, so
equal IDs are not yet evidence of equal numbers.

`vitrifit2` has two DMA paths of its own:
- `analyze_dma_ramp`: whole-trace tan δ peak, called from `thermal_workflow.py:46`.
- `analyze_dma_window`: TH-01 windows, called from `thermal_workflow.py:397` and `numeric_thermal.py:202`.

`vitrifit_dma` adds results the baseline does not have:
- E″ peak.
- tan δ peak FWHM.
- E′ at a chosen T, and window mean.
- Replicate mean ± SD.
- Figures F1–F4.

Plan:
1. Run both engines on the CL-03 golden fixtures (`claude/cl-03-thermal-compare-golden-fixtures`) and on the
   `vitrifit_dma` synthetic ramps. Compare segments, tan δ peak and onset with a stated tolerance.
2. If they match, keep one implementation of each shared ID. Preferred: the baseline `thermal_analysis.py`,
   with `vitrifit_dma` calling it. That is an engine change and needs owner approval.
3. If they differ, the module that differs must bump its ID (for example `_v2`) before both coexist on `develop`.
4. The extra `vitrifit_dma` results keep their own IDs (`dma_loss_modulus_peak_v1`,
   `dma_tan_delta_peak_shape_v1`, `dma_modulus_at_temperature_v1`, `dma_modulus_window_mean_v1`). Move them into
   the shared engine later as new, separately reviewed definitions.

### D2 Network density

| | Baseline `network_density.py` | `vitrifit_dma` |
|---|---|---|
| Model | Affine rubber elasticity, R = 8.31446261815324, E′ ≈ 3G′ stated as an assumption | `rubber_elasticity_affine_v1`: ν = E′/(3RT) |
| Estimator | Median of pointwise estimates over a confirmed window (`median_of_pointwise_affine_estimates`) | Value at a user T, or from the window mean |

Same physics, different estimator; the IDs already differ. Recommendation: keep both, and show the estimator
name next to the value in tables and figures. Pick one when DMA is unified (D1).

### D3 Tensile

| Rule | Baseline `tensile_analysis.py` | `vitrifit_dma/tensile.py` |
|---|---|---|
| Input | Force/displacement CSV only | Force, length, displacement, stress or strain columns; sources chosen per specimen |
| E window | **Default 0.05–0.5 % strain**; `np.polyfit` | **No default** (owner decision 2026-12-20); OLS via Library ANA-OLS-01; warning when R² < 0.995 |
| Break | Not defined ("last recorded point is not necessarily fracture") | User-picked break point; εb, σb, toughness |
| True strain/stress | ln(1+ε), σ(1+ε) | Same formulas, project-wide choice |
| Materials | None | Materials, representative curve proposal, mean ± SD, T3/T4 figures |

The two engines can give different E for the same file: the default window and the fit routine differ.

Recommendation under option (a):
- Keep both on `develop` and label each result with its engine and definition ID.
- After owner review, adopt one engine for `vitrifit2` storage. The `vitrifit_dma` rules are the candidate because
  they follow the owner decisions. Porting is Codex work after approval.

### D4 Relaxation spectrum

`vitrifit2/spectrum_solver.py` states that it keeps the existing kernel, grid, normalisation and tail
convention and changes only the optimiser (`scipy_nnls_augmented_v1`). The v1 Streamlit GUI still uses
`can_relax/core/spectrum.py`, so v1 and v2 can return different weights for the same data.

Recommendation: keep the v2 solver. While v1 ships, add a parity test with a stated tolerance. Remove the v1
path when the Streamlit app is retired.

### D5 Maxwell-equivalent Tv

- **v1:** `can_relax/core/extrapolation.maxwell_equivalent_tv(slope, intercept, modulus)`, called from three v1 tabs.
- **v2:** `vitrifit2/maxwell_equivalent_threshold.py` (CL-22, owner conventions CL-22B), used by `tv_workspace.py`.
- **Not yet integrated:** `integral_viscosity.py` (CL-19, in the baseline) plus CL-20/23/25/26/28 (Requires
  Validation; canonical source `claude/cl-34-viscosity-stack-check`) add integral-viscosity, VFT and
  confidence-interval variants.

Recommendation:
- Add a parity test between v1 and CL-22 on shared inputs.
- Keep one Maxwell-equivalent core (CL-22).
- Integrate the CL-34 stack only after QA, each variant under its own ID and label (proxy versus integral viscosity).

### D6 TGA (TH-02)

TH-02 changes `vitrifit2/tga_maxdtg_onset.py`: `_dtg_minimum` is split into a new `unique_loss_minimum`
(diff from `7b1631b` to `246185f`). The sign, tie and endpoint policy should be unchanged, but this is a
refactor of a validated core.

Before acceptance:
- Re-run `tests/test_cl14_*`, `test_cl18_*`, `test_cl21_*` and `test_cl27_*`.
- Run the exact-arithmetic oracles from `codex/scientific-acceptance-oracles`.

TH-02 is also the first UI use of `tga_mass_loss_steps.py`, which the baseline marks "not wired in".

### D7 FTIR (TH-02)

TH-02 `numeric_ftir.py` imports `ftir_band_analysis.analyze_band` and `ftir_band_ratio.band_ratio`. That is
reuse, not a new engine. Validate the wrapper's row mapping only.

### D8 Import

Each parser has its own rules for encoding, decimal mark and unit headers:
- `header_units.py` (CL-50 declared units).
- `text_encoding.py`.
- WB-IMPORT-01 (Library) in `vitrifit_dma`.

Recommendation:
- Long term (KPA WP2): the workbook (`numeric_dataset.py`) is the single entry point, with technique adapters.
- Until then, record the parser and its version with every imported dataset; the baseline already does this for relaxation.

### D9 Figures

Several renderers apply journal sizes and styles. `publication_export.py` uses the v1 conventions; Figure
Composer (FS-01) reuses them. `vitrifit_dma/figures.py` uses Library PUB-FIGURE-01 and PUB-PREFLIGHT-01.

Recommendation:
- Under option (a), `vitrifit_dma` keeps its own figures.
- Long term, its templates (F1–F4, T1–T4) become Figure Composer panels fed by frozen data (KPA WP7).

## Order of work for Codex (after plan approval)

1. Parity tests D1 and D5: additive tests only, no engine edit.
2. Decide the IDs for D1: rename or retire, with owner approval.
3. Label estimators and engines in the outputs for D2 and D3.
4. Validate TH-02 (D6, D7) and the CL-34 viscosity stack.
5. Retire the v1-only paths (D4, D5 v1) when the Streamlit app is retired.
