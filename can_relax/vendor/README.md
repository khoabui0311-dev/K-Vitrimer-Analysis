# Stress relaxation Library candidate

The relaxation corrections stacked on [Library draft #58](https://github.com/khoabui0311-dev/Library/pull/58), at `acad2bb68a8dce68e3ddb27050d89b895b01a0ff`, supply the five experimental REL tools. [pins.json](pins.json) records the exact generated Git blobs and the identical existing shared files from [the DMA vendor directory](../../vitrifit_dma/vendor/README.md). Each file comes from `toolbox/` with the same basename. Keep the header and Academic and Research License. Regenerate upstream and copy verbatim when updating. No qualification or release is implied.

Tool | Consumer and boundary
---|---
REL-FIT-01 | can_relax.core adapters preserve public names, legacy pandas duplicate grouping, automatic trim and independent solver bindings. vitrifit2.science passes explicitly retained seconds, MPa and °C from project and Workbook to analyze_selected. It attaches the same fit evidence, config and immutable revision. The measured 1/e interval stays separate from intrinsic component tau.
REL-CROSS-01 | Quick, project, material and figure diagnostics pass the original row identities before fit sampling. Compressed workbook imports recover zero-based positions from immutable one-based source_rows before applying the revision mask. observed_crossings verifies the saved model and revision before passing retained indices and the plateau ratio to the bounded root solver. Observations require an adjacent original-row bracket.
REL-KIN-01 | kinetic_inputs, kinetics, arrhenius_policy and observed_kinetics use the shared eligibility and regression paths. Exact equal-temperature log means, historical all-observation policy, observed windows and VFT remain distinct. Other legacy kinetics methods stay local.
REL-TTS-01 | core.tts and advanced_relaxation use fit-derived shifts and gap-aware overlap. The app checks compatible samples, references, plateaus, masks and parameter evidence.
REL-SPECTRUM-01 | spectrum_solver supplies the one-thread context for v2 fixed-alpha augmented NNLS. The separate legacy sklearn Ridge and L-curve option remains confined to v1.
WB-IMPORT-01 | numeric_dataset reads rectangular text fields. Its compatibility reader still handles irregular input. numeric_relaxation projects declared columns and one-based row masks into a transient numeric snapshot. Original bytes, text, units and revision hashes stay with VitriFit.
ANA-OLS-01 | fit_xy handles nonconstant means with three or more temperatures via the original SciPy linregress path. Two-point, constant, legacy and observed-interval conventions stay with REL-KIN-01. KPA-NUMERIC-01 conductivity Arrhenius uses a different sign, R and fit contract.
GI-GEOMETRY-01, GI-PICK-01 | relaxationPick.ts projects and clips measured vertices on live Plotly axes. Only source rows are selectable. Workbook picks propose boundaries and project picks use the existing two-click workflow.
PUB-FIGURE-01, PUB-PREFLIGHT-01 | Figure Studio uses physical sizing and advisory ACS AMI live-artwork checks for relaxation compositions. The example profile uses single column through 85 mm and double above. No export certification. The existing renderer retains mixed panels, frozen snapshots, CMYK and exact raster sizing. The standalone overlay exporter lacks these bindings.

The project import queue accepts an explicit source time unit per file. A declaration must agree with the header and inline units. Selecting hours enables hour parsing for that file. File-only import keeps the legacy validation and assumption acknowledgement. No schema or alpha allowlist changes.

Time-axis selectors convert seconds to s, min or h for plotting. Drag and selection events convert back to seconds, preserving exact measured endpoints. Fit tables, masks, revisions, kinetic inputs and exported source coordinates stay in canonical units. Figure snapshots keep canonical trace units separate from display units.

Interactive kinetic saves use the server's preview with matching inputs. The 16 most recent captured previews are held in memory. An expired or changed preview requires Calculate again. Saved reports are independent of this cache. Quick series replace temporary observation identities with verified persisted runs while keeping the fitted line. A new calculation from selected revisions remains available in Figure Studio. To reuse a saved regression, select it under Regression source. Both publication editors freeze the report with each saved figure.

Historical selections without numerical reports remain readable. Choose Compare and save a result before exporting a regression or forecasting. Historical kinetic figures without a report require a new explicit figure save for publication. Existing projects are never rewritten.

Targeted contracts cover vendor identity, original-row masks, Quick and project persistence, frozen Arrhenius and VFT publication, and display-only time units. Full parity, browser workflows, independent review and Windows packaging await final qualification.

## Corrections after the independent review

- Dual KWW uses 13 grid starts and about 15 scan starts, which find weak modes. More starts do not guarantee the best fit. New fits record the policy `retained-mask-conditional-multistart-scan-v3`. Fits saved under earlier policies keep their numbers and stay readable.
- The researcher chooses the model, mode, plateau and fits. The software never switches a model or mode, and failed or flagged fits stay visible.
- Dual KWW times are unqualified. Every new Dual KWW fit is coded `modes_unresolved`, even when it passes the provisional screens (`not_established`), because noise can move the best fit to wrong times. Fits saved without the code, including v2-policy fits, are `legacy_mode_resolution_unverified`. Two-Maxwell and single-mode fits are not affected.
- Unqualified times are left out of kinetics and TTS by default. The researcher can tick them. The choice is saved as `exploratory_run_ids`, and the result is labelled `unqualified` on screen, in the saved report, in CSV files and on exported figures. `not_flagged` means no recorded reason, not validated. Times outside the measured window stay excluded.
- Regressions saved before the label existed keep their numbers and selection. They are labelled when read and never rewritten. This includes saved figures: a figure without a recorded choice keeps its saved regression, while an empty choice leaves unqualified times out. Selections saved without a regression leave unqualified times out.
- The v1 desktop follows the same rule for kinetics, TTS, reports, figures and imported `fit_parameters.csv` files. A project saved without a recorded choice reopens without the unresolved fits.
- Material Matrix has no such choice. It shows the fitted time as `kinetic_excluded` and leaves it out of the Arrhenius fit.
- Standard errors include noise in the reference point, assuming independent errors of equal variance. They are too small if noise grows with modulus. Historical errors are kept and labelled as unreliable.
- TTS, spectrum and comparison point exports use original rows and state what an index means in `row_identity`. Sessions saved earlier are unchanged and read `not_recorded`.

Not available yet, as a separate task: holding a fit parameter other than the plateau at a set value, and entering initial guesses or bounds. The fits use the documented starts and bounds.

These corrections await independent review.
