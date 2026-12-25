"""Holds, heating and cooling runs, and frequencies in VitriFit 3: the numbers of the 2.1 protocols, refusals, and old projects."""
import copy
import json

import pytest
from tests.test_v3_dma import RECIPE, analysis, by_browser, client, post, sample, sha, source

from vitrifit3.common import Source
from vitrifit3.methods.dma import samples
from vitrifit_dma import protocols as P
from vitrifit_dma import synthetic
from vitrifit_dma.workspace import Workspace

HOLD = {"signal": "storage", "start": 0.0, "duration": 3600.0, "reference_time": 0.0, "method": "linear_consecutive", "max_step": 200.0,
        "evaluation_times": [1000.0], "slope_interval": [0.0, 3600.0], "temperature_setpoint": 150.0, "drift_limit": 1.0}
OPTIONS = {"encoding": "utf-8", "delimiter": ",", "decimal": ".", "skip_lines": 1, "header_rows": 1}
MAPPING = {"time": 0, "temperature": 1, "storage": 2, "loss": 3, "tan_delta": 4}
UNITS = {"time": "s", "temperature": "°C", "storage": "MPa", "loss": "kPa"}


def hold(src, key="h1", name="Hold 1", recipe=HOLD, **more):
    import base64
    pick = {"source": sha(src), "first_row": 3, "last_row": base64.b64decode(src["base64"]).count(b"\n"), "time_column": 0, "time_unit": "s", "temperature_column": 1,
            "temperature_unit": "°C", "storage_column": 2, "storage_unit": "MPa", "loss_column": 3, "loss_unit": "kPa", "tan_column": 4}
    return {"id": key, "name": name, "material": "Material A", "pick": pick, "recipe": recipe, "confirmed": True, **more}


def holds(*pairs, **more):
    return {"holds": [h for _, h in pairs], "hold_results": {h["id"]: post("holds/analyze", {"source": s, "hold": h}).json() for s, h in pairs}, **more}


def dataset(text, name="d"):
    return P.import_dataset(text.encode(), filename="a.csv", dataset_id=name, label=name, mapping=MAPPING, units=UNITS, options=OPTIONS, modulus_kind="tensile")


def numbers(rows):
    return [(r["label"], r["value"], r["unit"], r["valid"]) for r in rows]


# ---------------------------------------------------------------- holds

@pytest.mark.parametrize("signal", ["storage", "loss", "tan_delta"])
def test_a_hold_has_the_numbers_of_21(signal):
    text, recipe = P.synthetic_hold_csv(drift_c_per_s=1e-4, missing_rows=(5,)), {**HOLD, "signal": signal}
    src = source("a.csv", text)
    new = post("holds/analyze", {"source": src, "hold": hold(src, recipe=recipe)}).json()
    old = P.analyze_hold(dataset(text), recipe)
    assert numbers(new["rows"]) == numbers(P.hold_summary_rows(old) + P.hold_temperature_rows(old))
    assert [r["retention_percent"] for r in new["result"]["series"]] == [r["retention_percent"] for r in old["series"]]


def test_a_hold_known_answer():
    src = source("a.csv", P.synthetic_hold_csv(e0_mpa=2000.0, k_per_s=2e-5))
    found = {r["label"]: r["value"] for r in post("holds/analyze", {"source": src, "hold": hold(src)}).json()["rows"]}
    assert found["retention at end of hold"] == pytest.approx(100 * (1 - 2e-5 * 3600), rel=1e-12)
    assert found["dE′/dt"] == pytest.approx(-2000e6 * 2e-5, rel=1e-9)


def test_nothing_is_chosen_and_the_missing_choice_is_named():
    src = source("a.csv", P.synthetic_hold_csv())
    r = post("holds/analyze", {"source": src, "hold": hold(src, recipe={})}).json()
    assert r["result"] is None and "Choose the signal" in r["reason"] and len(r["curve"]["time"]) > 10
    r = post("holds/analyze", {"source": src, "hold": hold(src, recipe={**HOLD, "method": ""})}).json()
    assert r["result"] is None and "lookup rule" in r["reason"]


def test_a_row_that_is_left_out_is_a_gap():
    src = source("a.csv", P.synthetic_hold_csv())
    near = {**HOLD, "evaluation_times": [15.0]}
    ok = post("holds/analyze", {"source": src, "hold": hold(src, recipe=near)}).json()
    cut = post("holds/analyze", {"source": src, "hold": hold(src, recipe=near, excluded_rows=[4])}).json()
    assert ok["result"]["evaluations"][0]["valid"] and not cut["result"]["evaluations"][0]["valid"]


def test_unusable_rows_of_a_hold_are_named():
    lines = P.synthetic_hold_csv().splitlines()
    lines[5] = lines[5].replace(lines[5].split(",")[2], "-1")
    lines[6] = lines[6].replace(lines[6].split(",")[2], "bad")
    src = source("a.csv", "\n".join(lines) + "\n")
    assert post("holds/unusable", {"source": src, "hold": hold(src)}).json()["found"] == [
        {"reason": "with a storage modulus at or below zero", "rows": [6]}, {"reason": "with text", "rows": [7]}]
    post("holds/analyze", {"source": src, "hold": hold(src)}, 422)
    post("holds/analyze", {"source": src, "hold": hold(src, excluded_rows=[6, 7])})


@pytest.mark.parametrize("tolerance", [None, 0.1, 1.0])
def test_means_of_holds_follow_the_rule_of_21(tolerance):
    texts = [P.synthetic_hold_csv(), P.synthetic_hold_csv(e0_mpa=2100.0, k_per_s=3e-5, t_c=150.4)]
    srcs = [source(f"{i}.csv", t) for i, t in enumerate(texts)]
    a = holds((srcs[0], hold(srcs[0])), (srcs[1], hold(srcs[1], "h2", "Hold 2")), hold_tolerance_c=tolerance)
    new = post("summary", {"analysis": a}).json()["hold_means"]
    old = P.batch_preview_hold({"h1": dataset(texts[0]), "h2": dataset(texts[1])}, HOLD, ["h1", "h2"], temperature_tolerance_c=tolerance)
    assert [(m["label"], m["mean"], m["sd"], m["n"], m["valid"]) for m in new] == [(m["label"], m["mean"], m["sd"], m["n"], m["valid"]) for m in old["summaries"]]
    assert all(m["valid"] is (tolerance == 1.0) for m in new)
    if tolerance != 1.0:
        assert "Hold 1" in new[0]["reason"] and "h1" not in new[0]["reason"]


# ---------------------------------------------------------------- runs

def cycled():
    """Heating, cooling and heating again in one file, with a transition that moves up after the first run."""
    rows, clock = ["Time (min),T,E',E'',tan"], 0.0
    for tm, down in ((100, False), (100, True), (108, False)):
        body = synthetic.to_csv(synthetic.ramp(tm=tm, peaks=((tm + 5.0, .9, 9.0),))).splitlines()[1:]
        for line in body[::-1] if down else body:
            clock += .1
            rows.append(",".join([f"{clock:.1f}", *line.split(",")[1:]]))
    return "\n".join(rows) + "\n"


CYCLED = cycled()
TRANSITIONS = [{"kind": "tan_delta_peak", "label": "Tα", "t_low": 85.0, "t_high": 130.0}, {"kind": "loss_peak", "label": "E″ peak", "t_low": 60.0, "t_high": 120.0},
               {"kind": "onset", "label": "onset", "glassy": [30.0, 60.0], "transition": [95.0, 105.0]}]


def with_runs(**more):
    src = source("a.csv", CYCLED)
    a = analysis((src, sample(src, recipe={})))
    found = post("compare", {"analysis": a}).json()["cycles"]["runs"]["s1"]
    a["cycles"] = {"runs": [{"sample": "s1", "segment": r["segment"], "first_row": r["first_row"], "last_row": r["last_row"], "reference": r["name"] == "H1"} for r in found],
                   "temperatures_c": [120.0], "method": "linear_consecutive", "max_step_c": 5.0, "transitions": TRANSITIONS, **more}
    return src, a, found


def test_runs_have_the_numbers_of_21():
    _, a, found = with_runs()
    assert [r["name"] for r in found] == ["H1", "C1", "H2"]
    new = post("compare", {"analysis": a}).json()["cycles"]
    ws = Workspace()
    ws.add_sample(CYCLED.encode(), filename="a.csv", label="A1", mapping={"time": 0, "temperature": 1, "storage": 2, "loss": 3}, units={"temperature": "°C", "modulus": "MPa", "time": "min"},
                  tan_delta_source="computed", options={**OPTIONS, "skip_lines": 0}, sample_id="s1")
    trace = ws.samples["s1"]["trace"]
    old = P.compare_cycles({"s1": trace}, {
        "reversal_threshold_c": 2.0, "references": {"heating": 0}, "common_temperatures_c": [120.0], "method": "linear_consecutive", "max_step_c": 5.0, "transitions": TRANSITIONS,
        "entries": [{"sample_id": "s1", "segment_index": g["segment_index"], "row_id_start": g["row_id_start"], "row_id_end": g["row_id_end"]} for g in P.cycle_segments(trace, 2.0)]})
    keys = ("quantity", "value", "unit", "difference", "valid", "cycle_label")
    assert [[r[k] for k in keys] for r in new["table"]] == [[r[k] for k in keys] for r in P.cycles_table(old)]
    shift = next(r for r in new["table"] if r["cycle_label"] == "H2" and r["quantity"] == "Tα")
    assert shift["difference"] == pytest.approx(8, abs=.05)
    assert all(r["difference"] is None for r in new["table"] if r["cycle_label"] == "C1")


def test_a_run_never_moves_to_other_rows():
    _, a, _ = with_runs()
    a["cycles"]["runs"][2]["first_row"] += 5
    rows = post("compare", {"analysis": a}).json()["cycles"]["result"]["rows"]
    assert [r["valid"] for r in rows] == [True, True, False] and "never moved" in rows[2]["reason"]


def test_an_open_choice_of_the_runs_is_named():
    _, a, _ = with_runs(method="")
    found = post("compare", {"analysis": a}).json()["cycles"]
    assert found["result"] is None and "lookup rule" in found["reason"]


# ---------------------------------------------------------------- frequencies

def swept(freqs=(.1, 1.0, 10.0, 30.0), points=None):
    text, _ = P.synthetic_multifrequency_csv(freqs)
    src = source("m.csv", text)
    pairs = []
    for i, f in enumerate(freqs, 1):
        s = sample(src, f"s{i}", f"A at {f:g}", recipe={"peaks": [{"label": "Tα", "t_low": 80.0, "t_high": 160.0}]},
                   pick={"first_row": 3, "storage_column": 4, "loss_column": 5, "frequency": f, "frequency_unit": "Hz", "frequency_column": 2})
        pairs.append((src, s))
    a = analysis(*pairs)
    a["frequency_fit"] = {"definition": "Tα", "points": points or [s["id"] for _, s in pairs]}
    return text, src, a


def test_frequencies_have_the_numbers_of_21():
    text, _, a = swept()
    found = post("compare", {"analysis": a}).json()["frequencies"]
    data = P.import_dataset(text.encode(), filename="m.csv", dataset_id="m", label="m", modulus_kind="tensile", options=OPTIONS,
                            mapping={"time": 0, "temperature": 1, "frequency": 2, "amplitude": 3, "storage": 4, "loss": 5},
                            units={"time": "min", "temperature": "°C", "frequency": "Hz", "amplitude": "%", "storage": "MPa", "loss": "MPa"})
    sources = P.frequency_sources(data)
    old = P.analyze_multifrequency(sources, {
        "reversal_threshold_c": 2.0, "segment_index": 0, "definitions": [{"kind": "tan_delta_peak", "label": "Tα", "t_low": 80.0, "t_high": 160.0}],
        "arrhenius": {"model": "arrhenius_ln_f_inverse_t", "definition": "Tα", "points": [k for k, *_ in sources]}}, modulus_kind="tensile")
    assert [p["value"] for p in found["points"]] == [r["metrics"]["Tα"]["value"] for r in old["rows"]]
    fit = found["fits"][0]["fit"]
    for key in ("value", "ea_ci95_j_mol", "ln_prefactor_hz", "r_squared", "fitted_ln_hz"):
        assert fit[key] == old["arrhenius"][key]
    # The peak is a measured row, and the rows are 1 °C apart, so 300 kJ/mol is met within the interval only.
    assert fit["ea_ci95_j_mol"][0] < 300e3 < fit["ea_ci95_j_mol"][1] and fit["ea_kj_mol"] == pytest.approx(300, rel=.02)


def test_the_researcher_chooses_the_points():
    _, _, a = swept()
    for points, reason in (([], "Select the eligible frequencies"), (["s1", "s2"], "at least three")):
        a["frequency_fit"]["points"] = points
        fit = post("compare", {"analysis": a}).json()["frequencies"]["fits"][0]["fit"]
        assert not fit["valid"] and reason in fit["reason"]
    a["frequency_fit"] = {"definition": "Tα", "points": ["s1", "s2", "s3"]}
    a["samples"][0]["included"] = False
    assert "excluded" in post("compare", {"analysis": a}).json()["frequencies"]["fits"][0]["fit"]["reason"]


# ---------------------------------------------------------------- file, tables, figures, old projects

def everything():
    src, a, _ = with_runs()
    one = source("h.csv", P.synthetic_hold_csv())
    _, many, f = swept()
    for s in f["samples"]:
        a["results"][s["id"] + "f"] = f["results"][s["id"]]
        a["samples"].append({**s, "id": s["id"] + "f"})
    a["frequency_fit"] = {"definition": "Tα", "points": [s["id"] + "f" for s in f["samples"]]}
    return {sha(s): s for s in (src, one, many)}, {**a, **holds((one, hold(one)))}


AXES = {"x": {"title": "x"}, "y": {"title": "y"}}
STYLE = {"width_mm": 84, "height_mm": 70, "font": "DejaVu Sans", "label_size": 8, "tick_size": 7, "legend_size": 6, "line_width": 1, "marker_size": 3,
         "modulus_axes": AXES, "tan_axes": AXES, "bar_axes": AXES, "run_axes": AXES, "frequency_axes": AXES, "hold_axes": AXES}
LOOK = {"color": "#0f5c63", "label": "A"}


def test_save_reopen_damage_tables_and_figures():
    sources, a = everything()
    doc = by_browser({"kind": "dma", "sources": sources, "analysis": a, "figure": {}})
    opened = client.post("/api/open", content=post("save", doc).content).json()["analysis"]
    names = {k: s["name"] for k, s in sources.items()}
    for table, word in (("holds", "retention at end of hold"), ("hold_means", "E′ reference"), ("cycles", "H2"), ("frequencies", "Arrhenius fit")):
        assert word in post(f"export/{table}", {"analysis": opened, "source_names": names}).text
    looks = {"samples": {}, "runs": {f"s1:{k}": LOOK for k in range(3)}, "materials": {"Material A": LOOK}, "holds": {"h1": LOOK}}
    for plot, note in (("runs", "Dashed lines: cooling"), ("frequencies", "Temperatures are those of Tα"), ("holds", "Measured temperature: mean 150")):
        r = post("figure/preview", {"analysis": opened, "figure": {**STYLE, **looks, "plot": plot}}).json()
        assert any(note in n for n in r["notes"]), r["notes"]
    bad = copy.deepcopy(doc)
    bad["analysis"]["hold_results"]["h1"]["rows"][0]["value"] = 1
    assert "does not match its data" in post("save", bad, 422).json()["detail"]


def test_an_old_project_brings_its_holds_and_runs():
    ws = Workspace()
    s = ws.add_sample(CYCLED.encode(), filename="a.csv", label="A1", mapping={"time": 0, "temperature": 1, "storage": 2, "loss": 3}, units={"temperature": "°C", "modulus": "MPa", "time": "min"},
                      tan_delta_source="computed", options={**OPTIONS, "skip_lines": 0})
    ws.set_recipe(s["sample_id"], copy.deepcopy(RECIPE))
    d = ws.protocols.add_dataset(P.synthetic_hold_csv().encode(), filename="h.csv", label="Hold", mapping=MAPPING, units=UNITS, options=OPTIONS, modulus_kind="tensile")
    ws.protocols.save(ws, "hold", {"dataset_id": d["dataset_id"], "recipe": HOLD}, "My hold")
    segments = P.cycle_segments(s["trace"], 2.0)
    spec = {"reversal_threshold_c": 2.0, "references": {"heating": 0}, "transitions": TRANSITIONS,
            "entries": [{"sample_id": s["sample_id"], "segment_index": g["segment_index"], "row_id_start": g["row_id_start"], "row_id_end": g["row_id_end"]} for g in segments]}
    ws.protocols.save(ws, "cycles", spec, "Runs")
    r = client.post("/api/dma/legacy", content=json.dumps(ws.to_project()).encode()).json()
    a = r["doc"]["analysis"]
    assert [h["name"] for h in a["holds"]] == ["Hold"] and a["hold_results"]["h1"]["result"] and len(a["cycles"]["runs"]) == 3
    assert not any("Not taken over" in n or "not taken over, because" in n for n in r["notes"]), r["notes"]
    post("save", r["doc"])


def test_a_mean_never_joins_two_frequencies():
    _, _, a = swept()
    a["samples"][1]["included"] = False
    means = post("summary", {"analysis": a}).json()["means"]
    assert [(m["material"], m["n"]) for m in means if m["label"] == "Tα"] == [("Material A, 0.1 Hz", 1), ("Material A, 10 Hz", 1), ("Material A, 30 Hz", 1)]


@pytest.mark.parametrize("timed", [True, False])
def test_a_file_from_before_these_methods_opens(timed):
    """Files of the first version of DMA in 3.0 lack the new settings. A result whose curve has all it needs stays current."""
    src = source("a.csv", synthetic.to_csv(synthetic.ramp()))
    s = sample(src)
    s["pick"].update(time_column=0 if timed else None, time_unit="min" if timed else "")
    a = analysis((src, s))
    record = a["results"]["s1"]
    items = copy.deepcopy(record["items"])
    del record["curve"]["time_s"]
    for key in ("frequency", "frequency_unit", "frequency_column"):
        del record["request"]["pick"][key]
    record["result_digest"] = samples._signature(record)
    opened = client.post("/api/open", content=post("save", by_browser({"kind": "dma", "sources": {sha(src): src}, "analysis": a, "figure": {}})).content).json()["analysis"]
    assert opened["holds"] == [] and opened["cycles"]["runs"] == [] and opened["samples"][0]["pick"]["frequency"] is None
    if timed:
        assert opened["results"] == {}
        return
    assert opened["results"]["s1"]["items"] == items
    assert samples.Dma(**opened).current().keys() == {"s1"} and not samples.check(samples.Dma(**opened), {sha(src): Source(**src)})


def test_a_frequency_that_is_rounded_differently_is_one_frequency():
    lines = protocols_text().splitlines()
    src = source("a.csv", "\n".join(line.replace(",1.0,", ",1.0000001,", 1) if i % 2 else line for i, line in enumerate(lines)) + "\n")
    s = sample(src)
    s["pick"].update(first_row=3, last_row=len(lines), temperature_column=1, storage_column=4, loss_column=5, tan_column=6, frequency=1.0, frequency_unit="Hz", frequency_column=2)
    s["recipe"] = {}
    assert len(post("analyze", {"source": src, "sample": s}).json()["curve"]["rows"]) == (len(lines) - 2) // 3


def protocols_text():
    return P.synthetic_multifrequency_csv()[0]
