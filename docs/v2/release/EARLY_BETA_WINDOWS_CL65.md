# VitriFit Studio: Windows Early Beta (CL-65)

> **EARLY BETA: personal testing only, pending independent review.**
> This build is not reviewed or approved and is not a release. Do not use it for research data you cannot afford to lose. Test only with synthetic data or **copies** of your files, in a **separate test library**.

## Owner decisions applied

- **B-5:** standalone FTIR/TGA Quick Analysis is accepted for Beta 1. **Its results are not saved** to the library or to backups; export them yourself.
- **B-6:** Preview 66 upgrade compatibility is preserved (same product and default library). Early Beta testing uses an **isolated test library** and must **never modify the production research library**. Steps 1 and 4 below enforce this.

## Build

| Item | Value |
|---|---|
| Source commit | `6ee211a6e7124a8ff2c8e2bc02d3eaafaf455411` (frozen Beta 1 candidate; `claude/cl-63-specimen-relaxation`) |
| Workflow run | [47368289549](https://github.com/khoabui0311-dev/K-Vitrimer-Analysis/actions/runs/47368289549), succeeded 2026-12-04 15:45–15:54 UTC; artifact [15859330243](https://github.com/khoabui0311-dev/K-Vitrimer-Analysis/actions/runs/47368289549/artifacts/15859330243) (sign-in required; expires 2027-03-04) (`v2-windows-preview.yml`, one manual dispatch) |
| Artifact | `VitriFit2-Windows-Preview-x64` → `VitriFit2_Preview_Setup_x64.exe` |
| SHA-256 | Setup EXE: listed in `VitriFit2_Preview_Setup_x64.exe.sha256` inside the artifact. The workflow does not print it to the job log, and this QA container cannot download artifacts because its network policy blocks GitHub's artifact storage, so it is **not independently quoted here**. Artifact ZIP digest (from GitHub): `sha256:0148701ea13654fd1ee5d460f429c685f7f9e64384f7ce49cdbae5dcc2f7a4f6` |
| Installer metadata | Unchanged from the existing workflow: product "VitriFit 2 Preview", version string `2.0.0-preview.66`, per-user, unsigned. The Early Beta label lives in this document and on issue #6, not in the installer metadata, because changing the workflow or installer was out of scope. |

## What the build verified on a clean Windows runner (synthetic data)

Each check below is quoted from the job log of run 47368289549, which checked out `6ee211a`:

| Gate | Result |
|---|---|
| Desktop unit tests (clean-PATH environment, desktop host, native smoke harness) | 24 tests OK. The `"ok": false` printed in this step is an intentionally simulated failure case (`desktop_v2/test_native_smoke.py`). |
| Portable bundle: executable/server smoke (`desktop_v2/smoke.py`), with no Python on PATH | PASS. Covers health, JS assets, project/sample persistence across restart, FTIR import, DMA/DSC workspace, TGA, foreign Origin file, data-dir isolation. |
| Portable bundle: native WebView2 (`desktop_v2/native_smoke.py`) | PASS. Actual React UI in a native window, project persistence, backup ZIP and blob download, local service shutdown, test-profile cleanup. |
| Inno Setup compile | Succeeded. |
| Silent install, then the same two smokes on the **installed** copy | PASS (server 15:53:32, native 15:53:47 UTC). |
| Uninstall | Succeeded. |
| Restore on Windows | **Not exercised by CI.** Manual step 6 below. |

Every CI smoke used a disposable, explicitly passed data directory, never `%LOCALAPPDATA%\VitriFit2-Preview\library`.

## Installation (Windows 10/11 x64, no administrator rights needed)

1. **Protect your existing library first.** This installer shares its product ID and default library with VitriFit 2 Preview: `%LOCALAPPDATA%\VitriFit2-Preview\library`. If that folder exists, close VitriFit and copy the whole folder somewhere safe. The **Start Menu shortcut opens that default library**, and the beta adds new tables and triggers to any library it opens. The changes are additive, but they are still changes.
2. Download the artifact ZIP from the workflow run (you must be signed in to GitHub). Extract it, and check the checksum in PowerShell:
   ```powershell
   (Get-FileHash .\VitriFit2_Preview_Setup_x64.exe -Algorithm SHA256).Hash.ToLower()
   ```
   It must equal the hash in `VitriFit2_Preview_Setup_x64.exe.sha256` from the same ZIP. Also check the downloaded ZIP: `(Get-FileHash .\VitriFit2-Windows-Preview-x64.zip -Algorithm SHA256).Hash.ToLower()` must be `0148701ea13654fd1ee5d460f429c685f7f9e64384f7ce49cdbae5dcc2f7a4f6`. Please post the EXE hash on issue #6.
3. Run `VitriFit2_Preview_Setup_x64.exe`. Windows SmartScreen may warn about an unknown publisher because the build is unsigned: choose *More info* → *Run anyway*. It installs per user to `%LOCALAPPDATA%\Programs\VitriFit2-Preview`. An existing Preview installation is upgraded in place: its program files are replaced, and its library is not touched by the installer.
4. **Start the beta only against a separate test library.** Do not use the Start Menu shortcut. Instead, run this in PowerShell:
   ```powershell
   & "$env:LOCALAPPDATA\Programs\VitriFit2-Preview\desktop\VitriFit2Desktop.exe" --data-dir "$env:USERPROFILE\VitriFit-EarlyBeta-Test"
   ```
   The folder is created if it is missing. To make a shortcut, put that full command line in the shortcut target.
5. Work through the lab test plan in `docs/v2/release/BETA1_RC_HANDOVER.md` §7, using that test library.
6. **Backup and restore check** (not exercised by the Windows CI; do it manually):
   1. Overview → *Download complete local-library backup*.
   2. *Restore a backup into a new library*: verify the ZIP, then enter a **new empty** folder such as `%USERPROFILE%\VitriFit-EarlyBeta-Restored` and confirm.
   3. Close the app and reopen it with `--data-dir` pointing at the restored folder. Check that your records are there.
7. **Uninstall:** Settings → Apps → *VitriFit 2 Preview* → Uninstall. Program files are removed; library folders, including the test folders, are kept. Delete the test folders yourself when you are done.

## Known limitations

- **Not reviewed:** independent review by Codex (R1) and lab UAT (R5) are pending. See `BETA1_RC_HANDOVER.md` §3–4.
- Restore was verified on Linux (CL-54, CL-55, CL-61, CL-62B and CL-63 tests). The Windows CI verified the backup download but **not restore**, so do step 6.
- The installer is unsigned, and its metadata still says "Preview 66" (see above).
- Uses the same default library and product ID as Preview, so read step 1.
- Aggregation is disabled. Comparisons are descriptive.
- **FTIR and TGA in Quick Analysis are not saved** to the library or backup (G5; accepted for Beta 1 under B-5). Export results before closing.
- Relaxation curves are linked to specimens after import.
- Requires the Microsoft Edge WebView2 runtime, which is included in current Windows 10/11. Port 8000 must be free.
- The artifact lives on a **public** repository's workflow run. It is not a release, but any signed-in GitHub user who finds the run can download it. Actions keeps artifacts for 90 days by default. The owner can delete the artifact from the run page after downloading.
