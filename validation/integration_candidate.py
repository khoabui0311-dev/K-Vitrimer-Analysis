"""Cross-module smoke check for an integration candidate. Synthetic data and a temporary library only.

Each module's own branch writes a dataset, a saved revision and its report into one shared library:
    PYTHONPATH=.:tests python <candidate>/validation/integration_candidate.py write relaxation|thermal|ftir|rheology DIR
Then the candidate must reopen every record unchanged and build one figure from all of them:
    PYTHONPATH=.:tests python validation/integration_candidate.py check DIR
`check` alone writes any missing module record with the current code first.
"""
import copy
import json
import os
import sys
import tempfile
from pathlib import Path

NUMERIC = "/api/v2/numeric"
MODULES = {"relaxation": ["Relaxation"], "thermal": ["DMA", "DSC", "TGA"], "ftir": ["FTIR"], "rheology": ["Rheology"]}


def ok(response, status=(200, 201)):
    assert response.status_code in status, (response.request.url.path, response.status_code, response.text[:400])
    return response.json()


def connect(folder):
    os.environ["VITRIFIT2_DATA_DIR"] = str(folder / "library")
    from fastapi.testclient import TestClient
    from vitrifit2.api import app, get_store
    record = folder / "expected.json"
    state = json.loads(record.read_text()) if record.exists() else {"records": {}}
    http, store = TestClient(app), get_store()
    if "sample" not in state:
        from vitrifit2.sample_profile import create_specimen
        state["sample"] = store.create_sample(store.create_project("Synthetic"), "Integration")
        state["specimen"] = create_specimen(store, state["sample"], "S1")
    return http, store, state, record


def inputs(name, specimen):
    """The module's own tested synthetic dataset and settings."""
    if name == "Relaxation":
        import test_sr01_relaxation as t
        return t.table("Arrhenius-160C"), t.mapping(160)
    if name == "DMA":
        import test_th01_thermal as t
        return t.dataset("DMA-A"), t.selection("tan", "storage", "tan")
    if name == "DSC":
        import test_thermal_library as t
        return t.dataset(), t.config("melting", (165, 195), 0, baseline="endpoint_chord")
    if name == "TGA":
        import test_thermal_library as t
        ds, cfg = t.sharp_loss()
        return ds, dict(cfg, smoothing=t.SMOOTH)
    if name == "FTIR":
        import test_ftir_workbook as t
        return t.example("Before.csv"), t.config(reference=2, normalize="height")
    import test_v2_rheology_workbook as t
    sweep = t.sweep(specimen)
    sweep["config"]["excluded_rows"] = [2]
    return sweep["dataset"], sweep["config"]


def write(http, state, module):
    for name in MODULES[module]:
        dataset, config = inputs(name, state["specimen"])
        dataset["workbook"] = {"id": "candidate-" + name}
        saved = ok(http.post(f"{NUMERIC}/samples/{state['sample']}/datasets", json=dict(
            kind="workbook", request_id="candidate-" + name, title=name, dataset=dataset)))
        if name == "Relaxation":
            digest = ok(http.post(NUMERIC + "/relaxation/preview", json=dict(dataset=dataset, mapping=config)))["fit_digest"]
            run = ok(http.post(f"{NUMERIC}/datasets/{saved['id']}/relaxation-fits", json=dict(
                mapping=config, fit_digest=digest, request_id="candidate-fit")))
            url = f"{NUMERIC}/relaxation-fits/{run['run_id']}"
        elif name == "Rheology":
            draft = ok(http.post(NUMERIC + "/rheology/preview", json=dict(dataset=dataset, config=config, title=name)))
            run = ok(http.post(NUMERIC + "/rheology/save", json=dict(
                dataset_id=saved["id"], config=config, title=name, digest=draft["digest"], request_id="candidate-rheo")))
            url = f"{NUMERIC}/rheology/runs/{run['id']}"
        else:
            route = "/ftir/analyze" if name == "FTIR" else "/thermal/analyze"
            draft = ok(http.post(NUMERIC + route, json=dict(dataset=dataset, config=config)))
            run = ok(http.post(f"{NUMERIC}/datasets/{saved['id']}/thermal", json=dict(
                config=draft["config"], digest=draft["digest"], specimen_id=state["specimen"])))
            url = f"{NUMERIC}/thermal/revisions/{run['analysis_id']}"
        state["records"][name] = {"dataset": f"{NUMERIC}/datasets/{saved['id']}", "revision": url,
                                  "dataset_json": ok(http.get(f"{NUMERIC}/datasets/{saved['id']}")),
                                  "revision_json": ok(http.get(url))}


STYLE = dict(axis="y1", visible=True, inLegend=True, color="#126a77", width=1.5, size=3, marker="none", dash="solid")
AXIS = dict(scale="linear", rangeMode="auto", min="", max="", tickSpacing="", reverse=False)


def panel(name, r):
    """One Figure Studio panel holding a frozen copy of the saved curve."""
    if name == "Relaxation":
        rows = r["selection"]["rows"]
        t = [v for v, keep in zip(r["time_s"], r["mask"]) if keep]
        g = [v for v, keep in zip(r["modulus_mpa"], r["mask"]) if keep]
        fields = ("run_id", "revision_id", "dataset_id", "dataset_sha256", "workbook_id", "source_sha256", "mapping")
        pin = {k: r[k] for k in fields} | {"definition": r["tau_definition"],
                                           "reference_modulus_mpa": r["results"]["reference_modulus_mpa"],
                                           "reference_time_s": r["results"]["reference_time_s"]}
        kind, trace = "relaxation", dict(x=t, y=g, rows=rows, role="measured", xUnit="s", yUnit="MPa",
                                         xQuantity="Time", yQuantity="Relaxation modulus", pin=pin)
    elif name == "Rheology":
        from vitrifit2 import rheology_snapshot as s
        signal = "storage_modulus_pa"
        rows, x, y = s._coordinates(r["results"], signal)
        unit = r["results"]["x_unit"]
        pin = {k: r[k] for k in s._SOURCE} | {"rheology_id": r["id"], "signal": signal}
        kind, trace = "workbook", dict(x=x, y=y, rows=rows, role="rheology", xUnit=unit, yUnit="Pa",
                                       xQuantity=s._X[unit], yQuantity=s._SIGNALS[signal][0], pin=pin)
    else:
        s = r["series"][0]
        pin = {k: v for k, v in r.items() if k not in ("series", "rows") + (("construction",) if name in ("TGA", "FTIR") else ())}
        x_unit = "cm⁻¹" if name == "FTIR" else "°C"
        kind, trace = name, dict(x=s["x"], y=s["y"], rows=s["rows"], role=s["role"], xUnit=x_unit, yUnit=s["unit"],
                                 xQuantity="Wavenumber" if name == "FTIR" else "Temperature", yQuantity=name,
                                 pin=pin | {"series_index": 0})
    axes = {"x": dict(AXIS, title=trace["xQuantity"], unit=trace["xUnit"]),
            "y1": dict(AXIS, title=trace["yQuantity"], unit=trace["yUnit"])}
    return {"kind": "snapshot", "legend": True,
            "snapshot": {"kind": kind, "axes": axes, "traces": [dict(STYLE, label=name, **trace)]}}


def reopen(http, records):
    for name, saved in records.items():
        for key in ("dataset", "revision"):
            found, expected = ok(http.get(saved[key])), saved[key + "_json"]
            if name == "Rheology" and key == "revision":    # unit evidence is derived on reading and is not stored
                found, expected = ({k: v for k, v in r.items() if k != "unit_evidence"} for r in (found, expected))
            assert found == expected, f"{name} {key} changed on reopening"


def check(http, store, state, folder):
    written = [m for m, names in MODULES.items() if any(n not in state["records"] for n in names)]
    for module in written:
        write(http, state, module)
    records = state["records"]
    print("Written by this code:", ", ".join(written) or "none, every record came from its module branch")
    reopen(http, records)
    print("Reopened unchanged:", ", ".join(records))

    panels = [panel(name, saved["revision_json"]) for name, saved in records.items()]
    design = dict(name="Candidate", columns=3, style={"pub_width": 18}, panels=panels)
    figure = ok(http.post("/api/figure-compositions", json=design))
    assert len(figure["design"]["panels"]) == 6
    for fmt in ("svg", "pdf", "png"):
        r = http.get(f"/api/figure-compositions/{figure['id']}/export", params={"fmt": fmt})
        assert r.status_code == 200 and len(r.content) > 5000, (fmt, r.status_code, r.text[:200])
    print("Figure Studio saved and exported one figure with six sources")
    for i, name in enumerate(records):
        for change in ("coordinate", "hidden", "source"):
            bad = copy.deepcopy(design)
            traces = bad["panels"][i]["snapshot"]["traces"]
            if change == "hidden":
                traces.append(copy.deepcopy(traces[0]) | {"visible": False})
            if change == "source":
                traces[-1]["pin"]["dataset_sha256"] = "0"*64
            else:
                traces[-1]["y"][0] += 1
            assert http.post("/api/figure-compositions", json=bad).status_code == 422, (name, change)
    print("Refused altered coordinates, altered hidden curves and wrong sources for all six")

    from vitrifit2.backup_restore import restore_backup_bytes
    from vitrifit2.persistence import VitriFitStore
    target = folder / "restored"
    restore_backup_bytes(store.export_backup_bytes(), str(target), store.root)
    os.environ["VITRIFIT2_DATA_DIR"] = str(target)
    reopen(http, records)
    assert VitriFitStore(target).get_figure_composition(figure["id"])["design"] == figure["design"]
    print("Backup restored with every dataset, revision and the figure unchanged")

    studio = http.get("/api/mechanical-studio/")
    print("DMA & Tensile studio mount:", studio.status_code)
    assert studio.status_code == 200


def main():
    command, *rest = sys.argv[1:] or ["check"]
    folder = Path(rest[-1]) if rest else Path(tempfile.mkdtemp())
    folder.mkdir(parents=True, exist_ok=True)
    http, store, state, record = connect(folder)
    if command == "write":
        write(http, state, rest[0])
        record.write_text(json.dumps(state))
        print("Wrote", ", ".join(MODULES[rest[0]]))
    else:
        check(http, store, state, folder)


if __name__ == "__main__":
    main()
