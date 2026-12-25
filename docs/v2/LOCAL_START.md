# Running VitriFit 2.0 locally (development beta)

The React/FastAPI VitriFit 2.0 workspace is the ongoing development baseline.
The original Streamlit application and its Publication tab remain available
as a legacy compatibility product.

## Windows — quick start

1. Install Python 3.11+ and Node.js 22+ on your development machine.
2. Check out the current source and double-click run_v2.bat.
   After a source update, rebuild with the manual commands below to avoid stale UI assets.
3. The first startup creates a Python virtual environment, installs the
   existing scientific dependencies plus FastAPI, installs the web dependencies
   and builds the React interface. This step needs internet.
4. Open http://127.0.0.1:8000 — all raw data and the SQLite database remain
   on this computer. Subsequent runs do not require internet once dependencies
   and the web bundle are installed.
5. Close the launch terminal to stop the local server.

The existing v1 Streamlit app can be launched separately using run_app.bat.
The two interfaces do not share a live session; the new persistent library is
stored separately.

## Other operating systems / manual developer start

    python -m pip install -r requirements.txt -r requirements-v2.txt
    cd vitrifit2/web
    npm ci
    npm run build
    cd ../..
    python run_v2.py

For hot-reload development instead of production build, start
python run_v2.py in one terminal, then cd vitrifit2/web && npm run dev
in another terminal, and open http://127.0.0.1:5173.

## Data safety

- The application binds to 127.0.0.1:8000 only. There is no login; do not
  deploy the service to a public host or LAN.
- Source/developer mode (run_v2.py): persistent data defaults to
  ~/.vitrifit2; override with VITRIFIT2_DATA_DIR.
- Installed Windows preview: default library is
  %LOCALAPPDATA%/VitriFit2-Preview/library. It deliberately ignores inherited
  VITRIFIT2_DATA_DIR; use the explicit --data-dir argument instead.
- Use the **Download complete local-library backup** link in the Library tab.
  The resulting ZIP contains vitrifit.sqlite3, raw_blobs/<SHA256> and manifest.json.
- Before restoring, use **Verify backup integrity (optional)** in Sample
  Profile, select the ZIP and click **Verify ZIP**. This read-only check
  validates the archive structure, referenced raw-file hashes and SQLite
  integrity; it does not restore anything. A failed verification is a stop
  condition, not permission to repair or ignore a corrupt file.
- Manual recovery (no restore wizard): stop the local services, preserve
  the original workspace unchanged, and extract the *verified, unchanged* ZIP
  into a **new, empty** recovery directory. Never extract over an existing
  workspace or merge two databases. In source/developer mode, set
  VITRIFIT2_DATA_DIR to the recovery directory before starting v2.
  In the installed Windows desktop preview, run explicitly (PowerShell):
  `& "$env:LOCALAPPDATA/Programs/VitriFit2-Preview/desktop/VitriFit2Desktop.exe" --data-dir "C:/path/to/new recovery"`
  (adjust the EXE path if installed elsewhere). The browser compatibility
  launcher, VitriFit2.exe, also supports --data-dir. Preview 52 and earlier
  use VitriFit2.exe instead of the native host.
  Check projects, original files, saved analyses, revisions and figure
  exports before adopting the recovery copy. To return to the original
  workspace, stop v2 and relaunch with the original --data-dir (or normal
  shortcut for the default library); in source mode restore the previous
  VITRIFIT2_DATA_DIR setting.
- DMA & Tensile Studio uses an independent in-memory workspace. **Save to library**
  keeps the project in the research library, and the library ZIP contains every
  saved version. A `.vdma` file that you save yourself is not in the ZIP. A ZIP
  with studio projects has the format `vitrifit2-backup-v4`: older versions refuse
  it. An older version that opens such a library leaves the project files out of
  the backup it makes, so make backups with this version.
- The library ZIP covers persistent library records and their raw blobs;
  it is not a backup of all transient UI state. For FTIR, separately use
  **Save FTIR session** (pinned original bytes and settings), retain the
  raw input files and **Download exact result JSON**. Reopening the session
  reparses the spectra; analysis selections and results are not restored.
  For TGA, retain the original input and **Download exact result JSON**;
  TGA is currently stateless, not a stored library analysis.
- Do not share backup ZIPs or FTIR sessions publicly: they contain raw
  data. Integrity verification does not authenticate or encrypt them.
- Keep independent offline backups, especially before upgrading the software.
- Editing a curve produces masks and revisions, never destructive changes to
  the original uploaded file. A new edit flags earlier fitting runs as stale.
- Inputs are subject to current parser limitations: CSV/TXT/XLS/XLSX, wide
  relaxation time/modulus data (canonical seconds/MPa/°C). Genuine legacy BIFF XLS
  workbooks are supported with xlrd; renamed/invalid XLS files are rejected.
  The Sample Profile and guided DMA/DSC workspaces have their own explicit
  import settings and file/row-selection limitations. Do not assume every
  modality handles the same formats.

## Current feature status

Implemented in the current development workspace: persistent projects,
samples, specimens, immutable uploads and revision-pinned relaxation fits;
saved comparisons, presets and Figure Composer compositions/templates
(including explicitly pinned guided thermal windows);
saved guided DMA/DSC window analyses, actuation/stability reports, legacy
thermal and tensile workflows; separate FTIR and TGA candidate workspaces;
Quick Analysis → DMA & Tensile Studio for the recovered multi-specimen workflow.
See [mechanical integration](../MECHANICAL_STUDIO_INTEGRATION.md).
A Windows installer preview is available through the branch CI, subject
to the exact artifact's test results.

Still incomplete: representative instrument-file acceptance, full v1
publication parity, guided thermal quantitative Material Matrix integration,
integrated FTIR/TGA persistence and a restore wizard. See
[CX-51 backup and publication acceptance](CX51_BACKUP_ACCEPTANCE.md) and
[CX-52 guided thermal publication](CX52_GUIDED_PUBLICATION.md).

Do not replace v1 for production publication work until the parity matrix
in PUBLICATION_PARITY.md is checked.

See [Import Preview](IMPORT_PREVIEW.md) for file review and scientific integrity rules.
