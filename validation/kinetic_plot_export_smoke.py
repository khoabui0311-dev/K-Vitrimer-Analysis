"""Actual saved kinetic CSV API acceptance using independent synthetic curves."""
import csv
from io import StringIO
import math
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vitrifit2.api import app, get_store
from vitrifit2.arrhenius_policy import MEAN_POLICY, LEGACY_POLICY
from vitrifit2.kinetic_plot_export import KINETIC_COLUMNS
from vitrifit2.persistence import VitriFitStore
from can_relax.core.kinetics import R_GAS


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    with tempfile.TemporaryDirectory(prefix="synthetic-kinetics-csv-") as tmp:
        store = VitriFitStore(Path(tmp) / "workspace")
        project = store.create_project("=synthetic project")
        a = store.create_sample(project, "@sample A")
        b = store.create_sample(project, "sample B")
        c = store.create_sample(project, "sample C")
        runs, details = [], {}

        def add(sample, temp, tau, flags=()):
            i = len(runs)
            curve = store.import_experiment(sample, f"+synthetic-{i}.csv",
                     f"synthetic-{i}".encode(), [{"source_curve_id": "curve",
                     "temperature_c": temp, "time_s": [.01, 1., 100., 10000.],
                     "modulus_mpa": [10., 8., 4., 1.]}])["curve_ids"][0]
            run = store.save_analysis(curve, "Maxwell", "fit:Maxwell:characteristic",
                                      {}, {"tau_s": tau, "flag_codes": list(flags)})
            details[run] = (sample, temp, tau, curve, store.get_analysis(run)["revision_id"])
            runs.append(run)
            return run

        # Independent exact Arrhenius lines, unequal replicate counts, and
        # distinct windows. Excluded observations must not alter regression.
        for sample, ea, intercept, temperatures in [(a, 65000., -20., [70, 80, 80, 80, 90, 100]),
                                                     (b, 90000., -26., [100, 120])]:
            for temp in temperatures:
                offset = [0., .07, -.07][sum(details[r][1] == 80 and details[r][0] == a for r in runs)] if sample == a and temp == 80 else 0.
                add(sample, temp, math.exp(intercept + ea/R_GAS/(temp+273.15) + offset))
        outside = add(a, 160, 1.)
        unresolved = add(a, 85, 200., ["tau_outside_window"])
        no_eligible = add(c, 85, 200., ["tau_outside_window"])
        selected = list(runs)
        arr_windows = {a:[70,100], b:[100,120], c:[70,100]}
        with patch.dict(app.dependency_overrides, {get_store:lambda:store}), TestClient(app) as client:
            def save(ids, mode="kinetics", **settings):
                res = client.post("/api/comparisons", json={"name":"=synthetic comparison",
                    "mode":mode,"run_ids":ids,"settings":settings})
                assert res.status_code == 201, res.text
                return res.json()["id"]
            def download(cid, status=200):
                res = client.get(f"/api/comparisons/{cid}/kinetics.csv")
                assert res.status_code == status, res.text[:1000]
                if status != 200:
                    assert "content-disposition" not in res.headers
                    return res.json()["detail"]
                assert res.content.startswith(b"\xef\xbb\xbf")
                assert res.headers["cache-control"] == "no-store"
                assert "vitrifit-kinetics-plot.csv" in res.headers["content-disposition"]
                reader = csv.DictReader(StringIO(res.content.decode("utf-8-sig")))
                assert tuple(reader.fieldnames) == KINETIC_COLUMNS
                return list(reader)
            cid = save(selected, kinetic_model="Arrhenius", windows=arr_windows, arrhenius_policy=MEAN_POLICY)
            rows = download(cid)
            obs = [r for r in rows if r["row_kind"] == "observation"]
            means = [r for r in rows if r["row_kind"] == "temperature_mean"]
            lines = [r for r in rows if r["row_kind"] == "model_line"]
            assert len(obs) == len(selected) == 11 and len(means) == 6 and len(lines) == 200
            assert [r["run_id"] for r in obs] == selected
            for r in obs:
                sample, temp, tau, curve, rev = details[r["run_id"]]
                assert r["sample_id"] == sample and r["curve_id"] == curve and r["revision_id"] == rev
                assert float(r["temperature_c"]) == temp
                assert float(r["observed_tau_s"]) == tau
                assert float(r["ln_tau"]) == math.log(tau)
                assert float(r["x_1000_per_k"]) == 1000/(temp+273.15)
                assert r["project_name"] == "'=synthetic project" and r["comparison_name"] == "'=synthetic comparison"
                assert r["original_filename"].startswith("'+synthetic-")
                if r["run_id"] == outside:
                    assert r["exclusion_reason"] == "temperature_outside_window"
                elif r["run_id"] in (unresolved, no_eligible):
                    assert r["exclusion_reason"] == "tau_outside_window"
                assert (r["inclusion_status"] == "excluded") == (r["run_id"] in (outside, unresolved, no_eligible))
            assert next(r for r in obs if r["run_id"]==no_eligible)["fit_status"] == "no_eligible_observations"
            mean80 = next(r for r in means if r["sample_id"] == a and r["temperature_c"] == "80.0")
            assert mean80["n_replicates_at_temperature"] == "3"
            assert math.isclose(float(mean80["ln_tau"]), -20 + 65000/R_GAS/353.15, abs_tol=1e-14)
            assert all(not r["run_id"] and not r["observed_tau_s"] for r in means+lines)
            report = client.post("/api/compare", json={"mode":"kinetics","run_ids":selected,
                "kinetic_model":"Arrhenius","windows":arr_windows,"arrhenius_policy":MEAN_POLICY})
            assert report.status_code == 200
            for s, ea, intercept in [(a,65000.,-20.), (b,90000.,-26.)]:
                group = [r for r in lines if r["sample_id"] == s]
                fit = next(x for x in report.json()["samples"] if x["sample_id"] == s)
                x = np.array([float(r["x_1000_per_k"]) for r in group])
                y = np.array([float(r["ln_tau"]) for r in group])
                assert x.tolist() == fit["fitted_curve"]["x_1000_per_k"]
                assert y.tolist() == fit["fitted_curve"]["ln_tau"]
                np.testing.assert_allclose(y, intercept+ea/R_GAS*x/1000, atol=2e-12, rtol=0)
                assert abs(float(group[0]["Ea_kj_mol"])-ea/1000)<1e-8
                assert x.min() >= 1000/(arr_windows[s][1]+273.15)
                assert math.isclose(x.max(),1000/(arr_windows[s][0]+273.15), rel_tol=1e-14)
                if s==b:
                    assert not group[0]["Ea_ci95_lower_kj_mol"] and not group[0]["r2_regression"]
                    assert "Two-point" in group[0]["fit_warning"]
                    assert group[0]["ci_df"] == "0"
                else:
                    assert group[0]["n_observations"] == "6" and group[0]["ci_df"] == "2"
                    assert "not propagated" in group[0]["uncertainty_limitations"]
            legacy = download(save(selected, windows=arr_windows, arrhenius_policy=LEGACY_POLICY))
            assert not any(r["row_kind"] == "temperature_mean" for r in legacy)
            assert all(r["arrhenius_policy"] == LEGACY_POLICY for r in legacy)
            assert "provisional" in next(r for r in legacy if r["sample_id"]==a)["fit_warning"]
            empty = download(save([unresolved,no_eligible]))
            assert len(empty) == 2 and all(r["inclusion_status"] == "excluded" for r in empty)
            one = download(save([selected[0],no_eligible]))
            assert len([r for r in one if r["row_kind"]=="observation"])==2
            assert not any(r["row_kind"]=="model_line" for r in one)
            assert "fit_unavailable" in {r["fit_status"] for r in one}

            # Separate independent VFT example. Check every model-line point
            # against the analytical generating equation, not just the API.
            v = store.create_sample(project,"synthetic VFT")
            A,B,T0 = -10.,1400.,270.
            vft_ids = [add(v,t,math.exp(A+B/(t+273.15-T0))) for t in (70,80,90,100,110)]
            vft = download(save(vft_ids, kinetic_model="VFT"))
            vlines = [r for r in vft if r["row_kind"]=="model_line"]
            assert len(vft)==105 and len(vlines)==100
            assert all(not r["arrhenius_policy"] and not r["Ea_kj_mol"] for r in vft)
            assert not any(r["row_kind"]=="temperature_mean" for r in vft)
            x = np.array([float(r["x_1000_per_k"]) for r in vlines])
            y = np.array([float(r["ln_tau"]) for r in vlines])
            np.testing.assert_allclose(y, A+B/(1000/x-T0), atol=1e-7, rtol=0)
            np.testing.assert_allclose([float(vlines[0][p]) for p in ("vft_A","vft_B_k","vft_T0_k")],
                                      [A,B,T0], atol=1e-4, rtol=0)
            assert all(not r["run_id"] and not r["observed_tau_s"] for r in vlines)
            assert download(cid) == rows
            store = VitriFitStore(store.root)
            assert download(cid) == rows
            assert "only for saved kinetic" in download(save(selected[:2],mode="curves"),422)
            assert "one analysis run" in download(save([selected[0], selected[1], selected[0]]),422)
            download("missing",404)
            with patch("vitrifit2.kinetic_plot_export.MAX_ROWS", 50):
                assert "row limit" in download(cid,422)
            # Do not silently refit/reconstruct a stale saved kinetic selection.
            store.apply_region(details[selected[0]][3],"keep",0.01,100.)
            assert "stale" in download(cid,422).lower()
            summary = client.get(f"/api/comparisons/{cid}/export.csv")
            assert summary.status_code==200
        print("PASS: 217 Arrhenius rows, 105 VFT rows, analytical line/slope/parameters, exact comparison parity, excluded points & replicate means, two-point CI refusal, legacy/empty/insufficient fits, duplicate/stale/wrong mode/missing/row-limit guards, reopen and summary compatibility")


if __name__ == "__main__":
    main()
