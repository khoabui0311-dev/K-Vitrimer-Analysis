# VitriFit 2.1 final candidate: resolved and deferred

Working checkpoint of the final branch. Base: #72 `0fedb5d` (Owner Preview 3, kept as fallback). Also in: #66 `0584b22` (tooling) and #73 (export and save of the current ticks).
All tests are self-checks by the author. Rows marked **Q** change numbers, units, comparisons or saved data: **independent qualification pending**.

## Resolved

| Area | What was wrong | Now | Evidence |
|---|---|---|---|
| CP1 | Save, Send and export could use older ticks (#73, review 8063623301) | Every file is compared with the screen. A difference is told, also when the second store fails | `validation/studio_export_browser.py` |
| CP1 **Q** | A late request of project 1 changed project 2 (F3 / S2) | Each open project has an identity. Requests of another project are refused with 409 and a reason, in both servers | parts `late_project`, `two_pages`, `store`; `tests/test_studio_figure_selection.py` |
| CP1 **Q** | `140ºC-160C`, `140oC_160C`, `140celsius 160C` were read as one temperature (F1) | They are asked about, never filled in | `tests/js/workbook_import_proposals.test.mjs` |
| CP3 **Q** | Holds that drift in opposite directions were pooled; a sample could count twice; partial coverage was silent | Compared at both ends; refused; told | `tests/test_dma_protocols.py` |
| CP3 | Protocol results could not go to Figure Studio | Saved and current ones can, with their record | transfer part `protocol` |
| CP4 **Q** | Histogram counts in h and min could differ from the same data in ms or s | Times that are whole milliseconds are compared as such. Older figures tell when their counts change | `tests/test_final_21_figures.py` |
| CP4 | Single points between gaps vanish on a line without markers; equal names in the shared legend; caps counted as points (P2-18, P2-19) | Told; numbered; counted as error bars | same file |
| CP6 **Q** | 2.0 opened a 2.1 `.vdma` and dropped protocols, corrections and cyclic tests on save | 2.0 refuses such a file. A copy for 2.0 is a separate file that lists what it leaves out | `tests/test_project_safety.py`, checked with the 2.0 code of `develop` |
