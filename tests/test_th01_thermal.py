"""Analytic thermal checks against workbook observations. No instrument or library inputs."""
import csv
from copy import deepcopy
from pathlib import Path

import pytest

from vitrifit2 import numeric_dataset as nd, numeric_thermal as th, thermal_revisions as revisions
from vitrifit2.persistence import VitriFitStore
from vitrifit2.sample_profile import create_specimen


def dataset(name):
    with (Path(__file__).parents[1] / "examples/workbook/th01" / (name+".csv")).open(encoding="utf-8") as f:
        names, units, *rows = csv.reader(f)
    keys = ["t","storage","loss","tan"] if name.startswith("DMA") else ["t","heat"]
    quantities = [th.QUANTITIES[k][0] for k in keys]
    if units[1] == "W/g":
        quantities[1] = "Mass-normalized heat flow"
    return {"format":nd.FORMAT, "workbook":{"id":name},
            "columns":[dict(id=k, name=n, unit=u, quantity=q) for k,n,u,q in zip(keys,names,units,quantities)]
                      + [dict(id="empty", name="", unit="")],
            "rows":[list(map(float,row))+[None] for row in rows],
            "display":dict(x="t",y1=keys[1],y2=None)}


def selection(method, *signals, **kwargs):
    return dict(method=method, columns={k:k for k in ("t",*signals)}, first=6,last=116,
                direction="heating", **kwargs)


def values(report):
    return [m["value"] for m in report["metrics"]]


@pytest.mark.parametrize("name,peak", [("DMA-A",85), ("DMA-B",95)])
def test_independent_and_derived_peaks(name, peak):
    ds = dataset(name)
    original = deepcopy(ds)
    direct = th.analyze(ds,selection("tan","storage","tan",picked_row=peak-19))
    derived = th.analyze(ds,selection("ratio","storage","loss"))
    assert values(direct) == pytest.approx([peak,.635])
    assert values(derived) == pytest.approx(values(direct))
    assert direct["series"][-1]["rows"] == [peak-19]
    assert direct["series"][0]["y"][0] == pytest.approx(original["rows"][5][1]*(1e-6 if name=="DMA-B" else 1))
    loss = th.analyze(ds,selection("loss","loss"))
    assert loss["peak_row"] == max(range(6,117), key=lambda r:ds["rows"][r-1][2])
    assert loss["peak_row"] != direct["peak_row"]
    assert ds == original
    ds["rows"][24][1] = None
    assert values(th.analyze(ds,selection("tan","tan"))) == pytest.approx([peak,.635])
    with pytest.raises(ValueError,match="row 25"):
        th.analyze(ds,selection("tan","storage","tan"))
    with pytest.raises(ValueError,match="selected point"):
        th.analyze(ds,selection("tan","tan",picked_row=40))


def test_explicit_quantities_and_separate_cycles():
    ds = dataset("DMA-A")
    cfg = selection("tan","tan")
    col = ds["columns"][3]
    del col["quantity"]
    with pytest.raises(ValueError,match="requires"):
        th.analyze(ds,cfg)
    col.update(quantity="Loss factor", unit="MPa")
    with pytest.raises(ValueError,match="incompatible"):
        th.analyze(ds,cfg)
    col["unit"] = "1"
    ds["rows"] += ds["rows"][-2::-1]
    scans = th.trace(ds,"tan",cfg["columns"])["scans"]
    assert [s["direction"] for s in scans] == ["heating","cooling"]
    with pytest.raises(ValueError,match="reversal"):
        th.analyze(ds,dict(cfg,last=260))
    cool = th.analyze(ds,dict(cfg,**scans[1]))
    assert cool["peak_row"] == 216 and cool["series"][0]["x"][0] == 159
    hot = th.analyze(ds,dict(cfg,**scans[0]))
    assert hot["rows"] + cool["rows"] == list(range(1,282))
    ds["rows"][65][3] = ds["rows"][66][3]
    with pytest.raises(ValueError,match="unique"):
        th.analyze(ds,cfg)
    ds["rows"][140][0] = None
    passes = th.trace(ds,"tan",cfg["columns"])["scans"]
    assert [s["first"] for s in passes] == [1,142]
    assert [s["last"] for s in passes] == [140,281]


def test_log_tangents_point_and_interval_are_distinct():
    ds = dataset("DMA-A")
    for row in ds["rows"]:
        row[1] = 10**(3-.002*row[0]-.03*max(0,row[0]-70))
    onset = th.analyze(ds, selection("onset","storage",a=[10,31],b=[75,95]))
    assert values(onset) == pytest.approx([70])
    assert onset["series"][-1]["rows"] == []
    cfg = selection("point","storage",target_c=80)
    point = th.analyze(ds,cfg)
    assert values(point) == pytest.approx([10**2.54,80])
    assert point["series"][-1]["rows"] == [61]
    with pytest.raises(ValueError):
        th.analyze(ds,dict(cfg,target_c=80.5))
    for row,v in zip(ds["rows"],[10,12,16,30]):
        row[1] = v
    plateau = th.analyze(ds,dict(selection("plateau","storage"),first=1,last=4))
    assert values(plateau)[:2] == pytest.approx([14,17])


def step():
    return selection("step","heat",a=[8,27],b=[93,109],sign="endo-up",energy=True,
                     rate=dict(value=10,unit="K/min"),mass=dict(value=.01,unit="g"))


def test_step_total_specific_and_reverse():
    ds, cfg = dataset("DSC-Step"), step()
    report = th.analyze(ds,cfg)
    assert values(report) == pytest.approx([80,1,.6])
    assert report["conditions"]["mass"]["converted"] == 10
    assert report["construction"]["pre"]["row_start"] + report["construction_index_origin"] == 8
    for row in ds["rows"]:
        row[1] *= 100  # W/kg for a 10 mg specimen
    ds["columns"][1].update(quantity="Mass-normalized heat flow",unit="W/kg")
    cfg.pop("mass")
    cfg["rate"] = dict(value=1/6,unit="°C/s")
    assert values(th.analyze(ds,cfg)) == pytest.approx([80,.1,.6])
    ds["rows"].reverse()
    for row in ds["rows"]:
        row[1] *= -1
    assert values(th.analyze(ds,dict(cfg,direction="cooling"))) == pytest.approx([80,.1,.6])
    assert values(th.analyze(ds,selection("step","heat",a=[8,27],b=[93,109]) |
                             {"direction":"cooling"})) == pytest.approx([80,.1])


@pytest.mark.parametrize("override", [
    {"mass":None}, {"rate":None}, {"sign":None}, {"mass":{"value":-3,"unit":"mg"}},
    {"rate":{"value":0,"unit":"°C/min"}}, {"rate":{"value":2,"unit":"mg"}},
    {"a":[1,15]}, {"direction":"cooling"}, {"b":[18,41]}])
def test_bad_metadata_or_regions(override):
    with pytest.raises(ValueError):
        th.analyze(dataset("DSC-Step"),step()|override)


@pytest.mark.parametrize("name,method,direction,h", [("DSC-Melt","melting","heating",180),
                                                     ("DSC-Cooling","crystallization","cooling",-180)])
def test_triangle_relative_to_sloped_baseline(name,method,direction,h):
    ds = dataset(name)
    cfg = selection(method,"heat",sign="endo-up") | {"direction":direction}
    with pytest.raises(ValueError,match="baseline"):
        th.analyze(ds,cfg)
    cfg.update(baseline="endpoint_chord")
    assert values(th.analyze(ds,cfg)) == pytest.approx([100,1.5])
    cfg.update(rate=dict(value=10,unit="°C/min"),energy=True)
    r = th.analyze(ds,cfg)
    assert r["series"][1]["rows"] == [6,116]
    assert r["series"][0]["x"] == [row[0] for row in ds["rows"][5:116]]
    assert values(r) == pytest.approx([100,1.5,h])
    with pytest.raises(ValueError,match="mass"):
        th.analyze(ds,dict(cfg,mass=dict(value=10,unit="mg")))
    for row in ds["rows"]:
        row[1] *= -.01
    ds["columns"][1].update(quantity="Heat flow",unit="W")
    cfg.update(sign="endo-down",mass=dict(value=10000,unit="µg"))
    assert values(th.analyze(ds,cfg)) == pytest.approx([100,15,h])


def test_library_and_figure_pin_without_reanalysis(tmp_path,monkeypatch):
    store = VitriFitStore(tmp_path/"synthetic")
    sample = store.create_sample(store.create_project("TH-01"),"Polymer")
    sid = create_specimen(store,sample,"Film")
    ds, cfg = dataset("DSC-Step"), step()
    key = nd.save_dataset(store,sample,request_id="thermal-01",title="Step",kind="workbook",dataset=ds)["id"]
    dig = th.analyze(ds,cfg)["digest"]
    with pytest.raises(ValueError,match="changed"):
        revisions.save(store,key,sid,dict(cfg,last=111),dig)
    r = revisions.save(store,key,sid,cfg,dig)
    cfg = dict(cfg,last=114)
    newer = revisions.save(store,key,sid,cfg,th.analyze(ds,cfg)["digest"])
    assert newer["parent_id"] == r["analysis_id"]
    assert len(revisions.history(store,sample)) == 2
    monkeypatch.setattr(th,"analyze",lambda *a:pytest.fail("recalculation"))
    assert revisions.reopen(store,r["analysis_id"]) == r
    pin = {k:v for k,v in r.items() if k not in ("series","rows")}
    curve = dict(r["series"][0],pin=dict(pin,series_index=0),xUnit="°C",yUnit="mW")
    revisions.verify_curve(store,curve,"DSC",{})
    curve["y"][0] = 999
    with pytest.raises(ValueError,match="coordinates"):
        revisions.verify_curve(store,curve,"DSC",{})


def test_distinct_thermal_methods_coexist(tmp_path):
    store = VitriFitStore(tmp_path/"synthetic")
    sample = store.create_sample(store.create_project("TH-01"),"Polymer")
    sid = create_specimen(store,sample,"Film")
    ds = dataset("DMA-A")
    key = nd.save_dataset(store,sample,request_id="thermal-02",title="Sweep",kind="workbook",dataset=ds)["id"]
    records = []
    for cfg in [selection("tan","tan"),selection("loss","loss"),selection("tan","tan")]:
        records.append(revisions.save(store,key,sid,cfg,th.analyze(ds,cfg)["digest"]))
    assert [r["parent_id"] for r in records] == [None,None,records[0]["analysis_id"]]
    assert len(revisions.history(store,sample)) == 3
