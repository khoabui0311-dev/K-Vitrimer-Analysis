"""Test the actual bundled server from a foreign cwd with no Python/Node on child PATH."""
import argparse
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


def test(command, report):
    with socket.socket() as s:
        if os.name != "nt":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1",8000))
    with tempfile.TemporaryDirectory() as tmp:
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
        with httpx.Client(base_url="http://127.0.0.1:8000",trust_env=False,timeout=5) as client:
            proc=launch()
            try:
                wait(proc,client)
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
                assert not (root/"must-not-be-used").exists()
                assert client.get("/api/health",headers={"Origin":"https://example.invalid"}).status_code==403
            finally: stop(proc)
            proc=launch()
            try:
                wait(proc,client)
                projects=client.get("/api/projects").raise_for_status().json()
                assert len(projects)==1 and projects[0]["id"]==pid
                assert len(client.get(f"/api/projects/{pid}/samples").raise_for_status().json())==1
            finally: stop(proc)
    Path(report).write_text(json.dumps({"ok":True,"windows_clean_path":os.name=="nt","checks":["HTTP startup","bundled JS","project/sample persistence after restart","FTIR multipart exact result","foreign cwd","local-only origin","ignored inherited data-dir","child PATH stripped on Windows"]},indent=2))
    print("PASS executable/server smoke")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--report",required=True)
    parser.add_argument("command",nargs=argparse.REMAINDER)
    args=parser.parse_args()
    command=args.command[1:] if args.command[:1]==["--"] else args.command
    if not command: parser.error("provide executable")
    test(command,args.report)
