"""CL-47: thermal (DMA/DSC) import safety and pilot-readiness acceptance tests (prepares CX-66).

Test/docs only; synthetic fixtures in ``docs/v2/acceptance/fixtures/cl47`` (see ``make_fixtures.py``
and ``manifest.json``). Contract: ``docs/v2/proposals/CL47_THERMAL_IMPORT_SAFETY.md``.

Four groups:

A. **Today's engine** (must pass now and stay green): unit scaling Pa/kPa/MPa/GPa, DSC units kept
   verbatim, heating/cooling/reheating segments, physical line references, raw-byte preservation
   and reproducibility.
B. **CL-46 P1-1 contract** (``xfail(strict=True)`` until CX-66): no scientific unit may be
   defaulted on any thermal path. When CX-66 fixes it these XPASS and fail, so the markers must be
   removed in the same change. That is deliberate: the fix cannot land silently.
C. **Block-detection oracle**: an independent reference implementation of the proposed
   CX-66 block/column-role suggestion, checked against hand-written expectations and shown to be
   applicable with today's engine (every proposed block analyses to the constructed answer).
D. **Adapters**: the same table and invariants against production once
   ``thermal_workflow.suggest_thermal_layout`` (preferred name) exists; skipped until then.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from pathlib import Path

import numpy as np
import pytest

from vitrifit2.persistence import VitriFitStore
from vitrifit2.sample_profile import create_measurement, create_specimen
from vitrifit2 import thermal_workflow as tw
from vitrifit2.thermal_analysis import analyze_dma_ramp, analyze_dsc_trace, propose_segments

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "docs/v2/acceptance/fixtures/cl47"
MANIFEST = json.loads((FIX / "manifest.json").read_text())
DMA_UNITS = ("Pa", "kPa", "MPa", "GPa")
DSC_UNITS = ("mW", "W", "W/g", "mW/mg")
LEGACY_DMA = {"temperature_c": "T", "storage_modulus": "Ep", "loss_modulus": "Epp"}
LEGACY_DSC = {"temperature_c": "T", "heat_flow": "heat"}

try:  # HTTP tests run where FastAPI is installed (CI), like the existing thermal API tests.
    from fastapi.testclient import TestClient
    from vitrifit2.api import app
except Exception:  # pragma: no cover
    TestClient = app = None
needs_http = pytest.mark.skipif(TestClient is None, reason="FastAPI not installed")


def raw(name):
    return (FIX / name).read_bytes()


@pytest.fixture
def ctx(tmp_path):
    store = VitriFitStore(tmp_path / "data")
    sample = store.create_sample(store.create_project("P"), "synthetic")
    spec = create_specimen(store, sample, "film")
    return (store, create_measurement(store, spec, "DMA", "temperature_ramp"),
            create_measurement(store, spec, "DSC", "calorimetry"))


def layout(first, last, *, delimiter=",", decimal=".", encoding="utf-8-sig"):
    return {"kind": ".csv", "sheet": None, "first_row": first, "last_row": last,
            "delimiter": delimiter, "decimal_mark": decimal, "encoding": encoding}


def decoded_lines(data: bytes, encoding: str):
    """Independent physical-line split (not the production reader)."""
    text = tw.decode_instrument_text(data, encoding)
    return re.split(r"\r\n|\r|\n", text)


# ============================================================ A. today's engine
@pytest.mark.parametrize("unit", DMA_UNITS)
def test_a1_dma_units_scale_to_identical_si_values_and_peak(ctx, unit):
    store, dma, _ = ctx
    ref = tw.get_thermal_analysis(store, tw.import_thermal_csv(
        store, dma, "r.csv", raw("dma_ramp_MPa.csv"), method="temperature_ramp",
        columns=LEGACY_DMA, modulus_unit="MPa"))["results"]
    got = tw.get_thermal_analysis(store, tw.import_thermal_csv(
        store, dma, "u.csv", raw(f"dma_ramp_{unit}.csv"), method="temperature_ramp",
        columns=LEGACY_DMA, modulus_unit=unit))
    assert got["config"]["modulus_unit"] == unit
    r = got["results"]
    np.testing.assert_allclose(r["storage_modulus_pa"], ref["storage_modulus_pa"], rtol=1e-12)
    np.testing.assert_allclose(r["tan_delta"], ref["tan_delta"], rtol=1e-12)
    assert r["tan_delta_peak_temperature_c"] == 70.0 == MANIFEST[f"dma_ramp_{unit}.csv"]["tp_c"]
    assert 1.79e9 < max(r["storage_modulus_pa"]) < 1.81e9     # glassy E' of the construction, in Pa


@pytest.mark.parametrize("declared", DMA_UNITS)
def test_a2_a_wrong_declared_unit_is_off_by_exactly_the_scale_factor(ctx, declared):
    """Why an explicit unit matters: the engine cannot detect a wrong declaration."""
    store, dma, _ = ctx
    r = tw.get_thermal_analysis(store, tw.import_thermal_csv(
        store, dma, "m.csv", raw("dma_ramp_MPa.csv"), method="temperature_ramp",
        columns=LEGACY_DMA, modulus_unit=declared))["results"]
    factor = {"Pa": 1e-6, "kPa": 1e-3, "MPa": 1.0, "GPa": 1e3}[declared]
    assert max(r["storage_modulus_pa"]) == pytest.approx(max(dma_si()) * factor, rel=1e-12)
    assert r["tan_delta_peak_temperature_c"] == 70.0     # tan d is unit-free, so no warning sign


def dma_si():
    rows = list(csv.DictReader(io.StringIO(raw("dma_ramp_MPa.csv").decode())))
    return [float(x["Ep"]) * 1e6 for x in rows]


@pytest.mark.parametrize("unit", DSC_UNITS)
def test_a3_dsc_heat_flow_is_kept_verbatim_with_its_declared_unit(ctx, unit):
    store, _, dsc = ctx
    name = f"dsc_ramp_{unit.replace('/', '_')}.csv"
    rec = tw.get_thermal_analysis(store, tw.import_thermal_csv(
        store, dsc, name, raw(name), method="calorimetry", columns=LEGACY_DSC,
        heat_flow_unit=unit))
    rows = list(csv.DictReader(io.StringIO(raw(name).decode())))
    assert rec["config"]["heat_flow_unit"] == unit
    assert rec["results"]["heat_flow_unit"] == unit
    # No conversion and no normalisation: W/g and mW/mg are not converted to mW (that needs mass).
    assert rec["results"]["heat_flow"] == [float(r["heat"]) for r in rows]


@pytest.mark.parametrize("bad", ["mpa", "MPa ", "N/m2", "psi", "", None, "bar"])
def test_a4_unsupported_or_misspelled_modulus_units_are_refused(ctx, bad):
    store, dma, _ = ctx
    with pytest.raises(ValueError):
        tw.import_thermal_csv(store, dma, "m.csv", raw("dma_ramp_MPa.csv"),
                              method="temperature_ramp", columns=LEGACY_DMA, modulus_unit=bad)


@pytest.mark.parametrize("bad", ["mw", "mW/g", "J/g", "W/mg ", "", None, "uW"])
def test_a5_unsupported_or_misspelled_heat_flow_units_are_refused(ctx, bad):
    store, _, dsc = ctx
    with pytest.raises(ValueError):
        tw.import_thermal_csv(store, dsc, "d.csv", raw("dsc_ramp_mW.csv"), method="calorimetry",
                              columns=LEGACY_DSC, heat_flow_unit=bad)


def _utf16_blocks():
    m = MANIFEST["dma_heat_cool_reheat_utf16.txt"]
    return [b for b in m["blocks"] if b["tp_c"] is not None]


@pytest.mark.parametrize("block", _utf16_blocks(), ids=lambda b: b["label"])
def test_a6_heat_cool_reheat_blocks_give_constructed_peaks_and_physical_lines(ctx, block):
    store, dma, _ = ctx
    name = "dma_heat_cool_reheat_utf16.txt"
    m = MANIFEST[name]
    data = raw(name)
    up = tw.attach_thermal_workspace_file(store, dma, name, data)
    assert up["encodings"] == ["utf-16"] and up["sha256"] == hashlib.sha256(data).hexdigest()
    cols = {k: str(v) for k, v in m["columns"].items()}
    lay = layout(block["first_line"], block["last_line"], delimiter="\t", encoding="utf-16")
    trace = tw.open_thermal_workspace_trace(store, dma, up["file_id"], columns=cols,
                                            reversal_threshold_c=5, layout=lay)
    assert trace["csv_line"] == list(range(block["first_line"], block["last_line"] + 1))
    assert [(s["direction"], s["row_start"], s["row_end"]) for s in trace["segments"]] == \
        [(block["direction"], 0, block["n_rows"] - 1)]
    rec = tw.create_thermal_workspace_analysis(
        store, dma, up["file_id"], columns=cols, reversal_threshold_c=5, layout=lay,
        modulus_unit="MPa", window={"row_start": 0, "row_end": block["n_rows"] - 1,
                                    "direction": block["direction"]})
    peak = rec["results"]["tan_delta_peak"]
    assert peak["temperature_c"] == block["tp_c"]
    assert peak["value"] == pytest.approx(0.85, abs=1e-9)
    # The cited physical line really holds the peak row (checked on an independent line split).
    line = decoded_lines(data, "utf-16")[peak["csv_line"] - 1].split("\t")
    assert float(line[1]) == block["tp_c"]
    assert tw.verify_thermal_workspace_analysis(store, rec["analysis_id"])["reproduced"] is True


def test_a7_a_row_range_across_a_segment_separator_is_refused_with_its_physical_row(ctx):
    store, dma, _ = ctx
    name = "dma_heat_cool_reheat_utf16.txt"
    m = MANIFEST[name]
    heat1, cool = m["blocks"][1], m["blocks"][2]
    up = tw.attach_thermal_workspace_file(store, dma, name, raw(name))
    cols = {k: str(v) for k, v in m["columns"].items()}
    lay = layout(heat1["first_line"], cool["last_line"], delimiter="\t", encoding="utf-16")
    with pytest.raises(ValueError, match=rf"physical row {heat1['last_line'] + 1}\b"):
        tw.open_thermal_workspace_trace(store, dma, up["file_id"], columns=cols,
                                        reversal_threshold_c=5, layout=lay)


def test_a8_continuous_cycle_segments_and_per_segment_peaks(ctx):
    store, dma, _ = ctx
    name = "dma_continuous_cycle.csv"
    m = MANIFEST[name]
    up = tw.attach_thermal_workspace_file(store, dma, name, raw(name))
    cols = {k: str(v) for k, v in m["columns"].items()}
    blk = m["blocks"][0]
    lay = layout(blk["first_line"], blk["last_line"])
    trace = tw.open_thermal_workspace_trace(store, dma, up["file_id"], columns=cols,
                                            reversal_threshold_c=5, layout=lay)
    assert [[s["direction"], s["row_start"], s["row_end"]] for s in trace["segments"]] == \
        [s[:3] for s in m["segments"]]
    for direction, a, b, tp in m["segments"]:
        rec = tw.create_thermal_workspace_analysis(
            store, dma, up["file_id"], columns=cols, reversal_threshold_c=5, layout=lay,
            modulus_unit="MPa", window={"row_start": a, "row_end": b, "direction": direction})
        assert rec["results"]["tan_delta_peak"]["temperature_c"] == tp
        assert rec["results"]["window"]["csv_line_first"] == a + 2      # header on line 1
    # A window spanning the reversal is refused (the cycle must be split).
    h_end = m["segments"][0][2]
    with pytest.raises(ValueError, match="reverses"):
        tw.create_thermal_workspace_analysis(
            store, dma, up["file_id"], columns=cols, reversal_threshold_c=5, layout=lay,
            modulus_unit="MPa", window={"row_start": 0, "row_end": h_end + 40, "direction": "heating"})


def test_a9_dsc_heat_cool_reheat_segments():
    rows = list(csv.reader(io.StringIO(raw("dsc_heat_cool_reheat.csv").decode())))[1:]
    seg = propose_segments([float(r[0]) for r in rows], reversal_threshold_c=5)
    assert [[s["direction"], s["row_start"], s["row_end"]] for s in seg] == \
        MANIFEST["dsc_heat_cool_reheat.csv"]["segments"]


def test_a10_decimal_comma_windows_1252_block_matches_dot_version(ctx):
    store, dma, _ = ctx
    name = "dma_semicolon_decimal_comma_cp1252.csv"
    m = MANIFEST[name]
    up = tw.attach_thermal_workspace_file(store, dma, name, raw(name))
    assert "windows-1252" in up["encodings"] and "utf-8-sig" not in up["encodings"]
    b = m["blocks"][0]
    cols = {k: str(v) for k, v in m["columns"].items()}
    rec = tw.create_thermal_workspace_analysis(
        store, dma, up["file_id"], columns=cols, reversal_threshold_c=5, modulus_unit="MPa",
        layout=layout(b["first_line"], b["last_line"], delimiter=";", decimal=",",
                      encoding="windows-1252"),
        window={"row_start": 0, "row_end": b["n_rows"] - 1, "direction": "heating"})
    ref = analyze_dma_ramp(*_legacy_arrays("dma_ramp_MPa.csv"), modulus_unit="MPa")
    assert rec["results"]["storage_modulus_pa"] == ref["storage_modulus_pa"]   # exact, not approx
    assert rec["results"]["tan_delta_peak"]["temperature_c"] == 70.0


def _legacy_arrays(name):
    rows = list(csv.DictReader(io.StringIO(raw(name).decode())))
    return ([float(r["T"]) for r in rows], [float(r["Ep"]) for r in rows],
            [float(r["Epp"]) for r in rows])


def test_a11_truncated_row_is_refused_with_its_physical_line(ctx):
    store, dma, _ = ctx
    name = "dma_truncated_row.txt"
    bad = MANIFEST[name]["truncated_line"]
    up = tw.attach_thermal_workspace_file(store, dma, name, raw(name))
    cols = {"temperature_c": "1", "storage_modulus": "2", "loss_modulus": "3"}
    with pytest.raises(ValueError, match=rf"physical row {bad}\b"):
        tw.open_thermal_workspace_trace(store, dma, up["file_id"], columns=cols, reversal_threshold_c=5,
                                        layout=layout(2, 200, delimiter="\t"))


def test_a12_raw_bytes_hash_and_reanalysis_are_preserved(ctx):
    store, dma, _ = ctx
    name = "dma_heat_cool_reheat_utf16.txt"
    data = raw(name)
    m = MANIFEST[name]
    b = m["blocks"][1]
    up = tw.attach_thermal_workspace_file(store, dma, name, data)
    cols = {k: str(v) for k, v in m["columns"].items()}
    kw = dict(columns=cols, reversal_threshold_c=5, modulus_unit="MPa",
              layout=layout(b["first_line"], b["last_line"], delimiter="\t", encoding="utf-16"),
              window={"row_start": 0, "row_end": b["n_rows"] - 1, "direction": "heating"})
    one = tw.create_thermal_workspace_analysis(store, dma, up["file_id"], **kw)
    two = tw.create_thermal_workspace_analysis(store, dma, up["file_id"], **kw)
    assert one["analysis_id"] != two["analysis_id"] and one["results"] == two["results"]
    assert one["source_sha256"] == hashlib.sha256(data).hexdigest()
    from vitrifit2.sample_profile import get_measurement_file
    assert get_measurement_file(store, up["file_id"]) == data           # UTF-16 bytes, BOM and CRLF intact
    assert one["config"]["layout"]["encoding"] == "utf-16" and one["config"]["modulus_unit"] == "MPa"
    import sqlite3
    with pytest.raises(sqlite3.DatabaseError):
        with store._db() as db:
            db.execute("UPDATE v2_thermal_workspace_analyses SET label='x' WHERE id=?", (one["analysis_id"],))


def test_a13_kelvin_column_is_silently_treated_as_celsius_today():
    """Characterises the CL-47 P2 finding: there is no temperature-unit decision.

    A ``T [K]`` column analysed as temperature_c reports a "peak at 343.15 °C". This test
    documents today's behaviour; when CX-66 adds an explicit temperature-unit decision,
    replace it with the contract test in the proposal (§3, T1)."""
    rows = list(csv.reader(io.StringIO(raw("dma_kelvin.csv").decode())))
    assert "[K]" in rows[0][0]
    t, ep, epp = ([float(r[i]) for r in rows[1:]] for i in range(3))
    r = analyze_dma_ramp(t, ep, epp, modulus_unit="MPa")
    assert r["tan_delta_peak_temperature_c"] == pytest.approx(343.15)


# ===================================================== B. CL-46 P1-1 contract
P1 = pytest.mark.xfail(strict=True, reason="CL-46 P1-1: a scientific unit is defaulted; CX-66 must "
                       "remove the default and these markers")


@P1
@pytest.mark.parametrize("fn,kw", [
    ("import_thermal_csv", dict(method="temperature_ramp", columns=LEGACY_DMA)),
    ("import_thermal_csv", dict(method="calorimetry", columns=LEGACY_DSC)),
])
def test_b1_legacy_import_without_a_unit_is_refused(ctx, fn, kw):
    store, dma, dsc = ctx
    mid = dma if kw["method"] == "temperature_ramp" else dsc
    name = "dma_ramp_MPa.csv" if mid == dma else "dsc_ramp_mW.csv"
    with pytest.raises((TypeError, ValueError)):
        getattr(tw, fn)(store, mid, name, raw(name), **kw)


@P1
@pytest.mark.parametrize("method", ["temperature_ramp", "calorimetry"])
def test_b2_workspace_analysis_without_a_unit_is_refused(ctx, method):
    store, dma, dsc = ctx
    mid, name = ((dma, "dma_ramp_MPa.csv") if method == "temperature_ramp"
                 else (dsc, "dsc_ramp_mW.csv"))
    up = tw.attach_thermal_workspace_file(store, mid, name, raw(name))
    cols = ({"temperature_c": "1", "storage_modulus": "2", "loss_modulus": "3"}
            if method == "temperature_ramp" else {"temperature_c": "1", "heat_flow": "2"})
    with pytest.raises((TypeError, ValueError)):
        tw.create_thermal_workspace_analysis(store, mid, up["file_id"], columns=cols,
                                             reversal_threshold_c=5, layout=layout(2, 262),
                                             window={"row_start": 0, "row_end": 260,
                                                     "direction": "heating"})


@P1
@pytest.mark.parametrize("fn", [analyze_dma_ramp, analyze_dsc_trace])
def test_b3_analysis_functions_have_no_unit_default(fn):
    t = [20.0, 21.0, 22.0, 23.0, 24.0]
    with pytest.raises(TypeError):
        fn(t, [5.0] * 5, [1.0] * 5) if fn is analyze_dma_ramp else fn(t, [1.0] * 5)


@needs_http
@P1
@pytest.mark.parametrize("method,name,cols", [
    ("temperature_ramp", "dma_ramp_MPa.csv", LEGACY_DMA),
    ("calorimetry", "dsc_ramp_mW.csv", LEGACY_DSC)])
def test_b4_http_legacy_import_without_unit_is_422_and_stores_nothing(tmp_path, monkeypatch,
                                                                     method, name, cols):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path / "w"))
    with TestClient(app) as c:
        mid = _http_measurement(c, "DMA" if method == "temperature_ramp" else "DSC", method)
        r = c.post(f"/api/v2/measurements/{mid}/thermal/import",
                   files={"file": (name, raw(name), "text/csv")},
                   data={"method": method, "columns_json": json.dumps(cols)})
        assert r.status_code == 422, r.text
        assert c.get(f"/api/v2/measurements/{mid}/thermal/analyses").json() == []
        assert c.get(f"/api/v2/measurements/{mid}/files").json() == []


@needs_http
@P1
@pytest.mark.parametrize("method", ["temperature_ramp", "calorimetry"])
def test_b5_http_workspace_analysis_without_unit_is_422(tmp_path, monkeypatch, method):
    monkeypatch.setenv("VITRIFIT2_DATA_DIR", str(tmp_path / "w"))
    name = "dma_ramp_MPa.csv" if method == "temperature_ramp" else "dsc_ramp_mW.csv"
    cols = ({"temperature_c": "1", "storage_modulus": "2", "loss_modulus": "3"}
            if method == "temperature_ramp" else {"temperature_c": "1", "heat_flow": "2"})
    with TestClient(app) as c:
        mid = _http_measurement(c, "DMA" if method == "temperature_ramp" else "DSC", method)
        base = f"/api/v2/measurements/{mid}/thermal/workspace"
        fid = c.post(base + "/files", files={"file": (name, raw(name), "text/csv")}).json()["file_id"]
        body = {"file_id": fid, "columns": cols, "reversal_threshold_c": 5,
                "layout": layout(2, 262), "window": {"row_start": 0, "row_end": 260,
                                                     "direction": "heating"}}
        assert c.post(base + "/analyses", json=body).status_code == 422
        assert c.get(base + "/analyses").json() == []


def _http_measurement(c, technique, method):
    pid = c.post("/api/projects", json={"name": "P"}).json()["id"]
    sid = c.post(f"/api/projects/{pid}/samples", json={"name": "synthetic"}).json()["id"]
    spec = c.post(f"/api/v2/samples/{sid}/specimens", json={"label": "film"}).json()["id"]
    return c.post(f"/api/v2/specimens/{spec}/measurements",
                  json={"technique": technique, "method": method}).json()["id"]


WEB = ROOT / "vitrifit2/web/src"
# (file, pattern): a scientific input initialised or restored to a concrete value instead of
# "not chosen". The UI half of P1-1; a static check because the units are React state.
UI_DEFAULTS = [
    ("ThermalWorkspace.tsx", r'useState\("Pa"\)'),
    ("ThermalWorkspace.tsx", r'useState\("mW"\)'),
    ("ThermalWorkspace.tsx", r'set(?:ModulusUnit|HeatUnit)\("(?:Pa|mW)"\)'),
    ("SampleProfile.tsx", r'useState\("Pa"\)'),
    ("SampleProfile.tsx", r'useState\("mW"\)'),
    ("SampleProfile.tsx", r'heatingRate,setHeatingRate\]=useState\(5\)'),
    ("thermalBinding.ts", r'modulus_unit\?\?"Pa"|heat_flow_unit\?\?"mW"'),
]


@P1
@pytest.mark.parametrize("fname,pattern", UI_DEFAULTS, ids=[f"{f}:{p[:24]}" for f, p in UI_DEFAULTS])
def test_b6_ui_initialises_no_thermal_unit_or_rate(fname, pattern):
    assert not re.search(pattern, (WEB / fname).read_text(encoding="utf-8"))


# ===================================================== C. block-detection oracle
MIN_BLOCK_ROWS = 10
LOCALES = ((",", "."), (";", "."), (";", ","), ("\t", "."), ("\t", ","))
FORBIDDEN_KEYS = {"modulus_unit", "heat_flow_unit", "temperature_unit", "axis_unit", "unit"}
ROLE_PATTERNS = {  # matched against the header cell with its bracketed unit text removed
    "temperature_c": r"^(?:t|temp\.?|temperature|sample temp\.?)$",
    "storage_modulus": r"^(?:e'|e′|ep|g'|g′|storage modulus)$",
    "loss_modulus": r"^(?:e''|e″|epp|g''|g″|loss modulus)$",
    "heat_flow": r"^(?:heat ?flow|hf|heat)$",
    "tan_delta": r"^(?:tan ?delta|tan ?δ|tan d)$",
}
RULES = {"refuse_tied_locales": True, "refuse_comma_integers": True}  # switched off only by mutants
_UNIT_TEXT = re.compile(r"\s*[\[(]([^\])]*)[\])]\s*$")


class Refused(Exception):
    """The suggestion is refused; the user must set the layout manually."""


def _num(decimal):
    d = re.escape(decimal)
    return re.compile(rf"[+-]?(?:\d+(?:{d}\d*)?|{d}\d+)(?:[eE][+-]?\d+)?")


def _decode(data: bytes):
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        enc = "utf-16"
    else:
        try:
            data.decode("utf-8")
            enc = "utf-8-sig"
        except UnicodeDecodeError:
            enc = "windows-1252"
    try:
        text = tw.decode_instrument_text(data, enc)
    except ValueError as exc:
        raise Refused(f"encoding: {exc}") from exc
    ambiguous = enc == "utf-8-sig" and any(b >= 128 for b in data)
    return enc, ambiguous, re.split(r"\r\n|\r|\n", text)


def _cells(line, delimiter):
    return [c.strip() for c in next(csv.reader([line], delimiter=delimiter))] if line.strip() else []


def _numeric_width(line, delimiter, decimal):
    cells = _cells(line, delimiter)
    if cells and cells[-1] == "":
        cells = cells[:-1]
    pat = _num(decimal)
    if len(cells) >= 2 and all(pat.fullmatch(c) for c in cells):
        return len(cells)
    return 0


def _blocks(lines, delimiter, decimal):
    out, i = [], 0
    while i < len(lines):
        w = _numeric_width(lines[i], delimiter, decimal)
        if not w:
            i += 1
            continue
        j = i
        while j + 1 < len(lines) and _numeric_width(lines[j + 1], delimiter, decimal) == w:
            j += 1
        out.append((i + 1, j + 1, w))
        i = j + 1
    return out


def _role(cell):
    base = _UNIT_TEXT.sub("", cell).strip().lower()
    hits = [r for r, p in ROLE_PATTERNS.items() if re.fullmatch(p, base)]
    return hits[0] if len(hits) == 1 else None


def oracle_suggest_thermal_layout(data: bytes) -> dict:
    """Reference implementation of the CL-47 block/role suggestion contract (§2 of the proposal)."""
    enc, ambiguous, lines = _decode(data)
    scored = []
    for delimiter, decimal in LOCALES:
        cands = [b for b in _blocks(lines, delimiter, decimal) if b[1] - b[0] + 1 >= MIN_BLOCK_ROWS]
        if cands:
            scored.append((sum(b[1] - b[0] + 1 for b in cands), delimiter, decimal, cands))
    if not scored:
        raise Refused("no numeric block of at least 10 rows")
    best = max(s[0] for s in scored)
    top = [s for s in scored if s[0] == best]
    if len(top) > 1 and RULES["refuse_tied_locales"]:
        raise Refused("decimal mark/separator ambiguous (integer-only data)")
    _, delimiter, decimal, cands = top[0]
    if delimiter == "," and RULES["refuse_comma_integers"] and not any("." in lines[k] for a, b, _ in cands for k in range(a - 1, b)):
        raise Refused("comma-separated integers: decimal mark ambiguous")
    blocks, prev_header = [], None
    all_numeric = {n for a, b, _ in _blocks(lines, delimiter, decimal) for n in range(a, b + 1)}
    for a, b, w in cands:
        header, inherited, k = None, False, a - 1
        while k >= 1 and k not in all_numeric:
            cells = _cells(lines[k - 1], delimiter)
            if len(cells) == w and any(not _num(decimal).fullmatch(c) for c in cells if c):
                header = k
                break
            k -= 1
        if header is None and prev_header is not None and blocks and blocks[-1]["column_count"] == w:
            header, inherited = prev_header, True
        issues = []
        for n in (a - 1, b + 1):
            if 1 <= n <= len(lines) and lines[n - 1].strip() and n != header:
                first = re.split(r"[,;\s]+", lines[n - 1].strip())[0]
                if n in all_numeric or _num(".").fullmatch(first) or _num(",").fullmatch(first):
                    issues.append(n)
        cells = _cells(lines[header - 1], delimiter) if header else []
        roles = {}
        for col, cell in enumerate(cells, 1):
            r = _role(cell)
            if r:
                roles.setdefault(r, []).append(col)
        blocks.append({"first_line": a, "last_line": b, "n_rows": b - a + 1, "column_count": w,
                       "header_line": header, "header_inherited": inherited,
                       "header_cells": cells,
                       "header_unit_text": [(_UNIT_TEXT.search(c).group(1) if _UNIT_TEXT.search(c)
                                             else None) for c in cells],
                       "role_suggestions": {r: (v[0] if len(v) == 1 else None)
                                            for r, v in roles.items() if r != "tan_delta"},
                       "compare_only_columns": roles.get("tan_delta", []),
                       "issues": issues})
        prev_header = header
    fragments = sorted(n for a, b, _ in _blocks(lines, delimiter, decimal)
                       if b - a + 1 < MIN_BLOCK_ROWS for n in range(a, b + 1))
    warnings = []
    if ambiguous:
        warnings.append("File also decodes as Windows-1252; verify the encoding.")
    if fragments:
        warnings.append(f"Short numeric rows not proposed: physical line(s) {fragments[0]}"
                        f"{'…' if len(fragments) > 1 else ''}")
    return {"encoding": enc, "delimiter": delimiter, "decimal_mark": decimal,
            "blocks": blocks, "warnings": warnings}


# Hand-written expectations (not derived from the oracle).
U16 = MANIFEST["dma_heat_cool_reheat_utf16.txt"]["blocks"]
EXPECT = {
    "dma_heat_cool_reheat_utf16.txt": dict(
        encoding="utf-16", delimiter="\t", decimal=".",
        blocks=[(b["first_line"], b["last_line"], 5, 7, i > 0) for i, b in enumerate(U16)],
        roles={"temperature_c": 2, "storage_modulus": 3, "loss_modulus": 4}, compare=[5],
        unit_text=[None, "°C", "MPa", "MPa", None]),
    "dma_continuous_cycle.csv": dict(
        encoding="utf-8-sig", delimiter=",", decimal=".", blocks=[(2, 788, 3, 1, False)],
        roles={"temperature_c": 1, "storage_modulus": 2, "loss_modulus": 3}, compare=[]),
    "dma_semicolon_decimal_comma_cp1252.csv": dict(
        encoding="windows-1252", delimiter=";", decimal=",", blocks=[(3, 263, 3, 2, False)],
        roles={"temperature_c": 1, "storage_modulus": 2, "loss_modulus": 3}, compare=[]),
    "dma_repeated_headers.csv": dict(
        encoding="utf-8-sig", delimiter=",", decimal=".",
        blocks=[(2, 262, 3, 1, False), (265, 525, 3, 264, False)],
        roles={"temperature_c": 1, "storage_modulus": 2, "loss_modulus": 3}, compare=[]),
    "dma_truncated_row.txt": dict(
        encoding="utf-8-sig", delimiter="\t", decimal=".",
        blocks=[(2, 121, 3, 1, False, [122]), (123, 262, 3, 1, True, [122])],
        roles={"temperature_c": 1, "storage_modulus": 2, "loss_modulus": 3}, compare=[]),
    "dma_ramp_MPa.csv": dict(
        encoding="utf-8-sig", delimiter=",", decimal=".", blocks=[(2, 262, 3, 1, False)],
        roles={"temperature_c": 1, "storage_modulus": 2, "loss_modulus": 3}, compare=[]),
    "dsc_heat_cool_reheat.csv": dict(
        encoding="utf-8-sig", delimiter=",", decimal=".", blocks=[(2, 782, 2, 1, False)],
        roles={"temperature_c": 1, "heat_flow": 2}, compare=[]),
    "dma_kelvin.csv": dict(
        encoding="utf-8-sig", delimiter=",", decimal=".", blocks=[(2, 262, 3, 1, False)],
        roles={"temperature_c": 1, "storage_modulus": 2, "loss_modulus": 3}, compare=[],
        unit_text=["K", "MPa", "MPa"]),
    "dma_integer_only.csv": dict(refused="comma-separated integers"),
    "dma_integer_only_tab.txt": dict(refused="decimal mark/separator ambiguous"),
    "dma_short_fragment.csv": dict(refused="no numeric block"),
}


def _check(prop, exp):
    assert (prop["encoding"], prop["delimiter"], prop["decimal_mark"]) == \
        (exp["encoding"], exp["delimiter"], exp["decimal"])
    got = [(b["first_line"], b["last_line"], b["column_count"], b["header_line"], b["header_inherited"])
           for b in prop["blocks"]]
    assert got == [e[:5] for e in exp["blocks"]]
    for b, e in zip(prop["blocks"], exp["blocks"]):
        assert b["issues"] == (e[5] if len(e) > 5 else [])
        assert b["role_suggestions"] == exp["roles"]
        assert b["compare_only_columns"] == exp["compare"]
        if "unit_text" in exp:
            assert b["header_unit_text"][1:] == exp["unit_text"][1:]


@pytest.mark.parametrize("name", sorted(EXPECT))
def test_c1_oracle_matches_hand_written_expectations(name):
    exp = EXPECT[name]
    if "refused" in exp:
        with pytest.raises(Refused, match=exp["refused"]):
            oracle_suggest_thermal_layout(raw(name))
        return
    _check(oracle_suggest_thermal_layout(raw(name)), exp)


def _walk_keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from _walk_keys(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk_keys(v)


def _invariants(prop, name):
    assert not (set(_walk_keys(prop)) & FORBIDDEN_KEYS)            # never proposes a unit
    assert json.loads(json.dumps(prop)) == prop                     # JSON-safe
    for b in prop["blocks"]:
        assert "tan_delta" not in b["role_suggestions"]            # tan d is never an input


@pytest.mark.parametrize("name", [n for n in sorted(EXPECT) if "refused" not in EXPECT[n]])
def test_c2_every_proposed_block_analyses_to_the_construction_with_todays_engine(ctx, name):
    """The proposal is directly usable: apply each block + roles + an explicit unit."""
    store, dma, dsc = ctx
    data = raw(name)
    prop = oracle_suggest_thermal_layout(data)
    _invariants(prop, name)
    is_dsc = name.startswith("dsc")
    mid = dsc if is_dsc else dma
    up = tw.attach_thermal_workspace_file(store, mid, name, data)
    for b in prop["blocks"]:
        if b["issues"]:
            continue        # flagged blocks need the user's explicit confirmation first
        cols = {k: str(v) for k, v in b["role_suggestions"].items()}
        lay = layout(b["first_line"], b["last_line"], delimiter=prop["delimiter"],
                     decimal=prop["decimal_mark"], encoding=prop["encoding"])
        trace = tw.open_thermal_workspace_trace(store, mid, up["file_id"], columns=cols,
                                                reversal_threshold_c=5, layout=lay)
        assert trace["csv_line"] == list(range(b["first_line"], b["last_line"] + 1))
        assert trace["source_sha256"] == hashlib.sha256(data).hexdigest()
        for s in trace["segments"]:
            if s["direction"] == "undetermined" or is_dsc or name == "dma_kelvin.csv":
                continue
            rec = tw.create_thermal_workspace_analysis(
                store, mid, up["file_id"], columns=cols, reversal_threshold_c=5, layout=lay,
                modulus_unit="MPa", window={"row_start": s["row_start"], "row_end": s["row_end"],
                                            "direction": s["direction"]})
            assert rec["results"]["tan_delta_peak"]["temperature_c"] in (70.0, 66.0, 74.0)


def test_c3_header_words_do_not_change_the_layout():
    a = oracle_suggest_thermal_layout(raw("dma_ramp_MPa.csv"))
    b = oracle_suggest_thermal_layout(raw("dma_ramp_MPa.csv").replace(b"T,Ep,Epp", b"X,Y,Z", 1))
    assert [(x["first_line"], x["last_line"], x["header_line"]) for x in a["blocks"]] == \
        [(x["first_line"], x["last_line"], x["header_line"]) for x in b["blocks"]]
    assert b["blocks"][0]["role_suggestions"] == {}                 # unknown words: user maps


# Oracle mutants: each must be caught by test_c1 (evidence that the table is discriminating).
def _run_table():
    for name, exp in EXPECT.items():
        if "refused" in exp:
            try:
                oracle_suggest_thermal_layout(raw(name))
            except Refused:
                continue
            return False
        try:
            _check(oracle_suggest_thermal_layout(raw(name)), exp)
        except (AssertionError, Refused):
            return False
    return True


@pytest.mark.parametrize("mutant", ["min_rows_5", "no_inherit", "no_issue", "tan_as_input",
                                    "no_tie_refusal", "no_comma_integer_rule", "dot_only_locales"])
def test_c4_oracle_mutants_are_killed(monkeypatch, mutant):
    g = globals()
    if mutant == "min_rows_5":
        monkeypatch.setitem(g, "MIN_BLOCK_ROWS", 5)
    elif mutant == "no_inherit":
        monkeypatch.setitem(g, "oracle_suggest_thermal_layout", _mut_no_inherit(g["oracle_suggest_thermal_layout"]))
    elif mutant == "no_issue":
        monkeypatch.setitem(g, "oracle_suggest_thermal_layout", _mut_strip("issues", []))
    elif mutant == "tan_as_input":
        monkeypatch.setitem(g["ROLE_PATTERNS"], "storage_modulus", r"^(?:e'|e′|ep|g'|g′|storage modulus|tan delta)$")
    elif mutant == "no_tie_refusal":
        monkeypatch.setitem(g["RULES"], "refuse_tied_locales", False)
    elif mutant == "no_comma_integer_rule":
        monkeypatch.setitem(g["RULES"], "refuse_comma_integers", False)
    elif mutant == "dot_only_locales":
        monkeypatch.setitem(g, "LOCALES", ((",", "."), (";", "."), ("\t", ".")))
    assert _run_table() is False


_ORIGINAL = oracle_suggest_thermal_layout


def _mut_no_inherit(fn):
    def wrapped(data):
        p = _ORIGINAL(data)
        for b in p["blocks"]:
            if b["header_inherited"]:
                b["header_line"], b["header_inherited"] = None, False
        return p
    return wrapped


def _mut_strip(key, value):
    def wrapped(data):
        p = _ORIGINAL(data)
        for b in p["blocks"]:
            b[key] = value
        return p
    return wrapped


# ============================================================ D. adapters
def _production():
    for name in ("suggest_thermal_layout", "propose_thermal_blocks"):
        fn = getattr(tw, name, None)
        if callable(fn):
            return fn
    return None


needs_impl = pytest.mark.skipif(_production() is None,
                                reason="CX-66 thermal block suggestion not implemented yet")


@needs_impl
@pytest.mark.parametrize("name", sorted(EXPECT))
def test_d1_production_matches_the_table(name):
    fn, exp = _production(), EXPECT[name]
    if "refused" in exp:
        with pytest.raises(ValueError):
            fn(raw(name))
        return
    prop = fn(raw(name))
    _invariants(prop, name)
    _check(prop, exp)


@needs_impl
@pytest.mark.parametrize("name", [n for n in sorted(EXPECT) if "refused" not in EXPECT[n]])
def test_d2_production_is_deterministic_and_does_not_touch_the_bytes(name):
    data = raw(name)
    before = hashlib.sha256(data).hexdigest()
    assert _production()(data) == _production()(data)
    assert hashlib.sha256(data).hexdigest() == before
