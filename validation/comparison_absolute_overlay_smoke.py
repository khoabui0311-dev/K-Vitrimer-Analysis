"""Actual API acceptance for dimensional stress-relaxation comparison.

Synthetic data only, temporary isolated store; no pytest/browser required.
Run from the repository root with assertions enabled.
"""
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from vitrifit2.api import app, get_store
from vitrifit2.persistence import VitriFitStore
from vitrifit2.science import fit_saved_curve


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    with tempfile.TemporaryDirectory(prefix="absolute-overlay-synthetic-") as temp:
        store=VitriFitStore(Path(temp)/"workspace")
        project=store.create_project("Synthetic dimensional overlay")
        runs,curves=[],[]
        t=np.geomspace(.02,500,100)
        for i,amp in enumerate((5.,50.)):
            sample=store.create_sample(project,f"Synthetic sample {i+1}")
            g=amp*np.exp(-t/80)
            curve=store.import_experiment(sample,f"sample{i+1}.csv",
                  f"synthetic {i+1}".encode(),
                  [{"source_curve_id":"curve","temperature_c":100,
                    "time_s":t.tolist(),"modulus_mpa":g.tolist()}])["curve_ids"][0]
            # Trim beginning + independent internal gap; reference must be first
            # retained measurement, not the first raw row or another specimen.
            store.apply_region(curve,"keep",float(t[4+i]),float(t[-1]))
            store.apply_region(curve,"exclude",float(t[30+i]),float(t[40+i]))
            runs.append(fit_saved_curve(store,curve,"Maxwell")["run_id"])
            curves.append(curve)
        records=[store.get_analysis(r) for r in runs]
        originals=[store.get_curve(c) for c in curves]
        with patch.dict(app.dependency_overrides,{get_store:lambda:store}),TestClient(app) as client:
            def post(path,data,expected=200):
                r=client.post(path,json=data)
                assert r.status_code==expected,(path,r.status_code,r.text)
                return r.json()

            req={"run_ids":runs,"mode":"curves"}
            report=post("/api/compare",req)
            assert len(report["curves"])==2
            for row,src,rec in zip(report["curves"],originals,records):
                mask=np.array(src["mask"],dtype=bool)
                time=np.asarray(src["time_s"]); mod=np.asarray(src["modulus_mpa"])
                t0,g0=time[mask][0],mod[mask][0]
                assert row["time_s"]==time[mask].tolist()
                assert row["modulus_mpa"]==mod[mask].tolist()
                assert row["excluded_time_s"]==time[~mask].tolist()
                assert row["excluded_modulus_mpa"]==mod[~mask].tolist()
                assert row["observed_reference_time_s"]==t0
                assert row["observed_reference_modulus_mpa"]==g0
                assert g0!=mod[0]
                np.testing.assert_allclose(row["normalized_modulus"],mod[mask]/g0)
                np.testing.assert_allclose(row["excluded_normalized_modulus"],mod[~mask]/g0)
                assert row["fit_absolute_status"]=="available",row["fit_absolute_status"]
                np.testing.assert_allclose(row["fit_absolute_prediction_mpa"],
                                           np.asarray(rec["results"]["fit_normalized_prediction"])*g0)
                assert row["fit_time_s"]==rec["results"]["fit_time_s"]
                assert row["fit_normalized_prediction"]==rec["results"]["fit_normalized_prediction"]
            # User's research requires dimensional contrast remain visible even
            # where normalized shape is similar. No sample pooling.
            assert report["curves"][1]["observed_reference_modulus_mpa"]>9*report["curves"][0]["observed_reference_modulus_mpa"]

            # A historical fit with no explicit reference and a corrupted
            # reference must not get a fabricated dimensional fit, but retain
            # the original observations and historical normalized prediction.
            rec=records[0]
            old_settings=rec["config"]
            legacy_cases=[
                ("missing_reference_pin",lambda d:d.pop("reference_modulus_mpa",None)),
                ("missing_reference_pin",lambda d:d.update(revision_id="unbound")),
                ("reference_mismatch",lambda d:d.update(reference_modulus_mpa=999.)),
                ("reference_mismatch",lambda d:d.update(reference_time_s=999.)),
                ("invalid_fit_points",lambda d:d["fit_normalized_prediction"].__setitem__(0,"unknown")),
                ("missing_fit_points",lambda d:d.update(fit_normalized_prediction=[])),
                ("missing_observation_pin",lambda d:d.pop("fit_normalized_observed",None)),
                ("normalized_observation_mismatch",lambda d:d["fit_normalized_observed"].__setitem__(3,123.)),
                ("fit_time_mismatch",lambda d:d["fit_time_s"].__setitem__(3,
                   (d["fit_time_s"][3]+d["fit_time_s"][4])/2)),
            ]
            from copy import deepcopy
            for expected,mutate in legacy_cases:
                res=deepcopy(rec["results"]);mutate(res)
                historical=store.save_analysis(curves[0],rec["model"],rec["tau_definition"],old_settings,res,
                                               revision_id=rec["revision_id"])
                row=post("/api/compare",{"run_ids":[historical,runs[1]],"mode":"curves"})["curves"][0]
                assert row["fit_absolute_status"]==expected,(expected,row["fit_absolute_status"])
                assert row["fit_absolute_prediction_mpa"]==[]
                assert row["modulus_mpa"]==report["curves"][0]["modulus_mpa"]

            # Optional display settings do not recompute, rewrite or change
            # scientific inputs. Legacy saved sessions keep existing shape.
            for display in ({},{"curve_display":"absolute_mpa"},{"curve_display":"normalized"}):
                saved=post("/api/comparisons",{"name":"Synthetic view",**req,"settings":display},201)
                loaded=client.get("/api/comparisons/"+saved["id"])
                assert loaded.status_code==200 and loaded.json()["settings"]==display
                assert VitriFitStore(store.root).get_comparison(saved["id"])["settings"]==display
            assert [store.get_analysis(r) for r in runs]==records
            assert [store.get_curve(c) for c in curves]==originals
            assert post("/api/compare",req)==report
            # Existing fixed temperature API remains independent of view setting.
            fixed=post("/api/compare",{"run_ids":runs,"mode":"fixed_temperature","temperature_c":100})
            assert len(fixed["rows"])==2 and fixed["interpolation"] is False
    print("PASS: actual cross-sample overlay with distinct MPa, retained/excluded raw pins, verified fit scale, 9 refusal scenarios, 3 saved view roundtrips, immutable original fits")


if __name__=="__main__":
    main()
