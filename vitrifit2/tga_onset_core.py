"""CL-14 / CL-21 TGA onset and DTG. Same names as before, computed by the pinned Library tool TGA-CORE-01."""
from .vendor.kpa_tga import (  # noqa: F401
    ALGORITHM_VERSION, DEFAULT_POLICY_FOR_NEW_ANALYSES, DTG_DEFINITION_ID, KELVIN_OFFSET, LEGACY_TWO_WINDOW_BOUNDS,
    MASS_UNITS, MAX_ABS_DECIMAL_EXPONENT, MAX_NUMBER_TEXT_LENGTH, MIN_DTG_WINDOW_POINTS, MIN_ONSET_WINDOW_POINTS,
    ONSET_BOUNDS_RULE, ONSET_DEFINITION_ID, TEMPERATURE_UNITS, TWO_WINDOW_BOUNDS, _gases, _mass, _Refusal,
    _single_heating_pass, _temperatures_c, _window, exact_number, ols_line, tga_dtg_three_point,
    tga_onset_two_window, three_point_derivative, to_jsonable,
)
