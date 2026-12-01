"""CL-14: standalone TGA numerical core (review candidate, not wired into the app).

Implements the two CL-11 v2 definitions (docs/v2/acceptance/TGA_ONSET_DTG_PACKET.md):

* ``tga_onset_tangent_intersection_v1``: ordinary least-squares lines through a
  user-selected baseline window and a user-selected loss window; the onset is the
  temperature where the two lines intersect.
* ``tga_dtg_three_point_v1``: d(mass)/dT at each interior row of a user window by
  the three-point formula for unequal spacing, reported at the observed row of
  the unique, interior, negative minimum. No smoothing.

Scope limits (CL-14, issue #6): no API, UI, schema, registry or persistence; no
T5/T10/T50; no max-DTG tangent onset (that is CL-18); no smoothing; no ISO or
ASTM conformity claim. Every scientific setting that is still an owner decision
(temperature unit, mass unit and percent reference, DTG tie tolerance) is an
explicit argument without a default.

All arithmetic is exact (``fractions.Fraction``). Inputs are converted from their
decimal text, so ``9.6`` means 96/10, not the nearest binary float. Invalid input
or an invalid result is never an exception for the caller to forget: every public
function returns a mapping with ``valid`` and, when refused, a stable ``code`` and
a human ``reason``; no number is reported for a refused quantity.
"""

from __future__ import annotations

import math
import re
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from numbers import Integral
from typing import Any, Mapping, Sequence

ONSET_DEFINITION_ID = "tga_onset_tangent_intersection_v1"
DTG_DEFINITION_ID = "tga_dtg_three_point_v1"
ALGORITHM_VERSION = "cl14-core-2"

MIN_ONSET_WINDOW_POINTS = 4
MIN_DTG_WINDOW_POINTS = 5
KELVIN_OFFSET = Fraction("273.15")
TEMPERATURE_UNITS = ("C", "K")
MASS_UNITS = ("mg", "percent")

# Accepted decimal text: ASCII digits, one optional dot, optional exponent. No
# underscores, thousands separators, comma decimals, non-ASCII digits or words.
_DECIMAL_TEXT = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
MAX_NUMBER_TEXT_LENGTH = 64
# Resource bound, not a scientific limit: |decimal exponent| above this is refused
# before an exact rational is built (binary64 itself spans roughly 1e-324..1e308).
MAX_ABS_DECIMAL_EXPONENT = 400

# Validity rule for the two-window onset as frozen in CL-11 v2. CX-15 proposes a
# stricter interval for the max-DTG onset (after baseline end, before the peak);
# whether the two-window onset should follow it is an open owner decision.
ONSET_BOUNDS_RULE = "lowest baseline-window T <= onset <= highest loss-window T"
# CL-21: explicit, separately labelled bounds policies for the two-window onset.
# ``None`` (the default) keeps the CL-14 behaviour byte-for-byte: results made without
# a declared policy are LEGACY and are never reinterpreted.
LEGACY_TWO_WINDOW_BOUNDS = "legacy_baseline_start_to_loss_end"
# Owner decision (Khoa, 2026-12-01 06:31 Paris): the conservative rule is the policy for NEW analyses.
# This constant is what a runtime/UI should pre-select. The function default stays ``None`` (legacy) only so
# that existing calls and stored results are never silently reinterpreted.
DEFAULT_POLICY_FOR_NEW_ANALYSES = "after_baseline_end_to_loss_end"
TWO_WINDOW_BOUNDS = {
    LEGACY_TWO_WINDOW_BOUNDS: ONSET_BOUNDS_RULE,
    "after_baseline_end_to_loss_end": "highest baseline-window T < onset <= highest loss-window T",
}


class _Refusal(Exception):
    def __init__(self, code: str, reason: str, **detail: Any) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason
        self.detail = detail


def _refused(definition_id: str, exc: _Refusal) -> dict[str, Any]:
    out = {
        "valid": False,
        "definition_id": definition_id,
        "algorithm_version": ALGORITHM_VERSION,
        "code": exc.code,
        "reason": exc.reason,
    }
    out.update(exc.detail)
    return out


# ---------------------------------------------------------------- input checks

def exact_number(value: Any, what: str = "value") -> Fraction:
    """Convert one observation to an exact rational, refusing anything ambiguous.

    Accepted: int, Fraction, finite Decimal, finite float (taken by its shortest
    decimal repr) and plain decimal text (ASCII digits, optional dot, optional
    exponent). Refused: bool, None, NaN/inf, empty text, comma decimals,
    underscores, thousands separators, non-ASCII digits, any other type, and a
    decimal exponent beyond +/-MAX_ABS_DECIMAL_EXPONENT (resource bound).
    """
    if isinstance(value, bool) or value is None:
        raise _Refusal("invalid_number", f"{what}: {value!r} is not a number")
    if isinstance(value, Fraction):
        return value
    if isinstance(value, Integral):
        return Fraction(int(value))
    if isinstance(value, float):
        if not math.isfinite(value):
            raise _Refusal("nonfinite", f"{what}: {value!r} is not finite")
        return Fraction(repr(value))
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise _Refusal("nonfinite", f"{what}: {value!r} is not finite")
        return _bounded_decimal(value, what)
    if isinstance(value, str):
        text = value.strip()
        if text.lower().lstrip("+-") in ("nan", "snan", "inf", "infinity"):
            raise _Refusal("nonfinite", f"{what}: {value!r} is not finite")
        if len(text) > MAX_NUMBER_TEXT_LENGTH or not _DECIMAL_TEXT.fullmatch(text):
            raise _Refusal(
                "invalid_number",
                f"{what}: {value!r} is not plain dot-decimal text (ASCII digits, optional dot and exponent; "
                "no underscores, thousands separators or comma decimals)",
            )
        try:
            dec = Decimal(text)
        except InvalidOperation:  # pragma: no cover - the grammar above already excludes this
            raise _Refusal("invalid_number", f"{what}: {value!r} is not a dot-decimal number") from None
        return _bounded_decimal(dec, what)
    raise _Refusal("invalid_number", f"{what}: unsupported type {type(value).__name__}")


def _bounded_decimal(dec: Decimal, what: str) -> Fraction:
    if dec != 0 and abs(dec.adjusted()) > MAX_ABS_DECIMAL_EXPONENT:
        raise _Refusal(
            "number_out_of_range",
            f"{what}: decimal exponent {dec.adjusted()} outside +/-{MAX_ABS_DECIMAL_EXPONENT}",
        )
    return Fraction(dec)


def _series(values: Sequence[Any], what: str) -> list[Fraction]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise _Refusal("invalid_input", f"{what} must be a sequence of numbers")
    return [exact_number(v, f"{what}[{i}]") for i, v in enumerate(values)]


def _window(rows: Any, size: int, minimum: int, what: str) -> tuple[int, int]:
    if not isinstance(rows, (tuple, list)) or len(rows) != 2:
        raise _Refusal("invalid_window", f"{what}: expected (first_row, last_row)")
    lo, hi = rows
    if type(lo) is not int or type(hi) is not int:
        raise _Refusal("invalid_window", f"{what}: row indices must be integers, got {rows!r}")
    if not 0 <= lo <= hi < size:
        raise _Refusal("invalid_window", f"{what}: rows {lo}-{hi} outside 0-{size - 1}")
    if hi - lo + 1 < minimum:
        raise _Refusal("too_few_points", f"{what}: needs at least {minimum} points, got {hi - lo + 1}")
    return lo, hi


def _temperatures_c(temperature: Sequence[Any], unit: Any) -> tuple[list[Fraction], dict[str, str]]:
    if not isinstance(unit, str) or unit not in TEMPERATURE_UNITS:
        raise _Refusal("temperature_unit_required", f"temperature unit must be declared as one of {TEMPERATURE_UNITS}, got {unit!r}")
    t = _series(temperature, "temperature")
    if unit == "K":
        t = [v - KELVIN_OFFSET for v in t]
        info = {"declared_unit": "K", "conversion": "T_C = T_K - 273.15"}
    else:
        info = {"declared_unit": "C", "conversion": "none"}
    # Absolute temperature must be strictly positive: T_C > -273.15 (T_K > 0).
    # Checked on every row before any window or calculation (CX review 7263040716).
    for i, v in enumerate(t):
        if not v > -KELVIN_OFFSET:
            shown = temperature[i]
            raise _Refusal(
                "temperature_not_above_absolute_zero",
                f"temperature[{i}] = {shown!r} {unit} is at or below absolute zero",
                row=i,
            )
    return t, info


def _mass(mass: Sequence[Any], unit: Any, percent_reference_mg: Any) -> tuple[list[Fraction], dict[str, str]]:
    if not isinstance(unit, str) or unit not in MASS_UNITS:
        raise _Refusal("mass_unit_required", f"mass unit must be declared as one of {MASS_UNITS}, got {unit!r}")
    y = _series(mass, "mass")
    if any(v < 0 for v in y):
        raise _Refusal("negative_mass", "mass values must not be negative")
    basis: dict[str, str] = {"declared_unit": unit}
    if unit == "percent":
        if percent_reference_mg is None:
            raise _Refusal(
                "percent_reference_required",
                "percent mass needs an explicit instrument-entered reference mass in mg; it is never taken from the first row",
            )
        ref = exact_number(percent_reference_mg, "percent_reference_mg")
        if ref <= 0:
            raise _Refusal("invalid_percent_reference", "percent reference mass must be positive")
        basis["percent_reference_mg"] = str(ref)
        basis["percent_reference_source"] = "instrument-entered initial mass (declared by the user)"
    elif percent_reference_mg is not None:
        raise _Refusal("unexpected_percent_reference", "a percent reference was given for a mass declared in mg")
    return y, basis


def _gases(gas: Sequence[Any], size: int) -> list[str]:
    if isinstance(gas, (str, bytes)) or not isinstance(gas, Sequence) or len(gas) != size:
        raise _Refusal("invalid_input", "gas must be a sequence with one entry per row")
    return [g if isinstance(g, str) else "" for g in gas]


def _single_heating_pass(t: list[Fraction], gases: list[str], lo: int, hi: int, what: str) -> str:
    """Rows lo..hi (inclusive, including any gap rows) must be one strictly
    increasing heating pass under one declared gas (CX-12 / CX-15)."""
    for j in range(lo, hi):
        if not t[j + 1] > t[j]:
            raise _Refusal(
                "not_single_heating_pass",
                f"{what}: temperature does not strictly increase between rows {j} and {j + 1}",
                row=j + 1,
            )
    span = gases[lo:hi + 1]
    if any(not g.strip() for g in span):
        raise _Refusal("gas_not_declared", f"{what}: gas missing on a row in {lo}-{hi}")
    if len(set(span)) != 1:
        first = next(j for j in range(lo, hi + 1) if gases[j] != gases[lo])
        raise _Refusal("gas_changes", f"{what}: gas changes from {gases[lo]!r} to {gases[first]!r} at row {first}", row=first)
    return span[0]


# ------------------------------------------------------------------ arithmetic

def ols_line(x: Sequence[Fraction], y: Sequence[Fraction]) -> dict[str, Any]:
    n = len(x)
    mx, my = sum(x) / n, sum(y) / n
    sxx = sum((a - mx) ** 2 for a in x)
    if sxx == 0:
        raise _Refusal("degenerate_window", "all temperatures in a window are equal")
    slope = sum((a - mx) * (b - my) for a, b in zip(x, y)) / sxx
    intercept = my - slope * mx
    rss = sum((b - (intercept + slope * a)) ** 2 for a, b in zip(x, y))
    return {"slope": slope, "intercept": intercept, "n": n, "residual_sum_squares": rss}


def three_point_derivative(t: Sequence[Fraction], y: Sequence[Fraction], i: int) -> Fraction:
    """d y / d t at row i, exact for quadratics, valid for unequal spacing."""
    h1, h2 = t[i] - t[i - 1], t[i + 1] - t[i]
    return (-h2 / (h1 * (h1 + h2)) * y[i - 1]
            + (h2 - h1) / (h1 * h2) * y[i]
            + h1 / (h2 * (h1 + h2)) * y[i + 1])


# -------------------------------------------------------------- public methods

def tga_onset_two_window(
    temperature: Sequence[Any],
    mass: Sequence[Any],
    gas: Sequence[Any],
    *,
    baseline_rows: tuple[int, int],
    loss_rows: tuple[int, int],
    temperature_unit: str,
    mass_unit: str,
    percent_reference_mg: Any = None,
    onset_bounds: Any = None,
) -> dict[str, Any]:
    """Extrapolated onset ``tga_onset_tangent_intersection_v1``.

    ``onset_bounds`` (CL-21, optional): ``None`` keeps the legacy interval
    (reported as ``bounds_policy`` = ``legacy_baseline_start_to_loss_end``);
    ``"after_baseline_end_to_loss_end"`` is the conservative interval
    ``T(baseline end) < onset <= T(loss end)``. The two are separate labelled
    policies; neither is a standard and a result never changes policy silently.
    """
    try:
        if onset_bounds is not None and (not isinstance(onset_bounds, str) or onset_bounds not in TWO_WINDOW_BOUNDS):
            raise _Refusal(
                "onset_bounds_invalid",
                f"onset_bounds must be omitted (legacy) or one of {tuple(TWO_WINDOW_BOUNDS)}, got {onset_bounds!r}",
            )
        t, tinfo = _temperatures_c(temperature, temperature_unit)
        y, basis = _mass(mass, mass_unit, percent_reference_mg)
        if len(t) != len(y):
            raise _Refusal("invalid_input", "temperature and mass have different lengths")
        gases = _gases(gas, len(t))
        a, b = _window(baseline_rows, len(t), MIN_ONSET_WINDOW_POINTS, "baseline window")
        c, d = _window(loss_rows, len(t), MIN_ONSET_WINDOW_POINTS, "loss window")
        if not b < c:
            raise _Refusal("windows_overlap", "loss window must start after the baseline window ends")
        atmosphere = _single_heating_pass(t, gases, a, d, "baseline start to loss end")
        base = ols_line(t[a:b + 1], y[a:b + 1])
        loss = ols_line(t[c:d + 1], y[c:d + 1])
        m1, m2 = base["slope"], loss["slope"]
        if not m2 < 0:
            raise _Refusal("loss_tangent_not_decreasing", f"loss tangent slope {m2} is not negative")
        if not m2 < m1:
            raise _Refusal("loss_tangent_not_steeper", f"loss tangent not steeper than baseline ({m1} vs {m2})")
        onset = (loss["intercept"] - base["intercept"]) / (m1 - m2)
        policy = LEGACY_TWO_WINDOW_BOUNDS if onset_bounds is None else onset_bounds
        if policy == LEGACY_TWO_WINDOW_BOUNDS:
            lo, hi = t[a], t[d]
            inside = lo <= onset <= hi
        else:
            lo, hi = t[b], t[d]
            inside = lo < onset <= hi
        if not inside:
            raise _Refusal(
                "onset_outside_windows",
                f"tangents intersect at {onset} C, outside {TWO_WINDOW_BOUNDS[policy]} with bounds "
                f"{'[' if policy == LEGACY_TWO_WINDOW_BOUNDS else '('}{lo}, {hi}] C",
                onset_candidate_c=onset,
                bounds_policy=policy,
            )
    except _Refusal as exc:
        return _refused(ONSET_DEFINITION_ID, exc)
    return {
        "valid": True,
        "definition_id": ONSET_DEFINITION_ID,
        "algorithm_version": ALGORITHM_VERSION,
        "onset_temperature_c": onset,
        "baseline_rows": (a, b),
        "loss_rows": (c, d),
        "baseline_fit": base,
        "loss_fit": loss,
        "slope_unit": f"{mass_unit} per C",
        "bounds_rule": TWO_WINDOW_BOUNDS[policy],
        "bounds_policy": policy,
        "bounds_c": (lo, hi),
        "gas": atmosphere,
        "temperature": tinfo,
        "mass_basis": basis,
    }


def tga_dtg_three_point(
    temperature: Sequence[Any],
    mass: Sequence[Any],
    gas: Sequence[Any],
    *,
    window_rows: tuple[int, int],
    temperature_unit: str,
    mass_unit: str,
    tie_relative_tolerance: Any,
    percent_reference_mg: Any = None,
) -> dict[str, Any]:
    """DTG ``tga_dtg_three_point_v1``: fastest-loss observed row in a window."""
    try:
        t, tinfo = _temperatures_c(temperature, temperature_unit)
        y, basis = _mass(mass, mass_unit, percent_reference_mg)
        if len(t) != len(y):
            raise _Refusal("invalid_input", "temperature and mass have different lengths")
        gases = _gases(gas, len(t))
        if tie_relative_tolerance is None:
            raise _Refusal("tie_tolerance_required", "DTG tie tolerance must be declared explicitly")
        rtol = exact_number(tie_relative_tolerance, "tie_relative_tolerance")
        if not 0 <= rtol < 1:
            raise _Refusal("invalid_tie_tolerance", "tie tolerance must satisfy 0 <= rtol < 1")
        c, d = _window(window_rows, len(t), MIN_DTG_WINDOW_POINTS, "DTG window")
        atmosphere = _single_heating_pass(t, gases, c, d, "DTG window")
        interior = list(range(c + 1, d))
        g = {i: three_point_derivative(t, y, i) for i in interior}
        mn = min(g.values())
        derivatives = [(i, g[i]) for i in interior]
        if not mn < 0:
            raise _Refusal("no_mass_loss", f"minimum derivative {mn} is not negative", derivatives=derivatives)
        tied = [i for i in interior if abs(g[i] - mn) <= rtol * max(abs(g[i]), abs(mn))]
        if len(tied) != 1:
            raise _Refusal("tied_minima", f"{len(tied)} tied minima at rows {tied} ({mn})", rows=tied, derivatives=derivatives)
        peak = tied[0]
        if peak in (interior[0], interior[-1]):
            raise _Refusal("minimum_not_interior", f"minimum ({mn}) at the first/last interior row {peak}", rows=tied, derivatives=derivatives)
    except _Refusal as exc:
        return _refused(DTG_DEFINITION_ID, exc)
    return {
        "valid": True,
        "definition_id": DTG_DEFINITION_ID,
        "algorithm_version": ALGORITHM_VERSION,
        "peak_row": peak,
        "peak_temperature_c": t[peak],
        "dtg_min": mn,
        "dtg_unit": f"{mass_unit} per C",
        "neighbour_rows": (peak - 1, peak + 1),
        "local_spacing_c": (t[peak] - t[peak - 1], t[peak + 1] - t[peak]),
        "window_rows": (c, d),
        "derivatives": derivatives,
        "tie_relative_tolerance": rtol,
        "smoothing": "none",
        "gas": atmosphere,
        "temperature": tinfo,
        "mass_basis": basis,
    }


def to_jsonable(value: Any) -> Any:
    """Exact rationals become strings; containers are converted recursively."""
    if isinstance(value, Fraction):
        return str(value)
    if isinstance(value, Mapping):
        return {k: to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(v) for v in value]
    return value
