"""Synthetic real API acceptance for forecast and Maxwell-equivalent Tv.

Run: python -m validation.kinetic_prediction_smoke
No external data, no remote CI. OLS covariance checked independently by
a centered NumPy design matrix and known Student quantile.
"""
import csv
import io
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient
from scipy.stats import t as student_t

from vitrifit2.api import app, get_store
from vitrifit2.arrhenius_policy import LEGACY_POLICY, MEAN_POLICY
from vitrifit2.persistence import VitriFitStore
from vitrifit2.science import fit_saved_curve


def main():
    with TemporaryDirectory() as tmp:
        store=VitriFitStore(Path(tmp)/"store")
        project=store.create_project("=Synthetic forecasts")
        sequence=0
        def sample(label):
            return store.create_sample(project,"Generated "+label)
        def add(s,temp,log_tau,*,plateau="Zero",unresolved=False,actual=False):
            nonlocal sequence
            sequence+=1
            tau=math.exp(log_tau)
            elapsed=np.r_[0.,np.geomspace(max(.001,tau/1000),tau*8,95)]
            modulus=3*np.exp(-elapsed/tau)
            raw=("\n".join(f"{t:.17g},{m:.17g}" for t,m in zip(elapsed,modulus))).encode()
            cid=store.import_experiment(s,f"synthetic-{sequence}.csv",raw,[{
                "source_curve_id":"curve","temperature_c":temp,"time_s":elapsed.tolist(),
                "modulus_mpa":modulus.tolist()}])["curve_ids"][0]
            if actual:
                return fit_saved_curve(store,cid,"Maxwell")["run_id"]
            return store.save_analysis(cid,"Maxwell","fit:Maxwell:characteristic",
                {"plateau_mode":plateau,"fixed_plateau_mpa":.2 if plateau=="Fixed" else 0},
                {"tau_s":tau,"flag_codes":["tau_outside_window"] if unresolved else []})
        a,b,c,d,e,f=map(sample,("A","B","C","D","E","F"))
        # Real fit pipeline for the noisy equal-temperature-mean Arrhenius data.
        aa=[add(a,t,-17+7200/(t+273.15)+noise,actual=True)
            for t,noise in [(61,.07),(73,-.09),(73,.03),(86,.12),(101,-.02),(113,.04)]]
        excluded=add(a,180,1)
        unresolved=add(a,91,2,unresolved=True)
        bb=[add(b,t,-20+8000/(t+273.15)) for t in (80,110)]
        cc=[add(c,t,-19+7600/(t+273.15)) for t in (70,80,90,100)]
        dd=[add(d,t,-20+8000/(t+273.15),plateau="Fixed") for t in (75,95,115)]
        ee=[add(e,t,-15+1800/(t+273.15-153)) for t in (55,65,80,95,110,125)]
        ff=[add(f,t,20-5000/(t+273.15)) for t in (65,85,105,125)]
        with patch.dict(app.dependency_overrides,{get_store:lambda:store}), TestClient(app) as client:
            def save(ids,model="Arrhenius",policy=MEAN_POLICY,mode="kinetics",windows=None):
                response=client.post("/api/comparisons",json={"name":"Synthetic kinetics","run_ids":ids,
                    "mode":mode,"settings":{"kinetic_model":model,"arrhenius_policy":policy,"windows":windows or {}}})
                assert response.status_code==201,response.text
                return response.json()["id"]
            cid=save(aa+[excluded,unresolved]+bb+cc+dd+ff,windows={a:[60,120]})
            def request(id=cid,s=a,temps=None,allow=True,tv=None,expected=200,**extras):
                body=dict(sample_id=s,temperatures_c=[82,42,135] if temps is None else temps,
                    allow_extrapolation=allow,tv=tv or {"mode":"none"},**extras)
                res=client.post("/api/comparisons/"+id+"/predict",json=body)
                assert res.status_code==expected,(res.status_code,res.text[:800])
                return res.json()
            catalog=client.get("/api/comparisons/"+cid+"/prediction-catalog")
            assert catalog.status_code==200 and len(catalog.json()["samples"])==5
            before={r:store.get_analysis(r) for r in aa}
            comparison_before=store.get_comparison(cid)
            shear={"mode":"shear","modulus_mpa":.75,"confirmed":True}
            E={"mode":"tensile_incompressible","modulus_mpa":2.25,"confirmed":True}
            out=request(tv=shear)
            assert [p["domain"] for p in out["predictions"]]==["within_measured_window","extrapolated","extrapolated"]
            assert {s["run_id"] for s in out["sources"]}==set(aa)
            assert {s["run_id"] for s in out["excluded"]}=={excluded,unresolved}
            assert all(s["revision_id"]==before[s["run_id"]]["revision_id"] for s in out["sources"])
            # Independent regression: mean logs by T, centered inverse T and
            # direct matrix covariance, not the comparison's linregress route.
            grouped={}
            for r in out["sources"]:
                grouped.setdefault(r["temperature_c"],[]).append(math.log(r["tau_s"]))
            x=np.array([1/(t+273.15) for t in sorted(grouped)])
            y=np.array([np.mean(grouped[t]) for t in sorted(grouped)])
            xbar=np.mean(x)
            design=np.column_stack([np.ones(len(x)),x-xbar])
            coef=np.linalg.lstsq(design,y,rcond=None)[0]
            variance=np.sum((y-design@coef)**2)/(len(y)-2)
            covariance=variance*np.linalg.inv(design.T@design)
            for p in out["predictions"]:
                v=np.array([1.,1/(p["temperature_c"]+273.15)-xbar])
                logtau=float(v@coef)
                half=student_t.ppf(.975,len(y)-2)*math.sqrt(float(v@covariance@v))
                np.testing.assert_allclose([p["ln_tau"],*p["ci95"]["ln_tau"]],[logtau,logtau-half,logtau+half],rtol=0,atol=2e-11)
                assert math.isclose(p["tau_s"],math.exp(logtau),rel_tol=1e-11)
                assert p["ci95"]["df"]==len(y)-2
            target=math.log(1e12/(.75*1e6))
            expected=coef[1]/(target-(coef[0]-coef[1]*xbar))-273.15
            assert math.isclose(out["tv"]["tv_c"],expected,abs_tol=1e-9)
            assert out["tv"]["ci95"] is None and out["tv"]["domain"]=="extrapolated"
            exported=client.post("/api/comparisons/"+cid+"/predict.csv",json={
                "sample_id":a,"temperatures_c":[82,42,135],"allow_extrapolation":True,"tv":shear})
            assert exported.status_code==200 and exported.headers["cache-control"]=="no-store"
            rows=list(csv.DictReader(io.StringIO(exported.content.decode("utf-8-sig"))))
            assert len(rows)==4 and rows[-1]["row_kind"]=="tv_proxy"
            assert float(rows[-1]["tv_c"])==out["tv"]["tv_c"] and rows[-1]["tau_s"]==""
            assert float(rows[-1]["threshold_pa_s"])==1e12
            for row,p in zip(rows[:3],out["predictions"]):
                assert row["row_kind"]=="forecast" and row["tv_c"]==""
                assert float(row["ln_tau"])==p["ln_tau"]
                assert float(row["ci95_ln_lower"])==p["ci95"]["ln_tau"][0]
                assert row["project_name"].startswith("'=")
                assert {tuple(pair) for pair in json.loads(row["included_run_revision_json"])}=={
                    (r["run_id"],r["revision_id"]) for r in out["sources"]}
            eout=request(tv=E)
            assert eout["tv"]["tv_c"]==out["tv"]["tv_c"] and eout["tv"]["shear_modulus_mpa"]==.75
            blocked=request(allow=False,tv=shear)
            assert blocked["predictions"][0]["status"]=="available"
            assert all(p["status"]=="extrapolation_not_confirmed" and p["tau_s"] is None for p in blocked["predictions"][1:])
            assert blocked["tv"]["status"]=="unavailable" and blocked["tv"]["tv_c"] is None
            for s in (b,c):
                p=request(s=s)["predictions"][0]
                assert p["ci95"] is None
            assert "plateau" in request(s=d,tv=shear)["tv"]["reason"]
            assert "slope" in request(s=f,tv=shear)["tv"]["reason"]
            legacy=save(aa,policy=LEGACY_POLICY)
            assert request(id=legacy)["predictions"][0]["ci95"] is None
            vft=save(ee,model="VFT")
            v=request(id=vft,s=e,temps=[75,-140,170],tv=shear)
            parameters=v["parameters"]
            assert math.isclose(v["predictions"][0]["ln_tau"],parameters["A"]+parameters["B_k"]/(348.15-parameters["T0_k"]),abs_tol=1e-13)
            assert v["predictions"][0]["ci95"] is None
            assert v["predictions"][1]["status"]=="outside_vft_domain"
            assert v["tv"]["status"]=="available"
            assert math.isclose(v["tv"]["tv_c"],parameters["T0_k"]+parameters["B_k"]/(target-parameters["A"])-273.15,abs_tol=1e-10)
            # Claude review F1: a finite component/characteristic forecast
            # is not sufficient evidence for total Maxwell viscosity.
            for fitting_model,definition in [
                ("Single_KWW","fit:Single_KWW:characteristic"),
                ("Dual_KWW","fit:Dual_KWW:fast"),("Dual_KWW","fit:Dual_KWW:slow"),
                ("Two-Maxwell (Prony)","fit:Two-Maxwell (Prony):fast"),
                ("Two-Maxwell (Prony)","fit:Two-Maxwell (Prony):slow"),
                ("Maxwell","observed:1e"),("Single_KWW","fit:Maxwell:characteristic")]:
                ids=[]
                for rid in aa:
                    base=before[rid]
                    ids.append(store.save_analysis(base["curve_id"],fitting_model,definition,
                        {"plateau_mode":"Zero"},{"tau_s":base["results"]["tau_s"],"flag_codes":[]}))
                alt=save(ids)
                withheld=request(id=alt,tv=shear)
                assert withheld["predictions"][0]["status"]=="available"
                assert withheld["tv"]["status"]=="unavailable" and withheld["tv"]["tv_c"] is None
                assert "Maxwell characteristic tau" in withheld["tv"]["reason"]
                res=client.post("/api/comparisons/"+alt+"/predict.csv",json={
                    "sample_id":a,"temperatures_c":[82],"allow_extrapolation":True,"tv":shear})
                assert res.status_code==200
                last=list(csv.DictReader(io.StringIO(res.content.decode("utf-8-sig"))))[-1]
                assert last["row_kind"]=="tv_proxy" and last["tv_c"]=="" and "Maxwell characteristic tau" in last["tv_reason"]
            huge=request(temps=[-273.1499],tv={"mode":"none"})
            assert huge["predictions"][0]["status"]=="log_time_only" and huge["predictions"][0]["tau_s"] is None
            refusals=[
                dict(temps=[]),dict(temps=[True]),dict(temps=["70"]),dict(temps=[-273.15]),
                dict(temps=[70,70]),dict(temps=[10**400]),dict(temps=list(range(101))),
                dict(allow="yes"),dict(s="not-a-sample"),dict(tv=shear|{"confirmed":False}),
                dict(tv=shear|{"modulus_mpa":0}),dict(tv=shear|{"modulus_mpa":True}),
                dict(tv=shear|{"modulus_mpa":"0.75"}),dict(tv=shear|{"modulus_mpa":10**400}),
                dict(tv={"mode":"none","modulus_mpa":1}),dict(tv={"mode":"unknown"}),
                dict(id=save(aa,mode="curves")),dict(id="missing",expected=404)]
            for item in refusals:
                status=item.pop("expected",422)
                request(expected=status,**item)
            # No writes to settings or analysis snapshots.
            assert store.get_comparison(cid)==comparison_before
            assert all(store.get_analysis(r)==before[r] for r in aa)
            curve=before[aa[0]]["curve_id"]
            store.apply_region(curve,"keep",0,1)
            request(expected=422)
            assert client.post("/api/comparisons/"+cid+"/predict.csv",json={
                "sample_id":a,"temperatures_c":[82],"allow_extrapolation":True,"tv":shear}).status_code==422
            print("PASS: 6 real curve fits, 5 temperature means, independent log-mean covariance, two-point/exact/legacy/VFT interval refusal, VFT singularity, Tv shear/E/3, seven non-Maxwell definition/model refusals with forecast retained, plateau/slope/extrapolation guards, numeric log-only, 18 invalid HTTP requests, exact CSV and provenance, stale refusal, immutable reopen")
            print("Synthetic Tv",out["tv"]["tv_c"],"°C; forecast 82 °C",out["predictions"][0]["tau_s"],"s")


if __name__=="__main__":
    main()
