"""Certified fixed-alpha nonnegative ridge inversion for saved v2 spectra.

The physical kernel, log-time grid, normalization and optional tail heuristic
are the existing spectrum convention. Only the optimization method changes.
Legacy SpectrumAnalyzer and already saved sessions remain untouched.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.optimize import nnls
from threadpoolctl import threadpool_limits


SOLVER_ID = "scipy_nnls_augmented_v1"
# Relative stationarity error, scaled by ||A.T @ y||_infinity (floor 1).
# This is a numerical optimality check, not a physical fit-quality threshold.
KKT_TOL = 1e-9


def _nonnegative_ridge(kernel, target, alpha):
    """Minimize ||A w - y||² + alpha ||w||² with w >= 0.

    Solve the equivalent augmented least-squares system directly rather than
    relying on a generic limited-memory optimizer's termination condition.
    Check the first-order optimality conditions independently of its status.
    """
    modes = kernel.shape[1]
    augmented = np.vstack((kernel, math.sqrt(alpha) * np.eye(modes)))
    rhs = np.concatenate((target, np.zeros(modes)))
    try:
        with threadpool_limits(limits=1), np.errstate(over="raise", invalid="raise"):
            weights, _ = nnls(augmented, rhs, maxiter=30 * modes)
            if (weights.shape != (modes,) or not np.all(np.isfinite(weights))
                    or np.any(weights < 0)):
                raise ValueError("Spectrum solver returned invalid nonnegative weights")
            residual = kernel @ weights - target
            gradient = kernel.T @ residual + alpha * weights
            scale = max(1., float(np.max(np.abs(kernel.T @ target))))
            # On active positive coordinates the gradient must be zero;
            # at the lower bound it must be nonnegative.
            violation = np.where(weights > 0., np.abs(gradient), np.maximum(-gradient, 0.))
            kkt = float(np.max(violation) / scale)
            objective = float(residual @ residual + alpha * (weights @ weights))
    except (RuntimeError, FloatingPointError, np.linalg.LinAlgError) as exc:
        raise ValueError("Spectrum solver failed numerically; inspect observations or increase alpha") from exc
    if not (math.isfinite(kkt) and math.isfinite(scale) and math.isfinite(objective)) or kkt > KKT_TOL:
        raise ValueError("Spectrum solver failed the numerical optimality check; inspect observations or increase alpha")
    return weights, residual, {"solver": SOLVER_ID, "relative_kkt_violation": kkt,
                              "kkt_tolerance": KKT_TOL, "objective_normalized": objective}


def solve_spectrum(t, g, modes, alpha, subtract_tail):
    """Return a discrete spectrum in the supplied modulus units and diagnostics."""
    t, g = np.asarray(t, dtype=float), np.asarray(g, dtype=float)
    if (t.ndim != 1 or g.shape != t.shape or len(t) < 3 or not np.all(np.isfinite(t))
            or not np.all(np.isfinite(g)) or np.any(t < 0) or np.any(np.diff(t) <= 0)
            or np.any(g <= 0)):
        raise ValueError("Spectrum requires increasing nonnegative time and positive finite modulus")
    if (not isinstance(modes, int) or isinstance(modes, bool) or not 10 <= modes <= 100
            or not math.isfinite(alpha) or not 1e-6 <= alpha <= 100):
        raise ValueError("Choose 10–100 bins and alpha between 1e-6 and 100")
    with np.errstate(over="ignore", divide="ignore", under="ignore", invalid="ignore"):
        tau_min, tau_max = t[t > 0].min() / 2., float(t.max()) * 5.
        if tau_min <= 0 or not math.isfinite(tau_max):
            raise ValueError("Spectrum tau grid exceeds numerical range")
        tau = np.logspace(np.log10(tau_min), np.log10(tau_max), modes)
        kernel = np.exp(-t[:, None] / tau[None, :])
        normalized = g / g[0]
        if not np.all(np.isfinite(normalized)):
            raise ValueError("Spectrum normalization exceeds numerical range")
        # Same tail heuristic as legacy: mean of final 5%, ignored above 90%
        # of the first observation. Form the mean in normalized units.
        tail_count = max(1, len(g)//20)
        # Divide before summing to avoid overflow in the finite mean.
        measured_tail_fraction = float(np.mean(normalized[-tail_count:]))
        if not math.isfinite(measured_tail_fraction):
            measured_tail_fraction = float(np.sum(normalized[-tail_count:] / tail_count))
        if not math.isfinite(measured_tail_fraction):
            raise ValueError("Spectrum tail diagnostic exceeds numerical range")
        if not subtract_tail:
            tail_status = "disabled"
        elif measured_tail_fraction > .9:
            tail_status = "ignored_above_90_percent"
        else:
            tail_status = "applied_heuristic"
        # Keep the existing estimator and threshold; expose its decision.
        tail_fraction = measured_tail_fraction if tail_status == "applied_heuristic" else 0.
        amplitude = float(g[0]) * (1. - tail_fraction)
        plateau = float(g[0]) * tail_fraction
        target = (normalized - tail_fraction) / (1. - tail_fraction)
    if (not np.all(np.isfinite(tau)) or np.any(np.diff(tau) <= 0)
            or not np.all(np.isfinite(kernel)) or not np.all(np.isfinite(target))
            or not math.isfinite(amplitude) or amplitude <= 0 or not math.isfinite(plateau)):
        raise ValueError("Spectrum normalization or kernel exceeds numerical range")
    weights, normalized_residual, diagnostics = _nonnegative_ridge(kernel, target, alpha)
    with np.errstate(over="ignore", under="ignore", invalid="ignore", divide="ignore"):
        weights_mpa = weights * amplitude
        reconstruction = kernel @ weights_mpa + plateau
        # Compute RMSE in normalized coordinates to avoid squaring dimensional
        # moduli (large MPa values may otherwise overflow despite a good fit).
        relative_rmse = float(np.linalg.norm(normalized_residual) /
                              math.sqrt(len(t)) * (1. - tail_fraction))
    if (not np.all(np.isfinite(weights_mpa)) or not np.all(np.isfinite(reconstruction))
            or not math.isfinite(relative_rmse)):
        raise ValueError("Spectrum reconstruction exceeds numerical range")
    return {"tau_s": tau, "weights": weights_mpa, "reconstruction": reconstruction,
            "estimated_plateau": plateau, "relative_rmse": relative_rmse,
            "diagnostics": diagnostics,
            "tail_provenance": {"status": tail_status, "point_count": tail_count,
                                "measured_fraction_of_first": measured_tail_fraction,
                                "applied_fraction_of_first": tail_fraction,
                                "heuristic_limit_fraction": .9}}
