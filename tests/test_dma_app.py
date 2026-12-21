"""Workspace, project files and the local HTTP API of the VitriFit DMA app."""
import base64
import json
import threading
import urllib.error
import urllib.request
from urllib.parse import quote

import pytest

from vitrifit_dma import synthetic
from vitrifit_dma.server import make_server
from vitrifit_dma.workspace import Workspace, WorkspaceError


@pytest.fixture()
def server():
    httpd = make_server(0)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def call(base, path, body=None, method=None, headers=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + "/api/" + path, data=data, method=method or ("GET" if body is None else "POST"),
                                 headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req) as r:
        raw = r.read()
        return (json.loads(raw) if "json" in r.headers["Content-Type"] and not r.headers.get("Content-Disposition")
                else (raw, dict(r.headers)))


def csv_bytes(**kw):
    return synthetic.to_csv(synthetic.ramp(step=1.0, **kw), delimiter=";", decimal=",",
                            preamble=["Instrument;synthetic", ""]).encode("cp1252")


IMPORT = {"mapping": {"time": 0, "temperature": 1, "storage": 2, "loss": 3, "tan_delta": 4},
          "units": {"temperature": "°C", "modulus": "MPa", "time": "min"},
          "options": {"encoding": "cp1252", "delimiter": ";", "decimal": ",", "skip_lines": 2, "header_rows": 1}}


def test_http_flow_import_analyse_export_project(server):
    raw = csv_bytes()
    prev = call(server, "preview", {"filename": "a.txt", "data_base64": base64.b64encode(raw).decode()})
    assert prev["suggested"]["skip_lines"] == 2 and prev["suggested_mapping"]["storage"]["unit"] == "MPa"
    r = call(server, "import", {"filename": "a.txt", "data_base64": base64.b64encode(raw).decode(), "label": "Film A",
                                **IMPORT})
    sid = r["sample_id"]
    q = quote(sid)
    tr = call(server, f"trace/{q}")
    assert [round(c["temperature_c"]) for c in tr["candidates"]] == [105]
    recipe = {"peaks": [{"label": "Tα", "t_low": 80, "t_high": 130}],
              "rubbery_modulus": {"mode": "window", "t_low": 160, "t_high": 190}, "density_g_cm3": 1.2}
    out = call(server, f"sample/{q}/recipe", {"recipe": recipe})
    rows = {r["label"]: r for r in out["state"]["samples"][0]["rows"]}
    assert rows["Tα"]["value"] == 105.0 and rows["Mc"]["valid"]
    csv_raw, headers = call(server, "results.csv")
    assert b"dma_tan_delta_peak_v1" in csv_raw and "attachment" in headers["Content-Disposition"]
    png = call(server, "figure/preview", {"format": {"template": "F1"}, "samples": [sid]})
    assert png["checks"][0]["rule"] == "column_width" and base64.b64decode(png["png_base64"])[:4] == b"\x89PNG"
    tif, h = call(server, "figure/export", {"format": {"template": "F1"}, "samples": [sid], "kind": "tiff"})
    assert h["Content-Type"] == "image/tiff" and tif[:2] in (b"II", b"MM")
    proj, _ = call(server, "project")
    call(server, "new", {})
    assert call(server, "state")["samples"] == []
    reopened = call(server, "project", json.loads(proj))
    assert reopened["report"] == [{"sample_id": sid, "data_identical": True}]
    assert {r["label"] for r in reopened["state"]["samples"][0]["rows"]} >= {"Tα", "ν", "Mc"}


def test_bad_requests_are_reported_not_crashing(server):
    with pytest.raises(urllib.error.HTTPError) as e:
        call(server, "sample/nope/recipe", {"recipe": {}})
    assert e.value.code == 400 and "Unknown sample" in json.loads(e.value.read())["error"]
    with pytest.raises(urllib.error.HTTPError) as e:
        call(server, "demo", {}, headers={"Origin": "http://evil.example"})
    assert e.value.code == 403
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(server + "/../vitrifit_dma/server.py")
    assert e.value.code == 404


def test_static_files_are_served(server):
    with urllib.request.urlopen(server + "/") as r:
        assert b"VitriFit DMA" in r.read()
    with urllib.request.urlopen(server + "/vendor/kpa_plot_geometry.mjs") as r:
        assert r.headers["Content-Type"].startswith("text/javascript")


def test_demo_groups_and_averaging_is_opt_in():
    ws = Workspace()
    ws.load_demo()
    assert ws.synthetic and ws.group_summaries() == []  # averaging off by default
    ws.set_groups(True, ws.groups)
    ta = next(g for g in ws.group_summaries() if g["label"] == "Tα")
    assert ta["n"] == 3 and ta["mean"] == pytest.approx((105 + 107 + 104) / 3)
    assert "group,label,mean" in ws.results_csv()


def test_project_detects_tampered_file():
    ws = Workspace()
    ws.load_demo()
    proj = ws.to_project()
    proj["samples"][0]["file"]["data_base64"] = base64.b64encode(b"x" + base64.b64decode(
        proj["samples"][0]["file"]["data_base64"])).decode()
    with pytest.raises(WorkspaceError, match="SHA-256"):
        Workspace().load_project(proj)


def test_format_file_round_trip_drops_sample_colours():
    ws = Workspace()
    ws.load_demo()
    ws.set_figure_format({"template": "F3", "font_pt": 7, "colors": {"Film A-1": "#123456"}})
    fmt = Workspace.read_format_file(ws.format_file())
    assert fmt["template"] == "F3" and fmt["font_pt"] == 7 and fmt["colors"] == {}
    with pytest.raises(WorkspaceError):
        Workspace.read_format_file({"schema": "other"})


def test_recipe_errors_do_not_lose_other_results():
    ws = Workspace()
    ws.load_demo()
    sid = ws.order[0]
    r = dict(ws.samples[sid]["recipe"])
    r["peaks"] = r["peaks"] + [{"label": "out of range", "t_low": 300, "t_high": 400}]
    an = ws.set_recipe(sid, r)
    assert any("fewer than" in e for e in an["errors"]) and any(i["label"] == "Tα" for i in an["items"])
