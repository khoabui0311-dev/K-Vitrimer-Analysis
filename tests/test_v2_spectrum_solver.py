"""Nonnegative ridge regression against synthetic truth and independent optimality."""
import numpy as np
import pytest
from scipy.optimize import lsq_linear
from threadpoolctl import threadpool_limits

from vitrifit2 import spectrum_solver as solver


@pytest.mark.parametrize("alpha", [1e-6, 1e-4, .1, 100.])
def test_augmented_solver_matches_independent_bvls_objective(alpha):
    t = np.geomspace(.02, 5000., 320)
    g = 2 * np.exp(-t/100.) + .6 * np.exp(-t/2.)
    result = solver.solve_spectrum(t, g, 80, alpha, False)
    tau, w = result["tau_s"], result["weights"]/g[0]
    A = np.exp(-t[:, None]/tau[None, :])
    y = g/g[0]
    with threadpool_limits(limits=1):
        oracle = lsq_linear(np.vstack((A, np.sqrt(alpha)*np.eye(80))),
                            np.r_[y, np.zeros(80)], bounds=(0, np.inf),
                            method="bvls", tol=1e-12)
    assert oracle.success
    np.testing.assert_allclose(w, oracle.x, rtol=1e-5, atol=2e-7)
    expected_objective = np.sum((A@w-y)**2) + alpha*np.sum(w**2)
    assert result["diagnostics"]["objective_normalized"] == pytest.approx(expected_objective, rel=1e-9)
    gradient = A.T@(A@w-y) + alpha*w
    violation = np.where(w>0, abs(gradient), np.maximum(-gradient, 0))
    relative = np.max(violation)/max(1., np.max(abs(A.T@y)))
    assert relative < solver.KKT_TOL
    assert np.min(w) >= 0
    np.testing.assert_allclose(result["reconstruction"], A@result["weights"])


def test_windows_regression_strict_reconstruction_unchanged_threshold():
    # Exact synthetic trace in the formerly failing Windows CI test.
    t = np.geomspace(.02, 100, 320)*10.
    g = 2*np.exp(-t/100.)
    result = solver.solve_spectrum(t,g,80,.0001,False)
    assert result["relative_rmse"] < .005  # original threshold remains unchanged
    assert result["relative_rmse"] < .001  # stricter solver-specific ground truth
    assert np.sum(result["weights"]) == pytest.approx(2, rel=.02)
    assert 10**np.average(np.log10(result["tau_s"]),weights=result["weights"]) == pytest.approx(100,rel=.02)
    assert result["diagnostics"]["relative_kkt_violation"] < solver.KKT_TOL
    assert result["diagnostics"]["solver"] == solver.SOLVER_ID


@pytest.mark.parametrize("subtract_tail", [False, True])
def test_modulus_scaling_and_tail_policy(subtract_tail):
    t = np.r_[0., np.geomspace(.01, 500., 250)]
    g = .3+1.2*np.exp(-t/3.)+.7*np.exp(-t/80.)
    ref = solver.solve_spectrum(t,g,60,.01,subtract_tail)
    expected_tail = np.mean(g[-max(1,len(g)//20):]) if subtract_tail else 0.
    assert ref["estimated_plateau"] == pytest.approx(expected_tail)
    for factor in [1e-150, 1e-3, 1e3, 1e150]:
        scaled = solver.solve_spectrum(t,g*factor,60,.01,subtract_tail)
        np.testing.assert_allclose(scaled["weights"]/factor,ref["weights"],rtol=1e-7,atol=1e-10)
        np.testing.assert_allclose(scaled["reconstruction"]/factor,ref["reconstruction"],rtol=1e-9)
        assert scaled["relative_rmse"] == pytest.approx(ref["relative_rmse"],rel=1e-8)


def test_solver_rejects_false_success_and_nonfinite_result(monkeypatch):
    t = np.geomspace(.1, 100, 200)
    g = np.exp(-t/20.)
    # A solver can report success while violating first-order optimality.
    monkeypatch.setattr(solver,"nnls",lambda A,b,**kw:(np.zeros(A.shape[1]),0.))
    with pytest.raises(ValueError,match="optimality check"):
        solver.solve_spectrum(t,g,50,.01,False)
    monkeypatch.setattr(solver,"nnls",lambda A,b,**kw:(np.full(A.shape[1],np.nan),0.))
    with pytest.raises(ValueError,match="invalid nonnegative weights"):
        solver.solve_spectrum(t,g,50,.01,False)
    def fail(*a,**kw):
        raise RuntimeError("iteration limit")
    monkeypatch.setattr(solver,"nnls",fail)
    with pytest.raises(ValueError,match="failed numerically"):
        solver.solve_spectrum(t,g,50,.01,False)


def test_full_allowed_point_count():
    t = np.geomspace(.001,1e4,20_000)
    g = 1.4*np.exp(-t/1.5)+.8*np.exp(-t/300.)
    result = solver.solve_spectrum(t,g,100,1e-6,False)
    assert len(result["reconstruction"]) == len(t)
    assert result["relative_rmse"] < .001
    assert result["diagnostics"]["relative_kkt_violation"] < solver.KKT_TOL


def test_extreme_normalization_range_rejected():
    with pytest.raises(ValueError,match="normalization exceeds numerical range"):
        solver.solve_spectrum([0,1,2],[1e-300,1e308,1e-300],10,.01,False)


def test_tail_decision_provenance_and_runtime_roundtrip():
    from validation.spectrum_tail_smoke import main
    main()
