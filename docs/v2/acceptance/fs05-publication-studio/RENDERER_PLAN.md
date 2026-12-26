# One figure renderer: migration plan (P2-15)

Proposal only. Nothing here is implemented, and each step needs its own approval.

## Today

| Path | Draws | Used by |
|---|---|---|
| `vitrifit2/figure_composer.py` | Transferred plots and panels calculated from saved fits | Figure Studio |
| `vitrifit_dma/figures.py` | Eight templates | DMA & Tensile Studio |
| `vitrifit2/publication_export.py` | Five figure kinds from saved fits | Quick publication export |
| `can_relax/gui` | Version 1 publication tabs | Streamlit app |

Plotly draws the interactive plots on screen. They are views, not exports, and stay.

## Tested reuse

`python -m validation.fs05_renderer_reuse` draws the same synthetic data in both paths and compares the finished figures.

| Path | Curves and points found in the composer | Largest relative difference | Bars, SD | Same axis limits |
|---|---|---|---|---|
| DMA F1, F2, F3 | 2 of 2, 8 of 8, 3 of 3 | 2 × 10⁻¹⁶ | – | No |
| DMA F4 | 8 of 8 | 0 | equal | Yes |
| Tensile T1, T3 | 12 of 12, 4 of 4 | 2 × 10⁻¹⁶ | – | Yes |
| Tensile T2, T4 | 24 of 24, 6 of 6 | 0 | equal | No |
| Quick export, kinetics | 4 of 4 | 0 | – | Yes |
| Quick export, relaxation | **3 of 6** | 0 | – | No |

So the values can move without change. The gaps are:
- **Relaxation:** all three curves agree. The composer lacks the marker where each curve crosses 1/e. The quick export can also show fit lines, which this comparison leaves off.
- **Limits:** automatic limits differ in five templates and in the relaxation panel.
- **Tα:** the composer draws it as a data marker, the DMA Studio as an annotation.
- **Not compared:** fixed temperature, Eyring and van ’t Hoff figures. The composer has no such panels. Fonts, sizes, legends and CMYK were not compared either.

## Steps

Each step is one pull request, and the old path stays until the next one is accepted.

1. **Fix the reference.** Store numbers, limits, page size and pictures of every old path for synthetic data. Extend the comparison to the three remaining kinds. No app change.
2. **DMA & Tensile Studio.** Export through its existing transfer to the composer. Pass its limits explicitly. Offer both for one version. Lowest risk, because all eight templates already transfer.
3. **Quick export, kinetics.** Replace by a one-panel composition.
4. **Quick export, relaxation.** First add the 1/e markers and fit lines to the composer as options that are off by default. Then replace.
5. **Fixed temperature, Eyring, van ’t Hoff.** Add panels, then replace.
6. **Remove unused drawing code** after one release without a reported difference.

The Streamlit app stays as it is. It is the accepted version 1, and changing it gives researchers nothing new.

## Accepted only if

- Coordinates, group means and SD are equal within 10⁻¹², and n is equal.
- Limits are equal, or the difference is listed and approved.
- Page size is within 0.01 mm in SVG and PDF, and within one pixel in PNG and TIFF.
- Saved figures and old exports are identical to before.
- Preview time does not grow by more than 10 %.

**Way back.** Each step switches one call. Reverting its pull request restores the old path, because no stored data changes.
