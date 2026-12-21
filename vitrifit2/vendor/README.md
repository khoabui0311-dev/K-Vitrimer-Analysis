# Vendored Library thermal tools

Unmodified single-file copies from the KPA Library toolbox at commit `0ac769ba44589820b7a2c87be93c15e2361e9a68`. [pins.json](pins.json) holds the
Git blob of each file and `tests/test_thermal_library.py` checks them.

| File | Library ID | Used by |
|---|---|---|
| `kpa_tga.py` | TGA-CORE-01 (experimental) | `tga_onset_core`, `tga_maxdtg_onset`, `tga_mass_loss_steps`, `numeric_tga`, `tga_workspace` |
| `kpa_dsc.py` | DSC-CORE-01 (experimental) | `thermal_analysis`, `linear_peak`, `numeric_thermal` |

Do not edit these files. Fix the component in the Library, regenerate the toolbox file, copy it here and update
the pins. Mechanical Studio keeps its own copies under `vitrifit_dma/vendor/`.
