"""REL-SPECTRUM-01 with VitriFit's single-thread NNLS and KKT evaluation."""
from scipy.optimize import nnls
from threadpoolctl import threadpool_limits

from can_relax.vendor import kpa_rel_spectrum
from can_relax.vendor.kpa_rel_spectrum import KKT_TOL, SOLVER_ID


def solve_spectrum(t, g, modes, alpha, subtract_tail):
    return kpa_rel_spectrum.solve_spectrum(
        t, g, modes, alpha, subtract_tail,
        _solver=nnls, thread_context=lambda: threadpool_limits(limits=1),
    )
