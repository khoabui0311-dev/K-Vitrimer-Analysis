"""Verify long-curve fit pin mapping through both API and CSV (synthetic only)."""
import csv
from copy import deepcopy
from io import StringIO
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
from uuid import uuid4

import numpy as np
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vitrifit2.api import app, get_store
from vitrifit2.comparison_points import POINT_COLUMNS
from vitrifit2.persistence import VitriFitStore, _json, _now
from vitrifit2.science import fit_saved_curve


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    with tempfile.TemporaryDirectory(prefix="synthetic-downsample-pins-") as tmp:
        store=VitriFitStore(Path(tmp)/"store")
        project=store.create_project("Synthetic")
        curves,runs,snapshots,records=[],[],[],[]
        for ordinal,n in enumerate((1200,850)):
            sample=store.create_sample(project,f"Synthetic sample {ordinal}")
            # One linear and one log-spaced trace: the fitter's exact
            # sampled counts can differ, neither is the whole retained vector.
            t=np.linspace(.02,900,n) if ordinal==0 else np.geomspace(.02,900,n)
            g=(5+30*ordinal)*np.exp(-t/(70+20*ordinal))
            if ordinal==0:
                # Deliberate same-time raw duplicate with differing modulus.
                # The current time-range editor cannot exclude one of a pair;
                # create a separate synthetic row-mask revision below.
                t=np.insert(t,8,t[7])
                g=np.insert(g,8,g[7]*0.8)
            raw=("time_s,modulus_mpa\n"+"".join(f"{a},{b}\n" for a,b in zip(t,g))).encode()
            curve=store.import_experiment(sample,f"synthetic-{ordinal}.csv",raw,
                     [{"source_curve_id":"curve","temperature_c":100,
                       "time_s":t.tolist(),"modulus_mpa":g.tolist()}])["curve_ids"][0]
            store.apply_region(curve,"keep",float(t[7+ordinal]),float(t[-1]))
            store.apply_region(curve,"exclude",float(t[100]),float(t[135]))
            if ordinal==0:
                current=store.get_curve(curve)
                mask=list(current["mask"])
                assert mask[7] and mask[8]
                mask[8]=False
                with store._db() as db:
                    rid=str(uuid4())
                    db.execute("INSERT INTO processing_revisions VALUES (?,?,?,?,?,?)",
                        (rid,curve,current["active_revision_id"],_json(mask),
                         _json({"type":"synthetic_row_mask_for_test"}),_now()))
                    store._set_head(db,curve,rid,[])
            run=fit_saved_curve(store,curve,"Maxwell")["run_id"]
            rec=store.get_analysis(run)
            snapshot=store.get_curve_revision(curve,rec["revision_id"])
            assert len(rec["results"]["fit_time_s"])<sum(snapshot["mask"])
            runs.append(run);curves.append(curve);snapshots.append(snapshot);records.append(rec)

        with patch.dict(app.dependency_overrides,{get_store:lambda:store}), TestClient(app) as client:
            def overlay(ids):
                res=client.post("/api/compare",json={"mode":"curves","run_ids":ids})
                assert res.status_code==200,res.text[:1000]
                return res.json()["curves"]

            def save(ids):
                res=client.post("/api/comparisons",json={"name":"Synthetic downsample",
                    "mode":"curves","run_ids":ids,"settings":{"curve_display":"absolute_mpa"}})
                assert res.status_code==201,res.text
                return res.json()["id"]

            def read_csv(sid):
                res=client.get(f"/api/comparisons/{sid}/points.csv")
                assert res.status_code==200,res.text[:1000]
                reader=csv.DictReader(StringIO(res.content.decode("utf-8-sig")))
                assert tuple(reader.fieldnames)==POINT_COLUMNS
                return list(reader)

            views=overlay(runs)
            sid=save(runs); data=read_csv(sid)
            assert len(data)==2051
            n_sampled=unknown=excluded=0
            pos=0
            for ordinal,(view,rev,rec) in enumerate(zip(views,snapshots,records)):
                subset=data[pos:pos+len(rev["mask"])]
                pos+=len(subset)
                result=rec["results"]
                mask=np.asarray(rev["mask"],bool)
                t=np.asarray(rev["time_s"]);g=np.asarray(rev["modulus_mpa"])
                raw_indices=np.flatnonzero(mask)
                retained_t=t[mask]
                fit_t=np.asarray(result["fit_time_s"])
                # Independent exact identity via NumPy searchsorted (not
                # production linear merge), no tolerance or interpolation.
                pin=np.searchsorted(retained_t,fit_t)
                np.testing.assert_array_equal(retained_t[pin],fit_t)
                expected={int(raw):i for i,raw in enumerate(raw_indices[pin])}
                assert view["fit_retained_indices"]==pin.tolist()
                assert view["fit_sampled_points"]==len(fit_t)
                assert view["retained_points"]==sum(mask)
                assert view["fit_absolute_status"]=="available"
                assert view["time_s"]==retained_t.tolist()
                assert view["modulus_mpa"]==g[mask].tolist()
                assert view["fit_time_s"]==fit_t.tolist()
                assert view["fit_normalized_prediction"]==result["fit_normalized_prediction"]
                ref=result["reference_modulus_mpa"]
                np.testing.assert_array_equal(view["fit_absolute_prediction_mpa"],
                                             np.asarray(result["fit_normalized_prediction"])*ref)
                assert [int(r["original_row_index"]) for r in subset]==list(range(len(mask)))
                for j,row in enumerate(subset):
                    assert float(row["time_s"])==t[j] and float(row["observed_modulus_mpa"])==g[j]
                    assert row["included"]==str(bool(mask[j]))
                    assert row["fit_absolute_status"]=="available"
                    if j in expected:
                        fit_index=expected[j]
                        prediction=result["fit_normalized_prediction"][fit_index]
                        assert mask[j]
                        assert float(row["fit_normalized_prediction"])==prediction
                        assert float(row["fit_absolute_prediction_mpa"])==prediction*ref
                        n_sampled+=1
                    else:
                        assert row["fit_normalized_prediction"]==row["fit_absolute_prediction_mpa"]==""
                        if mask[j]: unknown+=1
                        else: excluded+=1
                if ordinal==0:
                    assert subset[7]["time_s"]==subset[8]["time_s"]
                    assert subset[7]["fit_absolute_prediction_mpa"]!=""
                    assert subset[8]["fit_absolute_prediction_mpa"]==""
            assert n_sampled+unknown+excluded==2051 and unknown>1000
            print("Mapped",n_sampled,"sampled points;",unknown,"retained unsampled;",excluded,"excluded")

            # Refuse a partial stored array without documented sampling, or
            # with false counts/reference/endpoint/row/observation evidence.
            rec=records[0]
            def drop_last(r):
                for k in ("fit_time_s","fit_normalized_prediction","fit_normalized_observed"):r[k].pop()
                r["reliability"]["preprocessing"]["retained_points"]-=1
            cases=[
                ("missing_sampling_pin",lambda r:r.pop("reliability")),
                ("missing_sampling_pin",lambda r:r["reliability"]["engine"].update(policy="unknown")),
                ("sampling_pin_mismatch",lambda r:r["reliability"]["preprocessing"].update(retained_points=999)),
                ("sampling_pin_mismatch",lambda r:r.update(retained_points=999)),
                ("sampling_pin_mismatch",lambda r:r["reliability"]["preprocessing"].update(reference_time=-1)),
                ("fit_time_mismatch",drop_last),
                ("fit_time_mismatch",lambda r:r["fit_time_s"].__setitem__(10,(r["fit_time_s"][10]+r["fit_time_s"][11])/2+1e-7)),
                ("fit_time_mismatch",lambda r:r["fit_time_s"].__setitem__(10,r["fit_time_s"][9])),
                ("normalized_observation_mismatch",lambda r:r["fit_normalized_observed"].__setitem__(10,.123)),
                ("reference_mismatch",lambda r:r.update(reference_modulus_mpa=r["reference_modulus_mpa"]*(1+1e-13))),
                ("sampling_residual_mismatch",lambda r:r["fit_normalized_prediction"].__setitem__(10,.123)),
                ("sampling_residual_mismatch",lambda r:r["reliability"].pop("residuals_normalized")),
            ]
            for reason,mutate in cases:
                result=deepcopy(rec["results"]);mutate(result)
                bad=store.save_analysis(curves[0],rec["model"],rec["tau_definition"],rec["config"],result,
                                        revision_id=rec["revision_id"])
                view=overlay([bad,runs[1]])[0]
                assert view["fit_absolute_status"]==reason,(reason,view["fit_absolute_status"])
                assert not view["fit_absolute_prediction_mpa"] and not view["fit_retained_indices"]
                rows=read_csv(save([bad,runs[1]]))[:len(snapshots[0]["mask"])]
                assert all(x["fit_absolute_status"]==reason and x["fit_absolute_prediction_mpa"]==x["fit_normalized_prediction"]=="" for x in rows)
                assert [x["observed_modulus_mpa"] for x in rows]==[x["observed_modulus_mpa"] for x in data[:len(rows)]]
            # Historical CSV stays pinned even after retrimming and restart.
            store.apply_region(curves[0],"keep",100,700)
            stale=read_csv(sid)
            first=len(snapshots[0]["mask"])
            assert all(x["is_current"]=="False" for x in stale[:first])
            assert [{**x,"is_current":"True"} for x in stale[:first]]==data[:first]
            assert stale[first:]==data[first:]
            store=VitriFitStore(store.root)
            assert read_csv(sid)==stale
            assert [store.get_analysis(r)["results"] for r in runs]==[r["results"] for r in records]
        print("PASS: 2051 exact raw rows, two genuine downsampled fits, original-unit predictions pinned, unsampled/excluded blanks, duplicate-time row identity, 12 tampered-fit refusals, historical reopen")


if __name__=="__main__":
    main()
