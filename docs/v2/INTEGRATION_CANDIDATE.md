# VitriFit 2.0 integration candidate

**Final integrated candidate.** It adds the three independently accepted corrections below to the earlier frozen candidate
(Library `44537cd`, VitriFit `0445149`). It is not approved for release. Issue #39 records the exact commits, tree IDs and CI results,
because this file cannot name its own commit.

## Contents

Each tip already contains the pull requests it is stacked on. They were merged in this order, and no source branch was changed.

| Order | Library | Contains | VitriFit | Contains | Module |
|---|---|---|---|---|---|
| 1 | #51 `f4effed` | – | #35 `e9d4281` | – | Stress Relaxation |
| 2 | #55 `ebd3c51` | #52 `92b4a69` | #42 `062c663` | #36 `e5460a7` | TGA and DSC, with the #40 correction |
| 3 | #56 `510f9a8` | #54 `7986da5` | #43 `9193893` | #37 `deaee6b`, #36 | FTIR, with the #41 correction |
| 4 | #57 `a5b4db0` | #53 `826179b` | #44 `3c8ff8d` | #38 `46a2ca5` | Rheology, with corrections D1–D8 |
| 5 | #59 `2ce9dc2` | #51 | #46 `4c32247` | #35 | Stress Relaxation corrections R1–R7 |
| 6 | – | – | #47 `fd13dc6` | orders 1–4 | Figure Studio stabilization |

| 7 | #60 `acad2bb` | orders 1–5 | #49 `e5bcc74` | orders 1–6 | Stress Relaxation: weak Dual KWW modes, labelled exploratory times |
| 8 | – | – | #50 `435c6d4` | orders 1–6 | Rheology: frequency unit evidence (D3) |
| 9 | – | – | #51 `62b3c4c` | orders 1–6 | Figure Studio: source names, export records, page size |

Bases: Library `main` `499e6c1`, VitriFit `develop` `7db03ec`. The only conflict was in `vitrifit2/vendor/pins.json`
(order 3), where both corrected pins were kept. In order 9, `vitrifit2/api.py` conflicted: figure notices now carry both the unit evidence (#50) and the source checks (#51),
and the new record route answers 409 for a damaged source file, like preview and export.
#48 (audit record, documentation only) and #52 (Figure Studio publication workflow) are not included.

## Qualification matrix

"Implementation evidence" comes from the sessions that wrote or assembled the code. It is not an independent approval.

| Area | Implementation evidence | Independent acceptance |
|---|---|---|
| Stress Relaxation | Focused tests and browser check pass; fits saved by the uncorrected code reopen unchanged | Accepted for #60 and #49 (R1, R3, F1, F2) |
| TGA | Pass | Numeric probes 11/11 on an earlier head; no open finding |
| DSC | Pass | **Pending** for the #40 correction |
| FTIR | Pass | **Pending** for the #41 correction |
| Rheology | Pass | Accepted: D1–D8, with D3 on #50 (CP15) |
| DMA and Tensile | Pass; Tensile only with its demo data | Nothing recorded for this candidate |
| Figure Studio | Overlay identity, unsaved edits, page size and disclosures pass | Accepted for the correction paths of #51 (CP14). Other audit findings in #48 stay open |
| Full suites, Linux and Windows | See issue #39 | – |

### Scientific limits that stay open

- **Uncertainty (R4):** standard errors assume independent, equal-variance errors. When noise grows with modulus, 95% interval
  coverage for a single-mode τ falls to 82–85%. For noisy Dual KWW fits, the slow τ interval contained the truth in 18 of 24 cases.
- **Mode screening (R3):** the thresholds (5% amplitude, 1.2 time ratio, 25% spread, 50% standard error, BIC) are **not approved**.
  An unflagged fit does not prove two processes.
- **Fit search (R1):** thirteen starts do not guarantee the global minimum.
- **Unqualified Dual KWW times** are left out of kinetics by default. The researcher can include them, always labelled. Saved
  regressions keep their numbers and are labelled when read.
- **Older TTS and spectrum sessions** read `not_recorded`, because their original rows cannot be recovered.
- **Eyring axis** still reads ln(τ·T) without units.
- **Rheology units:** a saved record whose original header contradicts its unit still opens with its saved scale and a notice.
  It cannot support a new LVR verification or network estimate.
- **Rheology:** saved fraction bounds are not recalculated, and Quick Analysis coordinates are only labelled as unchecked.
- **Figure Studio** warnings appear beside the preview and in the export record. Only unqualified Dual KWW times and unverified
  frequency scales are also marked on the artwork.
- Real instrument data and browsers other than Chromium are not tested.

## Focused checks

From the repository root, with the requirements and `playwright` installed. All data are synthetic.

```sh
# 1. Module tests, including the pin checks
python -m pytest -q tests/test_relaxation_library.py tests/test_relaxation_review_fixes.py tests/test_unresolved_modes_desktop.py tests/test_v2_fit_reliability.py tests/test_reliability.py tests/test_sr01_relaxation.py tests/test_v2_advanced_relaxation.py tests/test_exploratory_choice.py tests/test_frozen_relaxation_figures.py
python -m pytest -q tests/test_thermal_library.py tests/test_th01_thermal.py tests/test_th02_workbook.py tests/test_ftir_workbook.py
python -m pytest -q tests/test_v2_rheology_*.py tests/test_rheology_*.py tests/test_v2_lvr_*.py tests/test_v2_combined_figure_notices.py
python -m pytest -q tests/test_mechanical_studio_integration.py tests/test_tensile.py tests/test_v2_tensile_*.py tests/test_dma_{app,import,engine}.py
python -m pytest -q tests/test_wb01_workbook.py tests/test_fs01_figures.py tests/test_fs02_figure_disclosures.py tests/test_v2_figure_{composer,templates}.py tests/test_cl54_backup_restore.py tests/test_v2_backup_verify*.py
python -m pytest -q tests/test_v2_comparison_export*.py tests/test_v2_publication_export.py tests/test_v2_{guided_material,material}_publication.py tests/test_v2_backup_and_publication.py

# 2. Interface: types, build and Node tests
(cd vitrifit2/web && npm ci && npx tsc --noEmit && npm run build && npm run test:ftir)
(cd vitrifit2/web && node --test --experimental-strip-types tests/*.test.mjs src/*.test.mjs)

# 3. One library shared by all modules: save, reopen, Figure Studio, export, backup and restore
PYTHONPATH=.:tests python validation/integration_candidate.py check "$DIR"

# 4. Browser, one at a time. Needs the build and ports 5173 and 8000.
python validation/integration_entry_browser.py "$DIR"
python validation/sr01_workbook_browser.py
python validation/fs01_figure_browser.py
python validation/fs02_figure_stability_browser.py
python validation/fs03_figure_records_browser.py
python -m validation.cx69_rheology_tensile_browser
python validation/th03_thermal_browser.py
python validation/ftir01_browser.py
python -m validation.mechanical_studio_browser
```

To prove that records from the separate branches still open, run this in a checkout of each tip before step 3, with the
same `$DIR`. Modules: `relaxation` on #35 (the uncorrected code), `thermal` on #42, `ftir` on #43, `rheology` on #44.

```sh
PYTHONPATH=.:tests python <candidate>/validation/integration_candidate.py write <module> "$DIR"
```

In the Library candidate:

```sh
python tools/build_toolbox.py --check
python -m pytest -q tests/test_toolbox.py tests/test_build_toolbox_clash.py tests/test_relaxation.py tests/test_thermal.py tests/test_ftir.py tests/test_rheology.py
```

## Rules while the candidate is frozen

- Reviewers test the exact commits in issue #39. Any correction goes to its own branch and is merged on top, Library first.
- After a merge, repeat the pin check, the focused checks for the changed module, and the full suites on the new head.
- A cancelled or missing CI job is "not run", never "passed".
