# Acceptance tests — proposed, NOT executed
All IDs are mandatory for their assigned scope except deferred tests Q23-Q27. Use synthetic fixtures first, then owner-approved real data. Store input hashes, commands, expected/actual, environment, screenshots and result. Do not equate static inspection with PASS. For numerical baseline tests use exact existing tolerances and independently verify expected values.

## Q01 — Locale
- [ ] Test tab/semicolon decimal comma 1 234,56 -> 1234.56; US 1,234.56 -> 1234.56; Unicode minus −1,25E-3 -> -0.00125; ambiguous 1,234 blocks commit until choice; raw source unchanged.

## Q02 — Import fidelity
- [ ] Quoted newline CSV, UTF-16 BOM, blank rows, three headers, ragged paste, multiple XLSX sheets; compare physical row IDs and original source SHA; preview transpose requires explicit choice.

## Q03 — Bindings
- [ ] Two independent X arrays [0,1,3] and [0,2,4,8] with unequal lengths; overlay all seven source points; Y2 selected; hide/reorder and rename columns without rebinding; deletion reports dependencies, no fallback to Row.

## Q04 — Workbook transactions
- [ ] Paste 100x20 cells, undo once, redo once; copy 1.23456789012345 exactly; single cell edit cancel; no source mutation; close/reopen persists working copy; keyboard commands only in correct context.

## Q05 — Graph lifecycle
- [ ] Create 2 graphs from same workbook; duplicate graph has new graph/series IDs but same refs; change style independently; close/reopen retains configuration; delete workbook requires dependency policy; frozen graph remains verifiable.

## Q06 — Coordinate transforms
- [ ] Linear x 0..100 midpoint=50; log x 1..10000 midpoint=100; reversed x 100..0 quarter=75; left y linear 0..100 midpoint=50 vs right y log 1..1000 midpoint=sqrt(1000); inverse round-trip <=0.5 CSS px; DPR 1/2, resize, 75/100/200% zoom.

## Q07 — Object identity
- [ ] Hide middle of 3 curves and reorder; double-click final visible legend entry edits correct stable ID; title/axis overlap hit priority; clicked object matches latest render; heatmap unsupported targets fail explicitly.

## Q08 — No solver on styling
- [ ] Instrument solver call counter and result hash; style, legend drag, zoom, export = 0 new solver calls and unchanged stored results; explicit fit region change + Run triggers exactly 1 requested calculation.

## Q09 — Render concurrency
- [ ] Simulate delayed render revision 1 then newer 2; 1 cannot replace 2 image or geometry. Switch graphs A/B during renders; each retains independent state. Failed render leaves previous coherent image+geometry with error.

## Q10 — Selection semantics
- [ ] Pan/zoom changes viewport only; interval [2,8] uses correct data coordinate on log/reversed axes; CV repeated X maps to exact acquisition rows; gaps not connected; snap vs free cursor explicit; exclusion undo restores source row set.

## Q11 — Drag & keyboard
- [ ] Legend anchor (.7,.8) stays within 0.5 CSS px of expected anchor after resize; ghost follows pointer; commit once on release; Escape/pointercancel no mutation; reference line/data anchor follows physical data; arrow nudge not active while typing.

## Q12 — Responsiveness/history
- [ ] Measure 1k/10k/100k points on fixed hardware, 3 curves, 20 operations, median/p95; target pointer preview p95<=50 ms and final style update p95<=500 ms at 10k points (proposed, not measured). No full-dataset copies per style command; save failures visible.

## Q13 — Context editors
- [ ] Double-click X, Y, Y2, curve, legend, title and annotation opens correct editor; Apply commits; Cancel leaves unchanged; keyboard alternatives; all dialogs share one validated draft.

## Q14 — Format transfer
- [ ] Copy format from plot A onto B with different quantity/units/ranges and different series count; style changes only; data bindings, analysis params and axis units preserved.

## Q15 — Publication
- [ ] 170x90 mm at 300 dpi -> rounded 2008x1063 px; PDF page size within 0.1 mm; vector SVG/PDF actual curves; legend/text/reference anchors consistent with preview; unsupported feature explicitly disclosed.

## Q16 — Scientific regression
- [ ] Pinned existing synthetic tests: KWW tau 45 s beta .78; Arrhenius Ea 62 kJ/mol; VFT ln tau=-3.2+1200/(T-255); equivalent s/MPa/C and min/Pa/K; existing fitting constraints, absolute default and explicit normalization reference retained. Compare against exact baseline tolerances, no relaxed assertions.

## Q17 — Results lineage
- [ ] Fit result table with T,tau,beta,model,method/run IDs and units; create derived workbook without rounding stored values; reopen offline without solver; raw data edits mark dependent analysis stale; frozen results unchanged.

## Q18 — Safe transforms
- [ ] Evaluate simple arithmetic, log, exp with domain checks; division by zero invalid, no arbitrary names, imports, attributes, file/network access; unstack repeated samples preserves row mapping; formula inputs immutable; transformation recorded.

## Q19 — Baseline & errors
- [ ] Unequal/misaligned baseline rejected until explicit interpolation policy; no np.resize; negative error rejected; known triangular peak area=0.5*base*height, display shading must not change numerical integral.

## Q20 — Spectral transform
- [ ] Synthetic peaks heights 1 and .5 after full-domain normalization: zoom to smaller peak leaves .5; inverse x retained; offset display-only; raw intensity intact.

## Q21 — Mosaic/reproducibility
- [ ] Layout [[A,B,C],[D,E,E]], panel E spans 2 columns; invalid disjoint spans rejected; export and reopen pinned results with original hashes; no source path escape; reproduction manifest includes method version.

## Q22 — Packaging
- [ ] Portable Windows x64 on clean standard-user environment, bundled runtime/frontend, no Python/Node/CMD/admin, isolated library; accessible durable link, SHA256, release notes, screenshots, smoke evidence; offline after download.

## Q23 — Stats (deferred)
- [ ] Repeated X stays distinct when aggregation off; n=1 SD/SE/CI undefined; known sample [1,2,3] mean 2 SD 1; unavailable LOWESS errors explicitly; method, n, uncertainty and multiple-testing policy recorded.

## Q24 — Multivariate (deferred)
- [ ] Missing cells remain missing or explicit imputation record; constant columns/rank deficiency reported; PCA explained variance and loadings validated on reference matrix; no silent zero fill.

## Q25 — Electrochemistry (deferred)
- [ ] Separate scientific review: current vs density, reference scale, iR sign, electrode area, repeated cycles, EIS sign/units; tests and independent oracles required before activation.

## Q26 — BET/Tauc (deferred)
- [ ] Independent method review including BET consistency criteria and valid linear range, absorbance/alpha conventions, transition model and fit diagnostics; reject invalid slopes/degenerate data.

## Q27 — Web Lite (deferred)
- [ ] Dependency/license, local data privacy, reproducible runtime cache/offline first-load, memory and numerical parity review. No production migration.
