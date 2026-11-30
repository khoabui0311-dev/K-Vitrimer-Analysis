# VitriFit 2 React/FastAPI Windows preview (CX-30)

This is a separate experimental bundle, not the existing Streamlit RC desktop
product. The new Windows build workflow uses x64 Python 3.13 on the build machine,
PyInstaller onedir and the reviewed Inno Setup tool. Python, Node, pip, and
internet are not intended to be required on the user's machine.

The new installer has a distinct product ID/name, installs per user, and keeps
data under %LOCALAPPDATA%/VitriFit2-Preview/library. It does not adopt the old
desktop or ZIP beta library. Uninstall removes installed program files, not
the separately located library. No automatic migration; keep backups.
Launch the Start Menu entry. Its console window manages a service at
127.0.0.1:8000 and opens the browser after startup. Close the window or Ctrl+C
to stop. A busy port is refused; do not expose the service to a network.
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
