# KPA Unified Research Workspace — agent execution pack
Version 0.2 / 2026-12-14 / DRAFT — documentation only. Existing VitriFit development freeze remains in force. No implementation authorized by this pack.
 
## Read order
1. ROADMAP.md (scope and dependency gates)
2. SOURCE-MANIFEST.md or source-manifest.json (38 reusable asset groups, exact source anchors)
3. GRAPH-INTERACTION.md (implementation mechanism and corrections)
4. ACCEPTANCE.md (27 tests including deferred)
5. AGENT-RUNBOOK.md (execution and evidence rules)
6. STATUS.json (machine-readable current state)

## Pinned baseline
- SciPlotStudio: https://github.com/lephong2810/SciPlotStudio/tree/cde89d0d2f2ee3c50e449568f6ef6c90f54ad1ba ; tree 02b2cc1cafacfd57fd4988f43b5878550a47bd18
- VitriFit: https://github.com/khoabui0311-dev/K-Vitrimer-Analysis/tree/7b1631be22b9ef6b027846a0dd77adb9e3ad62e6 ; tree aef2e0a686e8fc7f6b96c5766b9d7033fb3536b2, branch consolidation/m2-r
- TH02 is not accepted; do not merge. No change to source repositories or baseline required for planning.
- Verified upstream blob IDs: app.js 0ad96d9d5a5f4f9bca1f38aad4d2f505868471f6; studio.py 86d158dad60f72b1d516710ff12f722371f847f6; sciplot.py 04b864caee5f7515d1060f2ddc87a50bab8e5351; glue.py d75ff9cc7cbb22455fcb7d00cc85243f8810cd2d; LICENSE 53ef6c58bb3c1b5656a515343601580d34b04f6d.
- Target verified blobs: workbookModel.ts 6f0ff811ebc756d274508622386ef66f0c01008e; WorkbookGrid.tsx a9af89909d173787c7c9b70945feae075af2e99e; AxisProperties.tsx 81f9d9a93a8dd08434484cb0dc83108163166fce; numeric_dataset.py 520109b8886f7db822250b359e21b0050f82a0c0; numeric_api.py c58033f2d6447d645c1f9ad7a0efeb5a1c1f1daf.
- MIT copyright (c) 2026 Lê Hoài Phong: preserve full LICENSE in any substantial port, document upstream path/commit and modifications; THIRD_PARTY_NOTICES.md and separately licensed Liberation fonts; do not copy font binaries unless separately necessary. No third-party code copied by this pack.
- Source analysis is static; no runtime/integration tests or renderer performance measurements yet. Source ranges are navigation anchors; extraction requires resolving helper dependencies. Architectural choices, acceptance targets and destination paths marked proposed require owner approval.
