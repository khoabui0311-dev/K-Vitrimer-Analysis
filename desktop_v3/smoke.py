"""Tests a packaged VitriFit 3 as a user has it: from another folder, without Python on the path, with synthetic files only.

python -m desktop_v3.smoke [--browser] -- path/to/VitriFit3.exe
`--browser` also runs the whole browser check of the repository against the packaged program.
"""
import argparse
import base64
import hashlib
import io
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
SR01 = ROOT / "examples" / "workbook" / "sr01"
URL = "http://127.0.0.1:8030"
METHODS = {"stress_relaxation", "dma", "tensile", "rheology", "dsc", "tga", "ftir", "actuation"}


def environment():
    omit = {"PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"} | ({"PATH"} if os.name == "nt" else set())
    env = {k: v for k, v in os.environ.items() if k.upper() not in omit}
    if os.name == "nt":
        env["PATH"] = os.pathsep.join([os.path.join(os.environ["SYSTEMROOT"], "System32"), os.environ["SYSTEMROOT"]])
    return env


@contextmanager
def started(command):
    with tempfile.TemporaryDirectory() as folder:
        log = Path(folder) / "log.txt"
        with log.open("wb") as out:
            process = subprocess.Popen([*command, "--no-browser"], cwd=folder, env=environment(), stdin=subprocess.DEVNULL, stdout=out, stderr=out)
        try:
            for _ in range(480):
                if process.poll() is not None:
                    raise RuntimeError("The program stopped:\n" + log.read_text(errors="replace")[-4000:])
                try:
                    if httpx.get(URL + "/api/info", trust_env=False, timeout=2).status_code == 200:
                        break
                except httpx.HTTPError:
                    time.sleep(.25)
            else:
                raise RuntimeError("The program does not answer:\n" + log.read_text(errors="replace")[-4000:])
            yield
        finally:
            process.terminate()
            process.wait(20)


def relaxation(client):
    """Opens three curves, fits them, calculates Ea, the master curve and a spectrum, draws, saves and opens again."""
    def post(path, **more):
        r = client.post("/api/" + path, **more)
        assert r.status_code == 200, f"{path}: {r.status_code} {r.text[:500]}"
        return r
    sources, curves, fits = {}, [], {}
    method = {"model": "Single_KWW", "component": "characteristic", "plateau_mode": "Zero", "fixed_plateau_mpa": None}
    for t in (140, 160, 180):
        data = (SR01 / f"Arrhenius-{t}C.csv").read_bytes()
        source, sha = {"name": f"{t}.csv", "base64": base64.b64encode(data).decode()}, hashlib.sha256(data).hexdigest()
        read = post("read", json=source).json()
        assert read["sha256"] == sha
        pick = {"source": sha, "sheet": None, "first_row": 3, "last_row": len(read["sheets"][0]["cells"]), "time_column": 0, "modulus_column": 1,
                "time_unit": "s", "modulus_unit": "MPa", "decimal_comma": False}
        curve = {"id": f"c{t}", "name": f"{t} °C", "series": "S", "pick": pick, "temperature": t, "temperature_unit": "°C", "start_s": None, "end_s": None,
                 "excluded_rows": [], "in_kinetics": True, "evidence": "", "doubts": [], "confirmed": True}
        sources[sha] = source
        curves.append(curve)
        fits[curve["id"]] = post("stress_relaxation/fit", json={"source": source, "curve": curve, "method": method}).json()
    a = {"curves": curves, "method": method, "fits": fits, "kinetics": None, "master_settings": {"series": "S", "reference": "c160"}}
    # The example files were made with 45 s at 160 °C.
    assert abs(fits["c160"]["results"]["tau_s"] / 45 - 1) < 1e-3
    a["kinetics"] = post("stress_relaxation/kinetics", json={"analysis": a}).json()
    a["master"] = post("stress_relaxation/master", json={"analysis": a}).json()
    a["spectra"] = {"c160": post("stress_relaxation/spectrum/c160", json={"analysis": a}).json()}
    saved = post("save", json={"kind": "stress_relaxation", "sources": sources, "analysis": a, "figure": {}}).content
    back = post("open", content=saved).json()
    assert back["analysis"]["fits"].keys() == fits.keys() and back["notes"] == []
    csv = post("stress_relaxation/export/kinetics", json={"analysis": a, "source_names": {}})
    assert len(csv.content) > 200


def workbook(client):
    from openpyxl import Workbook
    book, data = Workbook(), io.BytesIO()
    book.active.append(["Time", "G"])
    book.active.append([1, 2.5])
    book.save(data)
    read = client.post("/api/read", json={"name": "a.xlsx", "base64": base64.b64encode(data.getvalue()).decode()})
    assert read.status_code == 200 and read.json()["sheets"][0]["cells"][1][1].startswith("2.5"), read.text[:300]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", action="store_true")
    parser.add_argument("command", nargs="+")
    args = parser.parse_args()
    command = [str(Path(args.command[0]).resolve()), *args.command[1:]]
    with started(command), httpx.Client(base_url=URL, trust_env=False, timeout=120) as client:
        info = client.get("/api/info").json()
        assert set(info["methods"]) == METHODS, sorted(info["methods"])
        page = client.get("/")
        assert page.status_code == 200 and "<script" in page.text
        assert client.post("/api/open", content=b"{}", headers={"origin": "http://example.org"}).status_code == 403
        relaxation(client)
        workbook(client)
        print("PASS packaged service:", info["version"], ", ".join(sorted(info["methods"])))
        if args.browser:
            subprocess.run([sys.executable, "-m", "validation.v3_analysis_browser", *filter(None, [os.environ.get("VITRIFIT3_SHOTS")])],
                           cwd=ROOT, env={**os.environ, "VITRIFIT3_RUNNING": "1"}, check=True)


if __name__ == "__main__":
    main()
