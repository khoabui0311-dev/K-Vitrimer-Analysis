# VitriFit 2.1 draft integration candidate

Status on 2026-12-24: **draft, waiting for an independent integration review**. Every app input has an independent ACCEPT.
The final head, CI results and Windows build are in the two integration PRs. Synthetic data only. Nothing is released.

## Inputs and evidence

| Input | Exact head | Independent evidence |
|---|---|---|
| App #59, DMA protocols | `6995bdd069948ab8bc00447e6bcfad769671243c` | ACCEPT of `942b890..6995bdd`, [8025766006](https://github.com/khoabui0311-dev/K-Vitrimer-Analysis/pull/59#issuecomment-8025766006) |
| App #63, tensile extension (contains #60) | `bebb9643b1e3db5badb7377f7ccad3e2ee6c9ad7` | ACCEPT, 2026-12-23 21:16 UTC, on #63 |
| App #64, generic plots (contains #61 and #62) | `9d8b8f462602d881aa9b64ad81a792f68fecb7aa` | ACCEPT of `e5842db..9d8b8f4`, [8027581044](https://github.com/khoabui0311-dev/K-Vitrimer-Analysis/pull/64#issuecomment-8027581044). Posted by the coordinating session for the separate reviewer. Earlier deltas: reviews 8017020469 and 8025459371 |
| Library #63, DMA-PROTO-01 | `84dc187ce600e12e4b70ac825f99b0fe3641ac9f` | No formal ACCEPT. "No blocking problem in Library #63 itself", [8008796712](https://github.com/khoabui0311-dev/K-Vitrimer-Analysis/pull/59#issuecomment-8008796712) |
| Library #64, MECH-TENSILE-01 | `79ed2feea98fa6f3b2a305dc94fcf9a30c040671` | ACCEPT, recorded in the reviews of app #60 and #63 |

Bases: app `develop` `c1db493f2c54fc6a9dec33173119121f50fd8aa5`, Library `main` `c063f97b15b153bbb730306b318c825b4d387ab8`.

### Scope of the Library #63 evidence

Comment 8008796712 is an independent review of app #59 at `6c2c338`. Its verdict was CHANGES REQUIRED, for app findings F1 to F4,
which are now fixed. It compared Library `84dc187` with `a5b8d44`: hold, cycle and multifrequency numbers against separate
calculations, and the identity of the pinned file. It used synthetic data, did not rerun the full suites, tested neither the
Windows package nor XLSX import, and did not repeat the parity check on Python 3.11. It is evidence, not a formal verdict on
the Library PR.

Its smaller points are deferred. Correcting N1 to N3 changes the Library file and needs a new pin and review.

| | Known limitation |
|---|---|
| N1 | `linear_consecutive` returns a value on an exact row although the curve crosses it more than once |
| N2 | A decimal start plus duration can round below the last row, which is then left out without a message |
| N3 | A slope reports the requested interval, not the measured one |
| N4 | The batch API accepts the same sample twice; the page cannot send this |
| N5 | Library #63 tracks a compiled file, `dma/__pycache__/dma_protocols.cpython-313.pyc` |
| N6 | Windows per frequency can be set on the page for Tα only; E′ onset is available through the API only |

## Outstanding acceptance

1. Independent review of this integration: the conflict resolutions and "Changes beyond the merges" below.
2. A formal verdict on Library #63 at `84dc187`, if the owner requires one.

## How the trees were built

Both branches are `claude/trusting-planck-0r95yk`. Each tip was merged with its history. The two
accepted deltas merged without conflict, and all 12 files they change equal the accepted heads.

| Repository | Merges in order | Tree tested |
|---|---|---|
| Library | `79929eb` (#63), `0772bac` (#64) | `0772bac` |
| App | `cf314fe` (#63), `7f7815e` (#59), `1ffce7f` (#64), the fixes below, then the accepted deltas `d9720d7` (#59) and `33dacc8` (#64) | `33dacc8`, plus the corrected wait in `validation/integration_21_browser.py` |

`git show --remerge-diff COMMIT` shows how the conflicts of a merge were resolved. `git diff 1ffce7f 6bcf57d` shows the rest.

### Conflicts

- Library `TOOLS.json`, `TOOLS.md` and the component README: entries of both sides kept.
- Studio `server.py`, `app.js`, `index.html`: Protocols and Tensile methods both kept, as tabs and as routes.
- `App.tsx`: one listener for the embedded studio takes both kinds of transfer. Two would have used the same frame reference.
- `api.py`, `figure_composer.py`, `snapshot_panel.py`, `FigureComposer.tsx`: the notices for unqualified kinetics and unit
  evidence from `develop` and the source checks of #62 are all kept. In the merge, `_prepare` was also changed to read the
  curves of a generic plot; without this it stopped with an error.

### Changes beyond the merges

| Commit | Change | Reason |
|---|---|---|
| `34e5f64` | `tensile_workspace.py` writes `mechanics` and `cyclic` only when used | #63 added empty fields to every saved project, which failed the check of #59 that a 2.0 project saves unchanged |
| `b70cb2b` | `unit_evidence.py` also covers generic plots | A frequency column with an unproved unit had no notice in a generic plot |
| `b70cb2b` | `figure_shared.py`, `figure_composer.py` keep room for that notice | It overlapped a shared legend below the panels, and axes of a set size |
| `f728218` | `tests/test_integration_21.py`, 18 tests | 8 of them fail on the bare merge `1ffce7f` |

No scientific method was changed.

## Checks on the combined tree

| Check | Result |
|---|---|
| App: DMA, tensile, figure, generic plot, unit evidence, persistence and release tests | 978 passed, 3 skipped |
| Web build; `web/tests` and `tests/js` | Pass; 109 passed |
| Library: DMA, tensile and toolbox tests; toolbox up to date | 104 passed; yes |
| Vendored tools equal the Library blobs and the pins | Yes: DMA-PROTO-01 `fb487cc9…`, MECH-TENSILE-01 `9b206b67…` |
| DMA holds measured at 150 and 180 °C (`dma_protocols_browser.py`) | Mean withheld, both temperatures shown |
| Histogram, 0 to 300 s in s, min and h, 30 bins; 19200 to 32000 s in s and h, 4 bins | Same counts in every unit |
| 2.0 projects | Open and save unchanged, apart from the time of saving |
| Existing Chromium scripts, 13: protocols, tensile (2), mechanical studio, generic plots (2), FS-02, FS-04, FS-05 (2), shell, unit evidence, DMA comparison | Pass |
| `integration_candidate.py check` and `integration_entry_browser.py` | Pass |
| `integration_21_browser.py`, three runs | Pass |

`integration_21_browser.py` runs one session of the built app: a hold in the embedded studio, a tensile correction, transfers
from the Figure tab and from Tensile methods, and a plot with three Y axes, all in one figure. The figure is saved, reopened
after a page load and exported to SVG, PDF, PNG and TIFF. The project file is saved, a 2.0 project is opened, and the first
one is reopened with the same results. Its first run on this tree failed because the script read the state before the project
was open; it now waits for the message of the page.

## Limitations

- N1 to N6 above, and the points marked "not blocking" in the accepted reviews. Among these: opposite temperature drifts with
  the same mean and range are pooled, and some histograms of millisecond times in hours can be one bin off.
- A 2.0 app that opens and saves a 2.1 project drops its protocols.
- Leaving the Workbook tab closes the open plot builder, as in #64 alone.
- The Windows installer names itself `2.0.0-preview.66`, which is fixed in the workflow. `source-commit.txt` in the artifact
  names the commit.
- Illustrator, Acrobat and Inkscape were not used.

To repeat the combined session: build `vitrifit2/web`, then `OUT=shots python validation/integration_21_browser.py`.
