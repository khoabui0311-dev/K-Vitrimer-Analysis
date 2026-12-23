"""Write a historical library with the frozen #45 code. argv: data dir."""
import base64, csv, hashlib, io, json, os, sys
os.environ["VITRIFIT2_DATA_DIR"] = sys.argv[1]
from fastapi.testclient import TestClient
from vitrifit2.api import app, get_store
from vitrifit2.numeric_dataset import FORMAT
from vitrifit2.rheology_workflow import analyze_rheology_csv
from vitrifit2.sample_profile import create_measurement, create_specimen
c = TestClient(app); store = get_store()
sample = store.create_sample(store.create_project("Synthetic"), "A"); spec = create_specimen(store, sample, "A-1")
C = dict(temperature_c=40, geometry_id="pp-8", material_state_id="cured", specimen_id=spec)
out = dict(sample=sample, spec=spec, csv={}, wb={}, trace={})
def raw(names, units, rows):
    b = io.StringIO(); w = csv.writer(b); w.writerow(names); units and w.writerow(units); w.writerows(rows); return b.getvalue().encode()
F = [[1,1000,100],[2,1005,100],[4,1010,100],[8,1015,100]]
A = [[.01,1000,80],[.02,1000,80],[.03,1000,80],[.04,1000,80],[.05,1000,80],[.06,900,150]]
def legacy(h, unit, method="frequency_sweep", **cond):
    freq = method == "frequency_sweep"
    m = create_measurement(store, spec, "Rheology", method, {**C, "mode": "oscillatory_shear", "frequency_hz": 1, **({"strain_percent": .025} if freq else {})})
    return analyze_rheology_csv(store, m, "s.csv", raw([h,"Gp","Gpp"], None, F if freq else A), method=method,
        columns={("frequency" if freq else "strain_percent"): h, "storage_modulus": "Gp", "loss_modulus": "Gpp"},
        modulus_unit="Pa", **({"frequency_unit": unit} if freq else {"strain_unit": unit}))
for k, h, u in [("pHz","f (pHz)","Hz"),("KHz","f (KHz)","Hz"),("good","f (Hz)","Hz"),("generic","Frequency","Hz"),("krpm","Frequency (krpm)","Hz")]:
    out["csv"][k] = legacy(h, u)
out["csv"]["amp"] = legacy("Strain (%)", "%", "amplitude_sweep")
n = 0
def wb(key, header, unitrow, saved, freq=True, attach=True, rows=None, drop=0):
    global n; n += 1
    rows = rows or (F if freq else A)
    data = raw([header,"Gp","Gpp"], unitrow and [unitrow,"Pa","Pa"], rows)
    x, q = ("Hz","Frequency") if freq else ("%","Strain")
    ds = dict(format=FORMAT, workbook=dict(id=f"s{n}"), display=dict(x="x",y1="a",y2="b"), rows=rows[drop:],
      columns=[dict(id="x",name=saved,quantity=q,unit=x),dict(id="a",name="Gp",quantity="Storage modulus",unit="Pa"),dict(id="b",name="Gpp",quantity="Loss modulus",unit="Pa")])
    if attach: ds["workbook"]["source"] = dict(name="s.csv", sheet=None, sha256=hashlib.sha256(data).hexdigest())
    cfg = dict(method="frequency_sweep" if freq else "amplitude_sweep", x="x", storage="a", loss="b", x_unit=x, modulus_unit="Pa",
      first_row=1, last_row=len(rows)-drop, conditions={**C, "strain_percent": .025 if freq else None, "frequency_hz": None if freq else 1})
    r = c.post(f"/api/v2/numeric/samples/{sample}/datasets", json=dict(kind="workbook", request_id=f"sheet-{n:04}", title=key, dataset=ds,
        **({"source_base64": base64.b64encode(data).decode()} if attach else {}))); assert r.status_code == 201, r.text
    p = c.post("/api/v2/numeric/rheology/preview", json=dict(title=key, dataset=ds, config=cfg)); assert p.status_code == 200, p.text
    s = c.post("/api/v2/numeric/rheology/save", json=dict(dataset_id=r.json()["id"], title=key, config=cfg, digest=p.json()["digest"], request_id=f"revision-{n:04}"))
    assert s.status_code == 201, s.text; out["wb"][key] = s.json()["id"]
wb("renamed_pHz","f (pHz)",None,"Frequency"); wb("split_pHz","f","pHz","f"); wb("no_source","f (pHz)",None,"Frequency",attach=False)
wb("kept_pHz","f (pHz)",None,"f (pHz)"); wb("good","f (Hz)",None,"Frequency"); wb("good_units_row","Frequency","Hz","Frequency")
wb("generic","Frequency",None,"Frequency"); wb("renamed_dropped_row","f (pHz)",None,"Frequency",rows=[[.5,990,100],*F],drop=1)
wb("krpm","f (krev/min)",None,"Frequency"); wb("amp","Strain (%)",None,"Strain",freq=False)
json.dump(out, open(os.path.join(sys.argv[1], "ids.json"), "w"))
