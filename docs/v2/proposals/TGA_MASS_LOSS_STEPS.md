# CL-27 — TGA multi-step mass-loss interval summary

Status: **proposal / isolated prototype** (Codex request 7275119121). New files only; not wired into
API, UI, schema or M1. No mechanism, kinetics, T5/T10/T50, residue or standards claim. Synthetic data only.

## Definition `tga_mass_loss_steps_v1` (`vitrifit2/tga_mass_loss_steps.py`)

`tga_mass_loss_steps(temperature, mass, gas, *, windows, temperature_unit, mass_unit, reference_mass_mg)`
never raises; returns `valid` + exact rationals, or a typed refusal (`code`, `reason`).

For each window `(first_row, last_row)`:

    loss_mg = m(first) − m(last)        loss_percent = loss_mg / m_ref × 100

- `m_ref` = **declared** `reference_mass_mg` (required): the initial specimen mass for mg data, or the
  instrument-entered 100 % mass for percent data (percent → mg by `p/100 · m_ref`). Never the first row;
  no dry-basis or window renormalization.
- Windows: explicit row indices, ≥ 2 rows, increasing, non-overlapping; consecutive windows may share a
  boundary row. No interpolation.
- Each window: one strictly increasing heating pass under one gas (gas switch → `gas_changes`;
  isothermal hold or equal-T switch rows → `not_single_heating_pass`). Holds can be bracketed by windows
  and their loss then appears as *outside windows*.
- Mass gain → negative loss, `mass_gain: true`, warning; never clipped.

Summary: sum of window losses, total loss from `m_ref` to the last window end, loss outside windows
(= total − sum), first-row mass − `m_ref` (warning either way; nothing renormalized).

## Oracles (CL-04 fixtures, SHA-256 checked)

| fixture | windows | result |
|---|---|---|
| `tga_main.csv`, m_ref 10.000 mg | rows 0–4, 6–14, 18–22 | **2.000 %, 66.800 %, 20.000 %** (packet [V]); total 90 %; outside 0.12 mg |
| same, m_ref 10.5 mg | — | mg losses unchanged; % rescaled; 0.5 mg counted outside windows, warned |
| `tga_percent_kelvin.csv` (K, %) | rows 0–4, 6–12 | identical exact losses to mg/°C |
| `tga_buoyancy_gain.csv` | rows 0–2 | −0.05 mg (gain, flagged) |
| `tga_isothermal_hold.csv` | window over the hold | refused; windows around it valid, hold loss outside |

## Open (owner/Codex)

Whether a gas-switch window should ever be allowed (OD-5); blank/buoyancy correction (OD-7); whether
steps should accept temperature limits with interpolation instead of rows.
