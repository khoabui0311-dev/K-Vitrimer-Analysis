"""CL-50 rheology and tensile scientific safety: independent acceptance tests (test/docs only).

Contract and findings: docs/v2/proposals/CL50_RHEOLOGY_TENSILE_SAFETY.md
Fixtures (synthetic, analytic): docs/v2/acceptance/fixtures/cl50/ (regenerate with make_fixtures.py)

  A  current safe behaviour that must not regress
  B  strict-xfail contracts for the findings (they XPASS -> fail once fixed; then remove the marker)
  C  saved-record compatibility guards (pass today and must keep passing after any fix)
  D  reference oracle for header unit tokens (proposed contradiction check) with killed mutants
"""
import csv
import io
import json
import math
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vitrifit2.api import app, get_store
from vitrifit2.material_publication import load_material_source, material_panel
from vitrifit2.network_density import network_trace
from vitrifit2.rheology_history import compare_rheology_analyses, reanalyze_rheology_file
from vitrifit2.rheology_workflow import analyze_rheology_csv, get_rheology_analysis
from vitrifit2.sample_profile import create_measurement, create_specimen
from vitrifit2.tensile_workflow import get_tensile_analysis, import_tensile_csv

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "docs" / "v2" / "acceptance" / "fixtures" / "cl50"
MANIFEST = json.loads((FIX / "manifest.json").read_text(encoding="utf-8"))
MX, LVR, TEN = MANIFEST["maxwell"], MANIFEST["lvr"], MANIFEST["tensile"]
FREQ_COLS = lambda f, gp="Gp", gpp="Gpp": {"frequency": f, "storage_modulus": gp, "loss_modulus": gpp}
UI_DEFAULT_KEYS = ["temperature_c", "geometry_id", "material_state_id"]   # SampleProfile.tsx default
GEOMETRY = {"gauge_length_mm": "20", "width_mm": "4", "thickness_mm": "2"}


def raw(name):
    return (FIX / name).read_bytes()


# ------------------------------------------------------------------ harness
@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path / "vitrifit"))
    client = TestClient(app)
    store = get_store()
    project = store.create_project("Synthetic")
    sample = store.create_sample(project, "Material A")
    specimen = create_specimen(store, sample, "Specimen 1")

    class Env:
        pass
    e = Env()
    e.client, e.store, e.specimen = client, store, specimen
    e.measure = lambda technique, method, conditions=None: create_measurement(
        store, specimen, technique, method, conditions or {})
    return e


def rheo_post(e, mid, fixture, method, columns, **units):
    data = {"method": method, "columns_json": json.dumps(columns), **units}
    return e.client.post(f"/api/v2/measurements/{mid}/rheology/import",
                         files={"file": (fixture, raw(fixture), "text/csv")}, data=data)


def tensile_post(e, mid, fixture, columns, **form):
    data = {"columns_json": json.dumps(columns), **form}
    return e.client.post(f"/api/v2/measurements/{mid}/tensile/import",
                         files={"file": (fixture, raw(fixture), "text/csv")}, data=data)


def amp(e, conditions, unit="Pa"):
    return analyze_rheology_csv(e.store, e.measure("Rheology", "amplitude_sweep", conditions), "amp.csv",
                                raw("amp_lvr_percent.csv"), method="amplitude_sweep",
                                columns={"strain_percent": "strain_pct", "storage_modulus": "Gp"}, modulus_unit=unit)


def refused(response):
    return response.status_code == 422


# ============================================================ A. current safe behaviour
def test_a1_hz_and_rad_s_give_the_same_analytic_crossover(env):
    hz = rheo_post(env, env.measure("Rheology", "frequency_sweep"), "freq_maxwell_hz.csv", "frequency_sweep",
                   FREQ_COLS("f_Hz"), frequency_unit="Hz", modulus_unit="Pa")
    rad = rheo_post(env, env.measure("Rheology", "frequency_sweep"), "freq_maxwell_rad_s.csv", "frequency_sweep",
                    FREQ_COLS("omega_rad_s"), frequency_unit="rad/s", modulus_unit="Pa")
    assert hz.status_code == rad.status_code == 201, hz.text + rad.text
    for r in (hz.json(), rad.json()):
        (w,) = r["results"]["crossover_angular_frequency_rad_s"]
        (f,) = r["results"]["crossover_frequency_hz"]
        assert w == pytest.approx(MX["crossover_rad_s"], rel=1e-9)
        assert f == pytest.approx(MX["crossover_hz"], rel=1e-9)
    assert hz.json()["results"]["angular_frequency_rad_s"] == pytest.approx(
        rad.json()["results"]["angular_frequency_rad_s"], rel=1e-12)
    assert hz.json()["config"]["frequency_unit"] == "Hz" and rad.json()["config"]["frequency_unit"] == "rad/s"


def test_a2_kpa_input_is_stored_in_pa(env):
    pa = rheo_post(env, env.measure("Rheology", "frequency_sweep"), "freq_maxwell_hz.csv", "frequency_sweep",
                   FREQ_COLS("f_Hz"), frequency_unit="Hz", modulus_unit="Pa").json()
    kpa = rheo_post(env, env.measure("Rheology", "frequency_sweep"), "freq_maxwell_kpa.csv", "frequency_sweep",
                    FREQ_COLS("f_Hz", "Gp_kPa", "Gpp_kPa"), frequency_unit="Hz", modulus_unit="kPa").json()
    for key in ("storage_modulus_pa", "loss_modulus_pa", "complex_viscosity_pa_s"):
        assert kpa["results"][key] == pytest.approx(pa["results"][key], rel=1e-12)


@pytest.mark.parametrize("units", [
    {"frequency_unit": "kHz", "modulus_unit": "Pa"}, {"frequency_unit": "hz", "modulus_unit": "Pa"},
    {"frequency_unit": "rad/sec", "modulus_unit": "Pa"},
    {"frequency_unit": "Hz", "modulus_unit": "GPa"}, {"frequency_unit": "Hz", "modulus_unit": "mpa"},
    {"frequency_unit": "Hz", "modulus_unit": "mPa"}])
def test_a3_unknown_or_miscased_units_are_refused_and_nothing_is_saved(env, units):
    mid = env.measure("Rheology", "frequency_sweep")
    assert refused(rheo_post(env, mid, "freq_maxwell_hz.csv", "frequency_sweep", FREQ_COLS("f_Hz"), **units))
    assert env.client.get(f"/api/v2/measurements/{mid}/rheology/analyses").json() == []


def test_a4_tensile_with_explicit_geometry_recovers_analytic_modulus(env):
    r = tensile_post(env, env.measure("Tensile", "tensile_test"), "tensile_linear_n_mm.csv",
                     {"displacement_mm": "extension_mm", "force_n": "load_N"}, **GEOMETRY)
    assert r.status_code == 201, r.text
    res, cfg = r.json()["results"], r.json()["config"]
    assert res["youngs_modulus_mpa"] == pytest.approx(TEN["youngs_modulus_mpa"], rel=1e-9)
    assert res["modulus_fit_r2"] == pytest.approx(1.0, abs=1e-12)
    assert res["max_engineering_stress_mpa"] == pytest.approx(TEN["max_engineering_stress_mpa"], rel=1e-12)
    assert (cfg["gauge_length_mm"], cfg["width_mm"], cfg["thickness_mm"]) == (20, 4, 2)
    assert (cfg["displacement_unit"], cfg["force_unit"]) == ("mm", "N")


@pytest.mark.parametrize("missing", ["gauge_length_mm", "width_mm", "thickness_mm"])
def test_a5_tensile_geometry_is_required_by_the_api(env, missing):
    form = {k: v for k, v in GEOMETRY.items() if k != missing}
    mid = env.measure("Tensile", "tensile_test")
    assert refused(tensile_post(env, mid, "tensile_linear_n_mm.csv",
                                {"displacement_mm": "extension_mm", "force_n": "load_N"}, **form))
    assert env.client.get(f"/api/v2/measurements/{mid}/tensile/analyses").json() == []


@pytest.mark.parametrize("bad", ["0", "-2", "nan", "inf"])
def test_a5b_non_physical_geometry_is_refused(env, bad):
    r = tensile_post(env, env.measure("Tensile", "tensile_test"), "tensile_linear_n_mm.csv",
                     {"displacement_mm": "extension_mm", "force_n": "load_N"}, **{**GEOMETRY, "thickness_mm": bad})
    assert refused(r)


def test_a6_lvr_departure_matches_analytic_strain_in_percent(env):
    res = get_rheology_analysis(env.store, amp(env, {}))["results"]
    assert res["status"] == "departure_detected"
    assert res["highest_measured_in_range_strain_percent"] < LVR["departure_5pct_percent"] <= res["first_departure_strain_percent"]
    assert res["plateau_modulus_pa"] == pytest.approx(LVR["plateau_pa"], rel=1e-3)


def test_a7_reanalysis_appends_and_never_rewrites(env):
    first = amp(env, {}, unit="Pa")
    before = get_rheology_analysis(env.store, first)
    second = reanalyze_rheology_file(env.store, first, departure_fraction=0.10)
    assert second != first
    assert get_rheology_analysis(env.store, first) == before
    after = get_rheology_analysis(env.store, second)
    assert after["file_id"] == before["file_id"] and after["source_sha256"] == before["source_sha256"]
    assert after["config"]["modulus_unit"] == "Pa" and after["config"]["departure_fraction"] == 0.10


def test_a8_missing_or_different_conditions_are_never_matched(env):
    a = amp(env, {"temperature_c": 25, "frequency_hz": 1})
    b = amp(env, {"temperature_c": 25})
    c = amp(env, {"temperature_c": 40, "frequency_hz": 1})
    assert compare_rheology_analyses(env.store, [a, b], required_condition_keys=["frequency_hz"])["status"] == "incompatible_conditions"
    assert compare_rheology_analyses(env.store, [a, c], required_condition_keys=["temperature_c"])["status"] == "incompatible_conditions"
    both = compare_rheology_analyses(env.store, [a, c], required_condition_keys=["frequency_hz"])
    assert both["status"] == "conditions_matched" and len(both["analyses"]) == 2   # every source retained


def test_a9_up_down_sweep_with_repeated_frequencies_is_refused_not_merged(env):
    r = rheo_post(env, env.measure("Rheology", "frequency_sweep"), "freq_updown_hz.csv", "frequency_sweep",
                  FREQ_COLS("f_Hz"), frequency_unit="Hz", modulus_unit="Pa")
    assert refused(r)


# ============================================================ B. contracts for the findings
xfail = lambda reason: pytest.mark.xfail(strict=True, reason=reason)


@xfail("P1-1: frequency unit silently defaults to Hz (API Form default and UI pre-selection)")
def test_b1_frequency_sweep_requires_an_explicit_frequency_unit(env):
    r = rheo_post(env, env.measure("Rheology", "frequency_sweep"), "freq_maxwell_plain.csv", "frequency_sweep",
                  FREQ_COLS("freq"), modulus_unit="Pa")
    assert refused(r), f"accepted with frequency_unit={r.json().get('config', {}).get('frequency_unit')}"


@xfail("P1-1: a header that declares rad/s is accepted as Hz (crossover 2π too high)")
def test_b2_frequency_header_unit_contradicting_the_choice_is_refused(env):
    r = rheo_post(env, env.measure("Rheology", "frequency_sweep"), "freq_maxwell_rad_s.csv", "frequency_sweep",
                  FREQ_COLS("omega_rad_s"), frequency_unit="Hz", modulus_unit="Pa")
    assert refused(r), f"crossover saved at {r.json()['results']['crossover_angular_frequency_rad_s']} rad/s (true 10)"


@xfail("P1-2: rheology modulus unit silently defaults to Pa when omitted at the API")
@pytest.mark.parametrize("method,fixture,columns", [
    ("frequency_sweep", "freq_maxwell_hz.csv", FREQ_COLS("f_Hz")),
    ("amplitude_sweep", "amp_lvr_percent.csv", {"strain_percent": "strain_pct", "storage_modulus": "Gp"})])
def test_b3_rheology_requires_an_explicit_modulus_unit(env, method, fixture, columns):
    units = {"frequency_unit": "Hz"} if method == "frequency_sweep" else {}
    assert refused(rheo_post(env, env.measure("Rheology", method), fixture, method, columns, **units))


@xfail("P1-1/P1-2: an EMPTY unit field (the UI 'Choose unit' placeholder) becomes the Hz/Pa default")
@pytest.mark.parametrize("method,fixture,columns,units", [
    ("frequency_sweep", "freq_maxwell_hz.csv", FREQ_COLS("f_Hz"), {"frequency_unit": "", "modulus_unit": "Pa"}),
    ("frequency_sweep", "freq_maxwell_hz.csv", FREQ_COLS("f_Hz"), {"frequency_unit": "Hz", "modulus_unit": ""}),
    ("amplitude_sweep", "amp_lvr_percent.csv", {"strain_percent": "strain_pct", "storage_modulus": "Gp"},
     {"modulus_unit": ""})])
def test_b3b_empty_unit_field_is_refused_not_defaulted(env, method, fixture, columns, units):
    r = rheo_post(env, env.measure("Rheology", method), fixture, method, columns, **units)
    assert refused(r), f"saved with {r.json().get('config', {}).get('frequency_unit')}/{r.json().get('config', {}).get('modulus_unit')}"


@xfail("P1-2: a header that declares MPa is accepted as Pa (moduli 1e6 too low; propagates to network density)")
@pytest.mark.parametrize("method,fixture,columns,units", [
    ("frequency_sweep", "freq_maxwell_mpa_header.csv", FREQ_COLS("f_Hz", "Gp_MPa", "Gpp_MPa"), {"frequency_unit": "Hz"}),
    ("amplitude_sweep", "amp_lvr_mpa_header.csv", {"strain_percent": "strain_pct", "storage_modulus": "Gp_MPa"}, {})])
def test_b4_modulus_header_unit_contradicting_the_choice_is_refused(env, method, fixture, columns, units):
    assert refused(rheo_post(env, env.measure("Rheology", method), fixture, method, columns, modulus_unit="Pa", **units))


@xfail("P1-2: tensile force/displacement are hard-wired to N/mm; kN or m headers are accepted silently")
@pytest.mark.parametrize("fixture,columns", [
    ("tensile_linear_kn_mm.csv", {"displacement_mm": "extension_mm", "force_n": "load_kN"}),
    ("tensile_linear_n_m.csv", {"displacement_mm": "extension_m", "force_n": "load_N"})])
def test_b5_tensile_units_are_explicit_or_contradictions_refused(env, fixture, columns):
    r = tensile_post(env, env.measure("Tensile", "tensile_test"), fixture, columns, **GEOMETRY)
    if r.status_code == 201:      # acceptable only if the true unit was recorded and converted correctly
        res = r.json()["results"]
        assert res["max_engineering_stress_mpa"] == pytest.approx(TEN["max_engineering_stress_mpa"], rel=1e-9)
        assert res["youngs_modulus_mpa"] == pytest.approx(TEN["youngs_modulus_mpa"], rel=1e-9)
    else:
        assert refused(r)


@xfail("P2-3: strain is assumed to be percent; a fractional-strain header is accepted (LVR limit 100x low)")
def test_b6_fractional_strain_header_mapped_as_percent_is_refused(env):
    r = rheo_post(env, env.measure("Rheology", "amplitude_sweep"), "amp_lvr_fraction.csv", "amplitude_sweep",
                  {"strain_percent": "strain_fraction", "storage_modulus": "Gp"}, modulus_unit="Pa")
    assert refused(r)


@xfail("P2-2: comparison 'conditions_matched' depends only on caller keys; UI default omits frequency_hz/strain")
@pytest.mark.parametrize("method,key,values", [
    ("amplitude_sweep", "frequency_hz", (1, 10)),
    ("frequency_sweep", "strain_percent", (0.1, 50))])
def test_b7_method_specific_conditions_are_always_compared(env, method, key, values):
    base = {"temperature_c": 25, "geometry_id": "plate-8mm", "material_state_id": "cured"}
    ids = []
    for v in values:
        mid = env.measure("Rheology", method, {**base, key: v})
        if method == "amplitude_sweep":
            ids.append(analyze_rheology_csv(env.store, mid, "a.csv", raw("amp_lvr_percent.csv"), method=method,
                       columns={"strain_percent": "strain_pct", "storage_modulus": "Gp"}, modulus_unit="Pa"))
        else:
            ids.append(analyze_rheology_csv(env.store, mid, "f.csv", raw("freq_maxwell_hz.csv"), method=method,
                       columns=FREQ_COLS("f_Hz"), frequency_unit="Hz", modulus_unit="Pa"))
    try:
        out = compare_rheology_analyses(env.store, ids, required_condition_keys=UI_DEFAULT_KEYS)
    except ValueError:
        return                                                  # refusing is also acceptable
    assert out["status"] != "conditions_matched"
    assert key in out["mismatched_or_missing_keys"]


@xfail("P3-1: condition equality uses Python ==, so true == 1 and 1 == 1.0 == True match")
def test_b8_boolean_condition_never_equals_a_number(env):
    a, b = amp(env, {"frequency_hz": True}), amp(env, {"frequency_hz": 1})
    assert compare_rheology_analyses(env.store, [a, b], required_condition_keys=["frequency_hz"])["status"] != "conditions_matched"


def _data_rows(name):
    return list(csv.reader(io.StringIO(raw(name).decode())))[1:]


@xfail("P2-4: frequency-sweep results are re-sorted without physical source-row references")
def test_b9_frequency_sweep_results_keep_physical_source_rows(env):
    aid = analyze_rheology_csv(env.store, env.measure("Rheology", "frequency_sweep"), "d.csv",
                               raw("freq_maxwell_descending_hz.csv"), method="frequency_sweep",
                               columns=FREQ_COLS("f_Hz"), frequency_unit="Hz", modulus_unit="Pa")
    res = get_rheology_analysis(env.store, aid)["results"]
    rows = res.get("source_rows", res.get("source_row_numbers"))
    assert isinstance(rows, list) and len(rows) == len(res["angular_frequency_rad_s"])
    data = _data_rows("freq_maxwell_descending_hz.csv")
    # Accept 0-based data index, 1-based data index or 1-based file line (header = line 1); must be one convention.
    ok = [o for o in (0, 1, 2) if all(0 <= r - o < len(data) and
          float(data[r - o][0]) * 2 * math.pi == pytest.approx(w, rel=1e-12)
          for r, w in zip(rows, res["angular_frequency_rad_s"]))]
    assert ok, "source rows must point at the CSV rows that produced each stored point"


@xfail("P3-2: a tensile import whose force and displacement are all non-positive (compression) is accepted")
def test_b10_compression_data_is_not_accepted_as_tensile(env):
    r = tensile_post(env, env.measure("Tensile", "tensile_test"), "tensile_compression.csv",
                     {"displacement_mm": "extension_mm", "force_n": "load_N"}, **GEOMETRY)
    assert refused(r)


@xfail("P3-3: re-analysis of a record lacking modulus_unit raises KeyError, surfaced as HTTP 404")
def test_b11_reanalysis_of_a_unitless_record_is_a_clear_422(env):
    aid = amp(env, {})
    with env.store._db() as db:
        cfg = json.loads(db.execute("SELECT config_json FROM v2_measurement_analyses WHERE id=?", (aid,)).fetchone()[0])
        cfg.pop("modulus_unit")
        db.execute("UPDATE v2_measurement_analyses SET config_json=? WHERE id=?", (json.dumps(cfg), aid))
    r = env.client.post(f"/api/v2/rheology/analyses/{aid}/reanalyze", json={})
    assert r.status_code == 422 and "unit" in r.text.lower()


UI = ROOT / "vitrifit2" / "web" / "src" / "SampleProfile.tsx"


def _initial_state(setter):
    m = re.search(r"\[\w+,%s\]=useState\(([^)]*)\)" % re.escape(setter), UI.read_text(encoding="utf-8"))
    if not m:
        pytest.skip(f"{setter} not found in SampleProfile.tsx; re-point this static check to the CX form")
    return m.group(1).strip()


@xfail("P1-3: tensile geometry inputs are pre-filled (10/2/1 mm) so stress can be computed from placeholders")
@pytest.mark.parametrize("setter", ["setGaugeLength", "setWidth", "setThickness"])
def test_b12_ui_tensile_geometry_starts_empty(setter):
    assert _initial_state(setter) in ('""', "''", "null", "undefined", "")


@xfail("P1-1: UI frequency unit is pre-selected as Hz with no 'Choose unit' option")
def test_b13_ui_frequency_unit_starts_unselected():
    assert _initial_state("setFrequencyUnit") in ('""', "''", "null", "undefined", "")


# ============================================================ C. saved-record compatibility
LEGACY_RHEO_KEYS = {"columns", "frequency_unit", "modulus_unit", "plateau_points", "departure_fraction", "max_plateau_cv"}
LEGACY_TENSILE_KEYS = {"columns", "gauge_length_mm", "width_mm", "thickness_mm", "modulus_fit_strain_min",
                       "modulus_fit_strain_max", "calculate_true", "displacement_unit", "force_unit"}


def _force_legacy_shape(store, aid, keys):
    """Rewrite config_json to exactly today's key set, as any already-saved record has it."""
    with store._db() as db:
        cfg = json.loads(db.execute("SELECT config_json FROM v2_measurement_analyses WHERE id=?", (aid,)).fetchone()[0])
        legacy = {k: cfg[k] for k in keys}
        db.execute("UPDATE v2_measurement_analyses SET config_json=? WHERE id=?", (json.dumps(legacy), aid))
    return legacy


def test_c1_legacy_rheology_records_read_back_verbatim_and_reanalyse_in_their_stored_unit(env):
    aid = analyze_rheology_csv(env.store, env.measure("Rheology", "amplitude_sweep"), "a.csv",
                               raw("amp_lvr_percent.csv"), method="amplitude_sweep",
                               columns={"strain_percent": "strain_pct", "storage_modulus": "Gp"}, modulus_unit="kPa")
    results = get_rheology_analysis(env.store, aid)["results"]
    legacy = _force_legacy_shape(env.store, aid, LEGACY_RHEO_KEYS)
    got = get_rheology_analysis(env.store, aid)
    assert got["config"] == legacy and got["results"] == results     # never reinterpreted on read
    new = get_rheology_analysis(env.store, reanalyze_rheology_file(env.store, aid))
    assert new["config"]["modulus_unit"] == "kPa"                     # stored unit wins, never a new default
    assert new["results"]["plateau_modulus_pa"] == pytest.approx(LVR["plateau_pa"] * 1e3, rel=1e-3)


def test_c2_legacy_frequency_sweep_feeds_network_density_unchanged(env):
    aid = analyze_rheology_csv(env.store, env.measure("Rheology", "frequency_sweep"), "f.csv",
                               raw("freq_maxwell_rad_s.csv"), method="frequency_sweep",
                               columns=FREQ_COLS("omega_rad_s"), frequency_unit="rad/s", modulus_unit="Pa")
    before = network_trace(env.store, aid)
    _force_legacy_shape(env.store, aid, LEGACY_RHEO_KEYS)
    after = network_trace(env.store, aid)
    assert after["x"] == before["x"] and after["storage_modulus_pa"] == before["storage_modulus_pa"]
    assert min(after["x"]) == pytest.approx(0.1 / (2 * math.pi), rel=1e-12)     # Hz axis from stored rad/s


def test_c3_legacy_tensile_records_read_back_verbatim_and_plot_unchanged(env):
    aid = import_tensile_csv(env.store, env.measure("Tensile", "tensile_test"), "t.csv", raw("tensile_linear_n_mm.csv"),
                             columns={"displacement_mm": "extension_mm", "force_n": "load_N"},
                             gauge_length_mm=20.0, width_mm=4.0, thickness_mm=2.0)
    results = get_tensile_analysis(env.store, aid)["results"]
    legacy = _force_legacy_shape(env.store, aid, LEGACY_TENSILE_KEYS)
    got = get_tensile_analysis(env.store, aid)
    assert got["config"] == legacy and got["results"] == results
    panel = material_panel("tensile_engineering", [load_material_source(env.store, aid)])
    assert max(panel["ys"][0]) == pytest.approx(TEN["max_engineering_stress_mpa"], rel=1e-12)


# ============================================================ D. header unit token oracle
RULES = {"case_sensitive": True, "underscore_boundary": True, "brackets": True}
UNITS = {"Hz": "Hz", "kHz": "kHz", "rad/s": "rad/s", "rad_s": "rad/s", "Pa": "Pa", "kPa": "kPa", "MPa": "MPa",
         "GPa": "GPa", "mPa": "mPa", "N": "N", "kN": "kN", "mm": "mm", "m": "m", "%": "%", "pct": "%",
         "fraction": "fraction", "-": "fraction", "mm/mm": "fraction"}


def header_unit(header):
    """Unit declared by a header, or None. Only declared units count; nothing is guessed from names."""
    h = header.strip()
    table = UNITS if RULES["case_sensitive"] else {k.lower(): v for k, v in UNITS.items()}
    norm = (lambda t: t) if RULES["case_sensitive"] else str.lower
    m = re.search(r"[(\[]\s*([^)\]]+?)\s*[)\]]\s*$", h)
    if m and RULES["brackets"]:
        return table.get(norm(m.group(1)))
    for token in sorted(UNITS, key=len, reverse=RULES["underscore_boundary"]):
        suffix = ("_" + token) if RULES["underscore_boundary"] else token
        if norm(h).endswith(norm(suffix)):
            return table.get(norm(token))
    return None


HEADERS = [("omega_rad_s", "rad/s"), ("ω (rad/s)", "rad/s"), ("Angular frequency [rad/s]", "rad/s"),
           ("f_Hz", "Hz"), ("Frequency (Hz)", "Hz"), ("freq_kHz", "kHz"), ("freq", None),
           ("Gp_kPa", "kPa"), ("G' (MPa)", "MPa"), ("G' (mPa)", "mPa"), ("Storage modulus [Pa]", "Pa"), ("Gp", None),
           ("load_kN", "kN"), ("Force (N)", "N"), ("Standard force [kN]", "kN"), ("load", None),
           ("extension_mm", "mm"), ("extension_m", "m"), ("Displacement [m]", "m"),
           ("strain_pct", "%"), ("Strain (%)", "%"), ("strain_fraction", "fraction"), ("Strain (mm/mm)", "fraction"),
           ("Strain [-]", "fraction"), ("strain", None)]

# Fixture header + user's choice -> must the import be refused as a contradiction?
VERDICTS = [("omega_rad_s", "Hz", True), ("f_Hz", "Hz", False), ("freq", "Hz", False), ("freq", "rad/s", False),
            ("Gp_MPa", "Pa", True), ("Gp_kPa", "kPa", False), ("load_kN", "N", True), ("load_N", "N", False),
            ("extension_m", "mm", True), ("extension_mm", "mm", False), ("strain_fraction", "%", True),
            ("strain_pct", "%", False)]


def _check_oracle():
    for h, unit in HEADERS:
        assert header_unit(h) == unit, (h, header_unit(h), unit)
    for h, chosen, contradiction in VERDICTS:
        found = header_unit(h)
        assert (found is not None and found != chosen) == contradiction, (h, chosen)


def test_d1_header_unit_oracle_table():
    _check_oracle()


@pytest.mark.parametrize("rule", sorted(RULES))
def test_d2_oracle_mutants_are_killed(rule):
    RULES[rule] = False
    try:
        with pytest.raises(AssertionError):
            _check_oracle()
    finally:
        RULES[rule] = True
