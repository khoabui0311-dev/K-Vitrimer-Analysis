"""CL-68: synthetic stress-relaxation library (four temperatures) for the CL-68 gate and screenshots."""
from validation.cl67_seed import relaxation_csv


def seed(c, fit=True):
    pid = c.post("/api/projects", json={"name": "Synthetic vitrimer study"}).json()["id"]
    sid = c.post(f"/api/projects/{pid}/samples", json={"name": "A-1 bars"}).json()["id"]
    other = c.post(f"/api/projects/{pid}/samples", json={"name": "B-1 bars"}).json()["id"]
    spec = c.post(f"/api/v2/samples/{sid}/specimens", json={"label": "bar-1"}).json()["id"]
    eid = c.post(f"/api/samples/{sid}/experiments", files={"file": ("A-1_relaxation.csv", relaxation_csv((110, 120, 130, 140)), "text/csv")},
                 data={"metadata": '{"review_warnings_acknowledged": true}'}).json()["experiment_id"]
    oid = c.post(f"/api/samples/{other}/experiments", files={"file": ("B-1_relaxation.csv", relaxation_csv((115, 135)), "text/csv")},
                 data={"metadata": '{"review_warnings_acknowledged": true}'}).json()["experiment_id"]
    curves = c.get(f"/api/experiments/{eid}/curves").json()
    runs = []
    if fit:
        runs = [c.post(f"/api/curves/{cv['id']}/fit", json={"model": "Single_KWW", "plateau": "Zero"}).json()["run_id"] for cv in curves[:2]]
    return {"project": pid, "sample": sid, "other": other, "specimen": spec, "experiment": eid, "other_experiment": oid,
            "curves": curves, "runs": runs}
