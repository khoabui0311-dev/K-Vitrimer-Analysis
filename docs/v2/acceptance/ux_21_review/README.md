# Independent review of PR #68 (UX-only delta)

Base `6f7e4fbbf02a07896b5a7d52d850e4d029b31eea`, head `52a00102e32b547b70be6a7a3ffdb5c38cbc8b6a`. Read-only review; synthetic data.
Verdict: **CHANGES REQUIRED** (narrow: status labels; no data loss or changed numbers found).

| Checkpoint | State |
|---|---|
| CP0 | Done. Head live, no earlier verdict, review session differs from the author session. No `AGENTS.md` exists in the repository. |
| CP1 | Done. 1366x768 and 1920x1080 at 100, 125 and 150 %; keyboard path; dialogs, guards. |
| CP2 | Done. Findings 1 to 3 below. |
| CP3 | Done. Parity 32 of 32 identical; 338 focused tests pass on both sides; no application Python, pin, lock or schema change. |
| CP4 | Verdict posted on the PR. |

## Findings

1. **"Current" is shown on results that no longer match their source.** The label is defined as "Saved and matches its source".
   - FTIR (`WorkbookFtir.tsx`): save a result, edit the sheet, reopen FTIR. Shows "Current". The baseline showed only "Saved". Probe `ftir`, image 1.
   - Kinetics (`RelaxationResults.tsx`): reopen a saved series after one of its fits was superseded. The fit says "Stale", the regression "Current". Probe `stalekin`, image 2.
   - Figure Composer (`FigureComposer.tsx`): a saved figure with superseded sources says "Current" and "Stale" together. Probe `figstale`, image 3.
2. **A late DSC result appears under "Thermogravimetric analysis"** if TGA is chosen from Quick Analysis while DSC is still calculating.
   Probe `race2` (the reply is held back), image 4. The saved record is still correct: technique DSC. Without holding the reply back, a
   20 000 row sheet answered in 0.57 s, before the second click, so this needs a slow calculation.
3. **The 2.0 notice disappears after a page reload** although the project in memory still has 2.1 parts. Saving shows it again. Minor. Probe `compat`
   (its last step, the demo button, is not available for such a project and stops the probe).

## Notes

- `tensile_extension_browser` failed once on this head while other scripts were running, then passed twice; it passed on the baseline.
  Its wait can match the status text of the previous file, which probably explains the failure. That cause was not proven.
- `probes.py` holds the review probes. Probes `race`, `natural` and `newrace2` are exploratory.

# Second review: corrections `52a0010..c6421ef`

Head `c6421ef22dab22f5ae387f5c915d199edf825860`. Verdict: **ACCEPT** (UX delta only).

| Checkpoint | State |
|---|---|
| CP0 | Done. Head live, author session differs from this one, handoff read, no earlier verdict at this head. |
| CP1 | Done. Findings 1 to 3 fail on `52a0010` and are fixed here. Edge cases: probes `race3`, `race4`, `ftir2`, `ftir3`, `keptkin`, `figdel`, `compat2`. |
| CP2 | Done. Parity 32 of 32, 14 existing browser scripts pass, exact-head CI passes. |
| CP3 | Verdict posted on the PR. |

Deferred, not blocking: renaming a sheet marks its FTIR result stale; a failed analysis loses its error message when another technique
was chosen meanwhile; the file chooser wait in the `keyboard` check is unreliable (probe `chooser`: the application is not the cause).
