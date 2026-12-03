# CX-67 CI resource separation — owner approved

Preview 66 (`9a0310a`) remains the last validated Windows installer baseline.
Owner explicitly approved the manually dispatched native workflow during CX-67. The implementation adds `v2-native-compatibility.yml`; existing scientific/browser workflows and the default full-installer behavior remain unchanged.

## Development acceptance (every pushed candidate)

Keep `tests.yml` unchanged: all scientific tests, dependency checks, flake8 and bandit on Windows/Ubuntu with Python 3.11/3.13. Keep `v2-browser.yml`'s production build, locked dependencies, JavaScript safety tests and cumulative browser flows. Add feature regression cases to their existing runners, not weaker replacement gates. Continue independent exact-head Claude review. Screenshots and results identify the source commit. A failed scientific or integrity gate blocks development acceptance.

## Native compatibility (relevant desktop/UI/persistence candidates)

New manually dispatched `v2-native-compatibility.yml`, on an explicitly selected branch/commit. Reuse the current Windows preview workflow through its portable-native step: locked web build; existing desktop harness tests; standalone backend bundle; the same pinned WebView2 host; clean-child-PATH HTTP smoke; actual native React/import/zoom/download/persistence/lifecycle tests. Publish source SHA, dependency manifests and smoke reports as a small diagnostic artifact. Do not compile an Inno installer, install/uninstall it, or publish a release. Cancel superseded runs for the same branch. Run this for CX-67 because axis panels and narrow layouts change, then when desktop, viewport, persistence, runtime or dependency changes warrant it.

This retains the bundle build needed by the existing native harness. A future source-mode host would need its own reviewed contract; it is not silently substituted for the packaged-backend check.

## Installer milestone (CX-71 or CX-72)

Leave `v2-windows-preview.yml` and the separate legacy `desktop.yml` policy unchanged now. CX-67 is not in the preview push allowlist. At an approved milestone, explicitly run the full preview workflow, including portable/native, Inno build, installed API/native, install/uninstall, manifests and hashes. Build earlier for installer/native packaging, startup paths, runtime redistribution or deployment-sensitive dependency changes. Full installer acceptance requires those exact-head reports; development/native acceptance does not imply it. Release/main-merge authorization remains separate.

## Approved boundary

Approval covers the manually requested native compatibility workflow described above. No automatic installer expansion, removal of scientific/browser tests, matrix reduction, release trigger, schema change or paid resource is proposed. Preview 66 remains the installer baseline. Native compatibility results are reported separately and never represented as installer or release acceptance.

## Branch-only dispatch entry point

GitHub returned HTTP 404 when dispatching the new workflow on CX-67: a new workflow is not registered until it is present on the default branch. No main merge is authorized. The already registered `v2-windows-preview.yml` therefore exposes a manual boolean `native_compatibility_only` (default false). When explicitly true, it calls the new reusable native workflow and skips the full installer job. When false/omitted, the original full-installer job and every check are unchanged. Existing push triggers and their installer behavior are unchanged. This is the entry point for the approved native-only operation, not a temporary automatic trigger.

Dispatch `v2-windows-preview.yml` on the candidate branch with `native_compatibility_only: true`. Verify the native job runs and the full installer job is skipped. The new native workflow can also be dispatched directly once GitHub registers it. Its `workflow_call` entry point exists only to reuse the same implementation from the registered manual route.
