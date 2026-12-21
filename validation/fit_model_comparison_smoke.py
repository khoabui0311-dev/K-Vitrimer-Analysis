"""Actual same-revision API comparison of saved synthetic relaxation fits."""
from copy import deepcopy
import math
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from can_relax.core.models import PRONY
from vitrifit2.api import app, get_store
from vitrifit2.persistence import VitriFitStore
from vitrifit2.science import fit_saved_curve


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    with tempfile.TemporaryDirectory(prefix="synthetic-model-comparison-") as tmp:
        store = VitriFitStore(Path(tmp) / "workspace")
        sample = store.create_sample(store.create_project("Synthetic"), "Synthetic specimen")

        def imported(label, time, modulus):
            return store.import_experiment(sample, label+".csv", label.encode(), [
                {"source_curve_id":"synthetic curve", "temperature_c":100,
                 "time_s":time.tolist(), "modulus_mpa":modulus.tolist()}
            ])["curve_ids"][0]

        # A noisy stretched-exponential trace, many rows and irregular sampling.
        rng = np.random.default_rng(20)
        t = np.geomspace(.02, 500, 460)
        g = 5.3*np.exp(-(t/60)**.54)*(1+.004*rng.normal(size=len(t)))
        curve = imported("noisy-stretched", t, g)
        store.apply_region(curve, "keep", float(t[4]), float(t[-1]))
        store.apply_region(curve, "exclude", float(t[30]), float(t[40]))
        run_ids = [fit_saved_curve(store,curve,model,plateau,0.,
                      "slow" if model in (PRONY,"Dual_KWW") else "characteristic")["run_id"]
                   for model,plateau in [("Maxwell","Zero"),("Single_KWW","Zero"),
                                         (PRONY,"Zero"),("Single_KWW","Fit"),("Dual_KWW","Zero")]]
        original = [store.get_analysis(r) for r in run_ids]
        before_curve = store.get_curve(curve)

        def altered(record, mutate):
            result, cfg = deepcopy(record["results"]), deepcopy(record["config"])
            mutate(result,cfg)
            return store.save_analysis(record["curve_id"], record["model"],record["tau_definition"],
                                       cfg,result,revision_id=record["revision_id"])

        with patch.dict(app.dependency_overrides,{get_store:lambda:store}), TestClient(app) as client:
            def compare(ids, status=200):
                response=client.post("/api/analyses/model-comparison",json={"run_ids":ids})
                assert response.status_code==status,response.text[:1000]
                return response.json()
            report = compare(run_ids)
            assert report["sampled_observations"]<report["retained_observations"]
            assert report["score_observations"]==report["sampled_observations"]-1
            assert report["comparison_status"]=="comparable_conditional_scores"
            assert report["time_s"]==original[0]["results"]["fit_time_s"]
            assert report["normalized_observed"]==original[0]["results"]["fit_normalized_observed"]
            scores=[]
            for row,rec,p in zip(report["rows"],original,[1,2,3,3,5]):
                assert row["run_id"]==rec["id"] and row["free_mean_parameters"]==p
                assert row["likelihood_parameters"]==p+1
                y=np.asarray(rec["results"]["fit_normalized_observed"])
                pred=np.asarray(rec["results"]["fit_normalized_prediction"])
                assert row["prediction"]==pred.tolist()
                np.testing.assert_array_equal(row["residuals_normalized"], y-pred)
                z=(y-pred)[1:]
                n=len(z); k=p+1
                rss=math.fsum(float(v)**2 for v in z)
                base=n*math.log(rss/n)
                aicc=base+2*k+(2*k*(k+1))/(n-k-1)
                bic=base+k*math.log(n)
                assert math.isclose(row["conditional_aicc"],aicc,abs_tol=1e-10)
                assert math.isclose(row["conditional_bic"],bic,abs_tol=1e-10)
                assert math.isclose(row["rmse_mpa"],math.sqrt(rss/n)*report["reference_modulus_mpa"],rel_tol=1e-14)
                scores.append(aicc)
            np.testing.assert_allclose([r["delta_aicc"] for r in report["rows"]],
                                       np.asarray(scores)-min(scores),atol=1e-10,rtol=0)
            assert report["rows"][1]["conditional_aicc"]<report["rows"][0]["conditional_aicc"]
            assert [store.get_analysis(r) for r in run_ids]==original
            assert store.get_curve(curve)==before_curve
            # Fixed plateau is externally declared; count no free plateau.
            fixed_id=fit_saved_curve(store,curve,"Single_KWW","Fixed",0.01)["run_id"]
            fixed=compare([run_ids[1],fixed_id])["rows"][1]
            assert fixed["free_mean_parameters"]==2 and fixed["plateau_mode"]=="Fixed"
            assert math.isclose(fixed["plateau_mpa"],.01)

            # Same curve/revision but missing or false provenance is refused.
            rec=original[1]
            for mutate, fragment in [
                (lambda r,c:r.pop("reliability"),"optimizer evidence"),
                (lambda r,c:r["fit_normalized_observed"].__setitem__(4,.123),"observations do not match"),
                (lambda r,c:r["fit_normalized_prediction"].__setitem__(4,.123),"predictions do not match"),
                (lambda r,c:r["reliability"]["residuals_normalized"].__setitem__(4,.123),"residual evidence"),
                (lambda r,c:r["reliability"].update(covariance_parameter_names=["wrong"]),"parameter provenance"),
                (lambda r,c:r["reliability"]["engine"].update(scipy_version="unbound"),"engine identity"),
            ]:
                bad=altered(rec, mutate)
                assert fragment in compare([run_ids[0],bad],422)["detail"]
            bad=altered(rec,lambda r,c:(r["reliability"]["engine"].update(scipy_version="other"),
                                          c["engine_identity"].update(scipy_version="other")))
            assert "identical sampled data and engine identity" in compare([run_ids[0],bad],422)["detail"]
            def different_sampling(r,c):
                for k in ("fit_time_s","fit_normalized_observed","fit_normalized_prediction"):
                    r[k].pop(10)
                r["reliability"]["residuals_normalized"].pop(10)
                r["reliability"]["preprocessing"]["retained_points"]-=1
            bad=altered(rec,different_sampling)
            assert "identical sampled data" in compare([run_ids[0],bad],422)["detail"]
            assert "distinct" in compare([run_ids[0]]*2,422)["detail"]
            compare([run_ids[0],"missing"],404)

            other=imported("different-curve",t,g)
            other_fit=fit_saved_curve(store,other,"Maxwell")["run_id"]
            assert "same curve and exact processing revision" in compare([run_ids[0],other_fit],422)["detail"]
            store.apply_region(curve,"keep",float(t[20]),float(t[-1]))
            new_fit=fit_saved_curve(store,curve,"Maxwell")["run_id"]
            assert "same curve and exact processing revision" in compare([run_ids[0],new_fit],422)["detail"]
            historical=compare(run_ids)
            assert historical["historical_revision"] and historical["time_s"]==report["time_s"]
            for old,new in zip(report["rows"],historical["rows"]):
                assert {**new,"is_current":True}==old
            store=VitriFitStore(store.root)
            assert compare(run_ids)==historical

            # Numerical-floor fit: warn rather than invent likelihood ranking.
            tt=np.geomspace(.02,100,100)
            cc=imported("exact-exponential",tt,3*np.exp(-tt/20))
            floor=compare([fit_saved_curve(store,cc,m)["run_id"] for m in ("Maxwell","Single_KWW")])
            assert floor["comparison_status"]=="delta_aicc_unavailable_for_selection"
            assert any(r["score_status"]=="residual_numerical_floor" for r in floor["rows"])
            assert all(r["delta_aicc"] is None for r in floor["rows"])

            # Eight measured points => seven scored. Dual KWW k=6, n=k+1,
            # so its conditional AICc is undefined even with nonzero residuals.
            t8=np.geomspace(.1,150,8)
            g8=3*np.exp(-(t8/20)**.7)*np.array([1,.99,1.03,.98,1.02,.95,1.02,1])
            c8=imported("small-sample",t8,g8)
            small=compare([fit_saved_curve(store,c8,"Maxwell")["run_id"],
                           fit_saved_curve(store,c8,"Dual_KWW",component="slow")["run_id"]])
            assert small["rows"][1]["conditional_aicc"] is None
            assert small["rows"][1]["score_status"] in ("insufficient_observations_for_aicc","residual_numerical_floor")
            assert all(r["delta_aicc"] is None for r in small["rows"])
        print("PASS: 5 saved models/configurations and fixed plateau, identical downsampled data, independent conditional AICc/BIC/RMSE, 8 tampered evidence refusals, cross-curve/revision/duplicate/missing guards, historical reopen, numerical floor and small-n AICc refusal; no refit or mutation during comparison")


if __name__=="__main__":
    main()
