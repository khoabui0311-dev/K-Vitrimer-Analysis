"""CL-27: isolated TGA multi-step mass-loss interval summary (review candidate, not wired in).

Definition ``tga_mass_loss_steps_v1``. For each user-selected window of rows
``(first, last)``:

    loss_mg       = m(first) - m(last)
    loss_percent  = loss_mg / m_ref * 100

where ``m_ref`` is the DECLARED reference mass in mg (``reference_mass_mg``,
required, no default):

* mass declared in ``mg``: the declared initial specimen mass;
* mass declared in ``percent``: the instrument-entered mass that defines 100 %
  (CL-14 rule), and the percent values are converted to mg by ``p/100 * m_ref``.

``m_ref`` is never taken from the first row, and nothing is renormalized to a
selected window (no dry basis here). Windows are explicit row indices (no
interpolation), in increasing order and non-overlapping; consecutive windows
may share one boundary row. Each window must be one strictly increasing
heating pass under one declared gas (a gas switch or an isothermal hold inside
a window is refused, CL-04 OD-5). A mass GAIN in a window is reported as a
negative loss and flagged, never clipped.

Summary (all exact): sum of window losses; total loss from ``m_ref`` to the
last window's end; loss outside the windows (= total - sum, i.e. before the
first window and in gaps); first-row mass versus ``m_ref``.

Scope limits: no mechanism or kinetic assignment, no T5/T10/T50, no residue
claim, no smoothing, no standards conformance claim. Synthetic data only.
"""
from __future__ import annotations

from fractions import Fraction
from typing import Any, Sequence

from .tga_onset_core import (
    _gases,
    _mass,
    _Refusal,
    _single_heating_pass,
    _temperatures_c,
    _window,
    exact_number,
)

DEFINITION_ID = "tga_mass_loss_steps_v1"
ALGORITHM_VERSION = "cl27-steps-1"
MIN_WINDOW_POINTS = 2
MAX_WINDOWS = 50
HUNDRED = Fraction(100)


def _refused(exc: _Refusal) -> dict[str, Any]:
    """CL-14-style refusal stamped with THIS definition's id and version."""
    out = {"valid": False, "definition_id": DEFINITION_ID, "algorithm_version": ALGORITHM_VERSION,
           "code": exc.code, "reason": exc.reason}
    out.update(exc.detail)
    return out


def _reference(reference_mass_mg: Any) -> Fraction:
    if reference_mass_mg is None:
        raise _Refusal("reference_mass_required",
                       "reference_mass_mg is required: the declared mass that defines 100 % (never the first row)")
    ref = exact_number(reference_mass_mg, "reference_mass_mg")
    if not ref > 0:
        raise _Refusal("invalid_reference_mass", "reference_mass_mg must be positive")
    return ref


def _windows(windows: Any, size: int) -> list[tuple[int, int]]:
    if isinstance(windows, (str, bytes)) or not isinstance(windows, (list, tuple)):
        raise _Refusal("invalid_windows", "windows must be a list of (first_row, last_row) pairs")
    if not 1 <= len(windows) <= MAX_WINDOWS:
        raise _Refusal("invalid_windows", f"give 1..{MAX_WINDOWS} windows")
    out = [_window(w, size, MIN_WINDOW_POINTS, f"window {k}") for k, w in enumerate(windows)]
    for k, ((_, hi), (lo, _)) in enumerate(zip(out, out[1:])):
        if lo < hi:
            raise _Refusal("windows_overlap_or_unordered",
                           f"window {k + 1} starts at row {lo}, before window {k} ends at row {hi}",
                           window=k + 1)
    return out


def tga_mass_loss_steps(
    temperature: Sequence[Any],
    mass: Sequence[Any],
    gas: Sequence[Any],
    *,
    windows: Sequence[Sequence[int]],
    temperature_unit: str,
    mass_unit: str,
    reference_mass_mg: Any,
) -> dict[str, Any]:
    """Per-window mass loss relative to a declared reference mass; never raises."""
    try:
        ref = _reference(reference_mass_mg)
        t, tinfo = _temperatures_c(temperature, temperature_unit)
        if mass_unit == "percent":
            pct, _ = _mass(mass, "percent", ref)
            y = [p / HUNDRED * ref for p in pct]
            basis = {"declared_unit": "percent", "reference_mass_mg": ref,
                     "reference_source": "instrument-entered mass defining 100 % (declared by the user)",
                     "conversion": "m_mg = percent / 100 * reference_mass_mg"}
        else:
            y, _ = _mass(mass, mass_unit, None)
            basis = {"declared_unit": "mg", "reference_mass_mg": ref,
                     "reference_source": "declared initial specimen mass (not the first row)",
                     "conversion": "none"}
        if len(t) != len(y):
            raise _Refusal("invalid_input", "temperature and mass have different lengths")
        gases = _gases(gas, len(t))
        wins = _windows(windows, len(t))

        steps, warnings = [], []
        for k, (lo, hi) in enumerate(wins):
            atmosphere = _single_heating_pass(t, gases, lo, hi, f"window {k}")
            loss = y[lo] - y[hi]
            if loss < 0:
                warnings.append(f"window {k}: mass increases (gain of {-loss} mg); reported as a negative loss")
            steps.append({
                "window": k,
                "rows": (lo, hi),
                "temperature_start_c": t[lo],
                "temperature_end_c": t[hi],
                "gas": atmosphere,
                "mass_start_mg": y[lo],
                "mass_end_mg": y[hi],
                "loss_mg": loss,
                "loss_percent_of_reference": loss / ref * HUNDRED,
                "mass_end_percent_of_reference": y[hi] / ref * HUNDRED,
                "mass_gain": loss < 0,
            })
        sum_loss = sum((s["loss_mg"] for s in steps), Fraction(0))
        last_end = y[wins[-1][1]]
        total_loss = ref - last_end
        outside = total_loss - sum_loss
        first_offset = y[0] - ref
        if y[0] > ref:
            warnings.append(f"first-row mass exceeds the declared reference by {first_offset} mg "
                            "(buoyancy, tare or entry error?); nothing is renormalized")
        elif y[0] < ref:
            warnings.append(f"first-row mass is {-first_offset} mg below the declared reference; "
                            "that difference counts as loss outside the windows")
    except _Refusal as exc:
        return _refused(exc)

    return {
        "valid": True,
        "definition_id": DEFINITION_ID,
        "algorithm_version": ALGORITHM_VERSION,
        "steps": steps,
        "summary": {
            "sum_of_window_losses_mg": sum_loss,
            "sum_of_window_losses_percent": sum_loss / ref * HUNDRED,
            "total_loss_to_last_window_end_mg": total_loss,
            "total_loss_to_last_window_end_percent": total_loss / ref * HUNDRED,
            "loss_outside_windows_mg": outside,
            "loss_outside_windows_percent": outside / ref * HUNDRED,
            "first_row_mass_mg": y[0],
            "first_row_minus_reference_mg": first_offset,
        },
        "mass_basis": basis,
        "temperature": tinfo,
        "warnings": warnings,
        "caveats": [
            "Operational interval mass loss between observed rows; no interpolation, smoothing or standard conformance.",
            "No mechanism, composition or kinetic assignment is made for any step.",
            "Percentages are of the declared reference mass only; no dry-basis or window renormalization.",
        ],
    }
