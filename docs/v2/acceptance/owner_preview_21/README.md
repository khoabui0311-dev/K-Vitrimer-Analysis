# VitriFit 2.1 Owner Preview 3: candidate record

For restricted testing by the owner. Not a release. Synthetic data only. CI results, installer and checksum are in the pull request.

## Inputs

| Input | Head | Independent verdict |
|---|---|---|
| #67, 2.1 integration | `6f7e4fbbf02a07896b5a7d52d850e4d029b31eea` | ACCEPT |
| #68, first use | `d286440982ae63879a1a8d106fed2f0b32618aa9` | ACCEPT |
| #69, Workbook import | `cf9328105527a1c5efe0f0361e45d6ad25dc6be8` | ACCEPT |
| #70, Figure Studio workspace | `f3554e5e346cc5e177fa9f7d22968130ad5008b6` | ACCEPT |
| #71, exact Send | `5db53df98b043d9db65e48e9893a63457272e18c` | ACCEPT, [8059366496](https://github.com/khoabui0311-dev/K-Vitrimer-Analysis/pull/71#issuecomment-8059366496) |
| #65, Windows shards | `fbe129e9b6e6cf3ed52f1f5cfec633114e9ae2a7` | ACCEPT, [8059366810](https://github.com/khoabui0311-dev/K-Vitrimer-Analysis/pull/65#issuecomment-8059366810) |
| Library #67 | `0772bac1e38531f082ba7766ddd5eec25427baef` | Pins and vendored files equal #67; not changed here |

The verdicts on #71 and #65 were given by the session that then built this candidate. It wrote neither of them. **Its own changes, listed
below, have no independent review yet.**

## Merges

```
d286440  #68, contains #67
 └ 36e93a5  merge #69   no conflict
 └ a4b0830  merge #70   style.css: both sides add a block at the end, both kept whole
 └ 8de6bd2  merge #71   no conflict
 └ 0cdc613  merge #65   no conflict
 └ the commits after it: the changes below
```

## Changes beyond the merges

1. **Export in the DMA & Tensile Studio** (`app.js`, `figure_send.js`). The buttons used the ticks of the last redraw. They now follow the rule
   of Send: only the drawn figure of the current ticks and settings, never an empty selection. A file whose figure changed meanwhile is not saved, and
   the reason stays beside the buttons.
2. **Project changes.** Send and Export wait while a request that changes the project is open. This closes the gap found in the review of #71.
3. **Save project, Save format.** Ticks and settings that no preview has stored yet are stored first. Before, the file silently held the earlier ones.
4. **Temperatures in filenames** (`importProposals.ts`). One end of a range, a second number (`P_140_160C`, `P_4 0C`) and a value relative to Tg are
   questions, whatever word or specimen name stands before them and whichever sign joins the numbers. See "Review of `9714e54`".
5. **Installer.** Version `2.1.0-owner-preview.3` in the app and the setup, an own file and artifact name, a warning before the installation, a
   manifest with source commit, pins and the SHA-256 of every file, and a Start Menu entry with a separate test library. Product ID and
   default library stay as decided in B-6, so it **replaces an installed VitriFit 2 Preview**.
6. **CI.** The browser workflow also runs the Send and Export scripts.

No application Python, method, unit, schema, pin or dependency was changed.

## First CI cycle, and why this is preview 2

Head `8086a2b` was built as Owner Preview 1. `test_manifest_states_source_version_pins_and_files` failed in every Windows job that ran it, because
Windows sorts paths without case and the package manifest therefore had another order. No other test failed. The manifest now has one order on every
system; the test is unchanged. Preview 1 must not be used. The app differs from it only in its version text. The screenshots show preview 1.

## Review of `9714e54`, and why this is preview 3

[Comment 8060354382](https://github.com/khoabui0311-dev/K-Vitrimer-Analysis/pull/72#issuecomment-8060354382) asked for one change and named one smaller fault. Preview 2 (`fdc033e`) holds both and must not be used.

- **Blocker.** `film_140_160C` was read as 160 °C, because a word such as "film" made any number after it a label. Now every other number in the
  name is a reason to ask, and no value is filled in. Not asked about: a single digit 1 to 9 or a leading zero (`run_2_160C`, `film_01_160C`), a date,
  a number with a unit, a code such as `EP50`, and a number of four or more digits. Any reference to Tg or RT asks.
  The price is one press for `run_12_160C`, and for `run_2_80C`, which can be a split 280.
- **Save after a failed preview.** The project or format is saved as before. If the file lacks the last ticks or settings, the message now says so, as a
  warning, instead of "Project saved". The message compares the saved file itself with the last change.

No calculation, saved format, application Python, pin or dependency was changed. #73 changes the same save code on another branch and is not part of this one.

## Local checks

These are of preview 1 unless stated.


| Check | Result |
|---|---|
| Full Python suite, four parallel parts | 3557 tests collected and accounted for. 4 Streamlit tests stopped at their own 60 to 120 s limit while all parts ran at once; the same 4 pass alone in 11 to 16 s each |
| Session parity with #68 (`ux_21_parity`) | 32 of 32 identical |
| Relaxation: 18 fit requests and results, against #68 | Identical |
| Line, scatter, bar and three-axis figure against #68: design, warnings, SVG, PDF, PNG, TIFF | 24 of 24 identical; figures saved by #68 open and give the same files |
| `studio_export_browser.py`, new, 8 parts | Pass; all 8 fail on #71. Ninth part `unsaved`: fails on `fdc033e`, passes on preview 3 |
| `ux_workbook_review_browser.py doubts`, ten more filenames | Fails on `fdc033e`, passes on preview 3 |
| `studio_transfer_browser.py`, 10 parts | Pass |
| `owner_preview_21_browser.py`, new: import, fits, DMA, tensile, three Y axes, one five-panel figure, undo, recovery, four formats | Pass at 1366×768, 1093×614 (125 %) and 911×512 (150 %) |
| 2.0 project `tensile_v45_demo.vdma` between two 2.1 projects (`integration_21_browser.py`) | Opens unchanged |
| Existing browser scripts of 2.1, FS-01 to FS-06, GP-01, SR, TH, FTIR, TGA, DMA, tensile | Pass, except the two below |

- `wb02_workbook_browser` fails here and on #68 with the same error (`.wb-analysis` is not on the page).
- `actuation_cycle_comparison_browser` was **not run**: it needs `/usr/bin/chromium`. #68 lists it as already failing at its baseline.

```
python -m pytest -q
OUT=shots python validation/studio_export_browser.py
OUT=shots python validation/studio_transfer_browser.py
OUT=shots python validation/owner_preview_21_browser.py
OUT=a python validation/ux_21_parity.py      # also at d286440, then: compare a b
```

## Limits

- VitriFit 2.0 drops protocols, tensile corrections and cyclic tests when it saves a 2.1 project. Work on copies.
- Five panels make a tall page: at 1366×768 the whole figure is about 232 px wide. "Focus figure" enlarges it.
- `A160C` and `160 C` give no temperature and no question. A code before the number, as in `P140_160C`, is read as a specimen name. "Cured at 160C" is read as 160 °C.
- An export that is still being made is refused when another tab is opened.
- N1 to N6 of the Library evidence and the deferred points in the accepted reviews remain.
- Not tested: a person at a Windows PC, real display scaling, WebView2 clipboard, screen readers, real instrument files.

## Owner checklist

1. Download a library backup in the installed preview and keep its installer. Compare the SHA-256 of the setup file.
2. Install. Start **VitriFit 2.1 Owner Preview (separate test library)**. The page footer shows `2.1.0-owner-preview.3` and the commit of `source-commit.txt`.
3. Import several relaxation files at once, one with a range in its name. Check every temperature, then fit and calculate Arrhenius.
4. Open a **copy** of a DMA or tensile project. Untick a curve and at once press Send, an export format and Save project. Check the curves in each result.
5. Build a five-panel figure with a three-axis plot. Undo, close the app without saving, reopen, save, and export SVG, PDF, PNG and TIFF.
6. Edit a source sheet and check that its result says Stale.
7. Repeat the import and the figure at Windows scaling 125 and 150 %.
8. Never save a 2.1 project with VitriFit 2.0.
