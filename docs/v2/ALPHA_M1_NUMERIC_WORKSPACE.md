# Structural Alpha M1 — generic numeric workspace (CHP-ASSEMBLY-01)

Disposable assembly on CL68 `03f726b`. Not a release. No scientific method runs here.

## Start (disposable library only)

    cd vitrifit2/web && npm ci && npm run build && cd ../..
    VITRIFIT2_DATA_DIR=/path/to/new/disposable-library python run_alpha.py

Open http://127.0.0.1:8000. The alpha refuses to start without `VITRIFIT2_DATA_DIR`
and refuses the default `~/.vitrifit2`. `python run_v2.py` still starts the full CL68 app.

## What is supported

- **Quick Analysis → Numeric data** and **Research Workspace → sample → Open numeric data**
  open the same `NumericWorkspace` component. Quick data stays unsaved until a project
  and sample are chosen.
- Three input routes producing one payload: CSV template, paste, manual entry.
- Plot X / Y1 / Y2 with the existing Axis Properties and ScientificPlot. Units are shown
  as declared; different units on one axis are refused. Registered unit groups (for
  example s/min/h, Pa/kPa/MPa/GPa) keep their existing display conversion; any other unit
  is identity-only.
- Save: every save is a new immutable row (`generic_datasets`, SQLite UPDATE/DELETE
  triggers). The exact CSV bytes, or a JSON snapshot of pasted/manual cells, are kept as a
  content-addressed raw blob.
- Export CSV (in the template format; it re-imports to the identical payload) and SVG.
- Backup / verify / restore. A library holding generic datasets is archived as
  `vitrifit2-backup-v3-alpha-generic`. CL68 and earlier readers refuse it ("Unsupported
  backup format"). The new reader refuses an older-format label that contains generic datasets,
  a count mismatch or a payload hash mismatch.

## CSV template `vitrifit-numeric-table-v1`

    format,vitrifit-numeric-table-v1
    column_id,time,modulus,temperature
    name,Time,Relaxation modulus,Temperature
    unit,s,MPa,°C
    data
    0,1.25,100
    10,1.0,100

- UTF-8. 2–12 columns; IDs `[a-z][a-z0-9_]*`, unique. Every column needs a name and an
  explicit unit (`1` for dimensionless). No commas inside names or units.
- At least 2 rows, at most 100000. Every row has exactly one value per column. Values are
  plain decimal or scientific notation. Empty cells, `nan`, `inf`, `1_000`, decimal commas
  and surrounding spaces are refused. Row order is kept. Nothing is converted, sorted or repaired.
- Paste: one row per line, tab- or comma-separated, no header; the columns are declared in the form.

## Server routes (everything else is not registered: 404)

`GET /api/health`, `GET /api/backup`, `GET|POST /api/projects`,
`GET|POST /api/projects/{id}/samples`, `POST /api/v2/backup/verify`,
`POST /api/v2/backup/restore`, `/api/generic-datasets/*`.
