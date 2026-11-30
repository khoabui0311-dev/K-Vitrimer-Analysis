"""Synthetic HTTP acceptance of independent raw-crossing Arrhenius windows."""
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

from can_relax.core.kinetics import R_GAS
from vitrifit2.api import app,get_store
from vitrifit2.persistence import VitriFitStore
from vitrifit2.observed_kinetics import POLICY


def main():
    with TemporaryDirectory() as tmp:
        store=VitriFitStore(Path(tmp)/"workspace")
        project=store.create_project("=Synthetic observed kinetics")
        a=store.create_sample(project,"Synthetic A")
        b=store.create_sample(project,"Synthetic B")
        c=store.create_sample(project,"Synthetic exact")
        seq=0
        generated={}
        def source(sample,temp,t,g,*,flag=False,tau=7.,trim=None,definition="fit:Single_KWW:characteristic"):
            nonlocal seq
            seq+=1
            raw="\n".join(f"{x:.17g},{y:.17g}" for x,y in zip(t,g)).encode()
            curve=store.import_experiment(sample,f"generated-{seq}.csv",raw,[{
                "source_curve_id":"generated","temperature_c":temp,"time_s":list(t),"modulus_mpa":list(g)}])["curve_ids"][0]
            if trim: store.apply_region(curve,*trim)
            return store.save_analysis(curve,"Single_KWW",definition,{"plateau_mode":"Zero"},
                {"tau_s":tau,"flag_codes":["tau_outside_window"] if flag else []})
        def crossing(sample,temp,log_interval,*,ref=0.,flag=False,tau=7.):
            interval=math.exp(log_interval)
            t=[ref+interval*x for x in (0,.25,1,1.3,2)]
            g=[4.,3.2,4/math.e,.8,.4]
            rid=source(sample,temp,t,g,flag=flag,tau=tau)
            generated[rid]=(temp,interval)
            return rid
        low=[crossing(a,t,-15+6800/(t+273.15)+n,ref=ref,flag=(t==70),tau=9999.)
             for t,n,ref in [(50,.04,0),(60,-.03,0),(60,.08,0),(60,-.11,1),(70,.12,0),(80,-.05,0)]]
        high=[crossing(a,t,-7+3600/(t+273.15)+n,tau=.00001)
              for t,n in [(100,.02),(110,-.04),(120,.08),(130,-.01),(140,.03)]]
        outer=crossing(a,160,2)
        no_cross=source(a,90,[0.,1.,2.,3.,4.],[4.,3.8,3.4,3.,2.5])
        ambiguous=source(a,92,[0.,1.,2.,3.,4.],[4.,1.,2.5,.8,.4])
        masked=source(a,94,[0.,1.,2.,3.,4.,5.],[4.,3.2,2.,1.3,.8,.4],trim=("exclude",2,3))
        invalid=source(a,96,[0.,1.,2.,3.,4.],[4.,3.2,0.,.8,.4])
        # Valid crossing with a masked gap outside the bracket still warns.
        nonbracket_gap=source(a,135,[0.,1.,2.,3.,4.,5.],[4.,3.8,3.2,1.2,.8,.4],trim=("exclude",1,1))
        other=[crossing(b,t,-12+4900/(t+273.15)) for t in (65,85,105)]
        exact=[crossing(c,t,-9+5300/(t+273.15)) for t in (50,60,70,80,90)]
        ids=low+high+[outer,no_cross,ambiguous,masked,invalid,nonbracket_gap]+other+exact
        before={r:store.get_analysis(r) for r in ids}
        with patch.dict(app.dependency_overrides,{get_store:lambda:store}), TestClient(app) as client:
            def save(runs,windows=None,mode="kinetics"):
                res=client.post("/api/comparisons",json={"name":"=Synthetic comparison","run_ids":runs,
                    "mode":mode,"settings":{"windows":windows or {}}})
                assert res.status_code==201,res.text[:800]
                return res.json()["id"]
            cid=save(ids,{a:[50,140]})
            saved=store.get_comparison(cid)
            base="/api/comparisons/"+cid
            catalog=client.get(base+"/observed-kinetics-catalog")
            assert catalog.status_code==200 and catalog.headers["cache-control"]=="no-store"
            assert len(catalog.json()["samples"])==3 and len(catalog.json()["thresholds"])==4
            cat=next(s for s in catalog.json()["samples"] if s["sample_id"]==a)
            assert cat["parent_temperature_range_c"]==[50.,140.] and 160. not in cat["parent_temperatures_c"]
            def w(lo,hi): return {"min_c":lo,"max_c":hi}
            request={"sample_id":a,"threshold":"one_over_e","windows":[w(50,80),w(100,130),w(80,100),
                w(85,97),w(85,100),w(130,140)],"confirmed_comparable":True}
            def post(body=request,expected=200,id=cid):
                res=client.post("/api/comparisons/"+id+"/observed-kinetics",json=body)
                assert res.status_code==expected,(res.status_code,res.text[:900])
                if expected==200: assert res.headers["cache-control"]=="no-store"
                return res.json()
            report=post()
            assert report["policy"]==POLICY and report["threshold_fraction"]==1/math.e
            sources={r["run_id"]:r for r in report["sources"]}
            assert list(sources)==low+high+[outer,no_cross,ambiguous,masked,invalid,nonbracket_gap]
            assert all("intrinsic_tau_s" not in r and "model_crossing" not in r for r in sources.values())
            assert report["confirmed_comparable"] is True
            assert sources[outer]["observed"]["status"]=="outside_parent_window"
            assert sources[no_cross]["observed"]["status"]=="not_reached"
            assert sources[ambiguous]["observed"]["status"]=="ambiguous"
            assert sources[masked]["observed"]["status"]=="masked_bracket"
            assert sources[invalid]["observed"]["status"]=="invalid_observations"
            assert sources[nonbracket_gap]["internal_mask_gaps"]==1
            for rid in low+high:
                r=sources[rid]
                assert r["revision_id"]==before[rid]["revision_id"]
                assert r["observed"]["status"]=="observed_interpolation"
                assert math.isclose(r["observed"]["elapsed_interval_s"],generated[rid][1],rel_tol=1e-13)
                assert r["observed"]["bracket_raw_indices"]==[1,2]
            one,two,bridge,empty,single,end=report["windows"]
            assert one["n_observations"]==6 and one["n_distinct_temperatures"]==4
            assert two["n_observations"]==4 and two["n_distinct_temperatures"]==4
            assert {m["run_id"] for m in one["membership"] if m["included"]}==set(low)
            assert "different retained reference" in one["warnings"][0].lower()
            # Exact independent centered NumPy OLS and conditional covariance
            # with known model-free observations, not arbitrary saved tau fields.
            for window in (one,two):
                grouped={}
                for m in window["membership"]:
                    if m["included"]:
                        t,tau=generated[m["run_id"]]
                        grouped.setdefault(t,[]).append(math.log(tau))
                x=np.array([1000/(t+273.15) for t in sorted(grouped)])
                y=np.array([np.mean(grouped[t]) for t in sorted(grouped)])
                design=np.column_stack((np.ones(len(x)),x-x.mean()))
                coef=np.linalg.lstsq(design,y,rcond=None)[0]
                error=y-design@coef
                se=R_GAS*math.sqrt(float(np.sum(error**2)/(len(x)-2)*np.linalg.inv(design.T@design)[1,1]))
                ea=coef[1]*R_GAS
                margin=student_t.ppf(.975,len(x)-2)*se
                np.testing.assert_allclose([window["Ea_kj_mol"],*window["Ea_ci95_kj_mol"]],
                    [ea,ea-margin,ea+margin],rtol=0,atol=1e-9)
                raw_x=np.array([1000/(generated[m["run_id"]][0]+273.15) for m in window["membership"] if m["included"]])
                raw_y=np.array([math.log(generated[m["run_id"]][1]) for m in window["membership"] if m["included"]])
                raw_pred=coef[0]+coef[1]*(raw_x-x.mean())
                np.testing.assert_allclose(window["r2_temperature_means"],1-np.sum(error**2)/np.sum((y-y.mean())**2),atol=1e-12)
                np.testing.assert_allclose(window["r2_observations"],1-np.sum((raw_y-raw_pred)**2)/np.sum((raw_y-raw_y.mean())**2),atol=1e-12)
                curve=window["fitted_curve"]
                np.testing.assert_allclose(curve["ln_interval"],coef[0]+coef[1]*(np.array(curve["x_1000_per_k"])-x.mean()),atol=1e-12)
                assert curve["x_1000_per_k"][0]==min(x) and curve["x_1000_per_k"][-1]==max(x)
                assert curve["extrapolated"] is False
            assert one["Ea_kj_mol"]>two["Ea_kj_mol"]+15
            assert bridge["n_distinct_temperatures"]==2 and bridge["Ea_ci95_kj_mol"] is None and bridge["r2_temperature_means"] is None
            assert empty["n_observations"]==0 and empty["fitted_curve"] is None
            assert single["n_observations"]==1 and single["status"]=="insufficient_distinct_temperatures"
            assert any("selection-biased" in s for s in empty["warnings"])
            assert any("masked gaps" in s for s in end["warnings"])
            pairs={tuple(o["window_indices"]):o for o in report["overlaps"]}
            assert pairs[1,3]["n_shared_runs"]==1 and pairs[2,5]["n_shared_runs"]==1
            assert pairs[2,6]["n_shared_runs"]==1
            # All four explicit thresholds; shape is proportionately scaled.
            for threshold in ("two_over_e","half","ten_percent"):
                r=post(request|{"threshold":threshold,"windows":[w(50,80)]})
                assert r["threshold_id"]==threshold
                assert math.isclose(r["windows"][0]["Ea_kj_mol"],one["Ea_kj_mol"],abs_tol=1e-9)
            exact_report=post(request|{"sample_id":c,"windows":[w(50,90)]})
            ew=exact_report["windows"][0]
            assert math.isclose(ew["Ea_kj_mol"],5300*R_GAS/1000,abs_tol=1e-9)
            assert ew["Ea_ci95_kj_mol"] is None and ew["Ea_std_kj_mol"] is None
            # Historical/invalid tau records deliberately saved directly, not
            # through the fitted-kinetics route; raw source is still valid.
            faulty=[crossing(b,t,-12+4200/(t+273.15),flag=True,tau=None) for t in (60,80,100)]
            historical=store.save_comparison("Synthetic missing fitted tau","kinetics",faulty,{})
            h=post(request|{"sample_id":b,"windows":[w(60,100)]},id=historical)
            assert h["windows"][0]["n_observations"]==3
            assert math.isclose(h["windows"][0]["Ea_kj_mol"],4200*R_GAS/1000,abs_tol=1e-9)
            # Nonpositive slopes stay descriptive, not forced positive.
            opposite=[crossing(b,t,12-4000/(t+273.15)) for t in (60,80,100)]
            op=post(request|{"sample_id":b,"windows":[w(60,100)]},id=save(opposite))["windows"][0]
            assert math.isclose(op["Ea_kj_mol"],-4000*R_GAS/1000,abs_tol=1e-9)
            assert any("Nonpositive" in msg for msg in op["warnings"])
            # Duplicate measured curve via another analysis ID is refused, even
            # if a legacy comparison was created without the current API.
            rec=before[low[0]]
            duplicate=store.save_analysis(rec["curve_id"],rec["model"],rec["tau_definition"],rec["config"],rec["results"])
            dup=store.save_comparison("Synthetic repeated measured curve","kinetics",[low[0],duplicate],{})
            assert client.get("/api/comparisons/"+dup+"/observed-kinetics-catalog").status_code==422
            post(request,422,id=dup)
            # CSV evidence and separate summary/mean/fit line rows.
            exported=client.post(base+"/observed-kinetics.csv",json=request)
            assert exported.status_code==200 and exported.headers["cache-control"]=="no-store"
            rows=list(csv.DictReader(io.StringIO(exported.content.decode("utf-8-sig"))))
            assert all(r["project_name"]=="'=Synthetic observed kinetics" for r in rows)
            assert all(json.loads(r["parent_temperature_windows_json"])=={a:[50,140]} for r in rows)
            for window in report["windows"]:
                wr=[r for r in rows if r["window_index"]==str(window["window_index"])]
                summary=[r for r in wr if r["row_kind"]=="window_summary"]
                assert len(summary)==1 and summary[0]["status"]==window["status"]
                if window["Ea_kj_mol"] is not None: assert float(summary[0]["Ea_kj_mol"])==window["Ea_kj_mol"]
                obs=[r for r in wr if r["row_kind"]=="source"]
                assert len(obs)==len(sources)
                for row,m in zip(obs,window["membership"]):
                    src=sources[m["run_id"]]
                    assert (row["run_id"],row["revision_id"],row["included"],row["reason"])==(m["run_id"],m["revision_id"],str(m["included"]),m["reason"] or "")
                    assert row["observed_status"]==src["observed"]["status"]
                    assert (float(row["elapsed_interval_s"]) if row["elapsed_interval_s"] else None)==src["observed"]["elapsed_interval_s"]
                    assert (json.loads(row["bracket_raw_indices_json"]) if row["bracket_raw_indices_json"] else None)==src["observed"]["bracket_raw_indices"]
                line=[r for r in wr if r["row_kind"]=="fit_line"]
                assert len(line)==(100 if window["fitted_curve"] else 0)
                if line: assert [float(r["ln_interval"]) for r in line]==window["fitted_curve"]["ln_interval"]
                assert all(not r["run_id"] and not r["elapsed_interval_s"] for r in line)
            bad=[{"windows":[]},{"windows":[w(50,80)]*7},{"windows":[w(50,80)]*2},{"windows":[w(49,80)]},
                 {"windows":[w(80,50)]},{"windows":[w(50,50)]},{"windows":[w(True,80)]},{"windows":[w("50",80)]},
                 {"windows":[w(50,10**400)]},{"windows":[w(50,80)|{"extra":1}]},{"threshold":"0.37"},
                 {"sample_id":"missing"},{"confirmed_comparable":False},{"confirmed_comparable":"yes"},{"extra":True}]
            for replacement in bad: post(request|replacement,422)
            post(request,422,id=save(low,mode="curves"))
            post(request,404,id="missing")
            assert store.get_comparison(cid)==saved
            assert all(store.get_analysis(r)==snap for r,snap in before.items())
            store.apply_region(before[other[0]]["curve_id"],"keep",.1,100)
            post(request,422)
            assert client.get(base+"/observed-kinetics-catalog").status_code==422
            assert client.post(base+"/observed-kinetics.csv",json=request).status_code==422
            print("PASS: observed-only two-regime independent centered OLS/CIs, unequal replicates, four thresholds, exact-line/two-T/empty/one-T, unresolved and missing intrinsic tau independent, window/rebound/mask/censor/invalid guards, 19 HTTP refusals, exact CSV, immutable and stale other-sample refusal")


if __name__=="__main__":
    main()
