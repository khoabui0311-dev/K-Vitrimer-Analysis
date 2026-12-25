"""IR in VitriFit 3: the numbers of 2.1, known areas, files that only the old viewer read, saving, and refusals. Synthetic data only."""
import base64
import copy
import csv
import hashlib
import io
import json
import struct
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vitrifit2 import numeric_dataset as nd
from vitrifit2 import numeric_ftir as nf
from vitrifit3 import document
from vitrifit3.api import app

EX = Path(__file__).parents[1] / "examples" / "workbook" / "ftir01"
CL44 = Path(__file__).parents[1] / "docs" / "v2" / "acceptance" / "fixtures" / "cl44"
client = TestClient(app)
B1 = {"name": "", "anchors": ["1630", "1770"], "band": ["1640", "1760"]}
B2 = {"name": "", "anchors": ["1130", "1270"], "band": ["1140", "1260"]}
SETTINGS = {"convert": "absorbance", "bands": [B1, B2], "range": ["", ""], "polarity": "", "reference": 2, "tolerance": "1e-9", "compare_to": None}
# (file, first data row, last data row, signal, decimal comma)
FILES = [("Before.csv", 3, 203, "absorbance", False), ("After.csv", 3, 203, "absorbance", False), ("Instrument-export.csv", 11, 1011, "transmittance_percent", True)]


def post(path, body, status=200):
    r = client.post("/api/" + path, json=body)
    assert r.status_code == status, r.text
    return r


def source(name, data):
    return {"name": name, "base64": base64.b64encode(data).decode()}


def spectrum(key, src, first, last, signal="absorbance", comma=False, x_unit="cm⁻¹", **pick):
    return {"id": key, "name": key, "evidence": "", "doubts": [], "confirmed": True,
            "pick": {"source": hashlib.sha256(base64.b64decode(src["base64"])).hexdigest(), "sheet": None, "first_row": first, "last_row": last,
                     "x_column": 0, "y_column": 1, "x_unit": x_unit, "signal": signal, "decimal_comma": comma, **pick}}


def example(name, first, last, signal, comma):
    src = source(name, (EX / name).read_bytes())
    return src, spectrum(name.split(".")[0], src, first, last, signal, comma)


def analysis(pairs, settings=SETTINGS):
    traces = {s["id"]: post("ftir/spectrum", {"source": src, "pick": s["pick"], "convert": settings["convert"]}).json() for src, s in pairs}
    results = {s["id"]: post("ftir/measure", {"source": src, "spectrum": s, "settings": settings}).json() for src, s in pairs} if settings["bands"] else {}
    return {"spectra": [s for _, s in pairs], "settings": settings, "traces": traces, "results": results}


@pytest.fixture(scope="module")
def three():
    pairs = [example(*f) for f in FILES]
    return pairs, analysis(pairs)


def values(result):
    return {m["name"]: m["value"] for m in result["metrics"]}


def reference_dataset(name, first, last, signal, comma):
    """The file as a 2.1 workbook, built without version 3."""
    rows = nd.read_sheet(name, (EX / name).read_bytes())["cells"][first - 1:last]
    quantity, unit = {"absorbance": ("Absorbance", "AU"), "transmittance_percent": ("Transmittance", "%")}[signal]
    return {"format": nd.FORMAT, "workbook": {"id": "w"}, "display": {"x": "a", "y1": "b", "y2": None},
            "columns": [{"id": "a", "name": "Wavenumber", "unit": "cm⁻¹", "quantity": "Wavenumber"}, {"id": "b", "name": "Signal", "unit": unit, "quantity": quantity}],
            "rows": [[float(c.replace(",", ".") if comma else c) for c in r[:2]] for r in rows]}


def test_same_numbers_as_21(three):
    _, a = three
    old = []
    for f in FILES:
        convert = {"convert": "absorbance"} if f[3] != "absorbance" else {}
        ds, new = reference_dataset(*f), a["results"][f[0].split(".")[0]]
        r = nf.analyze(ds, {"method": "spectrum", "columns": {"wave": "a", "signal": "b"}, "tolerance": "1e-9", "reference": 2, **convert,
                            "bands": [{k: b[k] for k in ("anchors", "band")} for b in (B1, B2)]})
        old.append(r)
        assert new["construction"] == json.loads(nd.canonical(r["construction"]))
        assert new["metrics"] == r["metrics"] and new["warnings"] == r["warnings"]
        assert [(s["x"], s["y"]) for s in new["series"]] == [(s["x"], s["y"]) for s in r["series"][1:]]
        shown = nf.trace(ds, {"wave": "a", "signal": "b"}, convert.get("convert"))
        mine = a["traces"][f[0].split(".")[0]]
        assert (mine["x"], mine["y"], mine["unit"]) == (shown["x"], shown["y"], shown["unit"]) and mine["y"] == r["series"][0]["y"]
    changes = post("ftir/compare", {"before": a["results"]["Before"]["construction"], "after": [a["results"]["After"]["construction"]]}).json()["changes"]
    assert changes == json.loads(nd.canonical(nf.compare(old[0]["construction"], [old[1]["construction"]])["changes"]))


def test_known_areas_and_ratios(three):
    """Independent values: the triangles that generated the example files (README.md there)."""
    r = three[1]["results"]
    for name, areas, ratio in (("Before", (100, 50), 2), ("After", (37.5, 75), .5), ("Instrument-export", (40, 20), 2)):
        v = values(r[name])
        assert [v["B1 position"], v["B2 (ref) position"]] == [1700, 1200]
        assert [v["B1 area"], v["B2 (ref) area"]] == pytest.approx(areas, rel=2e-3) and v["B1 / B2 height"] == pytest.approx(ratio, rel=1e-3)
    assert r["Before"]["first_row"] == 3 and r["Instrument-export"]["first_row"] == 11
    marker = next(s for s in r["Before"]["series"] if s["role"] == "marker")
    assert (EX / "Before.csv").read_text(encoding="utf-8").splitlines()[marker["rows"][0] - 1].startswith("1700,")


def doc(pairs, a, figure=None):
    return {"kind": "ftir", "sources": {s["pick"]["source"]: src for src, s in pairs}, "analysis": a, "figure": figure or {}}


def reseal(d):
    d["digest"] = document._digest(d)
    return json.dumps(d).encode()


def test_save_and_reopen_without_measuring_again(three, monkeypatch):
    saved = document.save(doc(*three))
    monkeypatch.setattr(nf, "analyze", lambda *a, **k: pytest.fail("measured on open"))
    back = client.post("/api/open", content=saved).json()
    assert back["analysis"] == three[1] and back["notes"] == []
    older = json.loads(saved)
    r = older["analysis"]["results"]["Before"]
    r["engine"] = {**r["engine"], "band": "older"}
    from vitrifit3.common import digest
    r["digest"] = digest({k: v for k, v in r.items() if k != "digest"})
    assert "another version" in client.post("/api/open", content=reseal(older)).json()["notes"][0]


def test_damaged_files_are_refused(three):
    from vitrifit3.common import digest
    good = json.loads(document.save(doc(*three)))

    def sealed(change):
        def f(d):
            r = d["analysis"]["results"]["Before"]
            change(r)
            r["digest"] = digest({k: v for k, v in r.items() if k != "digest"})
        return f

    for change, message in [
        (lambda d: d["analysis"]["traces"]["Before"]["y"].__setitem__(5, 9.), "saved spectrum does not match"),
        (lambda d: d["analysis"]["results"]["Before"]["metrics"][0].__setitem__("value", 1.), "band result does not match"),
        (sealed(lambda r: r["metrics"][1].__setitem__("value", 1.)), "band result does not match"),
        (sealed(lambda r: r["construction"]["bands"][0]["peak_height"].__setitem__("exact", "3")), "band result does not match"),
        (sealed(lambda r: r["construction"]["bands"][0].__setitem__("peak_row", 7)), "band result does not match"),
        (sealed(lambda r: r["construction"]["ratios"][0]["ratio"].__setitem__("exact", "9")), "band result does not match"),
        (sealed(lambda r: r.__setitem__("first_row", 4)), "band result does not match"),
        (lambda d: d["analysis"]["spectra"].pop(), "without its spectrum"),
        (lambda d: d["analysis"]["spectra"][0]["pick"].__setitem__("last_row", 10**6), "not in Before.csv"),
        (lambda d: d["sources"].pop(d["analysis"]["spectra"][1]["pick"]["source"]), "is missing"),
    ]:
        d = copy.deepcopy(good)
        change(d)
        r = client.post("/api/open", content=reseal(d))
        assert r.status_code == 422 and message in r.json()["detail"], (message, r.text[:200])


def test_a_changed_setting_makes_results_stale_but_a_band_name_does_not(three):
    pairs, a = three
    a = copy.deepcopy(a)
    a["settings"]["bands"][0]["name"] = "C=O"
    rows = list(csv.DictReader(io.StringIO(post("ftir/export/bands", {"analysis": a, "source_names": {}}).content.decode("utf-8-sig"))))
    assert len(rows) == 3 * 8 and rows[0]["band_name"] == "C=O"
    ratio = next(r for r in rows if r["spectrum"] == "After" and r["quantity"] == "height ratio to B2")
    assert float(ratio["percent_change"]) == pytest.approx(-75, abs=.1) and ratio["compared_with"] == "Before"
    a["settings"]["bands"][0]["band"] = ["1650", "1750"]
    assert "no current band result" in post("ftir/export/bands", {"analysis": a}, 422).json()["detail"]
    assert document.save(doc(pairs, a))  # stale results stay in the file


# ------------------------------------------------------------------ files
def table(lines):
    return "\n".join(lines).encode()


@pytest.mark.parametrize("name,sep", [("a.dpt", "\t"), ("a.dat", "   "), ("a.prn", " "), ("a.asc", ";"), ("a.dpt", ",")])
def test_instrument_suffixes(name, sep):
    data = table(f"{4000 - 2 * i}.5{sep}{.1 + i / 1000:.4f}" for i in range(50))
    sheet = post("ftir/read", source(name, data)).json()["sheets"][0]
    assert sheet["cells"][0] == ["4000.5", "0.1000"] and len(sheet["cells"]) == 50


def session(*items):
    from vitrifit2.ftir_workspace import read_source
    from types import SimpleNamespace
    traces = []
    for label, raw, more in items:
        settings = {"encoding": "utf-8", "delimiter": ",", "decimal_mark": ".", "header_rows": "1", "axis_unit": "cm-1", "signal_type": "absorbance", **more}
        _, _, e = read_source(SimpleNamespace(file=io.BytesIO(raw)), json.dumps({**settings, "header_rows": 1}))
        traces.append({"label": label, "settings": settings, "raw_sha256": e["raw_sha256"], "source_token": e["source_token"], "raw_base64": base64.b64encode(raw).decode()})
    return {"schema": "vitrifit-ftir-session-v1", "traces": traces}


def test_session_files_of_the_old_viewer():
    raw = table(["x,y"] + [f"{1000 + 10 * i},{.1 * i:.2f}" for i in range(9)])
    s = session(("Film", raw, {}), ("Film", raw, {"signal_type": "transmittance_fraction"}), ("Long wave", raw, {"axis_unit": "um"}))
    sheets = post("ftir/read", source("s.json", json.dumps(s).encode())).json()["sheets"]
    assert [x["sheet"] for x in sheets] == ["Film", "Film (2)", "Long wave"]
    assert sheets[1]["cells"][:3] == [["Wavenumber", "Transmittance"], ["cm⁻¹", "fraction"], ["1000", "0.00"]] and sheets[2]["cells"][1][0] == "µm"
    src = source("s.json", json.dumps(s).encode())
    t = post("ftir/spectrum", {"source": src, "pick": spectrum("a", src, 3, 11, "transmittance_fraction", sheet="Film (2)")["pick"]}).json()
    assert t["unit"] == "%" and t["y"][:3] == [0, 10, 20]
    for change in (lambda t: t.__setitem__("raw_sha256", "0" * 64), lambda t: t.__setitem__("source_token", "0" * 64), lambda t: t["settings"].__setitem__("header_rows", "x"), lambda t: t.pop("label")):
        bad = copy.deepcopy(s)
        change(bad["traces"][0])
        assert "damaged" in post("ftir/read", source("s.json", json.dumps(bad).encode()), 422).json()["detail"]
    assert "not an FTIR session" in post("ftir/read", source("s.json", b"{}"), 422).json()["detail"]


def test_long_spectra_are_read_shown_and_measured_in_a_range():
    n = 120_000
    lines = ["Wavenumber,Absorbance"] + [f"{1000 + i / 100:.2f},{max(0, 1 - abs(i - 60_000) / 5000):.6f}" for i in range(n)]
    lines[30_001:30_001] = [""]  # an empty row keeps its place
    src = source("long.csv", table(lines))
    s = spectrum("long", src, 2, n + 2)
    settings = {**SETTINGS, "bands": [{**B1, "anchors": ["1540", "1660"], "band": ["1545", "1655"]}], "reference": None, "convert": ""}
    t = post("ftir/spectrum", {"source": src, "pick": s["pick"]}).json()
    assert len(t["x"]) == n + 1 and t["x"][30_000] is None and t["x"][-1] == 2199.99 and t["missing"] == 1
    assert "Set a spectrum range" in post("ftir/measure", {"source": src, "spectrum": s, "settings": settings}, 422).json()["detail"]
    figure = post("ftir/figure/preview", {"analysis": {"spectra": [s], "settings": settings, "traces": {"long": t}, "results": {}}, "figure": look(["long"])}).json()
    assert any("lowest and highest value" in x for x in figure["notes"])
    src = source("long.csv", table([x for x in lines if x]))
    s = spectrum("long", src, 2, n + 1)
    r = post("ftir/measure", {"source": src, "spectrum": s, "settings": {**settings, "range": ["1530", "1670"]}}).json()
    assert values(r)["B1 position"] == 1600 and values(r)["B1 area"] == pytest.approx(50, rel=1e-6) and values(r)["B1 height"] == 1
    assert r["first_row"] == 2 + 53_000
    assert document.save(doc([(src, s)], {"spectra": [s], "settings": settings, "traces": {}, "results": {"long": r}}))


def test_wavelength_is_shown_and_never_measured():
    src = source("um.csv", table(["um,A"] + [f"{2.5 + i / 10:.1f},{i / 100}" for i in range(50)]))
    s = spectrum("um", src, 2, 51, x_unit="µm")
    t = post("ftir/spectrum", {"source": src, "pick": s["pick"]}).json()
    assert t["x"][:2] == [2.5, 2.6] and t["x_unit"] == "µm" and t["y"][1] == .01
    assert "does not convert" in post("ftir/measure", {"source": src, "spectrum": s, "settings": SETTINGS}, 422).json()["detail"]


def jws(y, first=1000., last=1090., channels=1, points=None):
    """A minimal compound file with the two streams of a JASCO spectrum."""
    points = len(y) if points is None else points
    info = struct.pack("<6I3d", 3, 1, 0, channels, 1, points, first, last, abs(last - first) / (len(y) - 1)).ljust(96, b"\0")
    # struct above places the channels at 12 and the points at 20
    raw = struct.pack(f"<{len(y)}f", *y)
    mini = info.ljust(128, b"\0") + raw.ljust(-(-len(raw) // 64) * 64, b"\0")
    n = len(mini) // 64
    assert len(mini) <= 1024
    end, free, fat = 0xFFFFFFFE, 0xFFFFFFFF, 0xFFFFFFFD

    def entry(name, kind, start, size):
        text = name.encode("utf-16-le") + b"\0\0"
        return text.ljust(64, b"\0") + struct.pack("<HBB3I", len(text), kind, 1, free, free, free) + b"\0" * 36 + struct.pack("<IQ", start, size)

    header = bytes.fromhex("d0cf11e0a1b11ae1") + b"\0" * 16 + struct.pack("<5H6x", 0x3E, 3, 0xFFFE, 9, 6) + struct.pack("<9I", 0, 1, 1, 0, 4096, 2, 1, end, 0)
    header += struct.pack("<109I", 0, *[free] * 108)
    sectors = [struct.pack("<128I", fat, end, end, 4, end, *[free] * 123),
               entry("Root Entry", 5, 3, len(mini)) + entry("DataInfo", 2, 0, 96) + entry("Y-Data", 2, 2, len(raw)) + b"\0" * 128,
               struct.pack("<128I", 1, end, *[i + 1 if i < n - 1 else end for i in range(2, n)], *[free] * (128 - n)), *[mini.ljust(1024, b"\0")[i:i + 512] for i in (0, 512)]]
    return header + b"".join(sectors)


def test_jasco_files():
    y = [100., 99.5, 80.25, 99.5, 100., 100., 90., 100., 100., 100.]
    sheet, = post("ftir/read", source("a.JWS", jws(y))).json()["sheets"]
    assert [[float(v) for v in r] for r in sheet["cells"][1:]] == [[1000 + 10 * i, v] for i, v in enumerate(y)]
    assert "does not state its units" in sheet["notes"][0]
    assert post("read", source("a.jws", jws(y, 1090., 1000.))).json()["sheets"][0]["cells"][1] == ["1090.0", "100.0"]
    for bad in (jws(y, channels=2), jws(y, points=9), jws(y)[:1200], b"text", jws(y)[:600] + b"\0" * 600):
        assert "Export the spectrum as text" in post("ftir/read", source("a.jws", bad), 422).json()["detail"]


def test_refusals_name_the_file_row():
    lines = ["title", "Wavenumber,Absorbance"] + [f"{1600 + 10 * i},{.5 + max(0, 2 - abs(10 * i - 100) / 25)}" for i in range(21)]
    lines[6] = "1640,n/a"
    src = source("gap.csv", table(lines))
    s = spectrum("gap", src, 3, 23)
    one = {**SETTINGS, "bands": [{**B1, "anchors": ["1630", "1770"]}], "reference": None, "convert": ""}
    assert "file row 7" in post("ftir/measure", {"source": src, "spectrum": s, "settings": one}, 422).json()["detail"]
    r = post("ftir/measure", {"source": src, "spectrum": s, "settings": {**one, "range": ["1645", "1800"], "bands": [{**B1, "anchors": ["1650", "1750"], "band": ["1650", "1750"]}]}}).json()
    assert values(r)["B1 area"] == 100 and r["first_row"] == 8
    assert "Confirm" in post("ftir/measure", {"source": src, "spectrum": {**s, "confirmed": False}, "settings": one}, 422).json()["detail"]
    assert "Add a band" in post("ftir/measure", {"source": src, "spectrum": s, "settings": {**one, "bands": []}}, 422).json()["detail"]
    assert "Choose the unit" in post("ftir/spectrum", {"source": src, "pick": {**s["pick"], "x_unit": ""}}, 422).json()["detail"]
    assert "JCAMP" in post("ftir/read", source("a.dat", (CL44 / "jcamp_affn.jdx").read_bytes()), 422).json()["detail"]


# ------------------------------------------------------------------ figure and CSV
def look(ids, **more):
    axis = {"title": "Axis", "min": None, "max": None}
    return {"width_mm": 84, "height_mm": 70, "font": "DejaVu Sans", "label_size": 8, "tick_size": 7, "legend_size": 6.5, "line_width": 1.2, "marker_size": 3,
            "axes": {"x": axis, "y": axis}, "spectra": {i: {"color": "#257de0", "label": i} for i in ids}, **more}


def test_overlay_without_any_band_and_the_shift_is_disclosed(three):
    pairs, _ = three
    a = analysis(pairs, {**SETTINGS, "bands": [], "reference": None})
    out = post("ftir/figure/preview", {"analysis": a, "figure": look(["Before", "After", "Instrument-export"], offset=.5)}).json()
    assert out["image"].startswith("data:image/png") and any("shifted up by 0.5 AU" in n for n in out["notes"]) and any(n.startswith("Converted to absorbance") and "Instrument-export" in n for n in out["notes"])
    assert not any("Library" in n for n in out["notes"])
    pdf = post("ftir/figure", {"analysis": a, "figure": look(["Before"]), "format": "pdf", "dpi": 300}).content
    assert pdf.startswith(b"%PDF")
    raw = analysis(pairs, {**SETTINGS, "bands": [], "reference": None, "convert": ""})
    notes = post("ftir/figure/preview", {"analysis": raw, "figure": look(["Before", "Instrument-export"])}).json()["notes"]
    assert any(n.startswith("Instrument-export · Not drawn") for n in notes)
    rows = list(csv.DictReader(io.StringIO(post("ftir/export/spectra", {"analysis": raw}).content.decode("utf-8-sig"))))
    assert len(rows) == 201 + 201 + 1001 and (rows[0]["file_row"], rows[0]["position"], rows[0]["signal"]) == ("3", "2000.0", "0.1")


def test_normalized_figure_has_the_numbers_of_21(three):
    from vitrifit3.methods.ftir import METHOD
    a, f = METHOD.analysis(**three[1]), METHOD.figure(**look(["Before", "After"], normalize="area", show_bands=True, offset=1.))
    (snap,), notes = METHOD.panels(a, f)
    old = nf.analyze(reference_dataset(*FILES[1]), {"method": "spectrum", "columns": {"wave": "a", "signal": "b"}, "tolerance": "1e-9", "reference": 2, "normalize": "area",
                                                    "bands": [{k: b[k] for k in ("anchors", "band")} for b in (B1, B2)]})
    after = [t for t in snap["traces"] if t["label"].startswith("After")]
    assert after[0]["y"] == old["series"][0]["y"] and after[0]["yUnit"] == "cm" and after[0]["offset"] == 1.
    assert [t["y"] for t in after[1:]] == [pytest.approx(s["y"], rel=1e-14) for s in old["series"][1:]]
    assert any("divided by the area of its own band B2" in n for n in notes) and snap["axes"]["x"]["reverse"]
