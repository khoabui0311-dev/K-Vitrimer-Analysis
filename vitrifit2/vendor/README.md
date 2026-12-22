# Vendored Library tools

Unmodified single-file copies from the KPA Library toolbox at commit `92b4a69283449edbbfc369d28bdcd2123c34b994`. [pins.json](pins.json) holds the
Git blob of each file and `tests/test_thermal_library.py` checks them.
FTIR-CORE-01 comes from commit `510f9a8e3cba13c3fbb261a31f921786dcfa474a`.

| File | Library ID | Used by |
|---|---|---|
| `kpa_tga.py` | TGA-CORE-01 (experimental) | `tga_onset_core`, `tga_maxdtg_onset`, `tga_mass_loss_steps`, `numeric_tga`, `tga_workspace` |
| `kpa_dsc.py` | DSC-CORE-01 (experimental) | `thermal_analysis`, `linear_peak`, `numeric_thermal` |
| `kpa_ftir.py` | FTIR-CORE-01 (experimental) | `ftir_band_analysis`, `ftir_band_ratio`, `numeric_ftir` |

Do not edit these files. Fix the component in the Library, regenerate the toolbox file, copy it here and update
the pins. Mechanical Studio keeps its own copies under `vitrifit_dma/vendor/`.
DSC-CORE-01 comes from commit `ebd3c51bbd19463369be06b394139b0f1aabe34b`.
