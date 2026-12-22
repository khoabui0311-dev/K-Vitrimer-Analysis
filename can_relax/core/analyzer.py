"""Compatibility layer for legacy automatic, saved and sensitivity fits."""
from scipy.optimize import curve_fit

from can_relax.vendor import kpa_rel_fit
from .optimization import fit_dual_kww_multistart, fit_prony_multistart
from .processing import DataProcessor


class CurveAnalyzer(kpa_rel_fit.CurveAnalyzer):
    processor_type = DataProcessor
    _prony_fit = staticmethod(fit_prony_multistart)
    _dual_kww_fit = staticmethod(fit_dual_kww_multistart)

    @staticmethod
    def _curve_fit(*args, **kwargs):
        # Resolve at call time so the single-start and multi-start solver
        # bindings remain independently replaceable for failure diagnostics.
        return curve_fit(*args, **kwargs)
