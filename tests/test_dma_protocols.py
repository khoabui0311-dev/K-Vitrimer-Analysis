"""DMA Studio protocol workflows (CP1–CP4): closed-form synthetic expectations, no measured data."""
import base64
import hashlib
import json
import math
import re
import threading
import urllib.error
import urllib.request

import numpy as np
import pytest

from vitrifit_dma import engine, protocols as P, synthetic
from vitrifit_dma.protocol_workspace import ProtocolSet
from vitrifit_dma.server import make_server
from vitrifit_dma.workspace import Workspace

R = 8.314462618
TEXT = {"encoding": "utf-8", "delimiter": ",", "decimal": ".", "skip_lines": 0, "header_rows": 1}


def table(header, rows):
    lines = [",".join(header)] + [",".join("" if v is None else repr(float(v)) for v in r) for r in rows]
    return ("\n".join(lines) + "\n").encode("utf-8")


def ramp_csv(segments):
    """segments: list of (temperatures, tm, ta): E′ sigmoid centred at tm, tan δ Gaussian at ta (MPa)."""
    rows, t_min = [], 0.0
    for temps, tm, ta in segments:
        for tc in temps:
            e1 = 8 + (2500 - 8) / (1 + math.exp((tc - tm) / 6))
            tan = 0.015 + 0.9 * math.exp(-((tc - ta) / 9) ** 2)
            rows.append((t_min, tc, e1, tan * e1, tan))
            t_min += 0.5
    return table(["Time (min)", "Temperature (°C)", "Storage modulus E' (MPa)", "Loss modulus E'' (MPa)",
                  "Tan delta"], rows)


def add_ramp(ws, label, raw):
    return ws.add_sample(raw, filename=f"{label}.csv", label=label,
                         mapping={"time": 0, "temperature": 1, "storage": 2, "loss": 3, "tan_delta": 4},
                         units={"temperature": "°C", "modulus": "MPa", "time": "min"}, options=TEXT)


# ================================================================== CP1 isothermal hold

HOLD_HEADER = ["Time (min)", "Temperature (°C)", "Storage modulus E' (MPa)", "Loss modulus E'' (kPa)"]
HOLD_MAP = {"time": 0, "temperature": 1, "storage": 2, "loss": 3}
HOLD_UNITS = {"time": "min", "temperature": "°C", "storage": "MPa", "loss": "kPa"}


def hold_rows(times_min, *, e0=1500.0, k_per_min=2e-3, t0=160.0, drift=0.0, missing=()):
    rows = []
    for i, t in enumerate(times_min):
        e = e0 * (1 - k_per_min * t)
        rows.append((t, t0 + drift * t, None if i in missing else e, e * 1000 * 0.04))
    return rows


def hold_set(rows, **kw):
    ps = ProtocolSet()
    raw = table(HOLD_HEADER, rows)
    d = ps.add_dataset(raw, filename="hold.csv", label="Hold", mapping=HOLD_MAP, units=HOLD_UNITS, options=TEXT,
                       modulus_kind=kw.get("kind", "tensile"))
    return ps, d, raw


def test_hold_known_answers_nonuniform_independent_units_and_source_hash():
    times = [0, 1, 2.5, 5, 9, 14, 20, 30, 45, 60]
    ps, d, raw = hold_set(hold_rows(times))
    data = d["data"]
    assert data["declared_units"] == {"time": "min", "temperature": "°C", "storage": "MPa", "loss": "kPa"}
    assert data["source"]["original_sha256"] == hashlib.sha256(raw).hexdigest()
    assert data["row_ids"][0] == "line-2" and data["symbols"]["storage"] == "E′"
    res = P.analyze_hold(data, {"signal": "storage", "start": 0, "duration": 60, "reference_time": 0,
                                "method": "linear_consecutive", "max_step": 15, "evaluation_times": [12, 52.5],
                                "slope_interval": [5, 60]})
    e = lambda t: 1500e6 * (1 - 2e-3 * t)
    assert res["reference"]["value"] == pytest.approx(e(0))
    ev12, ev52 = res["evaluations"]
    assert ev12["value"] == pytest.approx(e(12)) and ev12["source_rows"] == ["line-6", "line-7"]
    assert ev52["retention_percent"] == pytest.approx(100 * (1 - 2e-3 * 52.5))
    assert res["end_of_hold"]["relative_change"] == pytest.approx(-0.12)
    assert res["slope"]["value"] == pytest.approx(-1500e6 * 2e-3 / 60) and res["slope"]["unit"] == "Pa/s"
    assert res["slope"]["percent_of_reference_per_h"] == pytest.approx(-100 * 2e-3 * 60)
    assert res["series"][4]["loss"] == pytest.approx(e(9) * 0.04)        # kPa column converted on its own unit
    assert res["data_sha256"] == data["data_sha256"] and res["original_sha256"] == hashlib.sha256(raw).hexdigest()
    rows = P.hold_summary_rows(res)
    assert {r["quantity"] for r in rows} >= {"reference_value", "retention_percent", "observed_slope"}
    assert res["warnings"] == ["No temperature column mapped: thermal drift during the hold was not checked"] or \
        res["temperature_drift"]["valid"]


def test_hold_missing_gap_duplicate_drift_and_explicit_choices():
    times = [0, 1, 1, 2, 3, 10, 11, 12]
    ps, d, _ = hold_set(hold_rows(times, drift=0.05, missing=(3,)))
    data = d["data"]
    assert data["missing"] == {"storage": ["line-5"]}
    res = P.analyze_hold(data, {"signal": "storage", "start": 0, "duration": 12, "reference_time": 0,
                                "method": "linear_consecutive", "max_step": 2, "evaluation_times": [2.5, 6, 1],
                                "temperature_setpoint": 160, "drift_limit": 0.5})
    ev25, ev6, ev1 = res["evaluations"]
    assert not ev25["valid"] and "missing value" in ev25["reason"]
    assert not ev6["valid"] and "largest step" in ev6["reason"]
    assert not ev1["valid"] and "share x" in ev1["reason"]
    assert [r["row_id"] for r in res["series"]] == data["row_ids"]
    assert res["temperature_drift"]["max_abs_deviation_c"] == pytest.approx(0.6)
    assert any("Thermal drift" in w for w in res["warnings"])
    assert res["diagnostics"]["repeated_times"] == [["line-3", "line-4"]]
    for missing in ("signal", "start", "duration", "reference_time", "method"):
        recipe = {"signal": "storage", "start": 0, "duration": 12, "reference_time": 0, "method": "exact_row"}
        recipe.pop(missing)
        with pytest.raises(P.ProtocolError, match="Choose"):
            P.analyze_hold(data, recipe)
    with pytest.raises(P.ProtocolError, match="Unknown hold settings"):
        P.analyze_hold(data, {"signal": "storage", "start": 0, "duration": 12, "reference_time": 0,
                              "method": "exact_row", "extrapolate": True})


def test_hold_import_refuses_conflicting_or_missing_units_and_labels_shear():
    rows = hold_rows([0, 1, 2, 3])
    ps = ProtocolSet()
    with pytest.raises(ValueError, match="declares MPa"):
        ps.add_dataset(table(HOLD_HEADER, rows), filename="h.csv", label="h", mapping=HOLD_MAP,
                       units={**HOLD_UNITS, "storage": "kPa"}, options=TEXT, modulus_kind="tensile")
    with pytest.raises(P.ProtocolError, match="Declare the unit"):
        ps.add_dataset(table(HOLD_HEADER, rows), filename="h.csv", label="h", mapping=HOLD_MAP,
                       units={"time": "min", "storage": "MPa", "loss": "kPa"}, options=TEXT, modulus_kind="tensile")
    with pytest.raises(P.ProtocolError, match="Declare the modulus"):
        ps.add_dataset(table(HOLD_HEADER, rows), filename="h.csv", label="h", mapping=HOLD_MAP, units=HOLD_UNITS,
                       options=TEXT, modulus_kind=None)
    _, d, _ = hold_set(rows, kind="shear")
    res = P.analyze_hold(d["data"], {"signal": "storage", "start": 0, "duration": 3, "reference_time": 0,
                                     "method": "exact_row"})
    assert res["signal_symbol"] == "G′" and res["modulus_kind"] == "shear"


# ================================================================== CP2 cycles

GRID_UP = [float(v) for v in range(30, 181)]                       # 1 °C steps
GRID_DOWN = [180.0 - v for v in np.cumsum([0] + [1.5, 0.5, 2.0, 1.0] * 37)][:-1]   # irregular, descending


def cycles_ws(shift=5.0, gap=False):
    down = [t for t in GRID_DOWN if t >= 30]
    if gap:
        down = [t for t in down if not 55 < t < 65]
    ws = Workspace()
    add_ramp(ws, "Cyc", ramp_csv([(GRID_UP, 95, 105), (down, 90, 100), (GRID_UP[1:], 95 + shift, 105 + shift)]))
    return ws


def _rows(trace, thr, i):
    seg = P.cycle_segments(trace, thr)[i]
    return {"row_id_start": seg["row_id_start"], "row_id_end": seg["row_id_end"]}


def cycle_spec(gap=False, **kw):
    """Entries carry the rows confirmed when the cycles were proposed at a 2 °C threshold."""
    tr = cycles_ws(gap=gap).samples["Cyc"]["trace"]
    spec = {"reversal_threshold_c": 2, "entries": [{"sample_id": "Cyc", "segment_index": i, "role": r,
                                                    **_rows(tr, 2, i)}
                                                   for i, r in ((0, "before hold"), (1, ""), (2, "after hold"))],
            "references": {"heating": 0}, "common_temperatures_c": [60.0, 60.25], "method": "linear_consecutive",
            "max_step_c": 2.5, "transitions": [{"kind": "tan_delta_peak", "label": "Tα", "t_low": 80, "t_high": 135}]}
    spec.update(kw)
    return spec


def e_storage(tc, tm):
    return 1e6 * (8 + (2500 - 8) / (1 + math.exp((tc - tm) / 6)))


def test_cycles_labels_descending_irregular_and_common_temperature_known_answers():
    ws = cycles_ws()
    segs = P.cycle_segments(ws.samples["Cyc"]["trace"], 2)
    assert [(s["cycle_label"], s["direction"]) for s in segs] == [("H1", "heating"), ("C1", "cooling"),
                                                                 ("H2", "heating")]
    assert segs[1]["largest_step_c"] == pytest.approx(2.0)
    res = P.compare_cycles({"Cyc": ws.samples["Cyc"]["trace"]}, cycle_spec())
    h1, c1, h2 = res["rows"]
    assert h1["metrics"]["storage@60"]["value"] == pytest.approx(e_storage(60, 95))          # measured row
    chord = e_storage(60, 95) + 0.25 * (e_storage(61, 95) - e_storage(60, 95))
    assert h1["metrics"]["storage@60.25"]["value"] == pytest.approx(chord)                 # chord, not curve
    assert h1["metrics"]["Tα"]["value"] == 105 and h2["metrics"]["Tα"]["value"] == 110
    assert c1["metrics"]["Tα"]["value"] == pytest.approx(100, abs=1.0)
    assert h2["differences"]["Tα"]["value"] == 5
    assert h2["differences"]["storage@60"]["value"] == pytest.approx(e_storage(60, 100) - e_storage(60, 95))
    assert c1["differences"] == {} and c1["reference_entry"] is None
    assert any("No cooling reference" in w for w in res["warnings"])
    table_rows = P.cycles_table(res)
    assert {"original_sha256", "data_sha256", "row_id_start", "cycle_label", "definition_id"} <= set(table_rows[0])


def test_cycles_never_mix_directions_and_never_bridge_gaps():
    ws = cycles_ws(gap=True)
    tr = {"Cyc": ws.samples["Cyc"]["trace"]}
    with pytest.raises(P.ProtocolError, match="never compared"):
        P.compare_cycles(tr, cycle_spec(True, references={"heating": 1}))
    res = P.compare_cycles(tr, cycle_spec(True, references={"heating": 0, "cooling": 1}))
    c1 = res["rows"][1]
    assert not c1["metrics"]["storage@60"]["valid"] and "largest step" in c1["metrics"]["storage@60"]["reason"]
    out = P.compare_cycles(tr, cycle_spec(True, common_temperatures_c=[20.0]))
    assert "no extrapolation" in out["rows"][0]["metrics"]["storage@20"]["reason"]
    with pytest.raises(P.ProtocolError, match="largest temperature step"):
        P.compare_cycles(tr, cycle_spec(True, max_step_c=None))
    bad = P.compare_cycles(tr, cycle_spec(True, entries=[{"sample_id": "Cyc", "segment_index": 7}], references={}))
    assert not bad["rows"][0]["valid"] and "does not exist" in bad["rows"][0]["reason"]


def small_reversal_ws():
    """Heat 30→42 °C, reverse to 40 °C, heat to 180 °C, cool to 30 °C, heat to 180 °C (1 °C steps)."""
    up1 = [float(t) for t in range(30, 43)]
    back = [41.0, 40.0]
    up2 = [float(t) for t in range(41, 181)]
    down = [float(t) for t in range(179, 29, -1)]
    up3 = [float(t) for t in range(31, 181)]
    ws = Workspace()
    add_ramp(ws, "Rev", ramp_csv([(up1, 95, 105), (back, 95, 105), (up2, 95, 105), (down, 90, 100),
                                  (up3, 100, 110)]))
    return ws


def test_cycle_selection_is_bound_to_its_proposed_rows():
    """Regression (review F2): a new threshold must not silently turn the selected H2 into another segment."""
    ws = small_reversal_ws()
    tr = ws.samples["Rev"]["trace"]
    fine, coarse = P.cycle_segments(tr, 1.5), P.cycle_segments(tr, 5)
    assert [s["cycle_label"] for s in fine][:3] == ["H1", "C1", "H2"] and fine[2]["temperature_min_c"] < 42
    assert coarse[2]["cycle_label"] == "H2" and coarse[2]["row_id_start"] != fine[2]["row_id_start"]
    chosen = {"sample_id": "Rev", "segment_index": 2, "role": "before hold", **_rows(tr, 1.5, 2)}
    spec = {"reversal_threshold_c": 1.5, "entries": [chosen], "references": {},
            "transitions": [{"kind": "tan_delta_peak", "label": "Tα", "t_low": 80, "t_high": 135}]}
    ok = P.compare_cycles({"Rev": tr}, spec)["rows"][0]
    assert ok["valid"] and (ok["segment"]["row_id_start"], ok["segment"]["row_id_end"]) == (
        fine[2]["row_id_start"], fine[2]["row_id_end"])
    moved = P.compare_cycles({"Rev": tr}, {**spec, "reversal_threshold_c": 5})["rows"][0]
    assert not moved["valid"] and "metrics" not in moved
    assert fine[2]["row_id_start"] in moved["reason"] and coarse[2]["row_id_start"] in moved["reason"]
    assert "propose" in moved["reason"].lower()
    with pytest.raises(P.ProtocolError, match="rows"):
        P.compare_cycles({"Rev": tr}, {**spec, "entries": [{"sample_id": "Rev", "segment_index": 2}]})
    table = P.cycles_table(P.compare_cycles({"Rev": tr}, spec))
    assert {(r["row_id_start"], r["row_id_end"]) for r in table} == {(fine[2]["row_id_start"], fine[2]["row_id_end"])}



def test_cycle_record_without_rows_is_withheld_and_reselected_in_place():
    """Regression (review R1): a cycle analysis saved before row binding (#59 up to 035ebed) must not read as current
    or exportable; it is re-selected in place by the researcher, and no rows are ever filled in for it."""
    from vitrifit_dma.protocol_workspace import route
    ws = cycles_ws()
    spec = cycle_spec()
    ws.protocols.save(ws, "cycles", spec, "Cycles A")
    ws.protocols.save(ws, "cycles", spec, "Cycles B")
    proj = json.loads(json.dumps(ws.to_project()))
    for e in proj["protocols"]["analyses"][0]["spec"]["entries"]:       # as written before row binding
        del e["row_id_start"], e["row_id_end"]
    old = Workspace()
    old.load_project(proj)
    ps = old.protocols
    st = {a["id"]: a for a in ps.state(old)["analyses"]}
    assert st["P1"]["stale_reason"] is None and "Confirm the rows of cycle 1" in st["P1"]["withheld_reason"]
    assert st["P2"]["stale_reason"] is None and st["P2"]["withheld_reason"] is None
    with pytest.raises(P.ProtocolError, match="Confirm the rows"):
        ps.export(old, "P1", "csv")
    with pytest.raises(P.ProtocolError, match="Confirm the rows"):
        route(old, "POST", ["analysis", "P1", "confirm"], {})
    assert all("row_id_start" not in e for e in ps.get("P1")["spec"]["entries"])   # nothing guessed
    with pytest.raises(P.ProtocolError, match="cannot be replaced by a hold"):
        ps.save(old, "hold", spec, "x", "P1")
    with pytest.raises(P.ProtocolError, match="Unknown protocol analysis"):
        ps.save(old, "cycles", spec, "x", "P9")
    with pytest.raises(P.ProtocolError, match="Confirm the rows"):         # re-saving the old spec is refused
        ps.save(old, "cycles", ps.get("P1")["spec"], "Cycles A", "P1")
    out = route(old, "POST", ["analysis"], {"kind": "cycles", "spec": spec, "name": "Cycles A", "analysis_id": "P1"})
    assert out[1]["analysis"]["id"] == "P1" and ps.analysis_order == ["P1", "P2"]
    st = {a["id"]: a for a in out[1]["state"]["analyses"]}
    assert st["P1"]["withheld_reason"] is None and st["P1"]["stale_reason"] is None
    assert ps.view(old, "P1")["result"] == ps.view(old, "P2")["result"]
    assert ps.export(old, "P1", "csv")[0]


# ================================================================== CP3 multifrequency

TP = {0.1: 96.0, 1.0: 104.0, 10.0: 113.0}          # observed peak temperatures on the 1 °C grid


def multi_csv(missing_at=None, amp=None):
    rows = []
    for i, tc in enumerate(GRID_UP):
        for f, tp in TP.items():
            e1 = 8 + 2492 / (1 + math.exp((tc - tp + 10) / 6))
            tan = 0.015 + 0.9 * math.exp(-((tc - tp) / 9) ** 2)
            a = (amp or {}).get(f, 0.05)
            row = [i * 0.33, tc, f, a, e1, tan * e1, tan]
            if missing_at and missing_at == (f, tc):
                row[4] = None
            rows.append(row)
    return table(["Time (min)", "Temperature (°C)", "Frequency (Hz)", "Strain (%)", "Storage modulus E' (MPa)",
                  "Loss modulus E'' (MPa)", "Tan delta"], rows)


MULTI_MAP = {"time": 0, "temperature": 1, "frequency": 2, "amplitude": 3, "storage": 4, "loss": 5, "tan_delta": 6}
MULTI_UNITS = {"time": "min", "temperature": "°C", "frequency": "Hz", "amplitude": "%", "storage": "MPa",
               "loss": "MPa"}


def multi_spec(**kw):
    spec = {"reversal_threshold_c": 2, "segment_index": 0,
            "definitions": [{"kind": "tan_delta_peak", "label": "Tα", "t_low": 70, "t_high": 150},
                            {"kind": "loss_peak", "label": "E″ peak", "t_low": 60, "t_high": 150}]}
    spec.update(kw)
    return spec


def closed_form_ea(points):
    x = np.array([1 / (t + 273.15) for _, t in points])
    y = np.array([math.log(f) for f, _ in points])
    slope = ((x - x.mean()) * (y - y.mean())).sum() / ((x - x.mean()) ** 2).sum()
    return -R * slope


def test_multifrequency_groups_definitions_and_explicit_arrhenius():
    ps = ProtocolSet()
    d = ps.add_dataset(multi_csv(), filename="m.csv", label="M", mapping=MULTI_MAP, units=MULTI_UNITS, options=TEXT,
                       modulus_kind="tensile")["data"]
    groups = P.frequency_groups(d)
    assert [(g["frequency"], g["n_rows"], g["interleaved"]) for g in groups] == [(0.1, 151, True), (1.0, 151, True),
                                                                                 (10.0, 151, True)]
    res = P.analyze_multifrequency(P.frequency_sources(d), multi_spec(), modulus_kind="tensile")
    assert [r["metrics"]["Tα"]["value"] for r in res["rows"]] == [96, 104, 113]
    assert res["arrhenius"] is None                                   # nothing fitted unless chosen
    keys = [g["key"] for g in groups]
    deferred = P.analyze_multifrequency(P.frequency_sources(d), multi_spec(arrhenius={"definition": "Tα",
                                                                                      "points": keys}), modulus_kind="tensile")
    assert deferred["arrhenius"]["deferred"] and "model" in deferred["arrhenius"]["reason"]
    fit = P.analyze_multifrequency(P.frequency_sources(d), multi_spec(arrhenius={
        "model": "arrhenius_ln_f_inverse_t", "definition": "Tα", "points": keys}), modulus_kind="tensile")["arrhenius"]
    assert fit["valid"] and fit["value"] == pytest.approx(closed_form_ea(list(TP.items())), rel=1e-10)
    assert len(fit["residual_ln_hz"]) == 3 and fit["ea_ci95_j_mol"][0] < fit["value"] < fit["ea_ci95_j_mol"][1]
    assert "both parameters free" in fit["model_text"]
    excl = P.analyze_multifrequency(P.frequency_sources(d), multi_spec(excluded=[keys[0]], arrhenius={
        "model": "arrhenius_ln_f_inverse_t", "definition": "Tα", "points": keys}), modulus_kind="tensile")["arrhenius"]
    assert excl["deferred"] and "excluded by the researcher" in excl["reason"]
    two = P.analyze_multifrequency(P.frequency_sources(d), multi_spec(excluded=[keys[0]], arrhenius={
        "model": "arrhenius_ln_f_inverse_t", "definition": "Tα", "points": keys[1:]}), modulus_kind="tensile")["arrhenius"]
    assert two["deferred"] and "at least three" in two["reason"]


def test_multifrequency_missing_rows_amplitude_overrides_and_shear():
    ps = ProtocolSet()
    d = ps.add_dataset(multi_csv(missing_at=(1.0, 100.0), amp={10.0: 0.1}), filename="m.csv", label="M",
                       mapping=MULTI_MAP, units=MULTI_UNITS, options=TEXT, modulus_kind="shear")["data"]
    keys = [g["key"] for g in P.frequency_groups(d)]
    res = P.analyze_multifrequency(P.frequency_sources(d), multi_spec(overrides={keys[2]: {"Tα": {"t_low": 100,
                                                                                                    "t_high": 130}}}),
                                   modulus_kind="shear")
    r01, r1, r10 = res["rows"]
    assert r01["valid"] and not r1["valid"] and "missing" in r1["reason"]
    assert r10["windows"][0]["adjusted"] and r10["metrics"]["Tα"]["value"] == 113
    assert any("amplitude differs" in w for w in res["warnings"]) and res["symbols"]["storage"] == "G′"
    fit = P._arrhenius(res["rows"], {"model": "arrhenius_ln_f_inverse_t", "definition": "Tα", "points": keys}, ["Tα"])
    assert fit["deferred"] and "missing" in fit["reason"]


def test_multifrequency_from_studio_samples_with_declared_frequencies():
    ws = Workspace()
    for f, tp in TP.items():
        add_ramp(ws, f"F{f:g}", ramp_csv([(GRID_UP, tp - 10, tp)]))
    ws.protocols.save(ws, "multifrequency", {"studio_sources": [{"sample_id": f"F{f:g}", "frequency": f * 2 * math.pi,
                                                                 "frequency_unit": "rad/s"} for f in TP],
                                             **multi_spec(arrhenius={"model": "arrhenius_ln_f_inverse_t",
                                                                     "definition": "Tα",
                                                                     "points": [f"F{f:g}" for f in TP]})}, "studio")
    v = ws.protocols.view(ws, "P1")
    assert v["result"]["arrhenius"]["value"] == pytest.approx(closed_form_ea(list(TP.items())), rel=1e-10)


# ================================================================== CP4 batch

def batch_ws():
    ws = Workspace()
    for label, ta in (("R1", 104), ("R2", 106), ("R3", 108)):
        add_ramp(ws, label, ramp_csv([(GRID_UP, ta - 10, ta)]))
    add_ramp(ws, "Cool first", ramp_csv([([180.0 - v for v in range(0, 151)], 95, 105), (GRID_UP[1:], 95, 107)]))
    return ws


BATCH = {"kind": "ramp", "sample_ids": ["R1", "R2", "R3", "Cool first"], "expected_direction": "heating",
         "recipe": {"segment": 0, "reversal_threshold_c": 2, "peaks": [{"label": "Tα", "t_low": 80, "t_high": 135}]}}


def test_batch_preview_isolates_invalid_samples_and_keeps_n_sd_semantics():
    ws = batch_ws()
    before = json.dumps(ws.samples["R1"]["recipe"], sort_keys=True)
    rep = ws.protocols.batch_preview(ws, BATCH)
    status = {r["sample_id"]: r for r in rep["rows"]}
    assert status["Cool first"]["status"] == "invalid"
    assert "adjust this sample to segment 1" in status["Cool first"]["reasons"][0]
    assert all(status[s]["status"] == "valid" for s in ("R1", "R2", "R3"))
    assert status["R1"]["windows"][0]["row_id_start"] == "line-52"     # 80 °C, first window row
    ta = next(s for s in rep["summaries"] if s["label"] == "Tα")
    assert ta["n"] == 3 and ta["mean"] == 106 and ta["sd"] == pytest.approx(2.0)        # sample SD (n−1)
    assert [i["value"] for i in ta["individual"]] == [104, 106, 108]
    assert json.dumps(ws.samples["R1"]["recipe"], sort_keys=True) == before          # preview commits nothing
    adj = ws.protocols.batch_preview(ws, {**BATCH, "overrides": {"Cool first": {"segment": 1}}})
    ta = next(s for s in adj["summaries"] if s["label"] == "Tα")
    assert ta["n"] == 4 and ta["mean"] == pytest.approx(106.25)
    exc = ws.protocols.batch_preview(ws, {**BATCH, "excluded": {"R3": "cracked specimen"}})
    ta = next(s for s in exc["summaries"] if s["label"] == "Tα")
    assert ta["n"] == 2 and ta["samples"] == ["R1", "R2"] and exc["counts"]["excluded"] == 1
    with pytest.raises(P.ProtocolError, match="expected segment direction"):
        ws.protocols.batch_preview(ws, {**BATCH, "expected_direction": None})


def test_batch_apply_commits_only_valid_and_refuses_stale_preview():
    ws = batch_ws()
    rep = ws.protocols.batch_preview(ws, BATCH)
    ws.set_recipe("R2", {"segment": 0, "reversal_threshold_c": 3})               # changes after the preview
    with pytest.raises(P.ProtocolError, match="out of date"):
        ws.protocols.batch_apply(ws, BATCH, rep["preview_sha256"], "B")
    rep = ws.protocols.batch_preview(ws, BATCH)
    out = ws.protocols.batch_apply(ws, BATCH, rep["preview_sha256"], "B")
    assert out["applied"] == ["R1", "R2", "R3"]
    assert ws.samples["Cool first"]["recipe"]["peaks"] == []
    assert ws.samples["R1"]["recipe"]["peaks"][0]["t_low"] == 80
    aid = out["analysis_id"]
    assert ws.protocols.view(ws, aid)["stale"] is False
    ws.set_recipe("R1", {**ws.samples["R1"]["recipe"], "peaks": []})
    v = ws.protocols.view(ws, aid)
    assert v["stale"] and v["result"] is None and "R1 changed" in v["stale_reason"]
    with pytest.raises(P.ProtocolError, match="withheld"):
        ws.protocols.export(ws, aid, "csv")


def test_batch_hold_across_datasets():
    ws = Workspace()
    for name, k in (("H1", 1e-3), ("H2", 2e-3), ("H3", 3e-3)):
        ws.protocols.add_dataset(table(HOLD_HEADER, hold_rows([0, 5, 10, 20, 30], k_per_min=k)), filename=f"{name}.csv",
                                 label=name, mapping=HOLD_MAP, units=HOLD_UNITS, options=TEXT, modulus_kind="tensile")
    spec = {"kind": "hold", "sample_ids": ["H1", "H2", "H3"],
            "recipe": {"signal": "storage", "start": 0, "duration": 30, "reference_time": 0, "method": "exact_row",
                       "evaluation_times": [30]}}
    rep = ws.protocols.batch_preview(ws, spec)
    ret = next(s for s in rep["summaries"] if s["label"] == "retention at t = 30 min")
    assert [i["value"] for i in ret["individual"]] == pytest.approx([97, 94, 91]) and ret["sd"] == pytest.approx(3)
    out = ws.protocols.batch_apply(ws, spec, rep["preview_sha256"], "Hold batch")
    assert len(out["applied"]) == 3 and len(ws.protocols.analysis_order) == 4
    csv_text = ws.protocols.export(ws, out["analysis_id"], "csv")[0].decode("utf-8-sig")
    assert "# settings" in csv_text and "retention at t = 30 min" in csv_text and "summary_label" in csv_text


def _hold_ds(ws, name, *, time_unit="min", temp_unit="°C", k_per_min=6e-3):
    """Known answer: E′ = 2000 MPa (1 − k t), t on a 1 min grid 0–60 min, T = 150 °C (or 423.15 K)."""
    scale = 1 if time_unit == "min" else 60
    temp = 150.0 if temp_unit == "°C" else 423.15
    rows = [(m * scale, temp, 2000 * (1 - k_per_min * m)) for m in range(61)]
    header = [f"Time ({time_unit})", f"Temperature ({temp_unit})", "Storage modulus E' (MPa)"]
    ws.protocols.add_dataset(table(header, rows), filename=f"{name}.csv", label=name, dataset_id=name,
                             mapping={"time": 0, "temperature": 1, "storage": 2},
                             units={"time": time_unit, "temperature": temp_unit, "storage": "MPa"}, options=TEXT,
                             modulus_kind="tensile")


HOLD60 = {"signal": "storage", "start": 0, "duration": 60, "reference_time": 0, "method": "exact_row"}


def _summary(rep, label):
    return next(s for s in rep["summaries"] if s["label"] == label)


def _csv_summary(text, label):
    import csv
    import io
    rows = list(csv.reader(io.StringIO(text)))
    head = next(i for i, r in enumerate(rows) if r and r[0] == "summary_label")
    return next(dict(zip(rows[head], r)) for r in rows[head + 1:] if r and r[0] == label)


@pytest.mark.parametrize("units2,override,differs", [
    ({}, {"duration": 10}, "hold end"),                                  # same unit, different end time
    ({}, {"reference_time": 10}, "reference time"),                      # same unit, different reference
    ({"time_unit": "s"}, {}, "hold end"),                                 # "60" means 60 min and 60 s
    ({}, {"start": 5, "duration": 55, "reference_time": 10}, "hold start"),   # same end and reference, other start
])
def test_batch_hold_refuses_mean_sd_across_different_physical_conditions(units2, override, differs):
    """Regression (review F1): a summary pools only samples with the same start, end and reference in seconds."""
    ws = Workspace()
    _hold_ds(ws, "R1")
    _hold_ds(ws, "R2", **units2)
    recipe = {**HOLD60, "reference_time": 10} if differs == "hold start" else HOLD60
    spec = {"kind": "hold", "sample_ids": ["R1", "R2"], "recipe": recipe, "overrides": {"R2": override}}
    rep = ws.protocols.batch_preview(ws, spec)
    assert rep["counts"] == {"valid": 2, "invalid": 0, "excluded": 0}          # both samples keep their results
    for s in rep["summaries"]:
        assert s["valid"] is False and s["mean"] is None and s["sd"] is None, s["label"]
        assert differs in s["reason"] and "R1" in s["reason"] and "R2" in s["reason"]
        assert [i["sample_id"] for i in s["individual"]] == ["R1", "R2"]       # individual values retained
    end = next(s for s in rep["summaries"] if s["label"].startswith("retention at end of hold"))
    one = {r["sample_id"]: r for r in rep["rows"]}
    want = {x["label"]: x["value"] for x in one["R2"]["results"]}
    assert [i["value"] for i in end["individual"]][1] == want["retention at end of hold"]
    row = _csv_summary(P.batch_csv(rep), "retention at end of hold")
    assert row["mean"] == "" and row["sd"] == "" and row["valid"] == "False" and differs in row["reason"]


def test_batch_hold_refuses_set_points_that_differ_in_celsius():
    ws = Workspace()
    _hold_ds(ws, "R1")
    _hold_ds(ws, "R2", temp_unit="K")
    spec = {"kind": "hold", "sample_ids": ["R1", "R2"], "recipe": {**HOLD60, "temperature_setpoint": 150}}
    rep = ws.protocols.batch_preview(ws, spec)                       # 150 °C vs 150 K = −123.15 °C
    dev = _summary(rep, "largest deviation from set point")
    assert [i["value"] for i in dev["individual"]] == pytest.approx([0.0, 273.15])
    assert dev["valid"] is False and dev["mean"] is None and "set point" in dev["reason"]
    assert _summary(rep, "retention at end of hold")["valid"] is False


def test_batch_hold_pools_equivalent_mixed_unit_settings():
    """Positive control: 60 min = 3600 s and 150 °C = 423.15 K pool, with the canonical conditions reported."""
    ws = Workspace()
    _hold_ds(ws, "R1")
    _hold_ds(ws, "R2", time_unit="s", temp_unit="K")
    _hold_ds(ws, "R3")
    recipe = {**HOLD60, "temperature_setpoint": 150, "evaluation_times": [30]}
    spec = {"kind": "hold", "sample_ids": ["R1", "R2", "R3"], "recipe": recipe,
            "overrides": {"R2": {"duration": 3600, "evaluation_times": [1800], "temperature_setpoint": 423.15}}}
    rep = ws.protocols.batch_preview(ws, spec)
    end = _summary(rep, "retention at end of hold")
    assert end["valid"] and end["n"] == 3 and end["mean"] == pytest.approx(64) and end["sd"] == pytest.approx(0)
    assert end["conditions"] == {"start_s": 0.0, "end_s": 3600.0, "reference_s": 0.0, "setpoint_c": 150.0}
    at = _summary(rep, "retention at t = 1800 s")                     # labels differ (30 min / 1800 s): canonical
    assert at["valid"] and at["n"] == 3 and at["mean"] == pytest.approx(82)
    assert _summary(rep, "largest deviation from set point")["valid"]
    row = _csv_summary(P.batch_csv(rep), "retention at end of hold")
    assert float(row["mean"]) == pytest.approx(64) and row["n"] == "3" and row["valid"] == "True"
    assert json.loads(row["conditions"]) == end["conditions"]
    assert _csv_summary(P.batch_csv(rep), "retention at t = 1800 s")["n"] == "3"


# ------------------------------------------------------------------ F1: measured hold temperature

def _temp_ds(ws, name, temperature, *, k_per_min=6e-3, temp_unit="°C"):
    """E′ = 2000 MPa (1 − k t), 0–60 min on a 1 min grid; temperature(minute) is the measured column, None = no column."""
    rows = [(m, *(() if temperature is None else (temperature(m),)), 2000 * (1 - k_per_min * m)) for m in range(61)]
    names = (["Time (min)"] + ([] if temperature is None else [f"Temperature ({temp_unit})"])
             + ["Storage modulus E' (MPa)"])
    roles = ["time"] + ([] if temperature is None else ["temperature"]) + ["storage"]
    ws.protocols.add_dataset(table(names, rows), filename=f"{name}.csv", label=name, dataset_id=name,
                             mapping={r: i for i, r in enumerate(roles)},
                             units={"time": "min", "storage": "MPa",
                                    **({} if temperature is None else {"temperature": temp_unit})},
                             options=TEXT, modulus_kind="tensile")


def _at(value):
    return lambda minute: value


def _noisy(mean, seed):
    """A realistic controlled hold: readings to 0.01 °C within ±0.2 °C of the mean."""
    values = np.round(mean + np.random.default_rng(seed).uniform(-0.2, 0.2, 61), 2)
    return lambda minute: float(values[minute])


def _temp_ws(**samples):
    ws = Workspace()
    for (name, temperature), k in zip(samples.items(), (6e-3, 5e-3, 4e-3)):
        _temp_ds(ws, name, temperature, k_per_min=k)
    return ws


def _temp_spec(*ids, **extra):
    recipe = {**HOLD60, **({"temperature_setpoint": extra.pop("setpoint")} if "setpoint" in extra else {})}
    return {"kind": "hold", "sample_ids": list(ids), "recipe": recipe, **extra}


END = "retention at end of hold"


@pytest.mark.parametrize("setpoint", [{}, {"setpoint": 150}])
def test_batch_hold_withholds_unequal_measured_temperatures(setpoint):
    """Review F1, remaining part: 150 °C and 180 °C gave mean 67, SD 4.243, n = 2 without a word."""
    ws = _temp_ws(H150=_at(150.0), H180=_at(180.0))
    rep = ws.protocols.batch_preview(ws, _temp_spec("H150", "H180", **setpoint))
    assert rep["counts"]["valid"] == 2
    for s in rep["summaries"]:
        assert (s["valid"], s["mean"], s["sd"], s["n"]) == (False, None, None, None), s["label"]
        for text in ("H150 mean 150 °C", "H180 mean 180 °C", "largest difference 30 °C", "no tolerance was entered"):
            assert text in s["reason"]
    assert [i["value"] for i in _summary(rep, END)["individual"]] == pytest.approx([64, 70])


def test_batch_hold_tolerance_is_the_researchers_and_is_recorded():
    ws = _temp_ws(H150=_at(150.0), H180=_at(180.0))

    def end(tolerance):
        return _summary(ws.protocols.batch_preview(ws, _temp_spec("H150", "H180", temperature_tolerance_c=tolerance)), END)
    for tolerance in (None, 0, 1, 29.999):
        assert not end(tolerance)["valid"], tolerance
    assert "the researcher's tolerance is 29.999 °C" in end(29.999)["reason"]
    for tolerance in (30, 30.5):                                          # exactly at the limit, and above it
        s = end(tolerance)
        assert (s["valid"], s["n"]) == (True, 2)
        assert s["mean"] == pytest.approx(67) and s["sd"] == pytest.approx(18 ** .5)
        assert s["temperature"]["status"] == "within_tolerance" and s["temperature"]["tolerance_c"] == tolerance
        assert f"the researcher's tolerance is {tolerance:g} °C" in s["temperature"]["text"]
    a, b = (ws.protocols.batch_preview(ws, _temp_spec("H150", "H180", temperature_tolerance_c=t)) for t in (30, 31))
    assert a["preview_sha256"] != b["preview_sha256"] and a["settings"]["temperature_tolerance_c"] == 30
    with pytest.raises(P.ProtocolError, match="out of date"):             # a changed tolerance needs a new preview
        ws.protocols.batch_apply(ws, _temp_spec("H150", "H180", temperature_tolerance_c=31), a["preview_sha256"], "B")


def test_batch_hold_tolerance_covers_all_samples_together_not_neighbours():
    ws = _temp_ws(A=_at(150.0), B=_at(151.0), C=_at(152.0))
    rep = {t: _summary(ws.protocols.batch_preview(ws, _temp_spec("A", "B", "C", temperature_tolerance_c=t)), END)
           for t in (1, 2)}
    assert not rep[1]["valid"] and "largest difference 2 °C" in rep[1]["reason"]
    assert rep[2]["valid"] and rep[2]["n"] == 3
    order = _summary(ws.protocols.batch_preview(ws, _temp_spec("B", "C", "A", temperature_tolerance_c=1)), END)
    assert not order["valid"]


def test_batch_hold_same_mean_with_different_drift_does_not_match():
    ws = _temp_ws(FLAT=_at(150.0), DRIFT=lambda m: 120.0 + m)             # both have mean 150 °C
    s = _summary(ws.protocols.batch_preview(ws, _temp_spec("FLAT", "DRIFT", temperature_tolerance_c=29)), END)
    assert not s["valid"] and "DRIFT mean 150 °C, range 120–180 °C" in s["reason"]
    assert s["temperature"]["spread_c"] == pytest.approx({"mean": 0, "min": 30, "max": 30, "first": 30, "last": 30})
    assert _summary(ws.protocols.batch_preview(ws, _temp_spec("FLAT", "DRIFT", temperature_tolerance_c=30)), END)["valid"]


def test_batch_hold_compares_celsius_and_kelvin_files_as_temperatures():
    """The same drifting hold in °C and K matches; a tolerance is a difference, so 1 means 1 °C = 1 K."""
    ws = Workspace()
    drift = lambda m: round(150.1 + 0.01 * m, 2)
    _temp_ds(ws, "C", drift)
    _temp_ds(ws, "K", lambda m: round(drift(m) + 273.15, 2), temp_unit="K", k_per_min=5e-3)
    _temp_ds(ws, "K1", lambda m: round(drift(m) + 274.15, 2), temp_unit="K", k_per_min=5e-3)
    s = _summary(ws.protocols.batch_preview(ws, _temp_spec("C", "K")), END)
    assert s["valid"] and s["n"] == 2 and s["mean"] == pytest.approx(67) and s["temperature"]["status"] == "equal"
    off = _summary(ws.protocols.batch_preview(ws, _temp_spec("C", "K1")), END)
    assert not off["valid"] and "largest difference 1 °C" in off["reason"]
    for tolerance, ok in ((0.99, False), (1, True)):
        assert _summary(ws.protocols.batch_preview(ws, _temp_spec("C", "K1", temperature_tolerance_c=tolerance)),
                        END)["valid"] is ok
    _temp_ds(ws, "C2", lambda m: drift(m) + 1e-6)                         # small but real: not hidden as roundoff
    assert not _summary(ws.protocols.batch_preview(ws, _temp_spec("C", "C2")), END)["valid"]


def test_batch_hold_with_missing_measured_temperature():
    ws = _temp_ws(A=_at(150.0), N1=None, N2=None)
    s = _summary(ws.protocols.batch_preview(ws, _temp_spec("A", "N1", temperature_tolerance_c=500)), END)
    assert not s["valid"] and s["mean"] is None and "no measured hold temperature for N1" in s["reason"]
    rep = ws.protocols.batch_preview(ws, _temp_spec("N1", "N2"))          # none measured: pooled as before, and said
    s = _summary(rep, END)
    assert s["valid"] and s["n"] == 2 and s["mean"] == pytest.approx(73)
    assert "not available" in s["temperature"]["text"] and "not compared" in s["temperature"]["text"]
    row = _csv_summary(P.batch_csv(rep), END)
    assert row["n"] == "2" and "not compared" in row["measured_temperature_check"]


@pytest.mark.parametrize("bad", [-1, -1e-12, float("nan"), float("inf"), "1", "abc", "", True, [1],
                                 pytest.param(10 ** 400, id="huge")])
def test_batch_hold_refuses_an_invalid_tolerance(bad):
    ws = _temp_ws(H150=_at(150.0), H180=_at(180.0))
    with pytest.raises(P.ProtocolError, match="tolerance must be a finite number"):
        ws.protocols.batch_preview(ws, _temp_spec("H150", "H180", temperature_tolerance_c=bad))


def test_batch_hold_realistic_noisy_holds():
    """±0.2 °C control: nothing is pooled by an invented cutoff, and the researcher's 0.5 °C pools only true replicates."""
    ws = _temp_ws(R1=_noisy(150.0, 1), R2=_noisy(150.0, 2), R3=_noisy(150.0, 3))
    _temp_ds(ws, "R4", _noisy(155.0, 4))
    rep = ws.protocols.batch_preview(ws, _temp_spec("R1", "R2", "R3"))
    assert not _summary(rep, END)["valid"] and "no tolerance was entered" in _summary(rep, END)["reason"]
    s = _summary(ws.protocols.batch_preview(ws, _temp_spec("R1", "R2", "R3", temperature_tolerance_c=0.5)), END)
    assert s["valid"] and s["n"] == 3 and s["mean"] == pytest.approx(70) and s["sd"] == pytest.approx(6)
    s = _summary(ws.protocols.batch_preview(ws, _temp_spec("R1", "R2", "R4", temperature_tolerance_c=0.5)), END)
    assert not s["valid"] and "R4 mean 15" in s["reason"]


def test_measured_hold_temperature_is_in_preview_and_every_export():
    import csv
    import io
    ws = _temp_ws(H150=_at(150.0), H180=lambda m: 178.0 + m / 15)
    recipe = {**HOLD60, "start": 15, "duration": 30, "reference_time": 15}  # hold rows only: 179–181 °C, not 178–182
    spec = {**_temp_spec("H150", "H180", temperature_tolerance_c=40), "recipe": recipe}
    rep = ws.protocols.batch_preview(ws, spec)
    t = rep["rows"][1]["measured_temperature"]
    assert (t["mean_c"], t["min_c"], t["max_c"]) == pytest.approx((180, 179, 181))
    assert (t["row_start"], t["row_end"], t["n"], t["n_rows"]) == ("line-17", "line-47", 31, 31)
    assert t["text"] == "mean 180 °C, range 179–181 °C, from 179 to 181 °C, hold rows line-17–line-47"
    out = ws.protocols.batch_apply(ws, spec, rep["preview_sha256"], "B")
    single = next(a for a in ws.protocols.analysis_order if ws.protocols.get(a)["name"].endswith("H180"))
    text = ws.protocols.export(ws, out["analysis_id"], "csv")[0].decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    head = next(i for i, r in enumerate(rows) if r and r[0] == "sample_id")
    line = next(dict(zip(rows[head], r)) for r in rows[head + 1:] if r and r[0] == "H180")
    assert [float(line[f"measured_temperature_{k}_c"]) for k in ("mean", "min", "max")] == pytest.approx([180, 179, 181])
    assert line["measured_temperature_rows"] == "line-17–line-47 (31 of 31 rows)"
    assert ["# measured-temperature tolerance (°C, researcher's choice)", "40.0"] in rows
    end = _csv_summary(text, END)
    assert end["n"] == "2" and end["measured_temperature_tolerance_c"] == "40.0"
    assert "H180 mean 180 °C, range 179–181 °C" in end["measured_temperature_check"]
    body = json.loads(ws.protocols.export(ws, out["analysis_id"], "json")[0])
    assert body["result"]["rows"][1]["measured_temperature"] == t
    assert body["analysis"]["spec"]["temperature_tolerance_c"] == 40
    assert _summary(body["result"], END)["temperature"]["tolerance_c"] == 40
    one = json.loads(ws.protocols.export(ws, single, "json")[0])
    assert one["result"]["measured_temperature"] == t
    text = ws.protocols.export(ws, single, "csv")[0].decode("utf-8-sig")
    found = {r["quantity"]: r for r in csv.DictReader(io.StringIO("\n".join(
        x for x in text.splitlines() if not x.startswith(("#", '"#')))))}
    assert float(found["measured_temperature_mean"]["value"]) == pytest.approx(180)
    assert float(found["measured_temperature_max"]["value"]) == pytest.approx(181)
    assert found["measured_temperature_min"]["source_rows"] == "line-17–line-47"


def _saved_by_old_code(ws, spec, name):
    """Save a hold batch and drop the tolerance key: the exact record layout written up to 942b890."""
    aid = ws.protocols.save(ws, "batch", spec, name)["id"]
    ws.protocols.analyses[aid]["spec"].pop("temperature_tolerance_c", None)
    return aid


def test_old_batch_that_pooled_different_temperatures_is_withheld_not_current():
    ws = _temp_ws(H150=_at(150.0), H180=_at(180.0), E150=_at(150.0))
    bad = _saved_by_old_code(ws, _temp_spec("H150", "H180"), "different")
    good = _saved_by_old_code(ws, _temp_spec("H150", "E150"), "equal")
    no_mean = {**_temp_spec("H150", "H180"), "overrides": {"H180": {"duration": 10}}}     # already withheld then
    other = _saved_by_old_code(ws, no_mean, "no mean before")
    new = Workspace()
    new.load_project(json.loads(json.dumps(ws.to_project())))
    before = json.dumps(new.to_project()["protocols"]["analyses"], sort_keys=True)
    state = {a["id"]: a for a in new.protocols.state(new)["analyses"]}
    assert state[bad]["stale_reason"] is None and "H180 mean 180 °C" in (state[bad]["withheld_reason"] or "")
    view = new.protocols.view(new, bad)
    assert view["result"] is None and "Saved before measured hold temperatures were compared" in view["error"]
    for fmt in ("csv", "json"):
        with pytest.raises(P.ProtocolError, match="Saved before measured hold temperatures"):
            new.protocols.export(new, bad, fmt)
    assert state[good]["withheld_reason"] is None and state[other]["withheld_reason"] is None
    assert _summary(new.protocols.view(new, good)["result"], END)["mean"] == pytest.approx(70)
    # Looking at the records changes nothing in them.
    assert json.dumps(new.to_project()["protocols"]["analyses"], sort_keys=True) == before
    # Only the researcher's Review & confirm brings it back, with the mean still withheld.
    a = new.protocols.get(bad)
    new.protocols.save(new, a["kind"], a["spec"], a["name"], bad)
    assert new.protocols.withheld(new, new.protocols.get(bad)) is None
    s = _summary(new.protocols.view(new, bad)["result"], END)
    assert not s["valid"] and [i["value"] for i in s["individual"]] == pytest.approx([64, 70])


# ================================================================== persistence, stale results and HTTP

def full_ws():
    ws = cycles_ws()
    ws.protocols.load_demo(ws)
    hid = ws.protocols.order[0]
    ws.protocols.save(ws, "hold", {"dataset_id": hid, "recipe": {"signal": "storage", "start": 0, "duration": 3600,
                                                                 "reference_time": 0, "method": "linear_consecutive",
                                                                 "max_step": 130, "evaluation_times": [1800]}}, "hold")
    ws.protocols.save(ws, "cycles", cycle_spec(), "cycles")
    return ws


def test_project_roundtrip_recomputes_identically_and_old_projects_are_unchanged():
    ws = full_ws()
    proj = json.loads(json.dumps(ws.to_project()))
    views = [ws.protocols.view(ws, a)["result"] for a in ws.protocols.analysis_order]
    new = Workspace()
    report = new.load_project(proj)
    assert all(r["data_identical"] for r in report)
    assert [new.protocols.view(new, a)["result"] for a in new.protocols.analysis_order] == views
    plain = Workspace()
    plain.load_demo()
    assert "protocols" not in plain.to_project()            # ordinary projects keep their layout
    old = plain.to_project()
    again = Workspace()
    again.load_project(old)
    assert again.protocols.empty()
    assert again.results_csv() == plain.results_csv()


def test_removed_or_changed_source_makes_saved_analysis_stale():
    ws = full_ws()
    ws.remove("Cyc")
    view = ws.protocols.view(ws, "P2")
    assert view["stale"] and "was removed" in view["stale_reason"] and view["result"] is None
    with pytest.raises(P.ProtocolError):
        ws.protocols.save(ws, "cycles", view["analysis"]["spec"], "cycles", "P2")
    proj = ws.to_project()
    proj["protocols"]["datasets"][0]["file"]["data_base64"] = base64.b64encode(b"tampered").decode()
    with pytest.raises(P.ProtocolError, match="SHA-256"):
        Workspace().load_project(proj)


@pytest.fixture()
def server():
    httpd = make_server(0)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def call(base, path, body=None, method=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + "/api/" + path, data=data, method=method or ("GET" if body is None else "POST"),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        raw = r.read()
        return json.loads(raw) if not r.headers.get("Content-Disposition") else (raw, dict(r.headers))


def test_http_routes_import_preview_save_export_and_errors(server):
    raw = table(HOLD_HEADER, hold_rows([0, 1, 2, 4, 8]))
    r = call(server, "protocols/import", {"filename": "h.csv", "label": "Hold A", "mapping": HOLD_MAP,
                                          "units": HOLD_UNITS, "options": TEXT, "modulus_kind": "tensile",
                                          "data_base64": base64.b64encode(raw).decode()})
    assert r["dataset_id"] == "Hold A"
    spec = {"dataset_id": "Hold A", "recipe": {"signal": "storage", "start": 0, "duration": 8, "reference_time": 0,
                                               "method": "exact_row", "evaluation_times": [4]}}
    prev = call(server, "protocols/hold/preview", {"spec": spec})
    assert prev["evaluations"][0]["retention_percent"] == pytest.approx(100 * (1 - 8e-3))
    saved = call(server, "protocols/analysis", {"kind": "hold", "name": "A", "spec": spec})
    aid = saved["analysis"]["id"]
    data, headers = call(server, f"protocols/analysis/{aid}/csv")
    assert "attachment" in headers["Content-Disposition"] and b"retention" in data
    with pytest.raises(urllib.error.HTTPError) as err:
        call(server, "protocols/hold/preview", {"spec": {"dataset_id": "Hold A", "recipe": {"signal": "storage"}}})
    assert "Choose the hold start" in json.loads(err.value.read())["error"]
    proj, _ = call(server, "project")
    assert json.loads(proj)["protocols"]["analyses"][0]["id"] == aid


def test_saved_batch_stays_current_after_a_browser_json_round_trip():
    """Regression: JSON.parse/stringify turns 80.0 into 80; the source digest must not change."""
    ws = batch_ws()
    rep = ws.protocols.batch_preview(ws, BATCH)
    ws.protocols.batch_apply(ws, BATCH, rep["preview_sha256"], "B")
    text = json.dumps(ws.to_project())
    browser_like = json.loads(re.sub(r"(?<=[:\[, ])(-?\d+)\.0(?=[,\]} ])", r"\1", text))
    new = Workspace()
    new.load_project(browser_like)
    assert [new.protocols.staleness(new, new.protocols.analyses[a]) for a in new.protocols.analysis_order] == [None]


# ================================================================== CP5 parity with the accepted #45 baseline

BASE = __import__("pathlib").Path(__file__).parent / "fixtures" / "dma_protocols_baseline"


# Floats computed by the pinned ANA-OLS-01 fit_xy (scipy.stats.linregress), or directly from its result, vary in
# their last bits with the scipy/numpy/OpenBLAS build and with the CPU kernel OpenBLAS dispatches to. Accepted #45
# code (4338d906) and this branch give byte-identical outputs in every configuration tried (Python 3.11/numpy 2.4.6
# and Python 3.13/numpy 2.5.5, each under 7 OPENBLAS_CORETYPE kernels), while those outputs differ between kernels;
# CI runners differed the same way (1 ulp in a tensile modulus, last digit of an E' onset). Largest relative drift
# seen: 3.2e-13, in a slope standard error (residual-based, amplified by ~1/(1 - R^2)). Only these fields are compared
# at OLS_RTOL (~300x that, far below any reported or physically meaningful digit). Everything else is exact:
# structure, key/column order, types, strings, hashes, row ids, counts and all other floats.
OLS_DERIVED_KEYS = {"slope_log10_per_c", "intercept_log10", "slope_se", "r_squared", "slope_pa_per_c",
                    "relative_change"}
# Items whose own result is an OLS output: the keys of that item that come from the fit.
OLS_ITEM_KEYS = {"tensile_modulus_ols_window_v1": {"value", "intercept_pa", "slope_se_pa", "r_squared", "toe_strain"},
                 "studio_storage_modulus_tangent_intersection_v1": {"value"}}   # intersection of two OLS tangents
REPLICATE_SUMMARY = "dma_replicate_summary_v1"   # its mean/sd inherit the drift only for OLS-derived labels
OLS_RTOL = 1e-10


def _ols_labels(analysis):
    return {i["label"] for s in analysis.get("samples", []) for i in s.get("items", [])
            if "value" in OLS_ITEM_KEYS.get(i.get("definition_id"), ())}


def _close(got, want, where):
    assert math.isclose(got, want, rel_tol=OLS_RTOL, abs_tol=0.0), f"{where}: {got!r} != {want!r}"


def _assert_same_analysis(got, want, path="", ols=False, labels=frozenset()):
    assert type(got) is type(want), f"{path}: type {type(got).__name__} != {type(want).__name__}"
    if isinstance(want, dict):
        assert list(got) == list(want), f"{path}: keys differ"
        item_keys = set(OLS_ITEM_KEYS.get(want.get("definition_id"), ()))
        if want.get("definition_id") == REPLICATE_SUMMARY and want.get("label") in labels:
            item_keys |= {"mean", "sd"}
        for k in want:
            fit_key = k in OLS_DERIVED_KEYS or k in item_keys or (k == "value" and path.endswith("/heating_rate"))
            _assert_same_analysis(got[k], want[k], f"{path}/{k}", fit_key, labels)
    elif isinstance(want, list):
        assert len(got) == len(want), f"{path}: length differs"
        for i, (g, w) in enumerate(zip(got, want)):
            _assert_same_analysis(g, w, f"{path}[{i}]", ols, labels)
    elif isinstance(want, float) and ols:
        _close(got, want, path)
    else:
        assert got == want, f"{path}: {got!r} != {want!r}"


def _assert_same_results_csv(got, want):
    """Same rows, columns, line endings and cells; only OLS-derived numbers (same rule as the JSON) may differ."""
    import csv
    import io
    assert got.count("\r\n") == want.count("\r\n") and got.count("\n") == want.count("\n")
    g_rows, w_rows = list(csv.reader(io.StringIO(got))), list(csv.reader(io.StringIO(want)))
    assert len(g_rows) == len(w_rows)
    labels = {r[1] for r in w_rows if len(r) > 7 and "value" in OLS_ITEM_KEYS.get(r[7], ())}
    section = "results"
    for n, (g, w) in enumerate(zip(g_rows, w_rows)):
        assert len(g) == len(w), f"row {n}: column count"
        if w and w[0] == "group":
            section = "groups"
        tolerant = set()
        if section == "results" and len(w) > 7 and "value" in OLS_ITEM_KEYS.get(w[7], ()) and w[3]:
            tolerant = {3}
        elif section == "groups" and len(w) > 8 and w[8] == REPLICATE_SUMMARY and w[1] in labels:
            tolerant = {2, 3} - {i for i in (2, 3) if not w[i]}
        for c, (x, y) in enumerate(zip(g, w)):
            if c in tolerant:
                _close(float(x), float(y), f"row {n} col {c}")
            else:
                assert x == y, f"row {n} col {c}: {x!r} != {y!r}"


def test_analysis_comparison_is_exact_outside_ols_fields():
    """The tolerant comparison must not hide a change anywhere else."""
    want = {"items": [{"value": 87.88, "slope_se": 1e-5, "row_id": "line-3", "n": 61}], "heating_rate": {"value": 3.0}}
    _assert_same_analysis(json.loads(json.dumps(want)), want)
    _assert_same_analysis({"items": [{"value": 87.88, "slope_se": 1e-5 * (1 + 1e-12), "row_id": "line-3", "n": 61}],
                           "heating_rate": {"value": 3.0 * (1 + 1e-14)}}, want)
    modulus = {"definition_id": "tensile_modulus_ols_window_v1", "value": 1.7e8, "toe_strain": -5e-4, "n": 8}
    _assert_same_analysis({**modulus, "value": 1.7e8 * (1 + 2e-16), "toe_strain": -5e-4 * (1 + 1e-14)}, modulus)
    with pytest.raises(AssertionError):
        _assert_same_analysis({**modulus, "value": 1.7e8 * (1 + 1e-8)}, modulus)
    other = {**modulus, "definition_id": "other"}
    with pytest.raises(AssertionError):
        _assert_same_analysis({**other, "value": 1.7e8 * (1 + 2e-16)}, other)
    group = {"definition_id": REPLICATE_SUMMARY, "label": "E′ onset", "mean": 88.2, "sd": 1.48, "n": 3}
    _assert_same_analysis({**group, "sd": 1.48 * (1 + 1e-15)}, group, labels={"E′ onset"})
    with pytest.raises(AssertionError):
        _assert_same_analysis({**group, "sd": 1.48 * (1 + 1e-15)}, group, labels={"Tα"})
    for bad in ({"items": [{"value": 87.88 * (1 + 1e-15), "slope_se": 1e-5, "row_id": "line-3", "n": 61}]},
                {"items": [{"value": 87.88, "slope_se": 1e-5 * (1 + 1e-8), "row_id": "line-3", "n": 61}]},
                {"items": [{"value": 87.88, "slope_se": 1e-5, "row_id": "line-4", "n": 61}]},
                {"items": [{"value": 87.88, "slope_se": 1e-5, "row_id": "line-3", "n": 61.0}]},
                {"items": [{"slope_se": 1e-5, "value": 87.88, "row_id": "line-3", "n": 61}]}):
        bad["heating_rate"] = {"value": 3.0}
        with pytest.raises(AssertionError):
            _assert_same_analysis(bad, want)
    head = "sample_id,label,quantity,value,unit,valid,reason,definition_id\r\n"
    onset = "A,E′ onset,storage_modulus_onset,{},°C,True,,studio_storage_modulus_tangent_intersection_v1\r\n"
    peak = "A,Tα,tan_delta_peak_temperature,{},°C,True,,studio_dma_tan_delta_peak_v1\r\n"
    groups = "\r\ngroup,label,mean,sd,n,unit,samples,skipped,definition_id\r\nG,{},{},{},3,°C,A,,dma_replicate_summary_v1\r\n"
    want_csv = head + onset.format(repr(87.88291936747986)) + peak.format("105.0") + groups.format("E′ onset", 88.2, 1.483106220663171)
    _assert_same_results_csv(head + onset.format(repr(87.88291936747987)) + peak.format("105.0")
                             + groups.format("E′ onset", 88.2, 1.4831062206631695), want_csv)
    for bad in (head + onset.format(repr(87.88291936747986)) + peak.format("105.5") + groups.format("E′ onset", 88.2, 1.483106220663171),
                head + onset.format(repr(87.9)) + peak.format("105.0") + groups.format("E′ onset", 88.2, 1.483106220663171),
                want_csv.replace("\r\n", "\n"), want_csv.replace("A,Tα", "B,Tα")):
        with pytest.raises(AssertionError):
            _assert_same_results_csv(bad, want_csv)


def test_historical_vdma_from_45_reopens_with_identical_ordinary_results():
    """Fixture written by commit 4338d906 (#45) code: the new code must reproduce its accepted outputs.
    Project bytes, source data, hashes, row ids, structure and every non-OLS number: exact. OLS fit outputs in the
    analysis JSON and results CSV: OLS_RTOL (BLAS build/CPU roundoff, see OLS_DERIVED_KEYS)."""
    raw = (BASE / "baseline_45.vdma").read_bytes()
    before = hashlib.sha256(raw).hexdigest()
    obj = json.loads(raw)
    ws = Workspace()
    report = ws.load_project(obj)
    assert all(r["data_identical"] for r in report)
    from vitrifit_dma.workspace import dumps
    again = ws.to_project()
    again["saved_at"] = obj["saved_at"]
    assert dumps(again) == raw.decode("utf-8")              # same layout: no protocols key added
    assert hashlib.sha256((BASE / "baseline_45.vdma").read_bytes()).hexdigest() == before
    want = json.loads((BASE / "baseline_45_results.json").read_bytes())
    _assert_same_results_csv(ws.results_csv(), (BASE / "baseline_45_results.csv").read_bytes().decode("utf-8"))
    _assert_same_analysis(json.loads(dumps(ws.analysis_json())), want, labels=frozenset(_ols_labels(want)))


def test_embedded_asgi_mount_serves_protocol_routes():
    from fastapi.testclient import TestClient
    from vitrifit_dma.asgi import create_studio
    client = TestClient(create_studio())
    state = client.post("/api/protocols/demo", json={}).json()
    assert [d["dataset_id"] for d in state["datasets"]] == ["Hold 150 _C", "Multifrequency ramp"]
    bad = client.post("/api/protocols/hold/preview", json={"spec": {"dataset_id": "Hold 150 _C", "recipe": {}}})
    assert bad.status_code == 400 and "Choose the signal" in bad.json()["error"]
    assert client.get("/protocols.js").status_code == 200 and client.get("/protocols.css").status_code == 200


# ================================================================== final 2.1 stage: closed review leftovers

def test_holds_that_drift_in_opposite_directions_are_not_replicates():
    """120 → 180 °C and 180 → 120 °C share mean, lowest and highest value. First and last differ by 60 °C."""
    ws = _temp_ws(UP=lambda m: 120.0 + m, DOWN=lambda m: 180.0 - m)
    s = _summary(ws.protocols.batch_preview(ws, _temp_spec("UP", "DOWN")), END)
    assert not s["valid"] and s["mean"] is None and s["temperature"]["status"] == "differs"
    assert s["temperature"]["spread_c"] == pytest.approx({"mean": 0, "min": 0, "max": 0, "first": 60, "last": 60})
    assert "from 120 to 180 °C" in s["reason"] and "from 180 to 120 °C" in s["reason"]
    pooled = {t: _summary(ws.protocols.batch_preview(ws, _temp_spec("UP", "DOWN", temperature_tolerance_c=t)), END)["valid"]
              for t in (59.9, 60)}
    assert pooled == {59.9: False, 60: True}                               # still the researcher's tolerance


def test_one_measurement_is_one_replicate():
    ws = _temp_ws(A=_at(150.0))
    with pytest.raises(P.ProtocolError, match="Chosen twice: A"):
        ws.protocols.batch_preview(ws, _temp_spec("A", "A"))


def test_slope_states_the_rows_it_used():
    ws = Workspace()
    times = [0, 10, 20, 30, 31, 32, 33]                                    # min; nothing measured after 33 min
    raw = table(HOLD_HEADER, hold_rows(times))
    ws.protocols.add_dataset(raw, filename="s.csv", label="S", mapping=HOLD_MAP, units=HOLD_UNITS, options=TEXT,
                             modulus_kind="tensile")
    recipe = {"signal": "storage", "start": 0, "duration": 60, "reference_time": 0, "method": "exact_row",
              "slope_interval": [15, 60]}
    r = P.analyze_hold(ws.protocols.get_dataset("S")["data"], recipe)
    assert r["slope"]["measured_interval_s"] == [1200, 1980] and r["slope"]["interval_s"] == [900, 3600]
    assert any("cover 1200–1980 s of the chosen 900–3600 s" in w for w in r["warnings"])
    full = P.analyze_hold(ws.protocols.get_dataset("S")["data"], {**recipe, "duration": 33, "slope_interval": [0, 33]})
    assert not any("Slope" in w for w in full["warnings"])


def test_a_row_lost_to_decimal_rounding_is_named():
    ws = Workspace()
    raw = table(HOLD_HEADER, hold_rows([0.1, 1.1, 2.1, 3.1, 4.2]))
    ws.protocols.add_dataset(raw, filename="d.csv", label="D", mapping=HOLD_MAP, units=HOLD_UNITS, options=TEXT,
                             modulus_kind="tensile")
    r = P.analyze_hold(ws.protocols.get_dataset("D")["data"], {"signal": "storage", "start": 0.1, "duration": 4.1,
                                                               "reference_time": 0.1, "method": "exact_row"})
    assert r["hold"]["row_end"] == "line-6" or any("line-6" in w and "rounding" in w for w in r["warnings"])


@pytest.mark.parametrize("damage", [
    {"spec": None}, {"spec": [1]}, {"spec": {"dataset_id": "H150", "recipe": {**HOLD60, "slope_interval": 5}}},
    {"spec": {"dataset_id": ["x"], "recipe": {}}}, {"sources": None}, {"kind": "cycles", "spec": {"entries": 5}},
    {"kind": "cycles", "spec": {"entries": [3]}}, {"kind": "batch", "spec": {"kind": "ramp", "sample_ids": [{}]}},
    {"kind": "multifrequency", "spec": {"studio_sources": "x"}}])
def test_one_damaged_record_does_not_hide_the_others(damage):
    ws = _temp_ws(H150=_at(150.0))
    for name in ("good", "bad"):
        ws.protocols.save(ws, "hold", {"dataset_id": "H150", "recipe": HOLD60}, name)
    project = json.loads(json.dumps(ws.to_project()))
    project["protocols"]["analyses"][1].update(damage)
    again = Workspace()
    again.load_project(project)
    good, bad = again.protocols.state(again)["analyses"]
    assert not good["stale_reason"] and not good["withheld_reason"]
    assert bad["stale_reason"] or bad["withheld_reason"]
    view = again.protocols.view(again, bad["id"])
    assert view["result"] is None and (view["error"] or view["stale_reason"])
    kept = again.to_project()["protocols"]["analyses"][1]                 # shown as unusable, kept as it was
    assert {k: kept[k] for k in damage} == damage


def test_an_analysis_is_not_confirmed_without_its_source():
    ws = _temp_ws(A=_at(150.0), B=_at(150.0))
    a = ws.protocols.save(ws, "batch", _temp_spec("A", "B"), "Pair")
    ws.protocols.remove_dataset("B")
    with pytest.raises(P.ProtocolError, match="Not in this project: B"):
        ws.protocols.save(ws, "batch", a["spec"], "Pair", a["id"])
    assert ws.protocols.staleness(ws, ws.protocols.get(a["id"]))


def test_protocol_curves_go_to_a_figure_with_their_record():
    from vitrifit2 import figure_composer  # noqa: F401  (the receiving side validates the snapshot)
    from vitrifit2.snapshot_panel import prepare_snapshot
    from vitrifit_dma import protocol_figure
    ws = Workspace()
    ws.protocols.load_demo(ws)
    ps, hold = ws.protocols, ws.protocols.order[0]
    recipe = {"signal": "storage", "start": 0, "duration": 3600, "reference_time": 0, "method": "exact_row"}
    a = ps.save(ws, "hold", {"dataset_id": hold, "recipe": recipe}, "Hold")
    out = protocol_figure.build(ps, ws, a["id"], "retention_percent", a["saved_at"])
    [t] = out["plot"]["traces"]
    # E′ = E0 (1 − 2·10⁻⁵ s⁻¹ t): the retention follows from the generator, and the deleted cell stays a gap.
    assert t["y"].count(None) == 1 and t["rows"][0] == 3 and len(t["x"]) == len(t["y"]) == len(t["rows"])
    assert [y for y in t["y"] if y is not None] == pytest.approx(
        [100 * (1 - 2e-5 * x) for x, y in zip(t["x"], t["y"]) if y is not None])
    assert t["pin"]["protocol_analysis_id"] == a["id"] and t["pin"]["source_sha256"] and t["pin"]["warnings"]
    prepare_snapshot(out["plot"], 0, 100_000)
    seg = P.cycle_segments(ws.samples["Cycles"]["trace"], 5)
    entries = [{"sample_id": "Cycles", "segment_index": k, "row_id_start": seg[k]["row_id_start"],
                "row_id_end": seg[k]["row_id_end"]} for k in (0, 1)]
    c = ps.save(ws, "cycles", {"reversal_threshold_c": 5, "entries": entries, "common_temperatures_c": [100],
                               "method": "exact_row"}, "Cycles")
    out = protocol_figure.build(ps, ws, c["id"], "storage")
    source = ws.samples["Cycles"]["trace"]
    for t, s in zip(out["plot"]["traces"], seg):
        assert t["y"] == list(source["storage_pa"][s["row_start"]:s["row_end"] + 1])
        assert t["pin"]["direction"] == s["direction"]
    prepare_snapshot(out["plot"], 0, 100_000)
    m = ps.save(ws, "multifrequency", {"dataset_id": ps.order[1], "reversal_threshold_c": 5, "segment_index": 0,
                                       "definitions": [{"kind": "tan_delta_peak", "label": "Tα", "t_low": 60,
                                                        "t_high": 180}]}, "Frequencies")
    out = protocol_figure.build(ps, ws, m["id"], "tan_delta")
    assert [t["pin"]["frequency"] for t in out["plot"]["traces"]] == [0.1, 1.0, 10.0]
    prepare_snapshot(out["plot"], 0, 100_000)
    with pytest.raises(P.ProtocolError, match="saved again"):
        protocol_figure.build(ps, ws, m["id"], "tan_delta", "2000-01-01T00:00:00+00:00")
    ps.remove_dataset(hold)
    with pytest.raises(P.ProtocolError, match="was removed"):
        protocol_figure.build(ps, ws, a["id"], "value")
