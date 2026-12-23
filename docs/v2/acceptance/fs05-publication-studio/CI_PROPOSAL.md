# Browser checks for Figure Studio in CI (P2-14)

Proposal only. No workflow file is changed.

**Gap.** `v2-browser.yml` opens Figure Studio only in the guided publication check. Editing, layout, saved versions and exports are tested by hand-started scripts. Two older scripts failed unnoticed after CP4 for this reason: a button and a section had changed. Both are corrected in CP6.

**Proposed job.** Beside the present one, in the same file, so that no run is started twice. It reuses the same triggers.

```yaml
  figure-studio:
    runs-on: ubuntu-latest
    timeout-minutes: 12
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with: {node-version: '22'}
      - run: npm ci --no-audit --no-fund && npm run build
        working-directory: vitrifit2/web
      - uses: actions/setup-python@v5
        with: {python-version: '3.12', cache: pip}
      - run: python -m pip install -r requirements.txt -r requirements-v2.txt playwright==1.62.0
      - run: python -m playwright install --with-deps chromium
      - name: Exercise Figure Studio
        run: |
          for part in editing library layout calculated_editing calculated_library; do
            python -m validation.fs05_studio_browser $part
          done
          python -m validation.fs04_publication_browser transfer
          python -m validation.fs01_figure_browser
```

The path filters need `validation/fs0*_browser.py` as well.

| Part | Protects | Time here |
|---|---|---|
| `editing` | Clicks without change, dragging, limits, undo | 39 s |
| `library` | Versions, failed and outdated saves, delete, restore | 26 s |
| `layout` | Shared legend, plot area in mm, marker spacing | 38 s |
| `calculated_editing`, `calculated_library` | The same for saved fits | 17 s, 23 s |
| `fs04 transfer` | Stored values reach the figure unchanged | 26 s |
| `fs01` | Workbook, relaxation and kinetics to an export | 22 s |

Times are from this container with three checks at once. A GitHub runner was not measured. Together about 3.5 minutes, plus installation.

**Left out on purpose.** `exports` needs LibreOffice and Poppler for its full value. FS-02, FS-03 and the other FS-04 parts overlap with the ones above. Run them by hand before a release.

**Waiting.** The FS-05 script waits for the last preview reply, not for a time. The FS-04 script still has four fixed waits. No retry is proposed: a failure should be seen.
