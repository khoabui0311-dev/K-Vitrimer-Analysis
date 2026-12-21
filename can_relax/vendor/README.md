# Stress relaxation Library candidate

[Library draft #51](https://github.com/khoabui0311-dev/Library/pull/51) at `1b3e4a22252e0de72da6630a7eb1d29a731b0d2c` supplies the five experimental REL tools. [pins.json](pins.json) records the exact generated Git blobs and the identical existing shared files from [the DMA vendor directory](../../vitrifit_dma/vendor/README.md). Each file comes from `toolbox/` with the same basename. Keep the header and Academic and Research License. Regenerate upstream and copy verbatim when updating. No qualification or release is implied.

Tool | Consumer and boundary
---|---
REL-FIT-01 | can_relax.core adapters preserve public names, legacy pandas duplicate grouping, automatic trim and independent solver bindings. vitrifit2.science passes explicitly retained seconds, MPa and °C from project and Workbook to analyze_selected. It attaches the same fit evidence, config and immutable revision. The measured 1/e interval stays separate from intrinsic component tau.
REL-CROSS-01 | observed_crossings verifies the saved model and revision before passing retained indices and the plateau ratio to the bounded root solver. Observations require an adjacent original-row bracket.
REL-KIN-01 | kinetic_inputs, kinetics, arrhenius_policy and observed_kinetics use the shared eligibility and regression paths. Exact equal-temperature log means, historical all-observation policy, observed windows and VFT remain distinct. Other legacy kinetics methods stay local.
REL-TTS-01 | core.tts and advanced_relaxation use fit-derived shifts and gap-aware overlap. The app checks compatible samples, references, plateaus, masks and parameter evidence.
REL-SPECTRUM-01 | spectrum_solver supplies the one-thread context for v2 fixed-alpha augmented NNLS. The separate legacy sklearn Ridge and L-curve option remains confined to v1.
WB-IMPORT-01 | numeric_dataset reads rectangular text fields. Its compatibility reader still handles irregular input. numeric_relaxation projects declared columns and one-based row masks into a transient numeric snapshot. Original bytes, text, units and revision hashes stay with VitriFit.
ANA-OLS-01 | fit_xy handles nonconstant means with three or more temperatures via the original SciPy linregress path. Two-point, constant, legacy and observed-interval conventions stay with REL-KIN-01. KPA-NUMERIC-01 conductivity Arrhenius uses a different sign, R and fit contract.
GI-GEOMETRY-01, GI-PICK-01 | relaxationPick.ts projects and clips measured vertices on live Plotly axes. Only source rows are selectable. Workbook picks propose boundaries and project picks use the existing two-click workflow.
PUB-FIGURE-01, PUB-PREFLIGHT-01 | Figure Studio uses physical sizing and advisory ACS AMI live-artwork checks for relaxation compositions. The example profile uses single column through 85 mm and double above. No export certification. The existing renderer retains mixed panels, frozen snapshots, CMYK and exact raster sizing. The standalone overlay exporter lacks these bindings.

The project import queue accepts an explicit source time unit per file. A declaration must agree with the header and inline units. Selecting hours enables hour parsing for that file. File-only import keeps the legacy validation and assumption acknowledgement. No schema or alpha allowlist changes.

New project kinetic saves request a server-computed report in comparison settings. Reopen, prediction catalogs and CSV use this snapshot with the existing stale-fit rules. Historical selection-only comparisons reopen their settings and require Compare for a new regression. Their legacy exports and explicit on-demand publication panels can still calculate regressions from saved observations. Frozen Workbook plot transfers retain their plotted arrays. No display operation creates a new relaxation fit.

Synthetic checks are prepared in tests/test_relaxation_library.py and vitrifit2/web/tests/relaxationPick.test.mjs. Scientific parity, browser workflows, independent review and Windows packaging await final qualification.
