"""DMA in VitriFit 3: the numbers of the 2.1 studio, known answers, a file that reopens as it was, and refusals."""
import base64
import copy
import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from vitrifit3.api import app
from vitrifit_dma import engine, synthetic
from vitrifit_dma.workspace import Workspace

client = TestClient(app)
RECIPE = {"peaks": [{"label": "Tα", "t_low": 90.0, "t_high": 120.0}], "glassy_modulus": {"mode": "window", "t_low": 25.0, "t_high": 40.0},
          "rubbery_modulus": {"mode": "point", "temperature_c": 160.0}, "density_g_cm3": 1.1}


def post(path, body, status=200, kind="dma/"):
    r = client.post(f"/api/{'' if path in ('read', 'save', 'open') else kind}{path}", json=body)
    assert r.status_code == status, r.text
    return r


def source(name, text):
    data = text if isinstance(text, bytes) else text.encode()
    return {"name": name, "base64": base64.b64encode(data).decode()}


def sha(src):
    return hashlib.sha256(base64.b64decode(src["base64"])).hexdigest()


def sample(src, key="s1", name="A1", rows=None, recipe=RECIPE, **more):
    pick = {"source": sha(src), "first_row": 2, "last_row": rows or base64.b64decode(src["base64"]).count(b"\n"), "temperature_column": 1,
            "temperature_unit": "°C", "storage_column": 2, "storage_unit": "MPa", "loss_column": 3, "loss_unit": "MPa", "time_column": 0,
            "time_unit": "min", **more.pop("pick", {})}
    return {"id": key, "name": name, "material": "Material A", "pick": pick, "recipe": recipe, "confirmed": True, **more}


def analysis(*pairs):
    found = {s["id"]: post("analyze", {"source": src, "sample": s}).json() for src, s in pairs}
    return {"samples": [s for _, s in pairs], "results": found}


def by_browser(value):
    if isinstance(value, dict):
        return {k: by_browser(v) for k, v in value.items()}
    if isinstance(value, list):
        return [by_browser(v) for v in value]
    return int(value) if isinstance(value, float) and value.is_integer() else value


def studio(*texts, recipe=RECIPE):
    """The same data in the 2.1 studio."""
    ws = Workspace()
    for i, text in enumerate(texts, 1):
        s = ws.add_sample(text.encode(), filename=f"a{i}.csv", label=f"A{i}", mapping={"time": 0, "temperature": 1, "storage": 2, "loss": 3},
                          units={"temperature": "°C", "modulus": "MPa", "time": "min"}, tan_delta_source="computed",
                          options={"encoding": "utf-8", "delimiter": ",", "decimal": ".", "skip_lines": 0, "header_rows": 1})
        ws.set_recipe(s["sample_id"], copy.deepcopy(recipe))
    return ws


def values(items):
    return {i["label"]: (i.get("value"), i["unit"], i["valid"], i["reason"]) for i in items}


RAMP = synthetic.to_csv(synthetic.ramp(noise=.002, seed=1))
OTHER = synthetic.to_csv(synthetic.ramp(peaks=((108.0, .9, 9.0),), er=9.0))


def test_same_numbers_as_21():
    new, old = analysis((source("a.csv", RAMP), sample(source("a.csv", RAMP))))["results"]["s1"], next(iter(studio(RAMP).samples.values()))
    assert len(new["items"]) >= 4 and values(new["items"]) == values(old["analysis"]["items"])
    for key in ("temperature_c", "storage_pa", "loss_pa", "tan_delta"):
        assert new["curve"][key] == old["trace"][key]
    assert new["curve"]["rows"][:2] == [2, 3]


def test_known_answers():
    src = source("a.csv", synthetic.to_csv(synthetic.ramp()))
    found = {i["quantity"]: i["value"] for i in analysis((src, sample(src)))["results"]["s1"]["items"]}
    assert found["tan_delta_peak_temperature"] == pytest.approx(105, abs=.01)
    # ν = E′ / 3RT at 160 °C, with E′ = 8 MPa + (2500 − 8) / (1 + exp(65 / 6))
    modulus = (8 + 2492 / (1 + 2.718281828459045 ** (65 / 6))) * 1e6
    assert found["crosslink_density"] == pytest.approx(modulus / (3 * 8.314462618 * 433.15), rel=1e-9)


def test_moduli_in_two_units_and_row_order_of_the_file():
    lines = RAMP.splitlines()
    other = "\n".join([lines[0], *(",".join([c[0], c[1], c[2], repr(float(c[3]) * 1e6), c[4]]) for c in (x.split(",") for x in lines[1:]))]) + "\n"
    a, b = source("a.csv", RAMP), source("b.csv", other)
    one, two = analysis((a, sample(a)))["results"]["s1"], analysis((b, sample(b, pick={"loss_unit": "Pa"})))["results"]["s1"]
    assert two["curve"]["loss_pa"] == pytest.approx(one["curve"]["loss_pa"], rel=1e-14)


def test_rows_the_engine_refuses_are_named_and_only_left_out_by_choice():
    lines = RAMP.splitlines()
    cells = lines[300].split(",")
    lines[300] = ",".join([*cells[:3], "-0.5", cells[4]])
    lines[310] = ",".join([*lines[310].split(",")[:2], "", "", ""])
    src = source("a.csv", "\n".join(lines) + "\n")
    s = sample(src)
    assert post("unusable", {"source": src, "sample": s}).json()["found"] == [
        {"reason": "without a number", "rows": [311]}, {"reason": "with E″ below zero", "rows": [301]}]
    post("analyze", {"source": src, "sample": s}, 422)
    s["excluded_rows"] = [301, 311]
    found = post("analyze", {"source": src, "sample": s}).json()
    assert not {301, 311} & set(found["curve"]["rows"]) and len(found["curve"]["rows"]) == len(lines) - 3
    assert post("unusable", {"source": src, "sample": s}).json()["found"] == []


def test_save_reopen_and_damage():
    src = source("a.csv", RAMP)
    doc = by_browser({"kind": "dma", "sources": {sha(src): src}, "analysis": analysis((src, sample(src))), "figure": {}})
    saved = post("save", doc).content
    opened = client.post("/api/open", content=saved).json()
    assert opened["analysis"]["results"] == doc["analysis"]["results"]
    # still the current result after reopening, so it enters the tables
    text = post("export/results", {"analysis": opened["analysis"], "source_names": {sha(src): "a.csv"}}).text
    assert "Material A,A1,Tα" in text
    for change in (lambda r: r["items"][0].update(value=99), lambda r: r["curve"]["storage_pa"].__setitem__(3, 1.0)):
        bad = copy.deepcopy(doc)
        change(bad["analysis"]["results"]["s1"])
        assert "does not match its data" in post("save", bad, 422).json()["detail"]
    lost = {**doc, "analysis": {**doc["analysis"], "samples": []}}
    assert "without its sample" in post("save", lost, 422).json()["detail"]


def test_a_changed_setting_makes_the_result_stale():
    src = source("a.csv", RAMP)
    a = analysis((src, sample(src)))
    a["samples"][0]["recipe"] = {**RECIPE, "density_g_cm3": 1.2}
    assert "no current result" in post("export/results", {"analysis": a}, 422).json()["detail"].lower()


def test_mean_and_sd_per_material():
    one, two = source("a.csv", RAMP), source("b.csv", OTHER)
    a = analysis((one, sample(one)), (two, sample(two, "s2", "A2")))
    found = {m["label"]: m for m in post("summary", {"analysis": a}).json()["means"]}["Tα"]
    x, y = (values(a["results"][k]["items"])["Tα"][0] for k in ("s1", "s2"))
    assert found["n"] == 2 and found["mean"] == pytest.approx((x + y) / 2) and found["sd"] == pytest.approx(abs(x - y) / 2 ** .5)
    a["samples"][1]["included"] = False
    assert {m["label"]: m["n"] for m in post("summary", {"analysis": a}).json()["means"]}["Tα"] == 1


def test_unconfirmed_and_impossible_settings_are_refused():
    src = source("a.csv", RAMP)
    for change, says in (({"confirmed": False}, "Confirm the columns"), ({"pick": {"storage_unit": ""}}, "unit"), ({"pick": {"loss_column": 2}}, "own column"),
                         ({"excluded_rows": [9999]}, "outside this measurement"), ({"recipe": {"glassy_modulus": {"mode": "point"}}}, "Enter the temperatures")):
        assert says in post("analyze", {"source": src, "sample": sample(src, **change)}, 422).json()["detail"], change


AXES = {"x": {"title": "Temperature"}, "y": {"title": "E′"}}
FIGURE = {"width_mm": 170, "height_mm": 80, "font": "DejaVu Sans", "label_size": 8, "tick_size": 7, "legend_size": 7, "line_width": 1.2, "marker_size": 5,
          "modulus_axes": AXES, "tan_axes": AXES, "bar_axes": AXES, "bar": "Tα", "samples": {k: {"color": "#0f5c63", "label": k} for k in ("s1", "s2")}}


@pytest.mark.parametrize("plot", ["panels", "combined", "storage", "tan", "bars"])
def test_figures(plot):
    one, two = source("a.csv", RAMP), source("b.csv", OTHER)
    a = analysis((one, sample(one)), (two, sample(two, "s2", "A2")))
    r = post("figure", {"analysis": a, "figure": {**FIGURE, "plot": plot, "show_loss": True}, "format": "svg"})
    assert r.content.lstrip().startswith(b"<?xml")
    notes = post("figure/preview", {"analysis": a, "figure": {**FIGURE, "plot": plot}}).json()["notes"]
    assert any("n = 2" in n for n in notes) == (plot == "bars")


def test_a_21_project_opens_with_the_same_numbers():
    ws = studio(RAMP, OTHER)
    ws.set_groups(True, [{"name": "Material A", "members": list(ws.order)}])
    found = client.post("/api/dma/legacy", content=json.dumps(ws.to_project()).encode()).json()
    a = found["doc"]["analysis"]
    assert [(s["name"], s["material"], s["confirmed"]) for s in a["samples"]] == [("A1", "Material A", True), ("A2", "Material A", True)]
    for s, sid in zip(a["samples"], ws.order):
        assert values(a["results"][s["id"]]["items"]) == values(ws.samples[sid]["analysis"]["items"])
    assert post("save", by_browser(found["doc"])).status_code == 200


def test_other_files_are_not_a_21_project():
    for data in (b"", b"{}", b"abc", b'{"schema": "something else"}'):
        assert client.post("/api/dma/legacy", content=data).status_code == 422, data
    empty = json.dumps(Workspace().to_project()).encode()
    assert client.post("/api/dma/legacy", content=empty).json()["doc"] is None


def test_info_states_the_definitions():
    info = client.get("/api/info").json()["methods"]["dma"]
    assert info["samples"] == 60 and set(info["definitions"]) == set(engine.DEFINITIONS)
