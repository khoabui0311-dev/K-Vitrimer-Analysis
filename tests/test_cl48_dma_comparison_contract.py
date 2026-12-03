"""CL-48: DMA comparison eligibility, structured conditions and repeat semantics (prepares CX-67).

Test/docs only. Synthetic DMA traces are generated here (tan d peaks exactly at a chosen grid
temperature); every record is created through today's production API with an explicit unit.
Contract: ``docs/v2/proposals/CL48_DMA_COMPARISON_ACCEPTANCE.md``.

A. **Today** (pass now): what the data model already provides and the CL-46 gaps, characterised.
B. **Oracle**: an independent reference implementation of the comparison contract, run on real
   stored records through ``load_material_source`` (so the contract needs no schema change),
   checked against hand-written expectations, plus mutants.
C. **Adapters**: the same scenarios against production once ``vitrifit2.dma_comparison``
   provides ``compare_dma_sources``; skipped until then.
"""
from __future__ import annotations

import importlib
import json
import math
import statistics

import pytest

from vitrifit2.persistence import VitriFitStore
from vitrifit2.sample_profile import create_measurement, create_specimen
from vitrifit2 import thermal_workflow as tw
from vitrifit2.material_publication import (WORKSPACE_SOURCE_PREFIX, list_material_sources,
                                            load_material_source)
from vitrifit2.material_matrix import create_material_matrix

COLS = {"temperature_c": "T", "storage_modulus": "Ep", "loss_modulus": "Epp"}
FULL = {"frequency_hz": 1, "deformation_mode": "tension", "heating_rate_c_min": 3}


# ------------------------------------------------------------------ synthetic data
def dma(temp, tp):
    tan = 0.05 + 0.8 * math.exp(-((temp - tp) / 8) ** 2)
    ep = 1800 / (1 + math.exp((temp - tp - 5) / 6)) + 5           # MPa
    return ep, ep * tan


def grid(a, b, step=0.5):
    n = int(round(abs(b - a) / step))
    s = step if b > a else -step
    return [round(a + s * i, 4) for i in range(n + 1)]


def csv_bytes(temps, tps, header_lines=()):
    rows = list(header_lines) + ["T,Ep,Epp"]
    for t, tp in zip(temps, tps):
        ep, epp = dma(t, tp)
        rows.append(f"{t!r},{ep!r},{epp!r}")
    return ("\n".join(rows) + "\n").encode()


def ramp_file(tp, *, lo=20.0, hi=150.0):
    temps = grid(lo, hi)
    return csv_bytes(temps, [tp] * len(temps))


def cycle_file():
    """heating 1 (Tp 70) -> cooling (Tp 66) -> heating 2 (Tp 74), one continuous trace."""
    h, c, r = grid(20, 150), grid(150, 20)[1:], grid(20, 150)[1:]
    return csv_bytes(h + c + r, [70.0] * len(h) + [66.0] * len(c) + [74.0] * len(r)), \
        {"heating_1": (0, len(h) - 1), "cooling": (len(h), len(h) + len(c) - 1),
         "heating_2": (len(h) + len(c), len(h) + len(c) + len(r) - 1)}


def analyse(store, mid, data, window=None, *, name="synthetic.csv", parent=None):
    up = tw.attach_thermal_workspace_file(store, mid, name, data)
    n = data.count(b"\n") - 1
    w = window or {"row_start": 0, "row_end": n - 1, "direction": "heating"}
    rec = tw.create_thermal_workspace_analysis(store, mid, up["file_id"], columns=COLS,
                                               reversal_threshold_c=5, window=w,
                                               modulus_unit="MPa", parent_id=parent)
    return WORKSPACE_SOURCE_PREFIX + rec["analysis_id"], up["file_id"]


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    """Project with batch S1 (specimens A, B, C, E, F, G) and batch S2 (specimen D)."""
    store = VitriFitStore(tmp_path_factory.mktemp("cl48") / "data")
    pid = store.create_project("P")
    s1, s2 = store.create_sample(pid, "batch 1"), store.create_sample(pid, "batch 2")
    spec = {k: create_specimen(store, s1, k) for k in "ABCEFGH"}
    spec["D"] = create_specimen(store, s2, "D")
    m = lambda s, cond: create_measurement(store, spec[s], "DMA", "temperature_ramp", cond)
    ref = {}
    ref["A1"], _ = analyse(store, m("A", FULL), ramp_file(70.0))
    ref["A2"], _ = analyse(store, m("A", FULL), ramp_file(71.0))        # repeat acquisition
    ref["B1"], _ = analyse(store, m("B", FULL), ramp_file(72.0))
    ref["C1"], _ = analyse(store, m("C", {**FULL, "frequency_hz": 10}), ramp_file(76.0))
    ref["E1"], _ = analyse(store, m("E", {k: v for k, v in FULL.items() if k != "frequency_hz"}),
                           ramp_file(73.0))
    ref["F1"], _ = analyse(store, m("F", {"frequency": "1 Hz", "deformation_mode": "tension",
                                          "heating_rate_c_min": 3}), ramp_file(73.0))
    ref["H1"], _ = analyse(store, m("H", {**FULL, "frequency_hz": "1 Hz"}), ramp_file(73.0))
    # Frequency only in the raw file header (must never be read into conditions).
    hdr = csv_bytes(grid(20, 150), [73.0] * 261, header_lines=("Frequency,1 Hz", "Mode,Tension"))
    g_mid = m("G", {})
    up = tw.attach_thermal_workspace_file(store, g_mid, "header.csv", hdr)
    rec = tw.create_thermal_workspace_analysis(
        store, g_mid, up["file_id"], columns={"temperature_c": "1", "storage_modulus": "2",
                                              "loss_modulus": "3"},
        reversal_threshold_c=5, modulus_unit="MPa",
        layout={"kind": ".csv", "sheet": None, "first_row": 4, "last_row": 264, "delimiter": ",",
                "decimal_mark": ".", "encoding": "utf-8-sig"},
        window={"row_start": 0, "row_end": 260, "direction": "heating"})
    ref["G1"] = WORKSPACE_SOURCE_PREFIX + rec["analysis_id"]
    ref["D1"], _ = analyse(store, m("D", FULL), ramp_file(74.0))
    # One cycle file of specimen A: heating 1, cooling, heating 2 as three analyses.
    mid = m("A", FULL)
    data, seg = cycle_file()
    up = tw.attach_thermal_workspace_file(store, mid, "cycle.csv", data)
    for key, (a, b) in seg.items():
        rec = tw.create_thermal_workspace_analysis(
            store, mid, up["file_id"], columns=COLS, reversal_threshold_c=5, modulus_unit="MPa",
            window={"row_start": a, "row_end": b,
                    "direction": "cooling" if key == "cooling" else "heating"})
        ref["A3_" + key] = WORKSPACE_SOURCE_PREFIX + rec["analysis_id"]
    # A revision of A1's exact window, and a window that misses the peak (20-50 degC).
    parent = ref["A1"][len(WORKSPACE_SOURCE_PREFIX):]
    a1 = load_material_source(store, ref["A1"])
    rev = tw.create_thermal_workspace_analysis(
        store, a1["measurement_id"], a1["source_file_id"], columns=COLS, reversal_threshold_c=5,
        modulus_unit="MPa", window=a1["config"]["window"], parent_id=parent)
    ref["A1_rev"] = WORKSPACE_SOURCE_PREFIX + rev["analysis_id"]
    ref["B_low"], _ = analyse(store, m("B", FULL), ramp_file(72.0, lo=20.0, hi=50.0))
    return store, ref


# ============================================================== A. today's model
def test_a1_guided_dma_analyses_are_not_in_the_default_comparison_catalog(world):
    """CL-46 P1-2, characterised: guided records are invisible to the comparison catalog."""
    store, ref = world
    assert list_material_sources(store) == []
    ids = {s["analysis_id"] for s in list_material_sources(store, include_workspace=True)}
    assert ref["A1"] in ids and ref["A3_cooling"] in ids


def test_a2_material_matrix_rejects_guided_references_today(world):
    store, ref = world
    with pytest.raises(Exception):
        create_material_matrix(store, "m", [ref["A1"], ref["B1"]], [25.0], 0.5)


def test_a3_conditions_are_stored_verbatim_and_unvalidated_today(world):
    """CL-46 P1-3, characterised: '1 Hz' strings and arbitrary keys are accepted as-is."""
    store, ref = world
    f = load_material_source(store, ref["F1"])
    assert f["measurement_conditions"] == {"frequency": "1 Hz", "deformation_mode": "tension",
                                           "heating_rate_c_min": 3}
    g = load_material_source(store, ref["G1"])
    assert g["measurement_conditions"] == {}                     # the file header is not read


def test_a4_guided_sources_carry_everything_the_contract_needs(world):
    store, ref = world
    s = load_material_source(store, ref["A3_heating_2"])
    assert s["window"]["direction"] == "heating" and s["physical_rows"][0] == s["window"]["csv_line_first"]
    assert {"specimen_id", "sample_id", "measurement_id", "source_file_id", "source_sha256",
            "measurement_conditions", "config", "parent_id"} <= set(s)
    assert s["results"]["tan_delta_peak"]["temperature_c"] == 74.0
    c = load_material_source(store, ref["A3_cooling"])
    assert c["results"]["temperature_c"][0] > c["results"]["temperature_c"][-1]   # acquisition order


# ============================================================== B. oracle
REQUIRED = ("frequency_hz", "deformation_mode", "heating_rate_c_min")
MODES = {"tension", "single_cantilever", "dual_cantilever", "three_point_bending", "shear",
         "compression"}
SCAN_ROLES = {"first_heating", "cooling", "second_heating", "other"}
ORACLE_RULES = {"unknown_blocks": True, "within_batch_only": True, "repeats_once": True}


class Refused(Exception):
    pass


def _condition(conds, key):
    """Canonical typed key or 'not recorded' -- never parse free text or other keys."""
    if key not in conds:
        alt = [k for k in conds if k != key and k.split("_")[0] == key.split("_")[0]]
        return None, ("not_recorded" + (f" (unstructured key '{alt[0]}' not interpreted)" if alt else ""))
    v = conds[key]
    if key == "deformation_mode":
        return (v, "ok") if v in MODES else (None, "invalid")
    ok = isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0
    return (float(v), "ok") if ok else (None, "invalid")


def _metric(src, metric, target, tolerance):
    r = src["results"]
    if metric == "tan_delta_peak_c":
        p = r["tan_delta_peak"]
        if p.get("temperature_c") is None:
            return None, "not_captured", None
        return p["temperature_c"], "available", p["csv_line"]
    temps, ep = r["temperature_c"], r["storage_modulus_pa"]
    d = [abs(t - target) for t in temps]
    best = min(d)
    if best > tolerance + 1e-12:
        return None, "outside_tolerance", None
    if sum(1 for x in d if abs(x - best) <= 1e-12) != 1:
        return None, "ambiguous_nearest", None
    i = d.index(best)
    return ep[i] / 1e6, "available", src["physical_rows"][i]


def oracle_compare(sources, *, metric="tan_delta_peak_c", target_c=None, tolerance_c=0.5,
                   scan_roles=None, repeat_policy=None):
    """Reference implementation of the CL-48 contract (§2 of the proposal)."""
    scan_roles, repeat_policy = scan_roles or {}, repeat_policy or {}
    refs = [s["analysis_id"] for s in sources]
    if len(set(refs)) != len(refs):
        raise Refused("duplicate analysis")
    acq = [(s["source_file_id"], s["window"]["row_start"], s["window"]["row_end"]) for s in sources]
    if len(set(acq)) != len(acq):
        raise Refused("same acquisition window selected twice (revisions of one window)")
    if any(s["technique"] != "DMA" or s["method"] != "temperature_ramp" for s in sources):
        raise Refused("DMA temperature-ramp analyses only")
    for (f1, *_), s1 in zip(acq, sources):
        for (f2, *_), s2 in zip(acq, sources):
            if s1 is not s2 and f1 == f2 and scan_roles.get(s1["analysis_id"]) and \
                    scan_roles.get(s1["analysis_id"]) == scan_roles.get(s2["analysis_id"]):
                raise Refused("two windows of one file cannot share a scan role")
    rows, blocking = [], []
    status_by_key = {k: [] for k in REQUIRED}
    for s in sources:
        conds = {k: _condition(s["measurement_conditions"], k) for k in REQUIRED}
        for k, (v, st) in conds.items():
            status_by_key[k].append((v, st))
        value, status, line = _metric(s, metric, target_c, tolerance_c)
        rows.append({"analysis_id": s["analysis_id"], "specimen_id": s["specimen_id"],
                     "batch_id": s["sample_id"], "direction": s["window"]["direction"],
                     "scan_role": scan_roles.get(s["analysis_id"], "not_recorded"),
                     "conditions": {k: (v if st == "ok" else st) for k, (v, st) in conds.items()},
                     "value": value, "status": status, "physical_line": line})
    for k, pairs in status_by_key.items():
        states = {st for _, st in pairs}
        if states != {"ok"}:
            if ORACLE_RULES["unknown_blocks"]:
                blocking += [f"{'invalid' if st == 'invalid' else 'not_recorded'}:{k}"
                             for st in states if st != "ok"]
        elif len({v for v, _ in pairs}) > 1:
            blocking.append(f"mismatch:{k}")
    if len({r["direction"] for r in rows}) > 1:
        blocking.append("mismatch:direction")
    roles = {r["scan_role"] for r in rows}
    if "not_recorded" in roles:
        blocking.append("not_recorded:scan_role")
    elif len(roles) > 1:
        blocking.append("mismatch:scan_role")
    if len({r["batch_id"] for r in rows}) > 1 and ORACLE_RULES["within_batch_only"]:
        blocking.append("cross_batch_requires_material")
    by_spec = {}
    for r in rows:
        by_spec.setdefault(r["specimen_id"], []).append(r)
    specimen_values, excluded = {}, []
    for sid, rs in by_spec.items():
        if len(rs) > 1 and ORACLE_RULES["repeats_once"]:
            pol = repeat_policy.get(sid)
            if pol is None:
                blocking.append(f"unresolved_repeats:{sid}")
                continue
            if pol[0] == "choose":
                rs = [r for r in rs if r["analysis_id"] == pol[1]]
        avail = [r for r in rs if r["status"] == "available"]
        excluded += [(r["analysis_id"], r["status"]) for r in rs if r["status"] != "available"]
        if avail:
            specimen_values[sid] = statistics.fmean(r["value"] for r in avail)
    if not ORACLE_RULES["repeats_once"]:
        specimen_values = {r["analysis_id"]: r["value"] for r in rows if r["status"] == "available"}
    summary = None
    if not blocking and len(specimen_values) < 2:
        blocking.append("fewer_than_two_specimens")
    if not blocking:
        vals = list(specimen_values.values())
        summary = {"level": "within_batch", "statistical_unit": "specimen",
                   "n_specimens": len(vals), "n_batches": 1, "mean": statistics.fmean(vals),
                   "sd": statistics.stdev(vals), "dispersion": "sample SD across specimens (n-1)",
                   "n_selected_analyses": len(rows), "excluded": excluded}
    return {"rows": rows, "blocking": sorted(set(blocking)), "eligible_for_mean": not blocking,
            "summary": summary}


def _srcs(store, ref, *keys):
    return [load_material_source(store, ref[k]) for k in keys]


def _first(store, ref, *keys):
    return {"scan_roles": {ref[k]: "first_heating" for k in keys}}


# Hand-written expectations: (refs, kwargs, blocking set or "refused:<text>", mean, n)
def _sid(world, label):
    store, ref = world
    return {"A": load_material_source(store, ref["A1"])["specimen_id"]}[label]


SCENARIOS = {
    "two_specimens_one_batch": (("A1", "B1"), {}, set(), 71.0, 2),
    "repeat_unresolved": (("A1", "A2", "B1"), {}, {"unresolved_repeats:A"}, None, None),
    "repeat_mean_of_k": (("A1", "A2", "B1"), {"repeat_policy": {"A": ("mean",)}}, set(), 71.25, 2),
    "repeat_choose_one": (("A1", "A2", "B1"), {"repeat_policy": {"A": ("choose", "A2")}}, set(), 71.5, 2),
    "frequency_mismatch": (("A1", "C1"), {}, {"mismatch:frequency_hz"}, None, None),
    "frequency_missing": (("A1", "E1"), {}, {"not_recorded:frequency_hz"}, None, None),
    "frequency_unstructured": (("A1", "F1"), {}, {"not_recorded:frequency_hz"}, None, None),
    "frequency_only_in_file_header": (("A1", "G1"), {}, {"not_recorded:frequency_hz",
                                                          "not_recorded:deformation_mode",
                                                          "not_recorded:heating_rate_c_min"}, None, None),
    "frequency_typed_as_text": (("A1", "H1"), {}, {"invalid:frequency_hz"}, None, None),
    "cross_batch": (("A1", "D1"), {}, {"cross_batch_requires_material"}, None, None),
    "single_specimen": (("A1",), {}, {"fewer_than_two_specimens"}, None, None),
    "heating_vs_cooling": (("A3_heating_1", "A3_cooling"),
                           {"scan_roles": {"A3_heating_1": "first_heating", "A3_cooling": "cooling"},
                            "repeat_policy": {"A": ("mean",)}},
                           {"mismatch:direction", "mismatch:scan_role"}, None, None),
    "first_vs_second_heating_undeclared": (("A3_heating_1", "A3_heating_2"),
                                           {"undeclared_roles": True, "repeat_policy": {"A": ("mean",)}},
                                           {"not_recorded:scan_role"}, None, None),
    "scan_role_undeclared_blocks_mean": (("A1", "B1"), {"undeclared_roles": True},
                                         {"not_recorded:scan_role"}, None, None),
    "first_vs_second_heating_declared": (("A3_heating_1", "A3_heating_2"),
                                         {"scan_roles": {"A3_heating_1": "first_heating",
                                                         "A3_heating_2": "second_heating"},
                                          "repeat_policy": {"A": ("mean",)}},
                                         {"mismatch:scan_role"}, None, None),
    "same_file_same_role": (("A3_heating_1", "A3_heating_2"),
                            {"scan_roles": {"A3_heating_1": "first_heating",
                                            "A3_heating_2": "first_heating"}},
                            "refused:share a scan role", None, None),
    "duplicate_ref": (("A1", "A1"), {}, "refused:duplicate", None, None),
    "revision_of_same_window": (("A1", "A1_rev"), {}, "refused:same acquisition", None, None),
    "peak_not_captured_is_excluded": (("A1", "B1", "B_low"), {"repeat_policy": {"B": ("mean",)}},
                                      set(), 71.0, 2),
}


def _resolve(world, keys, kw):
    store, ref = world
    srcs = [load_material_source(store, ref[k]) for k in keys]
    spec = {lab: load_material_source(store, ref[k])["specimen_id"]
            for lab, k in (("A", "A1"), ("B", "B1"))}
    kw = dict(kw)
    if kw.pop("undeclared_roles", False):
        pass
    elif "scan_roles" not in kw:          # the user declared every analysis a first heating
        kw["scan_roles"] = {k: "first_heating" for k in keys}
    if "repeat_policy" in kw:
        kw["repeat_policy"] = {spec[s]: ((p[0], ref[p[1]]) if p[0] == "choose" else p)
                               for s, p in kw["repeat_policy"].items()}
    if "scan_roles" in kw:
        kw["scan_roles"] = {ref[k]: v for k, v in kw["scan_roles"].items()}
    return srcs, kw, {v: k for k, v in spec.items()}


def _expect(world, name, run):
    keys, kw, blocking, mean, n = SCENARIOS[name]
    srcs, kw, names = _resolve(world, keys, kw)
    if isinstance(blocking, str):
        with pytest.raises((Refused, ValueError), match=blocking.split(":", 1)[1] if run is oracle_compare else None):
            run(srcs, **kw)
        return None
    out = run(srcs, **kw)
    got = {b.split(":")[0] + ":" + names.get(b.split(":", 1)[1], b.split(":", 1)[1])
           if ":" in b else b for b in out["blocking"]}
    assert got == blocking
    assert out["eligible_for_mean"] is (not blocking)
    if mean is None:
        assert out["summary"] is None
    else:
        assert out["summary"]["mean"] == pytest.approx(mean, abs=1e-12)
        assert out["summary"]["n_specimens"] == n and out["summary"]["n_batches"] == 1
        assert out["summary"]["statistical_unit"] == "specimen"
        assert out["summary"]["level"] == "within_batch"
    return out


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_b1_oracle_matches_hand_written_scenarios(world, name):
    _expect(world, name, oracle_compare)


def test_b2_side_by_side_rows_always_shown_with_unknowns_explicit(world):
    store, ref = world
    out = oracle_compare(_srcs(store, ref, "A1", "E1", "C1"), **_first(store, ref, "A1", "E1", "C1"))
    assert [r["value"] for r in out["rows"]] == [70.0, 73.0, 76.0]          # every source shown
    assert out["rows"][1]["conditions"]["frequency_hz"] == "not_recorded"
    assert out["rows"][2]["conditions"]["frequency_hz"] == 10.0
    assert out["summary"] is None                                         # but no mean


def test_b3_unstructured_keys_are_named_not_interpreted(world):
    store, ref = world
    row = oracle_compare(_srcs(store, ref, "A1", "F1"))["rows"][1]
    assert row["conditions"]["frequency_hz"] == "not_recorded (unstructured key 'frequency' not interpreted)"


def test_b4_modulus_at_target_uses_the_nearest_measured_row_only(world):
    store, ref = world
    roles = _first(store, ref, "A1", "B1")
    out = oracle_compare(_srcs(store, ref, "A1", "B1"), metric="storage_modulus_mpa", target_c=25.0, **roles)
    for r, tp in zip(out["rows"], (70.0, 72.0)):
        assert r["value"] == pytest.approx(dma(25.0, tp)[0], rel=1e-12) and r["physical_line"] == 12
    out = oracle_compare(_srcs(store, ref, "A1", "B1"), metric="storage_modulus_mpa", target_c=25.2,
                         tolerance_c=0.1, **roles)
    assert {r["status"] for r in out["rows"]} == {"outside_tolerance"}
    assert "fewer_than_two_specimens" in out["blocking"]                  # no values -> no mean
    out = oracle_compare(_srcs(store, ref, "A1", "B1"), metric="storage_modulus_mpa", target_c=25.25,
                         tolerance_c=0.5, **roles)
    assert {r["status"] for r in out["rows"]} == {"ambiguous_nearest"}    # never an arbitrary pick


def test_b5_excluded_values_are_listed_and_n_counts_specimens(world):
    out = _expect(world, "peak_not_captured_is_excluded", oracle_compare)
    assert len(out["summary"]["excluded"]) == 1 and out["summary"]["excluded"][0][1] == "not_captured"
    assert out["summary"]["n_selected_analyses"] == 3 and out["summary"]["n_specimens"] == 2


def test_b6_mean_and_sd_are_the_plain_statistics_of_specimen_values(world):
    out = _expect(world, "repeat_mean_of_k", oracle_compare)
    assert out["summary"]["sd"] == pytest.approx(statistics.stdev([70.5, 72.0]), abs=1e-12)


@pytest.mark.parametrize("mutant", ["unknown_blocks", "within_batch_only", "repeats_once"])
def test_b7_oracle_mutants_are_killed(world, monkeypatch, mutant):
    monkeypatch.setitem(ORACLE_RULES, mutant, False)
    failures = 0
    for name in SCENARIOS:
        try:
            _expect(world, name, oracle_compare)
        except (AssertionError, pytest.fail.Exception):
            failures += 1
    assert failures > 0


# ============================================================== C. adapters
def _production():
    try:
        mod = importlib.import_module("vitrifit2.dma_comparison")
    except ImportError:
        return None
    return getattr(mod, "compare_dma_sources", None)


needs_impl = pytest.mark.skipif(_production() is None,
                                reason="CX-67 DMA comparison (vitrifit2.dma_comparison) not implemented")


@needs_impl
@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_c1_production_matches_the_scenarios(world, name):
    _expect(world, name, _production())


@needs_impl
def test_c2_production_never_mutates_records(world):
    store, ref = world
    before = [load_material_source(store, ref[k]) for k in ("A1", "B1")]
    _production()(before)
    assert [load_material_source(store, ref[k]) for k in ("A1", "B1")] == before
