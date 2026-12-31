# VitriFit 3.0

Open data, analyse, save the analysis, export a figure. There is no library and there are no projects or samples: one
analysis is one file that the researcher keeps where they like. Several materials can lie in one analysis as series.

The start screen asks for the method first. The methods in this version have a card there, and the screen names those
that are still in 2.1. [METHODS.md](METHODS.md) tells how to add one.

## Start

| | |
|---|---|
| Windows, nothing to install first | the setup file that the workflow "VitriFit 3 Windows" makes from `desktop_v3/` |
| Windows, from the source | double-click `run_v3.bat` (needs Python and Node.js) |
| Elsewhere | `cd vitrifit2/web && npm ci && npm run build:v3`, then `python run_v3.py` |

The app opens at <http://127.0.0.1:8030> and answers only this computer. Use Chrome or Edge to save back to the same
file; other browsers download a copy at each save.

## Where the numbers come from

`vitrifit3/` calls the calculations of 2.1. For stress relaxation `numeric_relaxation.preview` fits, `comparison.compare_records`
calculates Ea and VFT, and `figure_composer.render_composition` draws. The blocking force in LCE actuation is new in 3.0.

**Not checked independently yet:** the blocking force, the reading of TA `.tri` files, and the analysis file format. The DMA hold
and tensile methods of the 2.1 preview were reviewed with synthetic data only. See the [release notes](RELEASE_NOTES_3.0.md).

`tests/test_v3_analysis.py` compares the results with 2.1 and with the equations that generated the example files.

The points below are about stress relaxation.

- Columns, units and temperatures are proposals until the researcher confirms them. What a file does not state stays empty.
- A RheoCompass export with all results below each other is split into its relaxation intervals. The instrument clock runs on from one
  interval to the next, so t₀ is suggested at the end of the interval before the loading.
- The researcher chooses t₀ for each curve or a whole series: start of loading, first point, zero of the file, a number, or a point on the plot.
  Points before t₀ are not used.
- Removed points and the fit window are saved beside the source file, which keeps every point.
- A curve opened in the Fit step stands alone on the plot, so clicks and boxes reach no other curve. With no curve open, a box works on
  every curve on the plot, and the buttons say how many.
- Whether a curve is on the plot and whether its relaxation time goes into the kinetics are two choices. A curve left out of the kinetics
  is named beside the result, shown as a cross on the plot and listed under the figure.
- A result stays *current* while its inputs and settings are the ones it was calculated from. Otherwise it is marked stale and
  enters no kinetics, figure or CSV.
- The Kinetics step also gives the master curve (shifts are ratios of the fitted times) and the relaxation spectrum of 2.1
  (`advanced_relaxation`). Both use the points inside the fit windows and are marked stale with their fits.
- One model and one plateau setting apply to all curves of an analysis.

## The analysis file (`.vitrifit`, a working name)

UTF-8 JSON, `"format": "vitrifit-analysis"`, `"schema": 1`.

| Part | Content |
|---|---|
| `kind` | the method, such as `stress_relaxation`. Each has its own `analysis` part |
| `sources` | every source file byte for byte (Base64), by its SHA-256 |
| `analysis` | curves (file rows, columns, units, temperature, window, excluded rows), method, fits, kinetics, master curve, spectra |
| `figure` | the figure settings the researcher changed |
| `digest` | SHA-256 of all other parts |

Opening checks the digest, every source, and that each fit and regression belongs to its data. It makes no fit
again and replaces no saved value. A result that is plain arithmetic, such as a cycle strain or a blocking force, is worked out again
and compared, and a difference refuses the file. It says so when another version of the fit engine made the results. A newer schema, an unknown kind or a damaged file is refused. The digests
find damage and careless edits; they are no signature.

Independent qualification of this file format is pending.
