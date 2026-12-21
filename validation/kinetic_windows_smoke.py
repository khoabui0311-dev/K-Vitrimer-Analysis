"""Real HTTP acceptance with synthetic known two-region log-time trends."""
import csv
import io
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient
from scipy.stats import t as student_t

from can_relax.core.kinetics import R_GAS
from vitrifit2.api import app, get_store
from vitrifit2.arrhenius_policy import LEGACY_POLICY, MEAN_POLICY
from vitrifit2.persistence import VitriFitStore
from vitrifit2.science import fit_saved_curve


def main():
    with TemporaryDirectory() as tmp:
        store=VitriFitStore(Path(tmp)/"store")
        project=store.create_project("=Synthetic windows")
        a=store.create_sample(project,"Generated regimes")
        b=store.create_sample(project,"Generated VFT")
        seq=0
        def add(sample,temp,log_tau,*,unresolved=False,actual=False):
            nonlocal seq
            seq+=1
            tau=math.exp(log_tau)
            elapsed=np.r_[0., np.geomspace(max(tau/1000,.00001),tau*8,95)]
            modulus=3*np.exp(-elapsed/tau)
            raw="\n".join(f"{t:.17g},{m:.17g}" for t,m in zip(elapsed,modulus)).encode()
            cid=store.import_experiment(sample,f"synthetic-{seq}.csv",raw,[{
                "source_curve_id":"curve","temperature_c":temp,"time_s":elapsed.tolist(),
                "modulus_mpa":modulus.tolist()}])["curve_ids"][0]
            if actual:
                return fit_saved_curve(store,cid,"Maxwell")["run_id"]
            return store.save_analysis(cid,"Maxwell","fit:Maxwell:characteristic",
                {"plateau_mode":"Zero"},{"tau_s":tau,"flag_codes":["tau_outside_window"] if unresolved else []})
        low=[add(a,t,-15+6800/(t+273.15)+n,actual=True)
             for t,n in [(50,.04),(60,-.03),(60,.08),(60,-.11),(70,.12),(80,-.05)]]
        high=[add(a,t,-7+3600/(t+273.15)+n,actual=True)
              for t,n in [(100,.02),(110,-.04),(120,.08),(130,-.01),(140,.03)]]
        missing=add(a,90,3,unresolved=True)
        outer=add(a,160,2)
        vfts=[add(b,t,-15+1800/(t+273.15-153)) for t in (50,60,75,90,105,120,140)]
        ids=low+high+[missing,outer]+vfts
        before={r:store.get_analysis(r) for r in ids}
        def w(lo,hi,model="Arrhenius"):
            return {"model":model,"min_c":lo,"max_c":hi}
        with patch.dict(app.dependency_overrides,{get_store:lambda:store}), TestClient(app) as client:
            def save(runs,model="Arrhenius",mode="kinetics",windows=None):
                response=client.post("/api/comparisons",json={"name":"Synthetic windows","run_ids":runs,
                    "mode":mode,"settings":{"kinetic_model":model,"arrhenius_policy":LEGACY_POLICY,"windows":windows or {}}})
                assert response.status_code==201,response.text
                return response.json()["id"]
            cid=save(ids,windows={a:[50,140]})
            saved=store.get_comparison(cid)
            path="/api/comparisons/"+cid+"/kinetic-windows"
            request={"sample_id":a,"windows":[w(50,80),w(100,140),w(80,100),w(85,95),w(85,100),w(50,140,"VFT")]}
            def post(body=request,expected=200,endpoint=path):
                response=client.post(endpoint,json=body)
                assert response.status_code==expected,(response.status_code,response.text[:600])
                return response.json()
            report=post()
            assert report["parent_settings"]["arrhenius_policy"]==LEGACY_POLICY
            assert {r["run_id"] for r in report["sources"]}==set(low+high)
            assert {r["run_id"]:r["reason"] for r in report["parent_excluded"]}=={
                missing:"tau_outside_window",outer:"temperature_outside_window"}
            for source in report["sources"]+report["parent_excluded"]:
                assert source["revision_id"]==before[source["run_id"]]["revision_id"]
            one,two,bridge,empty,single,vft=report["windows"]
            assert one["n_observations"]==6 and one["n_distinct_temperatures"]==4
            assert two["n_observations"]==5 and two["n_distinct_temperatures"]==5
            assert one["arrhenius_policy"]==two["arrhenius_policy"]==MEAN_POLICY
            assert {o["run_id"] for o in one["membership"] if o["included"]}==set(low)
            assert {o["run_id"] for o in two["membership"] if o["included"]}==set(high)
            for result in (one,two):
                # Independent least-squares with temperature-level log means,
                # centered inverse Kelvin and explicit covariance.
                group={}
                included={m["run_id"] for m in result["membership"] if m["included"]}
                for src in report["sources"]:
                    if src["run_id"] in included:
                        group.setdefault(src["temperature_c"],[]).append(math.log(src["tau_s"]))
                x=np.array([1/(t+273.15) for t in sorted(group)])
                y=np.array([np.mean(group[t]) for t in sorted(group)])
                design=np.column_stack((np.ones(len(x)),x-x.mean()))
                intercept_center,slope=np.linalg.lstsq(design,y,rcond=None)[0]
                intercept=intercept_center-slope*x.mean()
                variance=np.sum((y-design@np.array([intercept_center,slope]))**2)/(len(x)-2)
                se=math.sqrt(variance*np.linalg.inv(design.T@design)[1,1])*R_GAS/1000
                ea=slope*R_GAS/1000
                margin=student_t.ppf(.975,len(x)-2)*se
                np.testing.assert_allclose([result["Ea_kj_mol"],*result["Ea_ci95_kj_mol"]],
                    [ea,ea-margin,ea+margin],rtol=0,atol=1e-9)
                curve=result["fitted_curve"]
                grid=np.array(curve["x_1000_per_k"])
                np.testing.assert_allclose(curve["ln_tau"],slope*grid/1000+intercept,atol=1e-11)
                np.testing.assert_allclose([grid[0],grid[-1]],1000*np.array([min(x),max(x)]),atol=1e-14)
                assert curve["extrapolated"] is False
            assert one["Ea_kj_mol"]>two["Ea_kj_mol"]+15
            assert bridge["n_distinct_temperatures"]==2 and bridge["Ea_ci95_kj_mol"] is None and bridge["r2_regression"] is None
            assert empty["status"]=="no_eligible_observations" and empty["fitted_curve"] is None
            assert single["status"]=="fit_unavailable" and single["n_distinct_temperatures"]==1
            pairs={tuple(o["window_indices"]):o for o in report["overlaps"]}
            assert (1,2) not in pairs and pairs[1,3]["n_shared_runs"]==1 and pairs[3,4]["n_shared_runs"]==0
            assert pairs[1,6]["n_shared_runs"]==len(low)
            assert pairs[2,5]["n_shared_runs"]==1
            # Test VFT on a known synthetic VFT curve, not an inferred
            # physical preference. Same window, different model allowed.
            vb=post({"sample_id":b,"windows":[w(50,140,"VFT"),w(50,140),w(50,60,"VFT")]})
            vr=vb["windows"][0]
            assert vr["status"]=="available" and vr["Ea_kj_mol"] is None and vr["Ea_ci95_kj_mol"] is None
            np.testing.assert_allclose([vr["parameters"][k] for k in ("A","B","T0")],[-15,1800,153],rtol=1e-6)
            assert vb["overlaps"][0]["n_shared_runs"]==7 and vb["windows"][2]["status"]=="fit_unavailable"
            # Parent's unavailable VFT fit must not preclude Arrhenius windows.
            small=save(low[:2],model="VFT")
            sr=post({"sample_id":a,"windows":[w(50,60),w(50,60,"VFT")]},endpoint="/api/comparisons/"+small+"/kinetic-windows")
            assert sr["windows"][0]["status"]=="available" and sr["windows"][1]["status"]=="fit_unavailable"
            csv_res=client.post(path+".csv",json=request)
            assert csv_res.status_code==200 and csv_res.headers["cache-control"]=="no-store"
            rows=list(csv.DictReader(io.StringIO(csv_res.content.decode("utf-8-sig"))))
            assert all(r["project_name"]=="'=Synthetic windows" for r in rows)
            for result in report["windows"]:
                wr=[r for r in rows if r["window_index"]==str(result["window_index"])]
                summary=[r for r in wr if r["row_kind"]=="window_summary"]
                assert len(summary)==1 and summary[0]["status"]==result["status"]
                if result["Ea_kj_mol"] is not None:
                    assert float(summary[0]["Ea_kj_mol"])==result["Ea_kj_mol"]
                membership=[r for r in wr if r["row_kind"]=="source"]
                assert len(membership)==len(low+high)
                for row,member in zip(membership,result["membership"]):
                    assert (row["run_id"],row["revision_id"],row["included"])==(member["run_id"],member["revision_id"],str(member["included"]))
                    assert row["reason"]==(member["reason"] or "")
                line=[r for r in wr if r["row_kind"]=="fit_line"]
                means=[r for r in wr if r["row_kind"]=="temperature_mean"]
                assert len(means)==len(result["temperature_means"] or [])
                assert all(not r["run_id"] and not r["tau_s"] for r in line+means)
                if result["fitted_curve"]:
                    assert len(line)==100
                    assert [float(r["ln_tau"]) for r in line]==result["fitted_curve"]["ln_tau"]
                else:
                    assert not line
            assert {r["run_id"] for r in rows if r["row_kind"]=="parent_excluded"}=={outer,missing}
            invalid=[[],[w(50,80)], [w(50,80)]*7,[w(50,80)]*2,[w(49,80),w(100,140)],
                     [w(50,50),w(100,140)],[w(70,60),w(100,140)],[w(True,80),w(100,140)],
                     [w("50",80),w(100,140)],[w(50,10**400),w(100,140)],
                     [w(-273.15,80),w(100,140)],[w(50,80,"unknown"),w(100,140)],
                     [w(50,80)|{"extra":1},w(100,140)]]
            for windows in invalid:
                post({"sample_id":a,"windows":windows},422)
            post(request|{"sample_id":"unknown"},422)
            post(request|{"extra":True},422)
            post(request,422,endpoint="/api/comparisons/"+save(low,mode="curves")+"/kinetic-windows")
            assert store.get_comparison(cid)==saved
            assert all(store.get_analysis(r)==before[r] for r in ids)
            # Trim even a parent-excluded run: no silent stale selection.
            store.apply_region(before[outer]["curve_id"],"keep",0,1)
            post(request,422)
            assert client.post(path+".csv",json=request).status_code==422
            print("PASS: 11 real fits, two independently verified equal-temperature Arrhenius slopes and CIs, VFT oracle, overlapping boundary/empty/one/two-T windows, unavailable parent VFT, 16 invalid requests, exact CSV membership/means/line, immutable save and stale excluded-run refusal")


if __name__=="__main__":
    main()
