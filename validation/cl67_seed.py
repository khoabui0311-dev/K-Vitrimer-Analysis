"""CL-67: synthetic Research Workspace library used by the CL-67 browser gate and screenshots."""
import numpy as np


def relaxation_csv(temps):
    cols, data = [], []
    for tc in temps:
        tau = float(np.exp(-20 + 12000 / (tc + 273.15)))
        t = np.geomspace(tau / 100, tau * 20, 30)
        cols += [f"Temp_{tc}C", f"Time_{tc}C", f"Modulus_{tc}C"]
        data.append([(tc, float(x), float(2 * np.exp(-x / tau))) for x in t])
    return (",".join(cols) + "\n" + "\n".join(",".join(repr(v) for tr in row for v in tr) for row in zip(*data)) + "\n").encode()


def dma_csv():
    return b"T,Ep,Epp\n" + b"\n".join(f"{t},{1e9 - t * 1e6},{1e7 + t * 1e4}".encode() for t in range(20, 120, 2)) + b"\n"


def seed(c):
    """Seed through the public API only. Returns the ids the gate needs."""
    pid = c.post("/api/projects", json={"name": "Synthetic vitrimer study"}).json()["id"]
    sid = c.post(f"/api/projects/{pid}/samples", json={"name": "A-1 bars"}).json()["id"]
    legacy = c.post(f"/api/projects/{pid}/samples", json={"name": "Legacy film (2024)"}).json()["id"]
    mid = c.post(f"/api/v2/projects/{pid}/materials", json={"name": "System A", "description": "Synthetic epoxy vitrimer"}).json()["id"]
    bid = c.post(f"/api/v2/materials/{mid}/batches", json={"label": "A-1", "synthesis_date": "2026-11-02"}).json()["id"]
    c.post(f"/api/v2/samples/{sid}/batch-link", json={"batch_id": bid})
    spec = {l: c.post(f"/api/v2/samples/{sid}/specimens", json={"label": l}).json()["id"] for l in ("bar-1", "bar-2")}
    m1 = c.post(f"/api/v2/specimens/{spec['bar-1']}/measurements", json={"technique": "DMA", "method": "temperature_ramp", "conditions": {}}).json()["id"]
    c.post(f"/api/v2/measurements/{m1}/thermal/workspace/files", files={"file": ("bar-1_dma_run1.csv", dma_csv(), "text/csv")})
    m2 = c.post(f"/api/v2/specimens/{spec['bar-1']}/measurements", json={"technique": "DMA", "method": "temperature_ramp", "conditions": {}}).json()["id"]
    m3 = c.post(f"/api/v2/specimens/{spec['bar-2']}/measurements", json={"technique": "DSC", "method": "calorimetry", "conditions": {}}).json()["id"]
    lspec = c.post(f"/api/v2/samples/{legacy}/specimens", json={"label": "film-1"}).json()["id"]
    lm = c.post(f"/api/v2/specimens/{lspec}/measurements", json={"technique": "Rheology", "method": "frequency_sweep", "conditions": {}}).json()["id"]
    eid = c.post(f"/api/samples/{sid}/experiments", files={"file": ("A-1_relaxation.csv", relaxation_csv((120, 140)), "text/csv")},
                 data={"metadata": '{"review_warnings_acknowledged": true}'}).json()["experiment_id"]
    return {"project": pid, "sample": sid, "legacy": legacy, "material": mid, "batch": bid, "specimens": spec,
            "dma_run1": m1, "dma_run2": m2, "dsc": m3, "legacy_specimen": lspec, "legacy_measurement": lm, "experiment": eid}
