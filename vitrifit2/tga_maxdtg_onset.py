"""CL-18: standalone TGA onset at the maximum loss rate (review candidate, not wired into the app).

Implements ``tga_onset_tangent_at_max_dtg_v1`` from the CL-11 v3 packet
(docs/v2/acceptance/TGA_ONSET_DTG_PACKET.md at 44b27ba) and the independent
CX-15 oracle (validation/science_contract_oracles.py at c28e688):

* an ordinary least-squares baseline line through a user-selected pre-loss
  window (>= 4 rows);
* the DTG of ``tga_dtg_three_point_v1`` (three-point formula for unequal
  spacing, no smoothing) over a user-selected window (>= 5 rows) that starts
  strictly after the baseline window ends; its unique, interior, negative
  minimum row p (explicit relative tie tolerance);
* the tangent with slope s = DTG(p) through the OBSERVED point (T_p, m_p);
* onset = intersection of tangent and baseline:
  T = T_p + (m_p - b1 - m1*T_p) / (m1 - s).

This is a DIFFERENT definition from the two-window onset
``tga_onset_tangent_intersection_v1`` (CL-14, ``tga_onset_core``); results of the
two are never aliased. The name is operational; ISO 11358-1 / ASTM E2550 were
not read and no conformity is claimed.

Validity (refusal, never a number):
* declared temperature unit (C or K, K converted exactly) and mass unit (mg or
  percent with an explicit instrument-entered reference mass); temperatures
  above absolute zero; finite non-negative masses (CL-14 input rules);
* the WHOLE span from the first baseline row to the last DTG row, including any
  unselected gap rows, is one strictly increasing heating pass under one
  declared gas (CX-15 / CX review 7262624069: checking only the selected rows is
  not enough);
* every DTG refusal (too few rows, no negative minimum, ties, minimum at the
  first/last interior row) propagates;
* tangent slope s < 0 and s < baseline slope m1 (s == m1: parallel, refused);
* the intersection must lie inside the interval chosen by the REQUIRED
  ``onset_bounds`` argument (no implicit default; conservative preselection for new analyses is owner-approved):
    - ``"after_baseline_end_before_peak"`` (CX-15 proposal): T_b_end < onset < T_p
    - ``"baseline_start_before_peak"`` (CL-11 v3 packet): T_b_start <= onset < T_p

No smoothing, fitted peak value, interpolation, rescaling, normalization,
automatic window selection or noise threshold. The result reports the baseline
residual sum of squares so the user can judge noise (CL-11 OT-8). Arithmetic is
exact (``fractions.Fraction``) from the decimal text of each observation.
"""

from __future__ import annotations

from fractions import Fraction
from typing import Any, Sequence

from vitrifit2 import tga_onset_core as core

DEFINITION_ID = "tga_onset_tangent_at_max_dtg_v1"
DTG_DEFINITION_ID = core.DTG_DEFINITION_ID
ALGORITHM_VERSION = "cl18-maxdtg-1"

MIN_BASELINE_POINTS = core.MIN_ONSET_WINDOW_POINTS  # 4
MIN_DTG_WINDOW_POINTS = core.MIN_DTG_WINDOW_POINTS  # 5

# Owner decision CL-21: new analyses only; callers still declare a policy.
DEFAULT_POLICY_FOR_NEW_ANALYSES = "after_baseline_end_before_peak"

ONSET_BOUNDS = {
    "after_baseline_end_before_peak": "T(baseline end) < onset < T(peak)  [CX-15 proposal]",
    "baseline_start_before_peak": "T(baseline start) <= onset < T(peak)  [CL-11 v3 packet]",
}


def _refused(exc: Any) -> dict[str, Any]:
    out = {
        "valid": False,
        "definition_id": DEFINITION_ID,
        "algorithm_version": ALGORITHM_VERSION,
        "code": exc.code,
        "reason": exc.reason,
    }
    out.update(exc.detail)
    return out


def _dtg_minimum(t: list[Fraction], y: list[Fraction], c: int, d: int, rtol: Fraction) -> tuple[int, Fraction, list]:
    interior = list(range(c + 1, d))
    derivatives = [(i, core.three_point_derivative(t, y, i)) for i in interior]
    peak, mn = unique_loss_minimum(derivatives, rtol)
    return peak, mn, derivatives


def unique_loss_minimum(derivatives, rtol):
    """Apply the same sign, tie and endpoint policy to ordered DTG observations."""
    g = dict(derivatives)
    interior = list(g)
    if len(interior) < 3:
        raise core._Refusal("too_few_points", "Select at least three derivative observations")
    mn = min(g.values())
    if not mn < 0:
        raise core._Refusal("no_mass_loss", f"minimum derivative {mn} is not negative", derivatives=derivatives)
    tied = [i for i in interior if abs(g[i] - mn) <= rtol * max(abs(g[i]), abs(mn))]
    if len(tied) != 1:
        raise core._Refusal("tied_minima", f"{len(tied)} tied minima at rows {tied} ({mn})", rows=tied, derivatives=derivatives)
    peak = tied[0]
    if peak in (interior[0], interior[-1]):
        raise core._Refusal(
            "minimum_not_interior", f"minimum ({mn}) at the first/last interior row {peak}", rows=tied, derivatives=derivatives
        )
    return peak, mn


def tga_onset_at_max_dtg(
    temperature: Sequence[Any],
    mass: Sequence[Any],
    gas: Sequence[Any],
    *,
    baseline_rows: tuple[int, int],
    dtg_window_rows: tuple[int, int],
    temperature_unit: str,
    mass_unit: str,
    tie_relative_tolerance: Any,
    onset_bounds: str,
    percent_reference_mg: Any = None,
) -> dict[str, Any]:
    """Onset ``tga_onset_tangent_at_max_dtg_v1``; see the module docstring.

    ``percent_reference_mg`` must be given (positive, mg) when ``mass_unit`` is
    ``"percent"`` and must be omitted for ``"mg"``; it is recorded, never used
    to rescale the data.
    """
    try:
        if not isinstance(onset_bounds, str) or onset_bounds not in ONSET_BOUNDS:
            raise core._Refusal(
                "onset_bounds_required",
                f"onset_bounds must be declared as one of {tuple(ONSET_BOUNDS)}, got {onset_bounds!r}",
            )
        t, tinfo = core._temperatures_c(temperature, temperature_unit)
        y, basis = core._mass(mass, mass_unit, percent_reference_mg)
        if len(t) != len(y):
            raise core._Refusal("invalid_input", "temperature and mass have different lengths")
        gases = core._gases(gas, len(t))
        if tie_relative_tolerance is None:
            raise core._Refusal("tie_tolerance_required", "DTG tie tolerance must be declared explicitly")
        rtol = core.exact_number(tie_relative_tolerance, "tie_relative_tolerance")
        if not 0 <= rtol < 1:
            raise core._Refusal("invalid_tie_tolerance", "tie tolerance must satisfy 0 <= rtol < 1")
        a, b = core._window(baseline_rows, len(t), MIN_BASELINE_POINTS, "baseline window")
        c, d = core._window(dtg_window_rows, len(t), MIN_DTG_WINDOW_POINTS, "DTG window")
        if not b < c:
            raise core._Refusal("windows_overlap", "DTG window must start after the baseline window ends")
        atmosphere = core._single_heating_pass(t, gases, a, d, "baseline start to DTG window end")
        peak, slope, derivatives = _dtg_minimum(t, y, c, d, rtol)
        base = core.ols_line(t[a:b + 1], y[a:b + 1])
        m1, b1 = base["slope"], base["intercept"]
        if not slope < m1:
            raise core._Refusal(
                "tangent_not_steeper",
                f"tangent slope {slope} is not steeper than the baseline slope {m1}",
                peak_row=peak,
            )
        tp, mp = t[peak], y[peak]
        tangent_intercept = mp - slope * tp
        onset = tp + (mp - b1 - m1 * tp) / (m1 - slope)
        if onset_bounds == "after_baseline_end_before_peak":
            lo, inside = t[b], t[b] < onset < tp
        else:
            lo, inside = t[a], t[a] <= onset < tp
        if not inside:
            raise core._Refusal(
                "onset_outside_bounds",
                f"tangent meets baseline at {onset} C, outside {ONSET_BOUNDS[onset_bounds]} with bounds [{lo}, {tp}) C",
                onset_candidate_c=onset,
                peak_row=peak,
            )
    except core._Refusal as exc:
        return _refused(exc)
    return {
        "valid": True,
        "definition_id": DEFINITION_ID,
        "dtg_definition_id": DTG_DEFINITION_ID,
        "algorithm_version": ALGORITHM_VERSION,
        "onset_temperature_c": onset,
        "peak_row": peak,
        "peak_temperature_c": tp,
        "peak_mass_observed": mp,
        "dtg_at_peak": slope,
        "dtg_unit": f"{mass_unit} per C",
        "tangent_intercept": tangent_intercept,
        "neighbour_rows": (peak - 1, peak + 1),
        "local_spacing_c": (tp - t[peak - 1], t[peak + 1] - tp),
        "baseline_rows": (a, b),
        "dtg_window_rows": (c, d),
        "baseline_fit": base,
        "derivatives": derivatives,
        "tie_relative_tolerance": rtol,
        "onset_bounds": onset_bounds,
        "onset_bounds_rule": ONSET_BOUNDS[onset_bounds],
        "smoothing": "none",
        "gas": atmosphere,
        "temperature": tinfo,
        "mass_basis": basis,
    }
