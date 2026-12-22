"""FTIR in the Workbook: import, units, band results, refusals and saved revisions. Synthetic data only."""
import copy
import csv
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vitrifit2 import api, ftir_band_analysis, ftir_band_ratio, numeric_dataset as nd, numeric_ftir as ftir
from vitrifit2.vendor import kpa_ftir

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples/workbook/ftir01"
COLS = {"wave": "x", "signal": "y"}
B1 = {"anchors": ["1630", "1770"], "band": ["1640", "1760"]}
B2 = {"anchors": ["1130", "1270"], "band": ["1140", "1260"]}


def make(points, quantity="Absorbance", unit="AU", wave_unit="cm⁻¹", names=("Wavenumber", "Signal")):
    return {"format": "vitrifit-numeric-dataset-v1", "workbook": {"id": "w1"},
            "columns": [{"id": "x", "name": names[0], "unit": wave_unit, "quantity": "Wavenumber"},
                        {"id": "y", "name": names[1], "unit": unit, "quantity": quantity}],
            "rows": [list(p) for p in points], "display": {"x": "x", "y1": "y", "y2": None}}


def example(name):
    rows = list(csv.reader((EX / name).open(encoding="utf-8")))[2:]
    return make([[float(a), float(b)] for a, b in rows])


def config(*bands, **kw):
    return {"method": "spectrum", "columns": COLS, "bands": list(bands or (B1, B2)), "tolerance": "1e-9", **kw}


def values(r):
    return {m["name"]: m["value"] for m in r["metrics"]}


def triangle(step=10):
    return [[float(x), .5 + max(0, 2 - abs(x-1700)/25)] for x in range(1600, 1801, step)]


def test_one_engine_with_historical_identifiers():
    assert ftir_band_analysis.analyze_band is kpa_ftir.analyze_band
    assert ftir_band_ratio.band_ratio is kpa_ftir.band_ratio
    assert (ftir_band_analysis.METHOD, ftir_band_analysis.ALGORITHM_VERSION) == ("ftir_band_two_point_baseline_v1", "cl17-band-2")
    assert (ftir_band_ratio.METHOD_RATIO, ftir_band_ratio.METHOD_SERIES, ftir_band_ratio.ALGORITHM_VERSION) == (
        "ftir_band_ratio_v1", "ftir_band_ratio_conversion_v1", "cl24-ratio-1")


def test_wavenumber_selection_matches_the_shared_cl43_cases():
    data = json.loads((ROOT/"docs/v2/acceptance/fixtures/cl43/wavenumber_selection_cases.json").read_text(encoding="utf-8"))
    checked = 0
    for case in data["cases"]:
        want = case["expect"]
        args = [json.loads(json.dumps(case[k])) for k in ("a", "b")]
        if type(case.get("minPoints")) is not int or not all(isinstance(v, (str, int, float)) for v in args + case["axis"]):
            continue
        axis = [repr(v) if isinstance(v, float) else v for v in case["axis"]]
        ends = [repr(v) if isinstance(v, float) else v for v in args]
        try:
            got = kpa_ftir.ftir_select_rows(axis, *ends, min_points=case["minPoints"])
        except kpa_ftir.FtirBandError:
            assert not want["ok"], case["name"]
        else:
            assert want["ok"] and got["rows"] == want["rows"] and got["points"] == want["points"], case["name"]
            assert [got[k]["how"] for k in ("low", "high")] == [want[k]["how"] for k in ("low", "high")]
        checked += 1
    assert checked > 100


def test_triangle_and_both_file_orders():
    band = {"anchors": ["1640", "1760"], "band": ["1650", "1750"]}
    up = ftir.analyze(make(triangle()), config(band))
    down = ftir.analyze(make(triangle()[::-1]), config(band))
    assert values(up) == values(down) == {"B1 position": 1700, "B1 height": 2, "B1 area": 100}
    assert {m["unit"] for m in up["metrics"]} == {"cm⁻¹", "AU", "AU·cm⁻¹"}
    assert (up["conditions"]["axis_order"], down["conditions"]["axis_order"]) == ("ascending", "descending")
    assert up["x_unit"] == "cm⁻¹" and up["series"][0]["rows"] == list(range(1, 22))


def test_units_are_explicit():
    band = {"anchors": ["1640", "1760"], "band": ["1650", "1750"]}
    si = ftir.analyze(make([[x*100, y] for x, y in triangle()], wave_unit="m⁻¹"), config(band))
    assert values(si) == {"B1 position": 1700, "B1 height": 2, "B1 area": 100}
    ftir.analyze(make(triangle(), names=("Wavenumber (cm-1)", "Signal")), config(band))
    for bad, words in ((make(triangle(), quantity="Heat flow", unit="mW"), "Declare the recorded signal"),
                       (make(triangle(), unit="%"), "incompatible"), (make(triangle(), wave_unit="µm"), "incompatible"),
                       (make(triangle(), wave_unit=""), "not set"),
                       (make(triangle(), names=("Wavenumber (m-1)", "Signal (%)")), "conflicts")):
        with pytest.raises(ValueError, match=words):
            ftir.analyze(bad, config(band))


def test_reference_band_ratios_and_normalization():
    ds = example("Before.csv")
    r = ftir.analyze(ds, config(reference=2))
    v = values(r)
    assert v["B1 area"] == 100 and v["B2 (ref) area"] == 50 and v["B1 / B2 height"] == v["B1 / B2 area"] == 2
    n = ftir.analyze(ds, config(reference=2, normalize="area"))
    assert values(n) == v and n["series"][0]["unit"] == "cm"
    assert n["series"][0]["y"][0] == pytest.approx(.1/50) and n["conditions"]["normalization"]["divisor"]["float"] == 50
    assert ftir.analyze(ds, config(reference=2, normalize="height"))["series"][0]["unit"] == "1"
    for cfg, words in ((config(reference=3), "one reference band"), (config(reference=0), "one reference band"),
                       (config(B1, reference=1), "one other band"), (config(normalize="height"), "reference band"),
                       (config(B1, {**B1, "band": ["1650", "1750"]}, reference=1), "share baseline rows")):
        with pytest.raises(ValueError, match=words):
            ftir.analyze(ds, cfg)


def test_signal_types_and_explicit_conversion():
    band = {"anchors": ["1640", "1760"], "band": ["1650", "1750"]}
    percent = [[x, 100*10**-y] for x, y in triangle()]
    ds = make(percent, "Transmittance", "%")
    before = copy.deepcopy(ds)
    direct = ftir.analyze(ds, config(band))
    assert "dip" in direct["series"][3]["name"] and direct["metrics"][1]["unit"] == "%"
    a = ftir.analyze(ds, config(band, convert="absorbance"))
    assert values(a)["B1 area"] == pytest.approx(100, rel=1e-12) and a["conditions"]["conversion"] == "A = -log10(%T / 100)"
    fraction = ftir.analyze(make([[x, y/100] for x, y in percent], "Transmittance", "fraction"), config(band, convert="absorbance"))
    assert values(fraction)["B1 area"] == pytest.approx(100, rel=1e-12)
    assert ds == before
    with pytest.raises(ValueError, match="absorbance"):
        ftir.analyze(make(percent, "Transmittance", "%"), config(band, band, reference=1))
    with pytest.raises(ValueError, match="already recorded"):
        ftir.analyze(make(triangle()), config(band, convert="absorbance"))
    counts = make([[x, 1000*y] for x, y in triangle()], "Arbitrary intensity", "a.u.")
    with pytest.raises(ValueError, match="polarity"):
        ftir.analyze(counts, config(band))
    r = ftir.analyze(counts, config(band, polarity="peak"))
    assert values(r)["B1 area"] == 100_000 and r["metrics"][2]["unit"] == "a.u.·cm⁻¹"
    with pytest.raises(ValueError, match="cannot be converted"):
        ftir.analyze(counts, config(band, polarity="peak", convert="absorbance"))


def test_transmittance_above_full_scale_is_never_clipped():
    rows = [[x, 102*10**-y] for x, y in [[x, max(0, .8-abs(x-1700)/62.5)] for x in range(1600, 1801, 5)]]
    ds = make(rows, "Transmittance", "%")
    with pytest.raises(ValueError, match="Convert to absorbance"):
        ftir.analyze(ds, config(B1))
    r = ftir.analyze(ds, config(B1, convert="absorbance"))
    assert values(r)["B1 area"] == pytest.approx(40, rel=1e-12) and min(r["series"][0]["y"]) < 0
    assert any("above 100 % transmittance" in w and "None was clipped" in w for w in r["warnings"])
    rows[0][1] = 0
    with pytest.raises(ValueError, match="zero or negative at row 1"):
        ftir.analyze(make(rows, "Transmittance", "%"), config(B1, convert="absorbance"))
    assert ftir.trace(make(rows, "Transmittance", "%"), COLS, "absorbance")["y"][0] is None


def test_missing_observations_are_not_bridged():
    pts = triangle()
    pts[1][1] = None
    ds = make(pts)
    band = {"anchors": ["1640", "1760"], "band": ["1650", "1750"]}
    assert ftir.trace(ds, COLS)["missing_rows"] == [2]
    with pytest.raises(ValueError, match="missing at row 2, 1610"):
        ftir.analyze(ds, config(band))
    r = ftir.analyze(ds, config(band, range=["1800", "1620"]))
    assert r["rows"][0] == 3 and values(r)["B1 area"] == 100 and r["series"][3]["rows"] == [11]
    pts[3][0] = None
    with pytest.raises(ValueError, match="row 4"):
        ftir.analyze(make(pts), config(band, range=["1800", "1700"]))
    with pytest.raises(ValueError, match="monotonic"):
        ftir.analyze(make([*triangle(), *triangle()]), config(band))


def test_picked_peak_and_limits():
    ds = example("Before.csv")
    assert not any("picked" in w for w in ftir.analyze(ds, config({**B1, "peak": "1701"}))["warnings"])
    assert any("picked 1720" in w for w in ftir.analyze(ds, config({**B1, "peak": "1720"}))["warnings"])
    for band, words in (({"anchors": ["1650", "1750"], "band": ["1640", "1760"]}, "bracket"),
                        ({"anchors": ["100", "1750"], "band": ["1640", "1700"]}, "outside the measured range"),
                        ({"anchors": ["1400", "1500"], "band": ["1410", "1490"]}, "unique")):
        with pytest.raises(ValueError, match="Band 1.*" + words):
            ftir.analyze(ds, config(band))


def test_before_after():
    a, b = (ftir.analyze(example(n), config(reference=2)) for n in ("Before.csv", "After.csv"))
    c, = ftir.compare(a["construction"], [json.loads(json.dumps(b["construction"]))])["changes"]
    assert c["bands"][0]["height"]["percent"] == -62.5 and c["bands"][1]["area"]["change"] == 25
    assert [r["percent"] for r in c["ratios"]] == [-75, -75] and c["bands"][0]["position_cm_inv"]["within_sampling"]
    with pytest.raises(ValueError, match="FTIR band"):
        ftir.compare({}, [{}])


@pytest.mark.parametrize("wave_unit,scale", [("cm⁻¹", 1), ("m⁻¹", 100)])
@pytest.mark.parametrize("descending", [False, True])
@pytest.mark.parametrize("step", [.1, .2, .25])
def test_a_shift_of_one_sampling_step_is_within_sampling(step, descending, wave_unit, scale):
    def result(signal):
        points = [[round((1000 + i * step) * scale, 6), v] for i, v in enumerate(signal)]
        ends = ["1000", str(round(1000 + 4 * step, 6))]
        return ftir.analyze(make(points[::-1] if descending else points, wave_unit=wave_unit),
                            config({"anchors": ends, "band": ends}, tolerance="0"))["construction"]
    first, one, two = ([0, 2, 1, 0, 0], [0, 1, 2, 0, 0], [0, 1, 0, 2, 0])
    client = TestClient(api.app)
    for before, after in ((first, one), (one, first)):
        r = client.post("/api/v2/numeric/ftir/compare", json={"before": result(before), "after": [result(after)]}).json()
        shift = r["changes"][0]["bands"][0]["position_cm_inv"]
        assert shift["within_sampling"] is True and abs(shift["change"]) == shift["sampling_step"] == step
    over, = ftir.compare(result(first), [result(two)])["changes"]
    assert over["bands"][0]["position_cm_inv"]["within_sampling"] is False


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path/"library"))
    return TestClient(api.app), api.get_store()


def test_save_reopen_history_and_figure(client):
    http, store = client
    sample = store.create_sample(store.create_project("FTIR"), "Synthetic")
    ds = example("Before.csv")
    did = nd.save_dataset(store, sample, request_id="ftir-0001", title="Before", kind="workbook", dataset=ds)["id"]
    specimen = http.post(f"/api/v2/samples/{sample}/specimens", json={"label": "Film"}).json()["id"]
    cfg = config({**B1, "peak": "1700", "name": "selected"}, B2, reference=2, normalize="height")
    r = http.post("/api/v2/numeric/ftir/analyze", json={"dataset": ds, "config": cfg})
    assert r.status_code == 200, r.text
    r = r.json()
    body = {"config": r["config"], "digest": r["digest"], "specimen_id": specimen}
    saved = http.post(f"/api/v2/numeric/datasets/{did}/thermal", json=body)
    assert saved.status_code == 201, saved.text
    saved = saved.json()
    again = http.get("/api/v2/numeric/thermal/revisions/"+saved["analysis_id"]).json()
    assert again == saved and again["config"] == cfg
    assert all(again[k] == r[k] for k in ("series", "metrics", "conditions", "construction", "digest", "dataset_sha256"))
    assert again["dataset_id"] == did and again["title"] == "Before"
    second = http.post(f"/api/v2/numeric/datasets/{did}/thermal", json=body).json()
    assert second["parent_id"] == saved["analysis_id"]
    assert http.post(f"/api/v2/numeric/datasets/{did}/thermal", json={**body, "digest": "0"*64}).status_code == 422
    items = http.get(f"/api/v2/numeric/samples/{sample}/thermal").json()
    assert [i["technique"] for i in items] == ["FTIR", "FTIR"] and items[0]["label"].startswith("FTIR · 2 bands · Before")
    profile = http.get(f"/api/v2/samples/{sample}/profile").json()
    assert profile["specimens"][0]["measurements"][0]["method"] == "spectrum"

    s, pin = saved["series"][0], {k: v for k, v in saved.items() if k not in ("series", "rows", "construction")}
    trace = {"x": s["x"], "y": s["y"], "rows": s["rows"], "role": "signal", "xUnit": "cm⁻¹", "yUnit": "1", "xQuantity": "Wavenumber",
             "yQuantity": "Normalized absorbance", "axis": "y1", "label": "Before", "visible": True, "inLegend": True, "color": "#126a77",
             "width": 1.5, "marker": "none", "size": 3, "dash": "solid", "offset": 0.5, "pin": {**pin, "series_index": 0}}
    axis = {"scale": "linear", "rangeMode": "auto", "min": "", "max": "", "tickSpacing": "", "title": "Wavenumber", "unit": "cm⁻¹"}
    design = {"name": "F", "columns": 1, "style": {}, "panels": [{"kind": "snapshot", "legend": True, "snapshot": {
        "kind": "FTIR", "axes": {"x": {**axis, "reverse": True}, "y1": {**axis, "title": "Normalized absorbance", "unit": "1"}},
        "traces": [trace]}}]}
    ok = http.post("/api/figure-compositions", json=design)
    assert ok.status_code == 201, ok.text
    # The offset is a drawing property. The frozen coordinates still equal the saved result.
    from vitrifit2.snapshot_panel import prepare_snapshot
    visible, _, _ = prepare_snapshot(design["panels"][0]["snapshot"], 0, 10**5)
    assert visible[0][2][0] == pytest.approx(s["y"][0] + .5) and trace["y"] == s["y"]
    moved = copy.deepcopy(design)
    moved["panels"][0]["snapshot"]["traces"][0]["y"][0] += .5
    assert http.post("/api/figure-compositions", json=moved).status_code == 422
    bad = copy.deepcopy(design)
    bad["panels"][0]["snapshot"]["traces"][0]["offset"] = "1e999"
    assert http.post("/api/figure-compositions/preview", json=bad).status_code == 422


def test_api_rejects_unknown_or_nonfinite_settings(client):
    http, _ = client
    ds = example("Before.csv")
    for cfg in (config(smooth=True), config({**B1, "anchors": ["1630"]}), config(method="ftir"), config(tolerance=1e-9),
                config({**B1, "anchors": ["1630", "nan"]}), config(tolerance="inf"), {**config(), "bands": []}):
        assert http.post("/api/v2/numeric/ftir/analyze", json={"dataset": ds, "config": cfg}).status_code == 422


@pytest.mark.parametrize("text,cells", [
    # Two decimal commas outnumber one semicolon in every row.
    ("cm-1;%T\n4000,5;98,1\n3999,5;98,2\n3998,5;101,3\n", ["4000,5", "98,1"]),
    ("Wavenumber  Absorbance\n4000.5 0.1\n3999.5   0.2\n 3998.5 0.3\n", ["4000.5", "0.1"]),
    ("a,b\n4000.5,0.1\n3999.5,0.2\n3998.5,0.3\n", ["4000.5", "0.1"]),
    ("a,b\n4000.5, 0.1\n3999.5, 0.2\n3998.5, 0.3\n", ["4000.5", " 0.1"]),
])
def test_text_import_finds_the_column_delimiter(text, cells):
    from vitrifit2.numeric_dataset import read_sheet
    grid = read_sheet("spectrum.txt", text.encode())["cells"]
    assert [len(r) for r in grid] == [2]*4 and grid[1] == cells


def test_instrument_export_reads_two_columns():
    from vitrifit2.numeric_dataset import read_sheet
    grid = read_sheet("x.csv", (EX/"Instrument-export.csv").read_bytes())["cells"]
    assert grid[10][:2] == ["1000,0000", "102,8016"]
