"""Prove the integration preserves both reliability and eligibility signals."""
import numpy as np
import pandas as pd

from can_relax.core.analyzer import CurveAnalyzer
from can_relax.core.models import PRONY
from can_relax.core.kinetic_inputs import kinetic_inputs


def test_integrated_analyzer_keeps_optimizer_and_structured_eligibility():
    t = np.geomspace(.01, 1000., 120)
    g = 1.2*np.exp(-t/4) + .6*np.exp(-t/68)
    result = CurveAnalyzer().fit_one_temp(120., pd.DataFrame({"Time": t, "Modulus": g}),
                                         fit_model=PRONY)
    fit = result["Fits"][PRONY]
    assert fit["success"]
    np.testing.assert_allclose(fit["popt"], [2/3, 4., 68.], rtol=1e-4)
    assert fit["optimization"]["attempted_starts"] == 13
    assert "rmse_normalized" in fit["residual_diagnostics"]
    assert fit["flag_codes"] == []
    run = {"id": "a", "curve_id": "a", "sample_id": "s", "temperature_c": 120.,
           "model": PRONY, "results": {"tau_s": float(fit["popt"][1]),
           "flag_codes": fit["flag_codes"], "flags": [
               "Near-equivalent starting guesses give relaxation times differing by more than 25%; modes may be unresolved."]}}
    _, eligibility = kinetic_inputs([run])
    assert eligibility["included_run_ids"] == ["a"]
    run["results"]["flag_codes"] = ["tau_outside_window"]
    _, eligibility = kinetic_inputs([run])
    assert eligibility["excluded"][0]["reason"] == "tau_outside_window"
