"""Test the actual bundled server from a foreign cwd with no Python/Node on child PATH."""
import argparse
from contextlib import contextmanager
import hashlib
from fractions import Fraction
import json
import ntpath
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
import traceback

import httpx


def child_environment(source, windows):
    """Strip developer runtime variables; Windows keys are case-insensitive."""
    omit = {"PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "VITRIFIT2_DATA_DIR"}
    if windows:
        omit.add("PATH")
    env = {k: v for k, v in source.items() if k.upper() not in omit}
    if windows:
        win = next((v for k, v in source.items() if k.upper() == "SYSTEMROOT"), None)
        if not win:
            raise RuntimeError("Windows SystemRoot is required for the clean-PATH gate")
        env["PATH"] = ";".join((ntpath.join(win, "System32"), win))
    return env


class SmokeTrace:
    """Bounded diagnostic record for the disposable synthetic HTTP gate."""

    def __init__(self):
        self.phase = "preflight"
        self.requests = []

    def record(self, method, url, started, **outcome):
        self.requests.append({"phase": self.phase, "method": method,
                              "path": httpx.URL(url).path,
                              "elapsed_ms": round((time.monotonic()-started)*1000),
                              **outcome})


class TimedClient(httpx.Client):
    def __init__(self, trace, **kwargs):
        self.trace = trace
        super().__init__(**kwargs)

    def request(self, method, url, *args, **kwargs):
        started = time.monotonic()
        try:
            response = super().request(method, url, *args, **kwargs)
        except Exception as exc:
            self.trace.record(method, url, started, error=type(exc).__name__)
            raise
        self.trace.record(method, url, started, status=response.status_code)
        return response


@contextmanager
def preserve_diagnostics(root, report, trace):
    """Write failure evidence while the synthetic log still exists."""
    try:
        yield
    except BaseException as exc:
        log = root / "server.log"
        try:
            tail = log.read_text(encoding="utf-8", errors="replace")[-20000:]
        except OSError as log_exc:
            tail = f"Server log unavailable: {type(log_exc).__name__}"
        payload = {"ok": False, "phase": trace.phase, "requests": trace.requests,
                   "error": type(exc).__name__, "traceback": traceback.format_exc(),
                   "server_log_tail": tail}
        Path(report).write_text(json.dumps(payload, indent=2), encoding="utf-8")
        raise


def require_library_ready(data, log, expected_count=1):
    if not (data / "vitrifit.sqlite3").is_file():
        raise AssertionError("Server returned health before initializing the explicit library")
    markers = re.findall(r"^VITRIFIT_LIBRARY_READY elapsed_ms=\d+$",
                         log.read_text(encoding="utf-8", errors="replace"), re.MULTILINE)
    if len(markers) != expected_count:
        raise AssertionError(f"Expected {expected_count} library readiness markers before health, found {len(markers)}")


def test(command, report):
    with socket.socket() as s:
        if os.name != "nt":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1",8000))
    smoke_trace = SmokeTrace()
    with tempfile.TemporaryDirectory() as tmp, preserve_diagnostics(Path(tmp), report, smoke_trace):
        root=Path(tmp)
        data=root/"test library"
        work=root/"unrelated cwd"
        work.mkdir()
        log=root/"server.log"
        env=child_environment(os.environ, os.name=="nt")
        env["VITRIFIT2_DATA_DIR"]=str(root/"must-not-be-used")
        def launch():
            with log.open("ab") as out:
                return subprocess.Popen([*command,"--no-browser","--data-dir",str(data)],
                                        cwd=work,env=env,stdout=out,stderr=subprocess.STDOUT)
        def wait(proc,client):
            for _ in range(240):
                if proc.poll() is not None:
                    raise RuntimeError(f"server exited: {log.read_text(errors='replace')[-6000:]}")
                try:
                    r=client.get("/api/health")
                    if r.status_code==200 and r.json().get("application")=="VitriFit 2.0": return
                except httpx.HTTPError: pass
                time.sleep(.25)
            raise RuntimeError(f"server timeout: {log.read_text(errors='replace')[-6000:]}")
        def stop(proc):
            if proc.poll() is None:
                proc.terminate()
                try: proc.wait(timeout=15)
                except subprocess.TimeoutExpired: proc.kill();proc.wait(timeout=10)
        with TimedClient(smoke_trace, base_url="http://127.0.0.1:8000",trust_env=False,timeout=5) as client:
            smoke_trace.phase = "first_start"
            proc=launch()
            try:
                wait(proc,client)
                require_library_ready(data, log)
                smoke_trace.phase = "first_start_checks"
                html=client.get("/").raise_for_status().text
                js=re.search(r'src="(/assets/[^"]+\.js)"',html)
                assert js and len(client.get(js[1]).raise_for_status().content)>10000
                assert client.get("/api/projects").raise_for_status().json()==[]
                pid=client.post("/api/projects",json={"name":"Synthetic installer gate"}).raise_for_status().json()["id"]
                client.post(f"/api/projects/{pid}/samples",json={"name":"Synthetic sample"}).raise_for_status()
                raw=b"100,0.1\n101,0.12\n102,0.14\n103,0.14\n104,0.14\n"
                cfg=dict(encoding="utf-8",delimiter=",",decimal_mark=".",header_rows=0,axis_unit="cm-1",signal_type="absorbance")
                def post(path,selection=None):
                    form={"settings":json.dumps(cfg)}
                    if selection is not None: form["selection"]=json.dumps(selection)
                    return client.post("/api/ftir/"+path,files={"file":("synthetic.csv",raw)},data=form).raise_for_status().json()
                preview=post("preview")
                band=post("band",dict(source_token=preview["source_token"],anchors=[0,4],band=[0,4],relative_tolerance="0"))
                assert band["result"]["peak_height"]["exact"]=="1/50"
                assert band["result"]["signed_area"]["exact"]=="1/25"
                # Independent oracle: flat baseline + two triangular bands.
                # Target height=0.6, area=0.6; reference height=0.4, area=0.4.
                # Both ratios are 3/2. Check original physical-line provenance.
                raw = b"axis,signal\r\n100,0.1\r\n101,0.1\r\n102,0.7\r\n103,0.1\r\n104,0.1\r\n105,0.1\r\n106,0.5\r\n107,0.1\r\n108,0.1\r\n"
                cfg["header_rows"] = 1
                preview = post("preview")
                assert preview["raw_sha256"] == hashlib.sha256(raw).hexdigest()
                assert preview["physical_lines"] == list(range(2, 11))
                ratio_request = dict(source_token=preview["source_token"],
                    target={"anchors":[0,4],"band":[0,4]},
                    reference={"anchors":[5,8],"band":[5,8]},
                    relative_tolerance="0", quantity="height")
                # Reference triangle has one nonzero sample and 1-unit spacing,
                # so areas are height * 1 (target .6, reference .4).
                for quantity in ("height", "area"):
                    ratio_request["quantity"] = quantity
                    response = post("ratio", ratio_request)
                    assert response["result"]["ratio"]["exact"] == "3/2"
                    assert response["physical_lines"]["target"]["peak"] == 4
                    assert response["physical_lines"]["reference"]["peak"] == 8
                refusal = client.post("/api/ftir/ratio",
                    files={"file": ("synthetic.csv", raw+b"\r\n")},
                    data={"settings": json.dumps(cfg), "selection": json.dumps(ratio_request)})
                assert refusal.status_code == 422
                assert "changed since preview" in refusal.text
                # Guided JASCO-style export with single-byte metadata and a footer.
                ir_raw = "Instrument;Équipement\r\nXYDATA\r\n100;0,1\r\n99;0,7\r\n98;0,1\r\nEND\r\n".encode("cp1252")
                ir_files = {"file": ("synthetic-ir.csv", ir_raw)}
                proposed = client.post("/api/ftir/suggest",files=ir_files).raise_for_status().json()
                assert proposed["settings"]["encoding"]=="windows-1252"
                assert proposed["settings"]["layout"]["footer_rows"]==1
                ir_cfg={**proposed["settings"],"axis_unit":"cm-1","signal_type":"absorbance"}
                ir=client.post("/api/ftir/preview",files=ir_files,data={"settings":json.dumps(ir_cfg)}).raise_for_status().json()
                assert ir["axis"]==[100,99,98] and ir["physical_lines"]==[3,4,5]
                assert ir["raw_sha256"]==hashlib.sha256(ir_raw).hexdigest()
                # CX-65: generic UTF-16 import keeps bytes and the exact FTIR result.
                utf16_raw=b"\xfe\xff"+"Échantillon\r\n100,0.1\r\n101,0.12\r\n102,0.14\r\n103,0.14\r\n104,0.14\r\n".encode("utf-16-be")
                utf_files={"file":("synthetic.dpt",utf16_raw)}
                proposal=client.post("/api/ftir/suggest",files=utf_files).raise_for_status().json()
                assert proposal["settings"]["encoding"]=="utf-16"
                assert "axis_unit" not in proposal["settings"] and "signal_type" not in proposal["settings"]
                utf_cfg={**proposal["settings"],"axis_unit":"cm-1","signal_type":"absorbance"}
                utf=client.post("/api/ftir/preview",files=utf_files,data={"settings":json.dumps(utf_cfg)}).raise_for_status().json()
                assert utf["raw_sha256"]==hashlib.sha256(utf16_raw).hexdigest() and utf["physical_lines"]==[2,3,4,5,6]
                utf_result=client.post("/api/ftir/band",files=utf_files,data={"settings":json.dumps(utf_cfg),
                    "selection":json.dumps(dict(source_token=utf["source_token"],anchors=[0,4],band=[0,4],relative_tolerance="0"))}).raise_for_status().json()
                assert utf_result["result"]["peak_height"]["exact"]=="1/50" and utf_result["result"]["signed_area"]["exact"]=="1/25"
                assert client.post("/api/ftir/preview",files=utf_files,data={"settings":json.dumps({**utf_cfg,"encoding":"utf-8"})}).status_code==422
                # Explicit metadata checks detect a numeric-looking footer without removing it.
                metadata_raw=b"FIRSTX;100,00\nLASTX;98,00\nDELTAX;-1,00\nXYDATA\n100,00;0,1\n99,00;0,7\n98,00;0,1\n97,9;0,1\n"
                q=client.post("/api/ftir/suggest",files={"file":("synthetic-footer.csv",metadata_raw)}).raise_for_status().json()
                assert q["point_count"]==4 and any("LASTX disagrees" in w for w in q["warnings"]) and any("DELTAX disagrees" in w for w in q["warnings"])
                # Native DMA/DSC workbook through the installed server, not a core mock.
                from io import BytesIO
                from openpyxl import Workbook
                sample=client.get(f"/api/projects/{pid}/samples").raise_for_status().json()[0]["id"]
                specimen=client.post(f"/api/v2/samples/{sample}/specimens",json={"label":"Synthetic"}).raise_for_status().json()["id"]
                for technique,method,columns in (
                    ("DMA","temperature_ramp",{"temperature_c":"1","storage_modulus":"2","loss_modulus":"3"}),
                    ("DSC","calorimetry",{"temperature_c":"1","heat_flow":"2"})):
                    mid=client.post(f"/api/v2/specimens/{specimen}/measurements",json={"technique":technique,"method":method}).raise_for_status().json()["id"]
                    base=f"/api/v2/measurements/{mid}/thermal/workspace"
                    wb=Workbook();ws=wb.active;ws.title="Heating"
                    ws.append(["T","Signal","Loss"]);ws.append(["C","MPa","MPa"])
                    for i in range(10): ws.append([20+i,100-i,10+i])
                    buffer=BytesIO();wb.save(buffer);workbook_raw=buffer.getvalue()
                    up=client.post(base+"/files",files={"file":("synthetic.xlsx",workbook_raw)}).raise_for_status().json()
                    assert up["sha256"]==hashlib.sha256(workbook_raw).hexdigest()
                    trace=client.post(base+"/trace",json={"file_id":up["file_id"],"columns":columns,"reversal_threshold_c":5,
                        "layout":{"kind":".xlsx","sheet":"Heating","first_row":3,"last_row":12,"delimiter":",","decimal_mark":"."}}).raise_for_status().json()
                    assert trace["trace"]["temperature_c"]==list(range(20,30)) and trace["csv_line"]==list(range(3,13))
                    thermal_raw=("\r\nTempérature;signal;loss\r\n"+"\r\n".join(f"{20+i};{100-i},1;{10+i},2" for i in range(10))+"\r\n").encode("cp1252")
                    up=client.post(base+"/files",files={"file":("synthetic-thermal.csv",thermal_raw)}).raise_for_status().json()
                    assert up["encodings"]==["windows-1252"]
                    inspect=client.post(base+"/inspect",json={"file_id":up["file_id"],"sheet":None,"delimiter":";","encoding":"windows-1252"}).raise_for_status().json()
                    assert inspect["preview"][0]["row"]==1 and inspect["preview"][0]["cells"]==[]
                    trace=client.post(base+"/trace",json={"file_id":up["file_id"],"columns":columns,"reversal_threshold_c":5,
                        "layout":{"kind":".csv","sheet":None,"first_row":3,"last_row":12,"delimiter":";","decimal_mark":",","encoding":"windows-1252"}}).raise_for_status().json()
                    assert trace["trace"]["temperature_c"]==list(range(20,30)) and trace["csv_line"]==list(range(3,13))
                    assert client.get(f"/api/v2/files/{up['file_id']}/raw").raise_for_status().content==thermal_raw
                # Re-run the exact TGA max-DTG acceptance on both the portable and
                # installed executable. The file includes an unmapped time column.
                masses=[100,100,100,100,100,99,95,70,55,52,51]
                tga_raw=("time;gas;temperature;weight\n"+"\n".join(
                    f"{i};N2;{273+i*10},15;{m}" for i,m in enumerate(masses))+"\n").encode()
                tga_cfg=dict(encoding="utf-8",delimiter=";",decimal_mark=",",header_rows=1,
                    temperature_unit="K",mass_unit="percent",reference_mass_mg="10",gas_mode="column",gas="",
                    columns=dict(column_count=4,temperature=3,mass=4,gas=2))
                def tga_post(path,selection=None,raw=tga_raw):
                    form={"settings":json.dumps(tga_cfg)}
                    if selection is not None: form["selection"]=json.dumps(selection)
                    return client.post("/api/tga/"+path,files={"file":("synthetic-tga.csv",raw)},data=form)
                tga_preview=tga_post("preview").raise_for_status().json()
                assert tga_preview["temperature_c"]==list(range(0,101,10))
                assert tga_preview["physical_lines"]==list(range(2,13))
                request=dict(source_token=tga_preview["source_token"],method="max_dtg_onset",
                    baseline=[0,3],dtg_window=[4,10],relative_tolerance="0",bounds_policy="after_baseline_end_before_peak")
                tga=tga_post("analyze",request).raise_for_status().json()
                result=tga["result"]
                assert result["definition_id"]=="tga_onset_tangent_at_max_dtg_v1"
                assert Fraction(result["onset_temperature_c"])==55 and Fraction(result["dtg_at_peak"])==-2
                assert result["peak_row"]==7 and result["dtg_unit"]=="percent per C"
                assert tga["selected_physical_line_bounds"]==[[2,5],[6,12]]
                plots={t["name"]:t for t in tga["plot"]}
                assert plots["Tangent at observed DTG minimum"]["x"]==[55,70]
                assert plots["Tangent at observed DTG minimum"]["y"]==[100,70]
                assert plots["DTG minimum"]["y"]==[-2]
                assert tga_post("analyze",request,raw=tga_raw+b"\n").status_code==422
                # The packaged API must replay exact sessions and refuse changed
                # selections/results; legacy recovery is explicitly a new analysis.
                session=tga_post("session/export",request).raise_for_status().json()
                assert session["schema"]=="vitrifit-tga-session-v2"
                def replay_session(bundle,path="restore",**form):
                    return client.post("/api/tga/session/"+path,
                        files={"file":("synthetic-session.json",json.dumps(bundle).encode())},data=form)
                assert replay_session(session).raise_for_status().json()==tga
                changed={**session,"selection":{**session["selection"],"bounds_policy":"baseline_start_before_peak"}}
                refused=replay_session(changed)
                assert refused.status_code==422 and "input integrity mismatch" in refused.text
                refused=replay_session({**session,"result_sha256":"0"*64})
                assert refused.status_code==422 and "exact-result integrity mismatch" in refused.text
                legacy={key:value for key,value in session.items() if key not in ("input_sha256","result_sha256")}
                legacy["schema"]="vitrifit-tga-session-v1"
                refused=replay_session(legacy)
                assert refused.status_code==422 and refused.json()["detail"]["code"]=="legacy_session_requires_reanalysis"
                assert replay_session(legacy,"reanalyze-legacy").status_code==422
                recovered=replay_session(legacy,"reanalyze-legacy",
                    confirmation="reanalyze-with-current-algorithm").raise_for_status().json()
                assert recovered["replay_verified"] is False and recovered["analysis"]==tga
                assert recovered["session"]==session
                assert not (root/"must-not-be-used").exists()
                assert client.get("/api/health",headers={"Origin":"https://example.invalid"}).status_code==403
            finally: stop(proc)
            smoke_trace.phase = "restart"
            proc=launch()
            try:
                wait(proc,client)
                require_library_ready(data, log, expected_count=2)
                smoke_trace.phase = "restart_checks"
                projects=client.get("/api/projects").raise_for_status().json()
                assert len(projects)==1 and projects[0]["id"]==pid
                assert len(client.get(f"/api/projects/{pid}/samples").raise_for_status().json())==1
            finally: stop(proc)
        server_log_tail = log.read_text(encoding="utf-8", errors="replace")[-20000:]
    Path(report).write_text(json.dumps({"ok":True,"windows_clean_path":os.name=="nt","requests":smoke_trace.requests,"server_log_tail":server_log_tail,"checks":["library initialized before HTTP startup","HTTP startup","bundled JS","project/sample persistence after restart","FTIR multipart exact band and height/area ratios, raw SHA and stale-byte refusal","FTIR Windows-1252 XYDATA guided import and metadata diagnostics","DMA and DSC native workbook and Windows-1252 traces","TGA mapped multipart exact onset/DTG, overlays and source binding","foreign cwd","local-only origin","ignored inherited data-dir","child PATH stripped on Windows"]},indent=2), encoding="utf-8")
    print("PASS executable/server smoke")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--report",required=True)
    parser.add_argument("command",nargs=argparse.REMAINDER)
    args=parser.parse_args()
    command=args.command[1:] if args.command[:1]==["--"] else args.command
    if not command: parser.error("provide executable")
    test(command,args.report)
