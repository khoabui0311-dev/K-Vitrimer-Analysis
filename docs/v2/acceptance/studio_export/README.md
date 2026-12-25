# Export and Save hold what the Figure tab shows

Figure tab of the DMA & Tensile Studio. Interface source checked: `1e4cc76fda6b`, on `5db53df` (#71). Synthetic data. The author's own checks.

## Origin

- `b4937cf` is the studio part of `c6aa98b` from #72, unchanged, so that both branches have the same code. Its filename temperature change is left out.
- `31f4bec` is new. It closes a gap found while testing that code: every figure request stores its ticks in the project, and an older
  request that was stored last made Save write the older ticks.
- `1e4cc76` is new. The reason of a refusal was out of sight after the next preview. It now stays in the status line (`export-refused.png`).
- Both new commits apply to #72 (`fdc033e`) without conflict.

## Parts of `validation/studio_export_browser.py`

Requests and replies are held and released by the test. The first eight fail on #71. `order` was run on `b4937cf`, where it fails. All pass here.

| Part | Before | Now |
|---|---|---|
| `quick` | SVG, PDF, TIFF, PNG and CSV of the old ticks | The buttons wait for the preview |
| `late` | A file of earlier ticks is downloaded without a word | Refused, with the reason in the status line and beside the buttons |
| `empty` | Nothing ticked exports every specimen | Disabled, with the reason |
| `reset` | Export has the settings from before "Reset to defaults" | It has those on the screen |
| `save`, `kinds` | The project file has the old ticks and settings | It has the newest |
| `project` | The next project's curves can leave while the last one is on the screen | Nothing leaves until the project is open |
| `recover` | Export stays enabled after a failed preview | Disabled, and it works again after the next preview |
| `order` | Save writes older ticks when requests overlap | It waits for them and stores the newest |

"Save format…" stores the settings first too, and "Download caption notes" follows the rule of the export buttons.

## Other checks

- The ten parts of `studio_transfer_browser.py` pass. `tests/test_studio_figure_send.py`: 19 pass, with eleven broken copies of the module that must fail.
- Parity with #67: 32 of 32 records identical (`parity.txt`). No application Python file changes. The project format is the same.
- 522 DMA, tensile, figure and integration tests pass, 3 skipped.
- Existing browser scripts: the two obsolete ones fail as on #67 (`actuation_cycle_comparison`, `wb02_workbook`). `cl60_formulation_editor` failed once and
  then passed 6 of 6 times. It also fails now and then on #71 (2 of 6), and it does not open this studio.
- Both new commits applied to #72 (`fdc033e`): all nineteen parts pass on that build.

## Known, not changed

- A setting typed just before the other data kind (DMA or Tensile) is chosen is lost: type a height, click "DMA", return, and the old height is shown.
  #71 does the same. Screen, export and saved project agree with each other.
- The full set of browser scripts and the 522 tests ran on `31f4bec`. After `1e4cc76` parity, all nineteen parts and the eleven scripts that
  open this studio or Figure Studio's records were repeated, and pass.
- Windows, real instrument files and very large projects were not tested.
