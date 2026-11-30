"""Synthetic independent checks: v2 spectrum tail provenance, persistence, CSV."""
import csv
import io
import json
from tempfile import TemporaryDirectory
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from vitrifit2.api import app, get_store
from vitrifit2.persistence import VitriFitStore
from vitrifit2.science import fit_saved_curve
from vitrifit2.spectrum_solver import solve_spectrum
from vitrifit2.advanced_relaxation import advanced_csv


def main():
    t = np.r_[0., np.geomspace(.05,100.,400)]
    for plateau in (0., .3, .95):
        g = plateau + (1.-plateau)*np.exp(-t/10)
        count = len(t)//20
        expected = sum(float(v/g[0]) for v in g[-count:])/count
        off = solve_spectrum(t,g,40,.0001,False)
        on = solve_spectrum(t,g,40,.0001,True)
        for result, requested in ((off,False),(on,True)):
            prov = result["tail_provenance"]
            assert prov["point_count"] == count
            np.testing.assert_allclose(prov["measured_fraction_of_first"], expected, rtol=1e-14)
            status = ("disabled" if not requested else
                      "ignored_above_90_percent" if expected>.9 else "applied_heuristic")
            assert prov["status"] == status
            applied = expected if status=="applied_heuristic" else 0.
            np.testing.assert_allclose(prov["applied_fraction_of_first"],applied,rtol=1e-14)
            np.testing.assert_allclose(result["estimated_plateau"],applied*g[0],rtol=1e-14)
            prediction = np.exp(-t[:,None]/result["tau_s"][None,:]) @ result["weights"] + applied*g[0]
            np.testing.assert_allclose(result["reconstruction"],prediction)
        if expected > .9:
            np.testing.assert_array_equal(on["weights"],off["weights"])
    # Exact 90% boundary remains applied; the next float above is ignored.
    for tail, status in ((.9,"applied_heuristic"),(np.nextafter(.9,1.),"ignored_above_90_percent")):
        result = solve_spectrum([0.,1.,2.],[1.,tail,tail],10,.01,True)
        assert result["tail_provenance"]["status"] == status

    with TemporaryDirectory() as root:
        store = VitriFitStore(Path(root)/"library")
        project = store.create_project("Synthetic")
        sample = store.create_sample(project,"Strong residual modulus")
        g = .95+.05*np.exp(-t/10.)
        curve = store.import_experiment(sample,"synthetic.csv",b"synthetic",
                 [{"source_curve_id":"1","temperature_c":100,
                   "time_s":t.tolist(),"modulus_mpa":g.tolist()}])["curve_ids"][0]
        run = fit_saved_curve(store,curve,"Maxwell")["run_id"]
        app.dependency_overrides[get_store] = lambda:store
        try:
            with TestClient(app) as client:
                base = "/api/advanced-relaxation"
                response = client.post(base+"/spectrum",json={"name":"Strong tail","run_id":run,"modes":40,"alpha":.0001,"subtract_tail":True})
                assert response.status_code == 201, response.text
                session = response.json()
                report = session["report"]
                json.dumps(report,allow_nan=False)
                p = report["tail_provenance"]
                assert p["status"]=="ignored_above_90_percent" and report["estimated_plateau_mpa"]==0.
                tau, w = np.array(report["tau_s"]), np.array(report["modal_weights_mpa"])
                np.testing.assert_allclose(p["slow_modal_weight_fraction"],sum(w[tau>t[-1]])/sum(w))
                assert p["slow_modal_weight_fraction"] > .9
                url=base+"/"+session["id"]
                csv_result=client.get(url+"/csv?section=diagnostics")
                assert csv_result.status_code==200
                metrics=dict(list(csv.reader(io.StringIO(csv_result.text)))[1:])
                assert metrics["status"]==p["status"]
                assert float(metrics["slow_modal_weight_fraction"])==p["slow_modal_weight_fraction"]
                assert client.get(url).json()["report"]==report
                # Old report: no invented decision, no retroactive mutation.
                historical={**session,"report":{k:v for k,v in report.items() if k!="tail_provenance"}}
                old_csv=advanced_csv(historical,"diagnostics")
                assert "not_recorded_in_historical_session" in old_csv
                assert "measured_fraction_of_first" not in old_csv
                assert "tail_provenance" not in historical["report"]
        finally:
            app.dependency_overrides.clear()
    print("PASS: 6 synthetic solver decisions, 2 exact boundary probes, API save/reopen/CSV, historical compatibility")


if __name__ == "__main__":
    main()
