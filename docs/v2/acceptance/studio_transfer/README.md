# Send to Figure Studio sends the current ticks

Figure tab of the DMA & Tensile Studio. Interface source checked: `4bb776c27f6c`, on `d286440` (#68). Synthetic data. The author's own checks.

## Cause

A tick changed the selection at once, but Send, the other figure settings and the late previews used the selection of the last redraw.
Each new tick postpones that redraw.

## Parts of `validation/studio_transfer_browser.py`

Previews and transfers are held and released by the test. All ten parts fail on #67 (`6f7e4fb`) and pass here.

| Part | On #67 | Now |
|---|---|---|
| `quick`, `dma` | An unticked curve is sent | Send waits for the preview |
| `toggles` | Send stays enabled during late previews | Disabled until the last one, in any order of arrival |
| `settings`, `refresh`, `leave` | The tick comes back after another setting, new data or a visit to another tab | It stays, also in the saved project |
| `reply` | A late reply is accepted | A late reply, or one with other curves, is refused with a message |
| `repeat` | Three presses send three figures | One |
| `empty` | Nothing ticked sends every specimen | Send is disabled |
| `switch` | No new preview is asked for while one of the other kind is late | Each kind keeps its own ticks |

After each send the test compares labels, order, specimen ids, source hashes and every coordinate in Figure Studio with the studio.

## Other checks

- `tests/test_studio_figure_send.py` runs in CI. It includes seven copies of the module with one guard removed; each must fail.
- Parity with #67: 32 of 32 records identical (`parity.txt`). No application Python file changes.
- Existing browser scripts: the same two obsolete ones fail as on #67 (`actuation_cycle_comparison`, `wb02_workbook`). `cp15_unit_evidence` and
  `integration_entry` need arguments and were not run. `fs04_publication`, which found the fault, passes, and its `transfer` part 8 of 8 times more.
- 522 DMA, tensile, figure and integration tests pass, 3 skipped.
- #69 (`cf93281`) and #70 (`f3554e5`) share no file with this change and merge without conflict. The ten parts pass on each merged build.

## Not changed, not tested

- The export buttons of the same tab still use the selection of the last redraw (read in the code, not tested).
- With nothing ticked the preview still shows all specimens, as before.
- Windows, real instrument files and very large projects were not tested.
