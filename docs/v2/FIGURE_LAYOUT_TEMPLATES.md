# Portable figure layout templates

The Publication Figure Composer can save and reuse the structure of a
multi-panel figure independently of its selected measurements. A template is
not a saved figure composition, result, or analysis receipt.

1. Build a layout (one to six panels, one to three columns), choosing panel
   types, axes, legend settings, kinetic model/policy and publication style.
2. Save a named layout template. It does not require a completed render.
3. Apply a template to a new draft, confirming replacement of the current
   draft selections. Explicitly select new fits, advanced sessions or
   supported saved measurement analyses for every panel.
4. Preview and save the new composition normally, with its own source
   provenance. The original saved composition and template are unchanged.

Templates preserve validated style and layout only. Run, session and
measurement-analysis IDs, per-sample kinetic windows, raw observations,
and automatically generated specimen labels are excluded. User-entered
template names and font names are retained: avoid confidential wording in
a template intended for sharing.

## Transfer and persistence

The JSON export is a versioned envelope:

```json
{"format":"vitrifit-layout-template","version":1,"name":"Example","design":{}}
```

Here the empty design is illustrative; valid files must contain a supported
panel structure and style. Import validates that structure, strips source
identities again and creates a new local template ID. It does not import
analysis data or edit a prior template. Templates live in the workspace
SQLite database and travel with its standard backup. The JSON file is
useful when exchanging layouts between workspaces.

- GET /api/figure-templates (metadata)
- POST /api/figure-templates (save layout from composer design)
- GET /api/figure-templates/{id}
- GET /api/figure-templates/{id}/export
- POST /api/figure-templates/import

Preview remains deliberately unavailable until valid sources are selected.
The raster export selector excludes DPI choices above the 40-million-pixel
limit using the saved figure dimensions; TIFF/CMYK and vector-format
restrictions are evaluated using the saved composition, not unsaved draft
style. The existing scientific render/export checks remain authoritative.

The material panels in this version still consume only the existing
versioned specimen analyses. New thermal-workspace records require a
separately reviewed adapter; they are not silently treated as legacy data.
