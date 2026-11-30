"""Manual Maxwell-equivalent Tv: independent synthetic HTTP and regression oracle."""
import math
import random
import numpy as np
from fastapi.testclient import TestClient
from vitrifit2.api import app
from vitrifit2.maxwell_equivalent_threshold import maxwell_equivalent_threshold
from vitrifit2.integral_viscosity import integral_viscosity


def test_manual_maxwell_threshold():
    temps = [100., 120., 140., 160., 180.]
    moduli = [1.3, 1.2, 1.1, 1.0, 0.9]
    ea = 85000.
    eta = [1e12*math.exp(ea/8.314462618*(1/(t+273.15)-1/413.15)) for t in temps]
    rows = [dict(temperature_c=t,tau_s=e/(g*1e6),modulus=g) for t,e,g in zip(temps,eta,moduli)]
    req = dict(rows=rows, modulus_unit="MPa", modulus_kind="shear", modulus_source="loading_origin_amplitude",
               tensile_to_shear=None, complete_relaxation_assumed=True, time_unit="s", source_model="Maxwell",
               threshold_pa_s=1e12,allow_extrapolation=False,glass_transition_c=145.)
    with TestClient(app) as c:
        def post(data):
            return c.post("/api/tv/maxwell-equivalent",json=data)
        out=post(req).raise_for_status().json()
        assert out["inputs"]==req and out["source"]=="user_declared_manual_inputs_no_saved_fit_verification"
        r=out["result"]
        assert abs(r["threshold_temperature_c"]-140)<1e-8
        assert abs(r["activation_energy_kj_mol"]-85)<1e-8
        assert r["tg_check"]=="below_tg" and not r["extrapolated"]
        for row,e,p in zip(rows,eta,r["per_temperature"]):
            integral=integral_viscosity([dict(kind="maxwell",g=row["modulus"],tau_s=row["tau_s"])],
                modulus_unit="MPa",modulus_kind="shear",plateau_modulus=0,plateau_evidence="synthetic exact model")
            assert math.isclose(e,p["eta_pa_s"],rel_tol=1e-14)
            assert math.isclose(e,integral["viscosity_pa_s"],rel_tol=1e-14)
        tensile={**req,"modulus_kind":"tensile","tensile_to_shear":"isotropic_incompressible_E_over_3",
                 "rows":[{**row,"modulus":3*row["modulus"]} for row in rows]}
        rt=post(tensile).raise_for_status().json()["result"]
        assert math.isclose(rt["threshold_temperature_c"],140,abs_tol=1e-8)
        unconverted=post({**tensile,"tensile_to_shear":None,"threshold_pa_s":3e12}).raise_for_status().json()["result"]
        assert "tensile_type" in unconverted["quantity"]
        assert math.isclose(unconverted["threshold_temperature_c"],140,abs_tol=1e-8)
        for field in req:
            missing={k:v for k,v in req.items() if k!=field}
            assert post(missing).status_code==422,field
        for over in [{"source_model":"KWW"},{"time_unit":"min"},{"complete_relaxation_assumed":False},
                     {"complete_relaxation_assumed":1},{"tensile_to_shear":"isotropic_incompressible_E_over_3"},
                     {"threshold_pa_s":1e15},{"threshold_pa_s":0},{"modulus_kind":"unknown"},
                     {"rows":[rows[0]]*3},{"rows":[{**rows[0],"tau_s":True},*rows[1:]]},
                     {"rows":[{**rows[0],"modulus":0},*rows[1:]]},{"glass_transition_c":"145"}]:
            assert post({**req,**over}).status_code==422,over
        extrap=post({**req,"threshold_pa_s":1e15,"allow_extrapolation":True}).raise_for_status().json()["result"]
        assert extrap["extrapolated"] and extrap["distance_outside_window_c"]>0
    # Independent NumPy least squares on noisy input, varied modulus; compare root and Ea.
    rng=random.Random(59821)
    kwargs={k:v for k,v in req.items() if k!="rows"}
    kwargs["allow_extrapolation"]=True
    for _ in range(100):
        noisy=[e*math.exp(rng.uniform(-0.15,0.15)) for e in eta]
        tau=[e/(g*1e6) for e,g in zip(noisy,moduli)]
        out=maxwell_equivalent_threshold(temps,tau,moduli=moduli,**kwargs)
        slope,intercept=np.polyfit(1/(np.asarray(temps)+273.15),np.log(noisy),1)
        expected=slope/(math.log(1e12)-intercept)-273.15
        assert math.isclose(out["threshold_temperature_c"],expected,abs_tol=1e-8)
        assert math.isclose(out["activation_energy_kj_mol"],slope*8.314462618/1000,rel_tol=1e-10)
    print("PASS manual Tv: exact HTTP, E/3 and tensile distinctions, 24 refusals, 100 independent NumPy checks")


if __name__=="__main__":
    test_manual_maxwell_threshold()
