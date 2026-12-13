"""Run with the built full UI, Playwright and a temporary synthetic library."""
import csv
import io
import json
import math
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen
from xml.etree import ElementTree

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:5173"
EX = Path("examples/workbook/sr01")
OUT = Path(os.environ.get("OUT", "shots"))
API = "/api/v2/numeric"


def demonstrate(browser):
    errors = []

    def fresh():
        page = browser.new_page(viewport={"width": 1536, "height": 1050}, accept_downloads=True)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("response", lambda r: print("HTTP", r.status, r.url, flush=True) if r.status >= 400 else None)
        page.set_default_timeout(12000)
        page.goto(BASE)
        page.get_by_role("button", name="Workbook", exact=True).click()
        return page

    page = fresh()
    project = sample = None

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def label(name):
        return page.get_by_label(name, exact=True)

    def capture(name):
        page.mouse.move(1, 1)
        page.evaluate("document.activeElement?.blur()")
        page.wait_for_timeout(300)
        page.screenshot(path=OUT / (name + ".png"), full_page=True)

    def library():
        button("Library").click()
        label("Library project").select_option(project)
        label("Library sample").select_option(sample)
        button("Library").click()

    def download(name):
        with page.expect_download() as downloading:
            button(name).click()
        content = downloading.value.path().read_bytes()
        (OUT / downloading.value.suggested_filename).write_bytes(content)
        assert content
        return content

    def open_series(stems, temps):
        for stem in stems:
            label("Open data file").set_input_files(EX / (stem + ".csv"))
            button("Create dataset and plot").click()
            page.get_by_role("tab", name=stem).wait_for()
        label("Quantity column A").fill("Time")
        label("Quantity column B").fill("Relaxation modulus")
        button("Stress relaxation").click()
        page.once("dialog", lambda dialog: dialog.accept())
        button("Apply quantities to matching blanks").click()
        for stem, temp in zip(stems, temps, strict=True):
            label("Temperature " + stem).fill(str(temp))
        page.locator(".sr-chart .js-plotly-plot").wait_for()

    def brush():
        hit = page.locator(".sr-chart .nsewdrag")
        hit.scroll_into_view_if_needed()
        box = hit.bounding_box()
        x, y = box["x"], box["y"] + box["height"] * .6
        page.mouse.move(x + box["width"] * .07, y)
        page.mouse.down()
        page.mouse.move(x + box["width"] * .77, y, steps=14)
        page.mouse.up()
        page.wait_for_function("document.querySelector('[aria-label=\"End (s)\"]').value!==''")
        assert 600 < float(label("End (s)").input_value()) < 1150
        # Keep the original loading reference and explicitly exclude one measured point.
        label("Start (s)").fill("0")
        label("Exclude rows").fill("45")
        button("Apply interval to selected").click()

    def fit(model, count, plateau=False):
        label("Relaxation model").select_option(model)
        if plateau:
            page.locator(".sr-advanced summary").click()
            label("Plateau mode").select_option("Fit")
        with page.expect_response(BASE + API + "/relaxation/preview") as resp:
            button(f"Fit selected ({count})").click()
        assert resp.value.ok, resp.value.text()
        page.locator(".sr-chart .js-plotly-plot").wait_for()
        page.wait_for_function("n=>document.querySelector('.sr-chart .js-plotly-plot')?.data?.length===n", arg=count*2)
        return resp.value.json()

    try:
        for mode, model, number in [("Arrhenius","Single_KWW",1),("VFT","Maxwell",4)]:
            if mode == "VFT":
                page.close()
                page = fresh()
            temps = [120,140,160,180,200]
            open_series([f"{mode}-{c}C" for c in temps], temps)
            if mode == "Arrhenius":
                button("Arrhenius-120C").click()
                brush()
                limit = float(label("End (s)").input_value())
                capture("01-prepare")
            button("Continue to Fit & Overlay →").click()
            first = fit(model, 5)
            if mode == "Arrhenius":
                page.wait_for_function("()=>document.querySelector('.sr-chart .js-plotly-plot').data[0].customdata.length>250")
                drawn = page.locator(".sr-chart .js-plotly-plot").evaluate("g=>g.data.map(t=>t.customdata)")
                assert first["selection"]["end_s"] == limit and max(first["time_s"]) <= limit
                assert drawn[0] == first["selection"]["rows"] and drawn[1] == first["grid"]["rows"]
                assert len(drawn[1]) < len(drawn[0]) and 45 not in drawn[0] and 45 not in drawn[1]
                capture("02-overlay")
                assert ElementTree.fromstring(download("Export SVG")).tag.endswith("svg")
                assert b"fit_modulus_mpa" in download("Fit CSV")
                assert json.loads(download("Fit JSON"))["results"]["tau_s"] > 0
            button("Use overlay in Kinetics →").click()
            label("Kinetic model").select_option(mode)
            with page.expect_response(BASE + API + "/relaxation/kinetics") as response:
                button("Calculate " + mode).click()
            assert response.value.ok, response.value.text()
            report = response.value.json()["report"]
            s = report["samples"][0]
            print(mode, s.get("Ea_kj_mol", s.get("parameters")), flush=True)
            if mode=="Arrhenius":
                assert math.isclose(s["Ea_kj_mol"],62,rel_tol=1e-5)
            else:
                assert math.isclose(s["parameters"]["T0"],255,rel_tol=1e-4)
            if mode == "Arrhenius":
                assert not page.request.get(BASE + "/api/projects").json()
                button("Library").click()
                page.once("dialog", lambda prompt: prompt.accept("Polymer references"))
                with page.expect_response(BASE + "/api/projects") as response:
                    button("New project").click()
                project = response.value.json()["id"]
                page.once("dialog", lambda prompt: prompt.accept("Synthetic series"))
                with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/samples")) as response:
                    button("New sample").click()
                sample = response.value.json()["id"]
                page.get_by_text("Polymer references / Synthetic series", exact=True).wait_for()
                button("Library").click()
                assert not page.request.get(BASE + API + "/samples/" + sample + "/datasets").json()
            else:
                library()
            label("Series name").fill(mode+" reference")
            with page.expect_response(BASE + API + "/relaxation/kinetics") as response:
                button("Save series to library").click()
            assert response.value.ok, response.value.text()
            saved = response.value.json()
            assert saved["id"] and s["fitted_curve"] == saved["report"]["samples"][0]["fitted_curve"]
            page.get_by_text("Saved “"+mode+" reference”", exact=False).wait_for()
            capture(f"{number+2:02d}-{mode.lower()}")
            assert ElementTree.fromstring(download("Export SVG")).tag.endswith("svg")
            assert len(list(csv.DictReader(io.StringIO(download("Kinetics CSV").decode())))) in (105,110)
            assert json.loads(download("Kinetics JSON"))["id"]==saved["id"]
            page.close()
            page=fresh()
            library()
            button("Stress relaxation").click()
            calls=[]
            page.on("request", lambda r: calls.append(r.url) if r.method=="POST" else None)
            how=BASE+API+"/relaxation/kinetics/"+saved["id"]
            with page.expect_response(how) as response:
                label("Saved kinetics").select_option(saved["id"])
            assert response.value.json()==saved
            page.get_by_text("Reopened the saved regression", exact=False).wait_for()
            assert json.loads(download("Kinetics JSON"))["report"]==saved["report"]
            assert not calls, calls
            if mode=="Arrhenius":
                capture("04-reopened")
            print("Reopened",mode,saved["id"],flush=True)

        page.close()
        page=fresh()
        open_series(["Dual-KWW-160C","Prony-160C"], [160,160])
        label("Use Prony-160C").uncheck()
        button("Continue to Fit & Overlay →").click()
        dual=fit("Dual_KWW",1)
        assert math.isclose(dual["results"]["tau_s"],125,rel_tol=1e-4)
        label("Use Dual-KWW-160C").uncheck()
        label("Use Prony-160C").check()
        prony=fit("Two-Maxwell (Prony)",1,True)
        assert math.isclose(prony["results"]["reliability"]["plateau_mpa"],.2,abs_tol=1e-6)
        label("Use Dual-KWW-160C").check()
        label("Curve display").select_option("raw")
        page.locator(".sr-advanced summary").click()
        page.wait_for_function("()=>document.querySelector('.sr-chart .js-plotly-plot')?.data?.length===4")
        library()
        button("Save datasets & fits").click()
        page.get_by_text("Saved selected datasets",exact=False).wait_for()
        capture("05-dual-mode")
        assert b"# plateau_mpa" in download("Fit CSV")
        assert json.loads(download("Fit JSON"))["saved"]
        button("Use overlay in Kinetics →").click()
        assert button("Calculate Arrhenius").is_disabled()
        print("Dual KWW and Prony pinned. Mixed definitions blocked.",flush=True)
        assert not errors,errors
    except Exception:
        print(page.locator("body").inner_text()[-1400:], errors,flush=True)
        capture("debug")
        raise


if __name__ == "__main__":
    # Never point the demo at an already running library.
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(("127.0.0.1", 5173))
        probe.listen()
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        env = dict(os.environ, VITRIFIT2_DATA_DIR=folder, VITRIFIT2_PROFILE="full")
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--host", "127.0.0.1",
                                   "--port", "5173", "--no-access-log"], env=env)
        try:
            for _ in range(90):
                if server.poll() is not None:
                    raise RuntimeError("Could not start the test server")
                try:
                    with urlopen(BASE + "/api/profile", timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(.5)
            else:
                raise RuntimeError("No response from test server")
            with sync_playwright() as driver:
                browser = driver.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"))
                try:
                    if server.poll() is not None:
                        raise RuntimeError("The isolated server exited")
                    demonstrate(browser)
                finally:
                    browser.close()
        finally:
            server.terminate()
            server.wait(timeout=10)
