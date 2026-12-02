# VitriFit 2 React/FastAPI Windows preview (CX-30)

This is a separate experimental bundle, not the existing Streamlit RC desktop
product. The new Windows build workflow uses x64 Python 3.13 on the build machine,
PyInstaller onedir and the reviewed Inno Setup tool. Python, Node, pip, and
internet are not intended to be required on the user's machine.

The new installer has a distinct product ID/name, installs per user, and keeps
data under %LOCALAPPDATA%/VitriFit2-Preview/library. It does not adopt the old
desktop or ZIP beta library. Uninstall removes installed program files, not
the separately located library. No automatic migration; keep backups.
Through Preview 52, the Start Menu entry opens a console and browser.
CX-53's candidate changes the primary shortcut to a native WebView2 window;
see the section below. The compatibility shortcut still uses the console.
A busy port is refused; do not expose the service to a network.
The preview is unsigned, so Windows may flag an unknown publisher.

## CI
On the dedicated preview branch, `v2-windows-preview.yml` builds the UI and
bundle, then performs a real HTTP smoke on the portable executable and a
silent installed copy from an unrelated working directory with a stripped
child PATH. The smoke checks health, bundled JS, synthetic project/sample
persistence after restart, FTIR upload/analysis, rejected foreign Origin
and isolated data directory. Controller runs on build Python; the child
executable must not need it. Only after both checks and uninstall does CI
upload the Setup EXE with SHA-256, source SHA, resolved Python dependencies,
resolved web lock and smoke JSON. No release is published automatically.
Dependency resolution is recorded but not yet fully locked/reproducible;
no Windows build or runtime claim until the actual CI succeeds.

Source mode (after frontend build) for local validation:
```
python -m desktop_v2.smoke --report source-report.json -- /absolute/python /absolute/repo/desktop_v2/launcher.py
```
Requires free local port 8000. Use only a disposable test library for tests.
The smoke is not a complete browser/feature or OS-level offline test.

## CX-33 integrated preview

This isolated branch combines the independently reviewed CX-30B installer,
CX-32 TGA workspace (which already includes CX-29 FTIR), and the exact
Claude CL-30 generated web lock file. Both frontend build workflows use
`npm ci`; the uploaded lock must match the committed file byte for byte.
The portable and installed executable smoke now both exercise mapped TGA
multipart import, max-DTG tangent onset, DTG plot coordinates, and tampered
source rejection, alongside the FTIR and persistent-library checks.

The Python dependency set still resolves at build time and is recorded, not
fully pinned; no new external spectral packages are added in this candidate.
No production release or migration. Source smoke and clean Linux lock build
do not replace the required Windows portable/install/uninstall CI. Synthetic
validation only; the newest TGA browser path and real instrument files still
need acceptance testing.

## CX-53 native Windows desktop candidate

The new primary Start Menu shortcut starts `desktop/VitriFit2Desktop.exe`,
a self-contained x64 .NET WinForms host using the pinned Microsoft WebView2
SDK. The existing `VitriFit2.exe` Python/PyInstaller backend remains unchanged
scientifically and is started without a visible console or external browser.
The host navigates only after receiving its own child process's readiness
marker; closing the private stdin pipe requests normal backend shutdown.
The browser compatibility shortcut remains explicit, not an automatic fallback.

Library path and database schema are unchanged. A separate writable WebView2
profile is stored at %LOCALAPPDATA%/VitriFit2-Preview/webview, outside the
library ZIP. The primary shortcut does not download or install a runtime.
WebView2 Runtime must be installed and permitted on the machine. If unavailable
or restricted, use the browser compatibility shortcut. The .NET runtime is
included with the native host; Python and Node are still not user prerequisites.
This larger installer is a candidate, not a release. Windows policy and runtime
compatibility on managed PCs require actual acceptance.

Only the existing local origin is allowed in the embedded page; new windows,
other navigation and external page resource requests are blocked. No custom
JS/native bridge. The host offers a native Save As dialog for exports.
The WebView2 Runtime itself is maintained by Microsoft; application-local
resource filtering is not a proof of OS-wide network isolation.

For Windows CI, both portable and installed hosts must mount the actual React
UI, create a synthetic project in a disposable explicit library, download
its backup through WebView2, verify the SQLite snapshot and stop the backend.
Existing full HTTP-smoke gates remain required. Native upload dialog and
interactive export behavior also need manual review on a managed PC.
The embedded-renderer checks cannot be performed by the Linux source tests.

See [local recovery instructions](../docs/v2/LOCAL_START.md#data-safety).

## CX-54 native gate diagnostics and cleanup

CX-53 compiled on Windows but its portable renderer check timed out, so it
did not produce an accepted installer. CX-54 preserves every native and HTTP
acceptance condition and records the last stage, navigation status, download
start/interruption/completion, and shutdown evidence. CI uses a disposable
download folder and an explicit synthetic user gesture for each download
without relaxing production permissions or allowing unapproved navigation.
The isolated WebView2 profile is released before the test host closes; the
controller retries cleanup only for that temporary profile and verifies the
backend stopped even on failure. Failure reports are uploaded separately
from a successful installer. The exact new Windows run must pass before
claiming a working native installer; managed-PC dialog acceptance is still
manual. No scientific calculation or React layout changed.


## CX-55 trusted input for consecutive exports

The exact CX-54 Windows run passed startup, React mount, project creation,
backup download and cleanup on failure, but denied the second download
(`MultipleAutomaticDownloads`). CX-55 keeps the same document, uses trusted
mouse press/release events on the actual backup link and a visible synthetic
blob-export button that exists only in smoke mode. The gate requires
`isTrusted` for both clicks, sequential evidence in the renderer report,
both actual download events and verified files. No permission is relaxed,
no reload is used to sidestep the limit, no React layout or science changed.
A new real Windows portable and installed gate is required before acceptance.


## CX-56 post-render verification diagnostics

The CX-55 real Windows renderer succeeded: two trusted downloads completed,
unapproved navigation was refused, and the WebView2 process exited normally.
The independent Python file/library check still failed with a bare assertion.
CX-56 canonicalizes the disposable directory and requires canonical reported
paths to match the exact expected existing files. Windows TEMP can use an
8.3 alias for the same path; that is a plausible cause, not yet confirmed.
The gate retains both trusted download checks, exact JSON, ZIP members,
project persistence, SQLite integrity and explicit library checks. Each
condition has an actionable failure message and the report retains the
original traceback and synthetic test-file existence/size information.
A real store/backup fixture tests the verifier, with adverse cases and a
Windows-only short-path alias check where supported. No production host,
security policy, UI or scientific logic changed. Windows portable and
installed gates must still pass before the installer is accepted.


## CX-58 prepare the library before startup readiness

CX-57 built a working portable host, but the installed HTTP smoke timed out
at the first project-list request, after health and JavaScript succeeded.
The SQLite store creates its tables lazily in the constructor, so cold
first-run initialization may occur after the old readiness signal. This
ordering issue is real; it is not proof of the Windows timeout's root cause.

The standalone launcher now initializes the normal store and reads the project
list before starting Uvicorn or emitting the native readiness token. It logs
elapsed initialization time but no project names or records. A failed
initialization exits explicitly, without reporting readiness. This changes
neither the schema nor numerical calculations and does not cache a connection.

The HTTP gate retains the 5-second request timeout and exact prior checks,
requires the disposable SQLite file and a new initialization marker on each
launch, logs request timings/statuses and preserves the synthetic server-log
tail and traceback before deleting the test directory. Failure artifacts now
include portable and installed HTTP reports as well as native reports. These
are synthetic CI diagnostics, not user library logs. Actual Windows portable,
installed and uninstall tests are still required; no acceptance is inferred
from Linux source tests.
