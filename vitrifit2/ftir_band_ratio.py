"""CL-24 FTIR band ratio and conversion series, computed by the pinned Library tool FTIR-CORE-01."""
from .vendor.kpa_ftir import (  # noqa: F401
    DIRECTIONS, MAX_SPECTRA, QUANTITIES, RATIO_METHOD as METHOD_RATIO, RATIO_VERSION as ALGORITHM_VERSION,
    SERIES_METHOD as METHOD_SERIES, TIME_UNITS, FtirRatioError, band_ratio, conversion_series,
)
