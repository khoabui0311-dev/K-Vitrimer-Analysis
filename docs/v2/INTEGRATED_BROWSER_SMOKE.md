# Opt-in integrated browser acceptance (CL-08)

Pin under test: the runtime of integrated PR #26, `26e3f543076bb8b79cce1b42f65eafe9d9fb0294`. This harness is validation-only; no application source, workflow, schema or product dependency changes. It is not a release or M1 gate override.

## Prerequisites

On a machine with the existing VitriFit v2 Python dependencies, a built `vitrifit2/web/dist/` matching the checked-out code, Playwright installed as a validation tool and an existing working Chromium binary, run from the repository root:

```sh
python validation/integrated_browser_smoke.py
# To specify an already installed browser:
python validation/integrated_browser_smoke.py --browser-executable /path/to/chromium
# HTTP-only checks (does NOT pass the browser gate):
python validation/integrated_browser_smoke.py --backend-only
```

No automatic package/browser install or remote services. Use only an environment with existing approved dependencies and free resources. The harness creates an isolated temporary workspace, seeds **synthetic** specimen records, starts the real app on loopback and always terminates that server; it will never read or modify the user's existing workspace. Browser requests outside that loopback origin are aborted and recorded.

The seeded fixture uses real persistence and method workflows: DSC legacy record and distinct Tg midpoint 70 °C; DMA Tα 90 °C; two nonalphabetical workbook sheets, stability retention 50%; saved legacy DSC publication figure. HTTP checks exercise the actual API, provenance separation, reproducibility, PNG export and verified backup. The browser pass additionally requires navigating all five workspaces at 1440 and 390 px, opening saved thermal records and verifying them, reopening saved actuation/stability and source-order evidence, legacy material catalog and saved figure image. Check page/console errors, HTTP failures, blocked external requests; horizontal overflow is reported for review, not a claim of mobile UI parity. This is not a complete real-data, accessibility, scientific or publication visual-parity test.

Exit status: 0 for completed requested checks (explicitly `NOT RUN` for browser in backend-only mode), 2 for missing build/browser prerequisite, nonzero for failed assertion or unexpected error. Do not treat absent browser execution, backend-only, or Vite build as a real-browser pass. A browser run can expose selector, rendering and other issues requiring fixes; until actually executed the browser portion is unverified.

Local evidence on the #26 runtime with cached Vite build: backend-only PASS; actual Chromium missing. No private raw data or network installs. Claude's CL-08 environment has Chromium but lacked FastAPI, HTTP and built web dependencies, so no combined browser pass from either agent at this writing.
