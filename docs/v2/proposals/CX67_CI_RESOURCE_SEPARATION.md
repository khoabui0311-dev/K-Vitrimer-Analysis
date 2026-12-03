# CX-67 CI resource separation — owner approved

Preview 66 (`9a0310a`) remains the last validated Windows installer baseline.
Owner explicitly approved the manually dispatched native workflow during CX-67. The implementation adds only `v2-native-compatibility.yml`; existing scientific, browser and installer workflow policies remain unchanged.

## Development acceptance (every pushed candidate)

Keep `tests.yml` unchanged: all scientific tests, dependency checks, flake8 and bandit on Windows/Ubuntu with Python 3.11/3.13. Keep `v2-browser.yml`'s production build, locked dependencies, JavaScript safety tests and cumulative browser flows. Add feature regression cases to their existing runners, not weaker replacement gates. Continue independent exact-head Claude review. Screenshots and results identify the source commit. A failed scientific or integrity gate blocks development acceptance.

## Native compatibility (relevant desktop/UI/persistence candidates)

New manually dispatched `v2-native-compatibility.yml`, on an explicitly selected branch/commit. Reuse the current Windows preview workflow through its portable-native step: locked web build; existing desktop harness tests; standalone backend bundle; the same pinned WebView2 host; clean-child-PATH HTTP smoke; actual native React/import/zoom/download/persistence/lifecycle tests. Publish source SHA, dependency manifests and smoke reports as a small diagnostic artifact. Do not compile an Inno installer, install/uninstall it, or publish a release. Cancel superseded runs for the same branch. Run this for CX-67 because axis panels and narrow layouts change, then when desktop, viewport, persistence, runtime or dependency changes warrant it.

This retains the bundle build needed by the existing native harness. A future source-mode host would need its own reviewed contract; it is not silently substituted for the packaged-backend check.

## Installer milestone (CX-71 or CX-72)

Leave `v2-windows-preview.yml` and the separate legacy `desktop.yml` policy unchanged now. CX-67 is not in the preview push allowlist. At an approved milestone, explicitly run the full preview workflow, including portable/native, Inno build, installed API/native, install/uninstall, manifests and hashes. Build earlier for installer/native packaging, startup paths, runtime redistribution or deployment-sensitive dependency changes. Full installer acceptance requires those exact-head reports; development/native acceptance does not imply it. Release/main-merge authorization remains separate.

## Approved boundary

Approval covers only adding the manually dispatched native compatibility workflow described above. No automatic installer expansion, removal of tests, matrix reduction, release trigger, schema change or paid resource is proposed. Preview 66 remains the installer baseline. Native compatibility results are reported separately and never represented as installer or release acceptance.
