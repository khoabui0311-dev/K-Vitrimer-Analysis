"""Synthetic HTTP regression acceptance for revision-verified parameter plots."""
from copy import deepcopy
import csv
import io
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient

from can_relax.core.models import PRONY
from vitrifit2.api import app,get_store
from vitrifit2.persistence import VitriFitStore
from vitrifit2.science import fit_saved_curve
from vitrifit2.parameter_trends import METRIC_KEYS


def main():
    with TemporaryDirectory() as tmp:
        store=VitriFitStore(Path(tmp)/"workspace")
        project=store.create_project("=Synthetic trends")
        a=store.create_sample(project,"Generated one")
        b=store.create_sample(project,"Generated two")
        seq=0
        t=np.geomspace(.02,6000,430)
        def curve(sample,temp,modulus):
            nonlocal seq
            seq+=1
            raw="\n".join(f"{x:.17g},{y:.17g}" for x,y in zip(t,modulus)).encode()
            return store.import_experiment(sample,f"generated-{seq}.csv",raw,[{
                "source_curve_id":"synthetic","temperature_c":temp,"time_s":t.tolist(),
                "modulus_mpa":modulus.tolist()}])["curve_ids"][0]
        def fit(sample,temp,model,modulus,mode="Zero",plateau=0,component="characteristic"):
            c=curve(sample,temp,modulus)
            return fit_saved_curve(store,c,model,mode,plateau,component)["run_id"]
        def kww(sample,temp,beta,tau,mode="Zero",plateau=0):
            return fit(sample,temp,"Single_KWW",plateau+4*np.exp(-(t/tau)**beta),mode,plateau)
        k0=kww(a,60,.48,165)
        k1=kww(a,80,.60,78)
        krep=kww(a,80,.64,72)
        k2=kww(b,80,.70,85)
        kfix1=kww(a,90,.58,49,"Fixed",.12)
        kfix2=kww(a,100,.69,36,"Fixed",.12)
        kfix3=kww(a,100,.75,40,"Fixed",.20)
        kfit=kww(a,110,.66,25,"Fit",.15)
        outer=kww(a,140,.72,11)
        # Each adversarial record uses a separate curve: the existing selection
        # forbids multiple analysis runs for a single measured curve.
        def altered(source_id,mutator):
            rec=store.get_analysis(source_id)
            r,c=deepcopy(rec["results"]),deepcopy(rec["config"])
            mutator(r,c)
            return store.save_analysis(rec["curve_id"],rec["model"],rec["tau_definition"],c,r,
                                       revision_id=rec["revision_id"])
        unresolved=altered(kww(a,95,.6,45),lambda r,c:r["flag_codes"].append("tau_outside_window"))
        no_evidence=altered(kww(a,96,.6,45),lambda r,c:r.pop("reliability"))
        bad_tau=altered(kww(a,97,.6,45),lambda r,c:r.update(tau_s=r["tau_s"]*1.2))
        bad_beta=altered(kww(a,98,.6,45),lambda r,c:r.update(beta=.9))
        bad_prediction=altered(kww(a,99,.6,45),lambda r,c:r["fit_normalized_prediction"].__setitem__(5,.123))
        bad_revision=altered(kww(a,101,.6,45),lambda r,c:r.update(revision_id="not-pinned"))
        good=[k0,k1,krep,k2,kfix1,kfix2,kfix3,kfit]
        bad=[no_evidence,bad_tau,bad_beta,bad_prediction,bad_revision]
        all_k=good+[outer,unresolved]+bad

        dual=[]
        for temp,fraction,fast,bf,slow,bs in [(70,.35,15,.70,220,.55),(100,.40,8,.8,100,.60)]:
            g=5*(fraction*np.exp(-(t/fast)**bf)+(1-fraction)*np.exp(-(t/slow)**bs))
            dual.append(fit(a,temp,"Dual_KWW",g,component="slow"))
        prony=[]
        for temp,fraction,fast,slow in [(80,.4,10,180),(110,.55,5,75)]:
            g=.12+5*(fraction*np.exp(-t/fast)+(1-fraction)*np.exp(-t/slow))
            prony.append(fit(a,temp,PRONY,g,"Fixed",.12,component="fast"))
        maxwell=[fit(a,temp,"Maxwell",4*np.exp(-t/tau)) for temp,tau in [(70,100),(100,25)]]
        snapshots={r:store.get_analysis(r) for r in all_k+dual+prony+maxwell}

        with patch.dict(app.dependency_overrides,{get_store:lambda:store}), TestClient(app) as client:
            def save(ids,mode="kinetics",windows=None):
                res=client.post("/api/comparisons",json={"name":"=Synthetic trend comparison","run_ids":ids,
                    "mode":mode,"settings":{"windows":windows or {}}})
                assert res.status_code==201,res.text
                return res.json()["id"]
            def get(cid,status=200):
                res=client.get("/api/comparisons/"+cid+"/parameter-trends")
                assert res.status_code==status,(res.status_code,res.text[:1000])
                if status==200: assert res.headers["cache-control"]=="no-store"
                return res.json()
            cid=save(all_k,windows={a:[60,115]})
            original=store.get_comparison(cid)
            out=get(cid)
            rows={r["run_id"]:r for r in out["rows"]}
            assert list(rows)==all_k
            assert len(out["metrics"])==12 and {m["key"] for m in out["metrics"]}==set(METRIC_KEYS)
            assert {rid for rid,row in rows.items() if row["status"]=="verified"}==set(good)
            assert rows[outer]["reason"]=="temperature_outside_window"
            assert rows[unresolved]["reason"]=="tau_outside_window"
            assert all(rows[r]["status"]=="unverified_fit" for r in bad)
            assert "selected tau differs" in rows[bad_tau]["reason"]
            assert "beta differs" in rows[bad_beta]["reason"]
            assert "predictions do not match" in rows[bad_prediction]["reason"]
            assert all(all(v is None for v in rows[r]["values"].values()) for r in bad+[outer,unresolved])
            assert rows[no_evidence]["saved_tau_s"]>0 and rows[unresolved]["saved_tau_s"] is None
            assert len(out["groups"])==5
            assert rows[k0]["group_id"]==rows[k1]["group_id"]==rows[krep]["group_id"]
            assert rows[k2]["group_id"]!=rows[k1]["group_id"]
            assert rows[kfix1]["group_id"]==rows[kfix2]["group_id"]
            assert rows[kfix3]["group_id"]!=rows[kfix2]["group_id"]
            assert rows[kfit]["group_id"]!=rows[kfix2]["group_id"]
            # Individual replicate points are retained, not aggregated.
            assert rows[k1]["temperature_c"]==rows[krep]["temperature_c"]==80
            for rid in good:
                r=rows[rid]
                s=snapshots[rid]
                v=r["values"]
                rev=store.get_curve_revision(s["curve_id"],s["revision_id"])
                raw_t=np.asarray(rev["time_s"])[rev["mask"]]
                raw_g=np.asarray(rev["modulus_mpa"])[rev["mask"]]
                assert r["reference_time_s"]==raw_t[0] and v["reference_modulus_mpa"]==raw_g[0]
                assert r["revision_id"]==s["revision_id"]
                assert v["tau_selected_s"]==s["results"]["parameters"][0]
                assert v["beta"]==s["results"]["parameters"][1]
                assert v["beta_fast"] is None and v["tau_fast_s"] is None
                assert v["plateau_mpa"]==s["results"]["reliability"]["plateau_mpa"]
                assert v["plateau_over_reference"]==v["plateau_mpa"]/v["reference_modulus_mpa"]
                y=np.asarray(s["results"]["fit_normalized_observed"])[1:]
                prediction=np.asarray(s["results"]["fit_normalized_prediction"])[1:]
                err=y-prediction
                np.testing.assert_allclose(v["rmse_normalized"],np.sqrt(np.mean(err**2)),rtol=1e-14)
                np.testing.assert_allclose(v["r2_excluding_reference"],1-np.sum(err**2)/np.sum((y-y.mean())**2),rtol=1e-14)
                assert r["x_1000_per_k"]==1000/(r["temperature_c"]+273.15)
            assert abs(rows[k0]["values"]["beta"]-.48)<1e-7
            assert abs(rows[kfix2]["values"]["plateau_mpa"]-.12)<1e-12
            assert abs(rows[kfit]["values"]["plateau_mpa"]-.15)<1e-6
            # Multi-mode ordered component extraction, without beta invention.
            for model,ids in [("Dual_KWW",dual),(PRONY,prony),("Maxwell",maxwell)]:
                other=get(save(ids))
                assert all(r["status"]=="verified" for r in other["rows"]),other["rows"]
                for row in other["rows"]:
                    p=snapshots[row["run_id"]]["results"]["parameters"]
                    v=row["values"]
                    assert v["beta"] is None
                    if model=="Dual_KWW":
                        assert [v["fast_fraction"],v["tau_fast_s"],v["beta_fast"],v["tau_slow_s"],v["beta_slow"]]==p
                        assert v["tau_selected_s"]==p[3] and p[1]<=p[3]
                    elif model==PRONY:
                        assert [v["fast_fraction"],v["tau_fast_s"],v["tau_slow_s"]]==p
                        assert v["tau_selected_s"]==p[1] and v["beta_fast"] is None and v["beta_slow"] is None
                    else:
                        assert v["tau_selected_s"]==p[0] and v["tau_fast_s"] is None and v["fast_fraction"] is None
            # All withheld/empty parent selections still produce explicit rows, not synthetic zeros.
            empty=get(save([k0,k1],windows={a:[120,130]}))
            assert not empty["groups"] and all(r["status"]=="parent_excluded" for r in empty["rows"])
            legacy=get(save([no_evidence,bad_tau]))
            assert not legacy["groups"] and all(r["status"]=="unverified_fit" for r in legacy["rows"])
            res=client.get("/api/comparisons/"+cid+"/parameter-trends.csv")
            assert res.status_code==200 and res.headers["cache-control"]=="no-store"
            exported=list(csv.DictReader(io.StringIO(res.content.decode("utf-8-sig"))))
            assert len(exported)==len(all_k)
            for row in exported:
                r=rows[row["run_id"]]
                assert row["revision_id"]==r["revision_id"] and row["status"]==r["status"]
                assert row["project_name"]=="'=Synthetic trends"
                for key in METRIC_KEYS:
                    assert (float(row[key]) if row[key] else None)==r["values"][key]
            get(save([k0,k1],mode="curves"),422)
            get("nonexistent",404)
            assert store.get_comparison(cid)==original
            assert all(store.get_analysis(r)==s for r,s in snapshots.items())
            store.apply_region(snapshots[outer]["curve_id"],"keep",.1,100)
            get(cid,422)
            assert client.get("/api/comparisons/"+cid+"/parameter-trends.csv").status_code==422
            print("PASS: 14 verified real fits across KWW/Dual KWW/Prony/Maxwell, fixed and fitted plateau groups, replicate retention, independent reference/RMSE/R², 5 evidence refusals, 2 parent exclusions, all-empty/legacy report, exact CSV, immutable data, stale excluded run refusal")


if __name__=="__main__":
    main()
