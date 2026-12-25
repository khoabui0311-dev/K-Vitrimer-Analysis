"""Real Chromium gate for guided thermal windows in Multi-panel Studio.

Run after the production web build; uses only synthetic temporary records.
    python -m validation.guided_publication_browser
"""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright
from vitrifit2.persistence import VitriFitStore
from vitrifit2.sample_profile import create_measurement, create_specimen
from vitrifit2.thermal_workflow import (
    attach_thermal_workspace_file, create_thermal_workspace_analysis,
)
from vitrifit2.material_publication import WORKSPACE_SOURCE_PREFIX
from validation.dma_comparison_browser import seed_comparison, exercise_comparison


def seed(store):
    sample = store.create_sample(store.create_project("Synthetic QA"), "Film A")
    spec = create_specimen(store, sample, "Specimen A")
    dma = create_measurement(store, spec, "DMA", "temperature_ramp")
    dsc = create_measurement(store, spec, "DSC", "calorimetry")
    dm = b"T,Ep,Epp\n"+b"\n".join(f"{t},{t*2},5".encode() for t in range(120,19,-5))
    ds = b"T,Q\n"+b"\n".join(f"{t},{1+t/100}".encode() for t in range(20,121,5))
    fid = attach_thermal_workspace_file(store,dma,"dma-synthetic.csv",dm)["file_id"]
    cfg = dict(columns=dict(temperature_c="T",storage_modulus="Ep",loss_modulus="Epp"),
               reversal_threshold_c=5,modulus_unit="MPa")
    original = create_thermal_workspace_analysis(store,dma,fid,**cfg,label="Full cooling",
            window=dict(row_start=0,row_end=20,direction="cooling"))
    child = create_thermal_workspace_analysis(store,dma,fid,**cfg,label="Pinned child",
            parent_id=original["analysis_id"],window=dict(row_start=2,row_end=18,direction="cooling"))
    fid = attach_thermal_workspace_file(store,dsc,"dsc-synthetic.csv",ds)["file_id"]
    heat = create_thermal_workspace_analysis(store,dsc,fid,columns=dict(temperature_c="T",heat_flow="Q"),
            reversal_threshold_c=5,heat_flow_unit="mW",label="Heating segment",
            window=dict(row_start=0,row_end=20,direction="heating"))
    return original, child, heat


def main():
    with tempfile.TemporaryDirectory() as tmp:
        store = VitriFitStore(Path(tmp)/"store")
        original, child, heat = seed(store)
        seed_comparison(store)
        with socket.socket() as check:
            check.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            check.bind(("127.0.0.1",8000))
        port=8000  # production localhost origin allow-list
        base=f"http://127.0.0.1:{port}"
        with open(Path(tmp)/"server.log","w+") as log:
            proc=subprocess.Popen([sys.executable,"-m","uvicorn","vitrifit2.api:app","--host","127.0.0.1","--port",str(port)],
                env={**os.environ,"VITRIFIT2_DATA_DIR":str(store.root)},stdout=log,stderr=log)
            try:
                for _ in range(120):
                    if proc.poll() is not None:
                        log.seek(0)
                        raise RuntimeError(log.read())
                    try:
                        urlopen(base,timeout=1).close()
                        break
                    except OSError:
                        time.sleep(.25)
                else:
                    raise RuntimeError("Server startup timed out")
                with sync_playwright() as pw:
                    opts={"args":["--no-sandbox"]}
                    if os.environ.get("CHROMIUM_EXECUTABLE"):
                        opts["executable_path"]=os.environ["CHROMIUM_EXECUTABLE"]
                    browser=pw.chromium.launch(**opts)
                    try:
                        page=browser.new_page(viewport={"width":1440,"height":1000},accept_downloads=True)
                        page.set_default_timeout(30_000)
                        errors=[]
                        page.on("pageerror",lambda e: errors.append(str(e)))
                        page.goto(base)
                        page.get_by_role("button",name="Figure Studio",exact=True).click()
                        page.get_by_role("button",name="Figure Composer",exact=True).click()
                        panels=page.locator(".composer-panel")
                        panels.nth(0).get_by_label("Panel content").select_option("dma_storage")
                        panels.nth(1).get_by_label("Panel content").select_option("dsc_heat_flow")
                        chosen=panels.nth(0).get_by_role("checkbox",name="Pinned child",exact=False)
                        expect(chosen).to_be_visible()
                        expect(panels.nth(0).get_by_text("Guided cooling · observations 2–18",exact=False)).to_be_visible()
                        chosen.check()
                        expect(panels.nth(0).get_by_role("checkbox",name="Full cooling",exact=False)).to_be_disabled()
                        panels.nth(1).get_by_role("checkbox",name="Heating segment",exact=False).check()
                        page.get_by_role("button",name="Preview composition").click()
                        expect(page.get_by_alt_text("Rendered multi-panel figure preview")).to_be_visible(timeout=45_000)
                        page.get_by_label("Figure project name").fill("Pinned thermal publication")
                        page.get_by_role("button",name="Save new figure project").click()
                        expect(page.get_by_text("Saved publication project",exact=True)).to_be_visible(timeout=45_000)
                        with page.expect_download() as dl:
                            page.get_by_role("button",name="Download provenance JSON").click()
                        manifest=json.loads(Path(dl.value.path()).read_text())
                        saved_id=manifest["id"]
                        sources=manifest["provenance"]["panels"]
                        assert sources[0]["measurement_analysis_ids"]==[WORKSPACE_SOURCE_PREFIX+child["analysis_id"]]
                        assert sources[0]["sources"][0]["physical_rows"]==list(range(4,21))
                        assert sources[0]["sources"][0]["parent_id"]==original["analysis_id"]
                        assert sources[1]["measurement_analysis_ids"]==[WORKSPACE_SOURCE_PREFIX+heat["analysis_id"]]
                        page.get_by_label("Export format").select_option("svg")
                        with page.expect_download(timeout=45_000) as dl:
                            page.get_by_role("button",name="Export saved figure").click()
                        svg=Path(dl.value.path()).read_text()
                        assert "cooling" in svg and "heating" in svg and "Storage modulus" in svg and "Heat flow" in svg
                        page.reload()
                        page.get_by_role("button",name="Figure Studio",exact=True).click()
                        page.get_by_role("button",name="Figure Composer",exact=True).click()
                        page.get_by_label("Open a saved figure").select_option(saved_id)
                        expect(page.get_by_text("Saved publication project",exact=True)).to_be_visible(timeout=45_000)
                        page.get_by_role("group",name="Show",exact=True).get_by_role("button",name="Sources",exact=True).click()
                        expect(page.locator(".composer-panel").nth(0).get_by_role("checkbox",name="Pinned child",exact=False)).to_be_checked()
                        exercise_comparison(page, base)
                        assert not errors,errors
                        print("PASS browser: guided cooling/heating source selection, alternate-window guard, preview, frozen figure export, exact provenance and reopen")
                    except Exception:
                        print("Browser diagnostics:", page.url, page.locator("body").inner_text()[:2500], errors)
                        log.seek(0)
                        print("Server diagnostics:", log.read()[-3000:])
                        raise
                    finally:
                        browser.close()
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


if __name__=="__main__":
    main()
