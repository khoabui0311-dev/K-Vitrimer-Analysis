# VitriFit 2.0 integration candidate

**Interim.** The Stress Relaxation corrections R1–R7 are not included yet, so this is not the final candidate. Exact commit
and tree IDs of each checkpoint are recorded in issue #39.

## Contents

Merge only the four tips. Each one already contains the pull requests it is stacked on.

| Order | Library | Contains | VitriFit | Contains | Module |
|---|---|---|---|---|---|
| 1 | #51 `f4effed` | – | #35 `e9d4281` | – | Stress Relaxation (**uncorrected**) |
| 2 | #55 `ebd3c51` | #52 `92b4a69` | #42 `062c663` | #36 `e5460a7` | TGA and DSC, with the #40 correction |
| 3 | #56 `510f9a8` | #54 `7986da5` | #43 `9193893` | #37 `deaee6b`, #36 | FTIR, with the #41 correction |
| 4 | #57 `a5b4db0` | #53 `826179b` | #44 `3c8ff8d` | #38 `46a2ca5` | Rheology, with corrections D1–D8 |

Bases: Library `main` `499e6c1`, VitriFit `develop` `7db03ec`. Merge Library first, because VitriFit pins Library commits.

## Qualification matrix

"Smoke" means the focused checks below on the assembled interim candidate. It is not an independent approval.

| Module | Pins | Smoke | Independent review | Blocks the final candidate |
|---|---|---|---|---|
| Stress Relaxation | match | pass, on uncorrected code | **Changes required** (R1–R7) | Yes: corrections, then a new review |
| TGA | match | pass | Numeric probes 11/11, on the earlier head | No open finding |
| DSC | match | pass | #40 found; **correction not retested independently** | Yes |
| FTIR | match | pass | #41 found; **correction not retested independently** | Yes |
| Rheology | match | pass | D1–D8 found; **corrections not accepted independently** | Yes |
| DMA | n/a | pass | Nothing recorded for this candidate | See Figure Studio |
| Tensile | n/a | pass: opens, demo results and figure | Nothing recorded for this candidate | See Figure Studio |
| Figure Studio | n/a | pass: six saved source types | **Audit active, no result published** | Yes |
| Windows 3.11 and 3.13 | n/a | **not run** | Passed on #37 and #43 only | Yes |

Open Relaxation findings: R1 and R2 (high), R3 and R4 (medium), R5 (low to medium), R6 and R7 (low).
R1, R3, R4 and R5 change the Library. R2, R6 and R7 change VitriFit.

## Focused checks

From the repository root, with the requirements and `playwright` installed. All data are synthetic.

```sh
# 1. Module tests, including the pin checks
python -m pytest -q tests/test_relaxation_library.py tests/test_sr01_relaxation.py tests/test_v2_advanced_relaxation.py
python -m pytest -q tests/test_thermal_library.py tests/test_th01_thermal.py tests/test_th02_workbook.py tests/test_ftir_workbook.py
python -m pytest -q tests/test_v2_rheology_*.py tests/test_rheology_legacy_kpa.py tests/test_v2_lvr_*.py
python -m pytest -q tests/test_mechanical_studio_integration.py tests/test_tensile.py tests/test_v2_tensile_*.py tests/test_dma_{app,import,engine}.py
python -m pytest -q tests/test_wb01_workbook.py tests/test_fs01_figures.py tests/test_v2_figure_{composer,templates}.py tests/test_cl54_backup_restore.py tests/test_v2_backup_verify*.py

# 2. Interface: types, build and Node tests
(cd vitrifit2/web && npm ci && npx tsc --noEmit && npm run build && npm run test:ftir)
node --test

# 3. One library shared by all modules: save, reopen, Figure Studio, export, backup and restore
PYTHONPATH=.:tests python validation/integration_candidate.py check "$DIR"

# 4. Browser, one at a time. Needs the build and port 5173.
python validation/integration_entry_browser.py "$DIR"
python validation/sr01_workbook_browser.py
python validation/th03_thermal_browser.py
python validation/ftir01_browser.py
python -m validation.mechanical_studio_browser
```

To prove that records from the separate branches still open, run this in a checkout of each tip before step 3, with the
same `$DIR`. Modules: `relaxation` on #35, `thermal` on #42, `ftir` on #43, `rheology` on #44.

```sh
PYTHONPATH=.:tests python <candidate>/validation/integration_candidate.py write <module> "$DIR"
```

In the Library candidate:

```sh
python tools/build_toolbox.py --check
python -m pytest -q tests/test_toolbox.py tests/test_build_toolbox_clash.py tests/test_relaxation.py tests/test_thermal.py tests/test_ftir.py tests/test_rheology.py
```

## Completing the candidate

1. Merge the corrected Library and VitriFit Relaxation heads into the integration branches. Earlier merges stay as they are.
2. Check that `can_relax/vendor/pins.json` names the corrected Library commit, then run the focused checks.
3. Records saved with the uncorrected Relaxation code must still open. Repeat the `write relaxation` step from `e9d4281`.
4. Merge any Figure Studio correction and repeat step 3 of the checks.
5. Push without `[skip ci]`. The full Ubuntu and Windows suites then run once, on the final candidate.
