# Owner test, VitriFit 2.1 Owner Preview 5

Use copies of real files. Keep the Preview 3 or 4 installer as the way back.

1. Download a library backup in the installed version. Compare the SHA-256 of the setup file with the pull request.
2. Install and start **VitriFit 2.1 Owner Preview (separate test library)**. The page shows `2.1.0-owner-preview.5` and the commit of `source-commit.txt`.
3. Import several relaxation files at once, one named like `film_140ºC-160C`. It must ask for the temperature. Check every temperature, then fit and calculate Arrhenius. Compare one τ and Ea with your own earlier result.
4. Open a copy of a DMA & Tensile project. Untick a curve and at once press Send, an export format and Save project. Check the curves in each result.
5. In two windows open the studio. Start a new project in one. Save in the other: it must refuse and say why.
6. Add a protocol, a correction or a cyclic test and save. Open that file in 2.0 (a copy): it must refuse. Then press "Contains 2.1-only parts", save the copy for 2.0 and open it there.
7. Build a five-panel figure with a three-axis plot. Undo, close without saving, reopen, save, export SVG, PDF, PNG and TIFF. Open the files in the programs you use.
8. Make a histogram of times in h and in ms. The counts must agree.
9. Change a source sheet. Its result must say Stale.
10. Open a copy of a project from an earlier preview that holds a DMA hold or a tangent modulus. The page must name them as outdated. In Protocols, Saved analyses, press Review & confirm. In Tensile methods, press Apply to this specimen. Compare the values with those you noted: a small change is expected when a window ends exactly on a measured row.
11. Make a hold whose end is a measured time, for example 0.1 min + 4.1 min. The 4.2 min row must be the last row.
12. Repeat 3 and 7 at Windows scaling 125 and 150 %.
