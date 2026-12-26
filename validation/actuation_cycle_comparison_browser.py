"""Optional Chromium smoke for CX-22 alone (not full integration acceptance).
Run after web build: python -m validation.actuation_cycle_comparison_browser
Uses disposable synthetic reports, local server and existing Chromium/Playwright.
"""
import os
import re
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

import httpx
from playwright.sync_api import sync_playwright, expect
from vitrifit2.persistence import VitriFitStore
from validation.actuation_cycle_comparison_smoke import make_report


def main():
    root=Path(__file__).resolve().parents[1]
    if not (root/"vitrifit2/web/dist/index.html").exists():
        raise RuntimeError("Build web application before browser smoke")
    # Without this variable the browser that Playwright installed is used.
    executable=os.environ.get("CHROMIUM_EXECUTABLE")
    with TemporaryDirectory() as tmp:
        store=VitriFitStore(Path(tmp)/"store")
        a,_=make_report(store,"A",[25,23,20.5,22,24.5,22,21,23,24])
        b,_=make_report(store,"B",[12,12.5,13.5,13,12,12.3,11,11.4,12.2],kind="thermal_stability",excluded=True)
        port=8000  # the application answers a page only on its own ports
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            sock.bind(("127.0.0.1",port))  # never use a library that is already running
        url=f"http://127.0.0.1:{port}"
        with open(Path(tmp)/"server.log","w+") as log:
            server=subprocess.Popen([sys.executable,"-m","uvicorn","vitrifit2.api:app","--host","127.0.0.1","--port",str(port)],
                cwd=root,env=os.environ|{"VITRIFIT2_DATA_DIR":str(store.root)},stdout=log,stderr=log)
            try:
                for _ in range(100):
                    if server.poll() is not None:
                        log.seek(0);raise RuntimeError(log.read())
                    try:
                        if httpx.get(url+"/api/actuation/reports",timeout=1,trust_env=False).status_code==200:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(.2)
                else:
                    raise RuntimeError("Local server startup timed out")
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(executable_path=executable,headless=True)
                    try:
                        for width in (1440,390):
                            context=browser.new_context(viewport={"width":width,"height":900},accept_downloads=True)
                            errors=[];external=[]
                            def local_only(route):
                                if route.request.url.startswith((url+"/","data:","blob:")):
                                    route.continue_()
                                else:
                                    external.append(route.request.url);route.abort()
                            context.route("**/*",local_only)
                            page=context.new_page()
                            page.on("pageerror",lambda e:errors.append(str(e)))
                            page.goto(url,wait_until="domcontentloaded")
                            page.get_by_role("button",name="Research Workspace",exact=True).click()
                            page.get_by_role("navigation",name="Research tools").get_by_role("button",name="+ New measurement").click()
                            page.get_by_role("radio",name="LCE actuation").check()
                            page.get_by_role("button",name="Open LCE actuation").click()
                            panel=page.locator(".matrix-result").filter(has=page.get_by_role("heading",name="Cross-report cycle comparison & constant-load work",exact=True))
                            pick=panel.get_by_label(re.compile("^Saved report"))
                            for report,number in ((a,3),(b,9)):
                                pick.select_option(report["id"])
                                panel.get_by_label(re.compile("^Included cycle")).select_option(str(number))
                                panel.get_by_role("button",name="Add cycle",exact=True).click()
                            panel.get_by_label(re.compile("^Work calculation")).first.select_option("constant_force_cold_area")
                            panel.get_by_label("Force (N)",exact=True).fill("2.5")
                            panel.get_by_label("Cold area (mm²)",exact=True).fill("2")
                            panel.get_by_text("I confirm a constant tensile load",exact=False).click()
                            panel.get_by_role("button",name="Compare 2 cycles",exact=True).click()
                            expect(panel.get_by_text("12 plotted leg observations",exact=False)).to_be_visible(timeout=20000)
                            expect(panel.locator("table").get_by_role("cell",name="225",exact=True)).to_be_visible()
                            expect(panel.locator(".js-plotly-plot")).to_be_visible()
                            assert panel.locator(".js-plotly-plot").evaluate("(el)=>el.data.length")==4
                            panel.get_by_label("Show absolute length (mm)",exact=True).check()
                            expect(panel.get_by_text("Absolute gauge length (mm)",exact=True)).to_be_visible()
                            with page.expect_download() as dl:
                                panel.get_by_role("button",name="Export exact plotted rows + work CSV").click()
                            assert dl.value.suggested_filename=="VitriFit_Actuation_Comparison.csv"
                            assert len(Path(dl.value.path()).read_text(encoding="utf-8-sig").splitlines())==13
                            panel.get_by_label("Force (N)",exact=True).fill("3")
                            expect(panel.locator(".js-plotly-plot")).to_have_count(0)
                            assert not errors,errors
                            assert not external,external
                            print(f"PASS Chromium {width}px: selection, work, 4 traces, axis switch, CSV download, edit clears stale result")
                            context.close()
                    finally:
                        browser.close()
            finally:
                server.terminate()
                try:server.wait(timeout=5)
                except subprocess.TimeoutExpired:server.kill();server.wait()


if __name__=="__main__":
    main()
