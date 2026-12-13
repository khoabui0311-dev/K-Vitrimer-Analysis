"""TH-02 synthetic checks. CL-04 CSVs from 23858700e3c39960d59e7bf56fa4a3f559d0aaaf."""
from copy import deepcopy
import csv
from pathlib import Path

import pytest

from vitrifit2 import numeric_dataset as nd, numeric_thermal as th, thermal_revisions as revisions
from vitrifit2.persistence import VitriFitStore
from vitrifit2.sample_profile import create_specimen, get_sample_profile

EX = Path(__file__).parents[1] / "examples/workbook/th02"
FIX = Path(__file__).parent / "fixtures/th02"


def dataset(name):
    if name.startswith("tga_"):
        rows = list(csv.reader((FIX/(name+".csv")).read_text().splitlines()))[1:]
        names = ["Time","Temperature","Mass"]
        units = ["min","°C","mg"]
        if name == "tga_percent_kelvin":
            names[2],units[1:] = "Relative mass",["K","%"]
        ids = ["time","t","mass"]
    else:
        _,units,*rows = list(csv.reader((EX/(name+".csv")).read_text(encoding="utf-8").splitlines()))
        ids,names = ((["wave","signal","tr"],["Wavenumber","Absorbance","Transmittance"])
                     if name.startswith("FTIR") else (["t","time","mass","dtg"],["Temperature","Time","Mass","DTG"]))
    return {"format":nd.FORMAT,"workbook":{"id":name},
            "columns":[dict(id=k,name=q,quantity=q,unit=u) for k,q,u in zip(ids,names,units)]
                      + [dict(id="note",name="Note",unit="")],
            "rows":[list(map(float,row[:len(names)]))+[None] for row in rows],
            "display":dict(x=ids[0],y1=ids[1],y2=None)}


def tga(method="mass", **over):
    base = dict(method=method,columns={"t":"t","mass":"mass"},direction="heating",gas="N2",first=1,last=201)
    return base|over


def bands(**over):
    return dict(method="bands",columns={"wave":"wave","signal":"signal"},
                direction="descending",first=1,last=221,tolerance=1e-9,reference=2,
                bands=[dict(anchors=[49,73],band=[51,71]),dict(anchors=[151,171],band=[153,169])])|over


def metrics(r):
    return {m["name"]:m["value"] for m in r["metrics"]}


def test_cl04_thresholds_distinct_bases_and_measured_residue():
    ds = dataset("tga_main")
    cfg = tga(last=18,thresholds=[5,10,50,90],picked_row=11,reference_row=1)
    report = th.analyze(ds,cfg)
    assert metrics(report)["Remaining"] == 70
    assert metrics(report)["Residual mass"] == 30
    assert report["thresholds"][0]["bracket"] == [8,9]
    assert report["thresholds"][3]["status"] == "not_reached"
    for r in (report, th.analyze(dataset("tga_percent_kelvin"),
                                 tga(last=13,mass=dict(value=.01,unit="g"),thresholds=[5,10,50]))):
        assert [x["temperature_c"] for x in r["thresholds"][:3]] == pytest.approx([281.25,306.25,1150/3])
    dry = th.analyze(ds,dict(cfg,reference_row=5))
    assert dry["thresholds"][0]["temperature_c"] == pytest.approx(293.125)
    with pytest.raises(ValueError,match="heating pass"):
        th.analyze(ds,dict(cfg,last=23))


def test_cl04_noisy_no_extrapolation():
    r = th.analyze(dataset("tga_noisy_t5"), tga(last=8,thresholds=[5],reference_row=1))
    assert r["thresholds"][0]["status"]=="ambiguous"
    assert "temperature_c" not in r["thresholds"][0]


def test_tga_equal_scales_nonzero_offset_and_unrelated_gaps():
    ds = dataset("TGA-One")
    cfg = tga("dtg",columns={"t":"t","mass":"mass","time":"time"},derivative="time",tolerance=1e-9)
    original = th.analyze(ds,cfg)
    ds["columns"][0]["unit"]="K"
    ds["columns"][1]["unit"]="s"
    ds["columns"][2]["unit"]="g"
    for row in ds["rows"]:
        row[0]=round(row[0]+273.15,2)
        row[1]=round(row[1]*60,2)
        row[2]=round(row[2]/1000,12)
        row[3]=None
    equivalent = th.analyze(ds,cfg)
    assert equivalent["metrics"]==original["metrics"]
    assert equivalent["series"]==original["series"]
    ds["rows"][18][1]=0
    with pytest.raises(ValueError,match="time"):
        th.analyze(ds,cfg)
    ds["rows"][18][2]=None
    with pytest.raises(ValueError,match="row 19"):
        th.analyze(ds,tga(reference_row=1))
    assert th.analyze(ds,tga(first=20,reference_row=20))["series"][0]["rows"][0]==20


def test_initial_mass_precedes_step_window_and_on_row_threshold():
    ds = dataset("TGA-Two")
    r = th.analyze(ds,tga("steps",windows=[[141,181]],reference_row=1))
    assert metrics(r)["Step 1 / reference"]==50
    assert r["conditions"]["reference_mass"]["workbook_row"]==1
    r = th.analyze(ds,tga(reference_row=1,thresholds=[30]))
    assert r["thresholds"][0]["status"]=="on row"
    assert r["series"][-1]["rows"]==[101]


def test_steps_relative_preserved_and_equivalent():
    ds = dataset("TGA-Two")
    cfg = tga("steps",windows=[[61,101],[141,181]],reference_row=1)
    r = th.analyze(ds,cfg)
    assert [float(s["loss_mg"]) for s in r["construction"]["steps"]] == [3,5]
    assert metrics(r)["Sum / reference"]==80
    ds["columns"][2].update(quantity="Relative mass",unit="1")
    for row in ds["rows"]:
        row[2]=round(row[2]/10,10)
    with pytest.raises(ValueError,match="rebase"):
        th.analyze(ds,cfg)
    del cfg["reference_row"]
    with pytest.raises(ValueError,match="100%"):
        th.analyze(ds,cfg)
    cfg.update(mass=dict(value=10,unit="mg"),first=81)
    cfg["windows"]=[[81,101],[141,181]]
    copy = deepcopy(ds)
    r = th.analyze(ds,cfg)
    assert r["series"][0]["y"][0] == 85
    assert metrics(r)["Step 1 change"]==15
    assert metrics(r)["Step 1 loss"]==1.5
    assert r["series"][1]["rows"]==[81,101]
    assert ds==copy
    with pytest.raises(ValueError,match="before"):
        th.analyze(ds,dict(cfg,windows=[[81,150],[120,170]]))


def test_calculated_vs_supplied_dtg_and_time():
    ds = dataset("TGA-One")
    cfg = tga("dtg",first=10,last=151,derivative="temperature",tolerance=1e-9)
    r = th.analyze(ds,cfg)
    # Centered difference across the cubic with half spacing h/80 = 1/40.
    exact = 8*(1.5-2*(2/80)**2)/80
    assert r["peak_row"]==101
    assert metrics(r)["Maximum loss rate"] == pytest.approx(exact)
    assert r["series"][1]["rows"]==list(range(11,151))
    time = th.analyze(ds,dict(cfg,columns=cfg["columns"]|{"time":"time"},derivative="time"))
    assert time["series"][1]["unit"]=="mg/s"
    assert metrics(time)["Maximum loss rate"] == pytest.approx(exact/6)
    assert metrics(time)["Elapsed time"]==1200
    supplied = dict(cfg,method="supplied",columns=cfg["columns"]|{"dtg":"dtg"},derivative="signed")
    s = th.analyze(ds,supplied)
    assert metrics(s)["Maximum loss rate"]==.15
    assert s["series"][1]["rows"][0]==10 and s["conditions"]["source"]=="supplied"
    for row in ds["rows"]:
        row[3]=-row[3]*10
    ds["columns"][3]["unit"]="mg/min"
    rate = th.analyze(ds,dict(supplied,derivative="loss_positive"))
    assert metrics(rate)["Maximum loss rate"]==.025
    assert rate["series"][1]["unit"]=="mg/s"
    ds["columns"][3]["unit"]="%/°C"
    with pytest.raises(ValueError,match="basis"):
        th.analyze(ds,supplied)


def test_tangent_policy_and_cl18_reference():
    ds = dataset("TGA-One")
    # CL-18 CX-15 main. Independent reference 75700/213 °C at maximum loss.
    mass = [10,9.99,9.98,9.97,9.96,9.95,9.94,9.93,9.92,9.91,9.90,9.89,9.88,9.60,
            8.55,7.45,6.50,6.30,6.20,6.15,6.14,6.135,6.130]
    ds["rows"] = [[100+i*20,None,m,None,None] for i,m in enumerate(mass)]
    cfg = tga("maxdtg",a=[1,12],b=[13,22],tolerance=1e-9,last=23)
    r = th.analyze(ds,cfg)
    assert metrics(r)["Extrapolated onset"] == pytest.approx(75700/213)
    assert metrics(r)["DTG peak"]==380
    assert r["series"][-1]["rows"]==[]
    two = th.analyze(ds,tga("tangent",a=[1,12],b=[14,17],last=23))
    assert metrics(two)["Extrapolated onset"] != pytest.approx(75700/213)
    assert two["construction"]["bounds_policy"]=="after_baseline_end_to_loss_end"


@pytest.mark.parametrize("changes", [dict(gas=" "),dict(thresholds=[0]),dict(thresholds=[5,5]),
                                     dict(mass=dict(value=-1,unit="mg")),dict(direction="cooling"),
                                     dict(picked_row=1000),dict(reference_row=0)])
def test_bad_tga_metadata(changes):
    with pytest.raises(ValueError):
        th.analyze(dataset("TGA-One"),tga(reference_row=1)|changes)


def test_ftir_descending_bands_and_signed_areas():
    ds = dataset("FTIR-A")
    original = deepcopy(ds)
    r = th.analyze(ds,bands())
    assert ds==original
    assert [m["value"] for m in r["metrics"]]==pytest.approx([1700,.6,24,1200,.3,9,2,8/3])
    assert r["series"][0]["x"]==list(range(2000,899,-5))
    assert r["series"][1]["rows"]==[49,73]
    assert r["series"][3]["rows"]==[61]
    assert r["ratios"][1]["ratio"]["exact"]=="8/3"
    ds["columns"][0]["unit"]="m^-1"
    for row in ds["rows"]:
        row[0]*=100
    assert th.analyze(ds,bands())["metrics"]==r["metrics"]


def test_transmission_conventions_and_explicit_conversion():
    ds = dataset("FTIR-A")
    cfg = bands(columns={"wave":"wave","signal":"tr"})
    with pytest.raises(ValueError,match="absorbance"):
        th.analyze(ds,cfg)
    original = th.analyze(ds,bands())
    r = th.analyze(ds,dict(cfg,convert="absorbance"))
    assert list(metrics(r).values()) == pytest.approx(list(metrics(original).values()))
    converted = th.analyze(ds,bands(reference=None,convert="transmittance_percent"))
    assert converted["series"][0]["y"]==pytest.approx([row[2] for row in ds["rows"]])
    pct = th.analyze(ds,dict(cfg,reference=None))
    assert pct["construction"][0]["feature"]=="dip"
    assert pct["metrics"][1]["unit"]=="%"
    ds["columns"][2]["unit"]="fraction"
    for row in ds["rows"]:
        row[2]/=100
    frac = th.analyze(ds,dict(cfg,reference=None))
    assert frac["metrics"][1]["value"]==pytest.approx(pct["metrics"][1]["value"]/100)
    ds["rows"][13][2]=0
    with pytest.raises(ValueError,match="positive"):
        th.analyze(ds,dict(cfg,convert="absorbance"))
    ds["rows"][13][2]=1.01
    with pytest.raises(ValueError,match="0–1"):
        th.analyze(ds,dict(cfg,reference=None))


def test_ascending_ft_ir_remains_in_original_order():
    ds=dataset("FTIR-A")
    ds["rows"].reverse()
    cfg=bands(direction="ascending",reference=None,bands=[dict(anchors=[149,173],band=[151,171])])
    r=th.analyze(ds,cfg)
    assert r["series"][0]["x"]==list(range(900,2001,5))
    assert r["series"][-1]["rows"]==[161]
    assert r["metrics"][-1]["value"]==24
    ds["rows"][12][0]=ds["rows"][11][0]
    with pytest.raises(ValueError,match="monotonic"):
        th.analyze(ds,cfg)


def test_incomplete_columns_and_invalid_anchors():
    ds = dataset("FTIR-A")
    ds["rows"][49][2] = None
    th.analyze(ds,bands())
    ds["rows"][49][1] = None
    with pytest.raises(ValueError,match="row 50"):
        th.analyze(ds,bands())
    ds = dataset("FTIR-A")
    spec = bands()["bands"][0]
    with pytest.raises(ValueError,match="overlap"):
        th.analyze(ds,bands(bands=[spec,spec]))
    with pytest.raises(ValueError,match="row 61"):
        th.analyze(ds,bands(reference=None,bands=[dict(spec,picked_row=55)]))
    ds["columns"][1]["quantity"]="Transmittance"
    with pytest.raises(ValueError,match="incompatible"):
        th.analyze(ds,bands())


@pytest.mark.parametrize("name,cfg", [("FTIR-A",bands()),("TGA-One",tga("dtg",derivative="temperature",tolerance=1e-9))])
def test_revision_figure_identity_no_recalculation(name,cfg,tmp_path,monkeypatch):
    store = VitriFitStore(tmp_path/"library")
    sample = store.create_sample(store.create_project("TH-02"),"Synthetic")
    sid = create_specimen(store,sample,"Reference")
    ds = dataset(name)
    key = nd.save_dataset(store,sample,request_id="thermal-02",title=name,kind="workbook",dataset=ds)["id"]
    dig = th.analyze(ds,cfg)["digest"]
    r = revisions.save(store,key,sid,cfg,dig)
    assert get_sample_profile(store,sample)["techniques"][r["technique"]]
    monkeypatch.setattr(th,"analyze",lambda *a:pytest.fail("rerun"))
    assert revisions.reopen(store,r["analysis_id"])==r
    pin = {k:v for k,v in r.items() if k not in ("series","rows")}
    curve = dict(r["series"][-1],pin=dict(pin,series_index=len(r["series"])-1),
                 xUnit=r.get("x_unit","°C"),yUnit=r["series"][-1]["unit"])
    revisions.verify_curve(store,curve,r["technique"],{})
    curve["x"][0]+=1
    with pytest.raises(ValueError,match="coordinates"):
        revisions.verify_curve(store,curve,r["technique"],{})
