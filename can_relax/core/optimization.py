"""REL-FIT-01 with the existing module-level SciPy binding for multi-start fits."""
from scipy.optimize import curve_fit

from can_relax.vendor import kpa_rel_fit
from can_relax.vendor.kpa_rel_fit import prony_starts, residual_diagnostics


def fit_prony_multistart(prediction, t, g, guess, bounds):
    return kpa_rel_fit.fit_prony_multistart(prediction, t, g, guess, bounds, _solver=curve_fit)


def fit_dual_kww_multistart(prediction, t, g, guess, bounds):
    return kpa_rel_fit.fit_dual_kww_multistart(prediction, t, g, guess, bounds, _solver=curve_fit)
