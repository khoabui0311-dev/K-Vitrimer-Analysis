"""Synthetic HTTP acceptance for measured and model threshold crossings."""
from copy import deepcopy
import csv
import io
import json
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


def main():
    with TemporaryDirectory() as tmp:
        store=VitriFitStore(Path(tmp)/"workspace")
        project=store.create_project("=Synthetic crossings")
        a=store.create_sample(project,"Generated sample A")
        b=store.create_sample(project,"Generated sample B")
        sequence=0
        def imported(sample,temp,t,g):
            nonlocal sequence
            sequence+=1
            raw="\n".join(f"{x:.17g},{y:.17g}" for x,y in zip(t,g)).encode()
            return store.import_experiment(sample,f"generated-{sequence}.csv",raw,[{
                "source_curve_id":"synthetic","temperature_c":temp,"time_s":list(t),"modulus_mpa":list(g)}])["curve_ids"][0]
        def fit(sample,temp,t,g,model="Single_KWW",plateau_mode="Zero",plateau=0,component="characteristic",trim=None):
            c=imported(sample,temp,t.tolist(),g.tolist())
            if trim:
                store.apply_region(c,*trim)
            return fit_saved_curve(store,c,model,plateau_mode,plateau,component)["run_id"]
        t=np.geomspace(.05,1200,420)
        kww=[]
        for temp,tau,beta in [(60,140,.46),(85,58,.61),(105,22,.7)]:
            # Retained reference is deliberately far from model time origin.
            kww.append(fit(a,temp,t,4*np.exp(-(t/tau)**beta),trim=("keep",8,1200)))
        plateau=fit(b,80,t,2.5+2*np.exp(-(t/70)**.55),plateau_mode="Fixed",plateau=2.5)
        shortt=np.geomspace(.05,120,120)
        short=fit(b,105,shortt,4*np.exp(-(shortt/100)**.6))
        # Mask a bracket around a model threshold with otherwise exact raw curve.
        mt=np.linspace(.1,220,441)
        gap=fit(b,90,mt,4*np.exp(-(mt/65)**.6),trim=("exclude",55,75))
        outer=fit(a,150,t,4*np.exp(-(t/15)**.62))
        def synthetic(temp,g,*,flag=False,trim=None,times=None):
            times=times or list(range(len(g)))
            c=imported(b,temp,times,g)
            if trim:
                store.apply_region(c,*trim)
            return store.save_analysis(c,"Single_KWW","fit:Single_KWW:characteristic",
                {"plateau_mode":"Zero","component":"characteristic"},{"tau_s":2.5,
                "flag_codes":["tau_outside_window"] if flag else []})
        # Missing/unverified optimizer evidence must not block observation extraction.
        unresolved=synthetic(70,[10.,7.,3.,2.,1.],flag=True)
        legacy=synthetic(75,[10.,7.,3.,2.,1.])
        ambiguous=synthetic(76,[10.,3.,5.,2.,1.])
        rebound=synthetic(77,[10.,7.,3.,4.,5.])
        # The removed points actually straddle threshold: no interpolation through them.
        rawgap=synthetic(79,[10.,8.,6.,4.,3.,1.],trim=("exclude",3,4))
        no_cross=synthetic(81,[10.,9.,8.,7.,6.])
        exact=synthetic(82,[10.,7.,5.,4.,2.])
        invalid=synthetic(83,[10.,8.,0.,2.,1.])
        rec=store.get_analysis(fit(b,84,t,4*np.exp(-(t/68)**.6)))
        bad=deepcopy(rec["results"]); bad["tau_s"]*=1.1
        tampered=store.save_analysis(rec["curve_id"],rec["model"],rec["tau_definition"],rec["config"],bad)
        ids=kww+[plateau,short,gap,outer,unresolved,legacy,ambiguous,rebound,rawgap,no_cross,exact,invalid,tampered]
        before={i:store.get_analysis(i) for i in ids}
        with patch.dict(app.dependency_overrides,{get_store:lambda:store}), TestClient(app) as client:
            def save(runs,windows=None,mode="kinetics"):
                response=client.post("/api/comparisons",json={"name":"=Synthetic crossing comparison","run_ids":runs,
                    "mode":mode,"settings":{"windows":windows or {}}})
                assert response.status_code==201,response.text[:500]
                return response.json()["id"]
            cid=save(ids,{a:[50,120]})
            snapshot=store.get_comparison(cid)
            def get(id=cid,threshold="one_over_e",expected=200):
                res=client.get("/api/comparisons/"+id+"/relaxation-crossings",params={"threshold":threshold})
                assert res.status_code==expected,(res.status_code,res.text[:900])
                if expected==200: assert res.headers["cache-control"]=="no-store"
                return res.json()
            out=get()
            assert out["threshold_fraction"]==1/math.e
            rows={r["run_id"]:r for r in out["rows"]}
            assert list(rows)==ids
            for rid in kww:
                r=rows[rid]; p=before[rid]["results"]["parameters"]
                ref=r["reference_time_s"]
                tau,beta=p
                # Independent analytical full-curve KWW crossing for nonzero original reference.
                expected=(ref**beta-tau**beta*math.log(out["threshold_fraction"]))**(1/beta)-ref
                assert math.isclose(r["model_crossing"]["elapsed_interval_s"],expected,rel_tol=1e-10)
                assert r["model_crossing"]["status"]=="model_within_retained_span"
                assert r["intrinsic_tau_s"]==tau and not math.isclose(expected,tau,rel_tol=.01)
                obs=r["observed"]
                assert obs["status"]=="observed_interpolation"
                i,j=obs["bracket_raw_indices"]
                rev=store.get_curve_revision(r["curve_id"],r["revision_id"])
                assert j==i+1 and rev["mask"][i] and rev["mask"][j]
                g0=r["reference_modulus_mpa"]
                g1,g2=rev["modulus_mpa"][i],rev["modulus_mpa"][j]
                t1,t2=rev["time_s"][i],rev["time_s"][j]
                independent=t1+(g0/math.e-g1)*(t2-t1)/(g2-g1)
                assert math.isclose(obs["crossing_time_s"],independent,rel_tol=1e-13)
                assert math.isclose(obs["elapsed_interval_s"],independent-ref,rel_tol=1e-13)
                assert abs(obs["elapsed_interval_s"]-expected)/expected<.002
            assert rows[plateau]["observed"]["status"]=="not_reached"
            assert rows[plateau]["model_crossing"]["status"]=="plateau_at_or_above_threshold" and rows[plateau]["fit_plateau_mode"]=="Fixed"
            assert rows[gap]["observed"]["status"]=="masked_bracket",rows[gap]
            assert rows[gap]["model_crossing"]["status"]=="model_in_masked_gap",rows[gap]
            assert rows[gap]["internal_mask_gaps"]==1
            assert rows[outer]["observed"]["status"]=="outside_parent_window"
            assert rows[unresolved]["parent_exclusion"]=="tau_outside_window"
            assert rows[unresolved]["observed"]["status"]=="observed_interpolation"
            assert rows[unresolved]["model_crossing"]["status"]=="parent_fit_excluded"
            assert rows[legacy]["observed"]["status"]=="observed_interpolation"
            assert rows[legacy]["model_crossing"]["status"]=="unverified_fit"
            assert rows[tampered]["observed"]["status"]=="observed_interpolation"
            assert rows[tampered]["model_crossing"]["status"]=="unverified_fit"
            assert rows[tampered]["intrinsic_tau_s"] is None
            assert rows[ambiguous]["observed"]["status"]==rows[rebound]["observed"]["status"]=="ambiguous"
            assert rows[rawgap]["observed"]["status"]=="masked_bracket"
            assert rows[no_cross]["observed"]["status"]=="not_reached" and rows[no_cross]["observed"]["elapsed_interval_s"] is None
            assert rows[invalid]["observed"]["status"]=="invalid_observations"
            half=get(threshold="half")
            exactrow=next(r for r in half["rows"] if r["run_id"]==exact)
            assert exactrow["observed"]["crossing_time_s"]==2 and exactrow["observed"]["elapsed_interval_s"]==2
            two=get(threshold="two_over_e")
            prow=next(r for r in two["rows"] if r["run_id"]==plateau)
            assert prow["model_crossing"]["status"]=="model_within_retained_span"
            q=prow["plateau_over_reference"]; tau,beta=before[plateau]["results"]["parameters"]
            ref=prow["reference_time_s"]
            root=(ref**beta-tau**beta*math.log((2/math.e-q)/(1-q)))**(1/beta)-ref
            assert math.isclose(prow["model_crossing"]["elapsed_interval_s"],root,rel_tol=1e-10)
            tenth=get(threshold="ten_percent")
            shortrow=next(r for r in tenth["rows"] if r["run_id"]==short)
            assert shortrow["model_crossing"]["status"]=="not_reached_in_retained_span"
            assert shortrow["observed"]["status"]=="not_reached"
            # Actual Maxwell, Dual-KWW and Prony full-model roots.
            for model,component in [("Maxwell","characteristic"),("Dual_KWW","slow"),(PRONY,"fast")]:
                runs=[]
                for temp,tau in [(70,80),(100,40)]:
                    if model=="Maxwell": g=4*np.exp(-t/tau)
                    elif model=="Dual_KWW": g=4*(.35*np.exp(-(t/(tau/5))**.7)+.65*np.exp(-(t/tau)**.55))
                    else: g=4*(.35*np.exp(-t/(tau/5))+.65*np.exp(-t/tau))
                    runs.append(fit(a,temp,t,g,model=model,component=component))
                report=get(id=save(runs))
                for r in report["rows"]:
                    assert r["model_crossing"]["status"]=="model_within_retained_span",r
                    p=store.get_analysis(r["run_id"])["results"]["parameters"]
                    def decay(x):
                        if model=="Maxwell": return math.exp(-x/p[0])
                        if model=="Dual_KWW": return p[0]*math.exp(-(x/p[1])**p[2])+(1-p[0])*math.exp(-(x/p[3])**p[4])
                        return p[0]*math.exp(-x/p[1])+(1-p[0])*math.exp(-x/p[2])
                    assert math.isclose(decay(r["model_crossing"]["crossing_time_s"])/decay(r["reference_time_s"]),1/math.e,rel_tol=1e-10)
                    if model=="Maxwell":
                        assert math.isclose(r["model_crossing"]["elapsed_interval_s"],p[0],rel_tol=1e-10)
                    else:
                        assert not math.isclose(r["model_crossing"]["elapsed_interval_s"],r["intrinsic_tau_s"],rel_tol=.01)
            csvres=client.get("/api/comparisons/"+cid+"/relaxation-crossings.csv",params={"threshold":"one_over_e"})
            assert csvres.status_code==200 and csvres.headers["cache-control"]=="no-store"
            exported=list(csv.DictReader(io.StringIO(csvres.content.decode("utf-8-sig"))))
            assert len(exported)==len(ids)
            for e in exported:
                r=rows[e["run_id"]]
                assert e["project_name"]=="'=Synthetic crossings" and e["revision_id"]==r["revision_id"]
                for prefix,key in [("observed","observed"),("model","model_crossing")]:
                    assert e[prefix+"_status"]==r[key]["status"]
                    assert (float(e[prefix+"_elapsed_interval_s"]) if e[prefix+"_elapsed_interval_s"] else None)==r[key]["elapsed_interval_s"]
                    bracket=e[prefix+"_bracket_raw_indices"]
                    assert (json.loads(bracket) if bracket else None)==r[key]["bracket_raw_indices"]
                assert (float(e["intrinsic_tau_s"]) if e["intrinsic_tau_s"] else None)==r["intrinsic_tau_s"]
            get(threshold="0.37",expected=422)
            get(id=save(kww,mode="curves"),expected=422)
            get(id="missing",expected=404)
            assert store.get_comparison(cid)==snapshot
            assert all(store.get_analysis(i)==before[i] for i in ids)
            store.apply_region(before[outer]["curve_id"],"keep",1,100)
            get(expected=422)
            assert client.get("/api/comparisons/"+cid+"/relaxation-crossings.csv").status_code==422
            print("PASS: 14 real fit-derived source rows (including excluded and tampered clone) across KWW/Maxwell/Dual KWW/Prony; independent analytical and full-curve roots, four thresholds, trimmed reference, plateau, masked gap, ambiguous/rebound, not-reached, eligible raw despite unresolved fit, legacy/tampered refusal, CSV parity, immutable/stale")


if __name__=="__main__":
    main()
