"""Optional real browser gate for FTIR ratio, overlay and exports."""
import base64
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from decimal import Decimal as D
from urllib.request import urlopen
from playwright.sync_api import sync_playwright
from validation.workspace_nav import open_older_viewer


def spectrum(scale):
    y=[scale*(D("0.1")+D("0.0005")*i) for i in range(30)]
    for start,h in [(5,D("0.6")),(18,D("0.4"))]:
        for j,v in enumerate((0,D("0.5"),1,D("0.5"),0)):
            y[start+j]+=scale*h*v
    return ("wavenumber,absorbance\n"+"\n".join(f"{1000+2*i},{v}" for i,v in enumerate(y))+"\n").encode()


def main():
    with tempfile.TemporaryDirectory() as tmp:
        with socket.socket() as check:
            check.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            check.bind(("127.0.0.1",8000))
        base="http://127.0.0.1:8000"
        proc=subprocess.Popen([sys.executable,"-m","uvicorn","vitrifit2.api:app","--host","127.0.0.1","--port","8000"],
            env={**os.environ,"VITRIFIT2_DATA_DIR":tmp},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(120):
                try: urlopen(base,timeout=1).close();break
                except OSError: time.sleep(.25)
            else: raise AssertionError("server not ready")
            with sync_playwright() as p:
                opts={"args":["--no-sandbox"]}
                if os.environ.get("CHROMIUM_EXECUTABLE"): opts["executable_path"]=os.environ["CHROMIUM_EXECUTABLE"]
                browser=p.chromium.launch(**opts)
                page=browser.new_page(viewport={"width":1440,"height":1000},accept_downloads=True)
                page.goto(base);open_older_viewer(page, "FTIR")
                def choose(label,value):
                    if label in ("Encoding","Delimiter","Decimal mark","Axis unit","Signal"):
                        drawer=page.locator(".source-drawer")
                        if drawer.count() and drawer.get_attribute("open") is None: drawer.locator("summary").first.click()
                    page.get_by_role("combobox",name=label,exact=True).select_option(value)
                def load(name,scale):
                    page.get_by_label("Spectrum file").set_input_files({"name":name,"mimeType":"text/csv","buffer":spectrum(scale)})
                    page.get_by_role("button",name="Confirm units & preview").click()
                    page.get_by_text("30 points ·",exact=False).wait_for()
                for key,value in (("Encoding","utf-8"),("Delimiter",","),("Decimal mark","."),("Axis unit","cm-1"),("Signal","absorbance")): choose(key,value)
                page.get_by_label("Header rows").fill("1")
                load("synthetic-a.csv",D(1))
                page.get_by_role("button",name="Pin spectrum for comparison").click()
                page.get_by_text("Spectrum comparison (1/8)").wait_for()
                page.evaluate("document.querySelectorAll('details.ftir-manual').forEach(d=>d.open=true)")  # CL-66: manual entry is under Advanced
                for name,value in zip(("Target anchors lower (cm⁻¹)","Target anchors upper (cm⁻¹)","Target band lower (cm⁻¹)","Target band upper (cm⁻¹)",
                    "Reference anchors lower (cm⁻¹)","Reference anchors upper (cm⁻¹)","Reference band lower (cm⁻¹)","Reference band upper (cm⁻¹)"),(1008,1020,1010,1018,1034,1046,1036,1044)):
                    page.get_by_label(name,exact=True).fill(str(value))
                page.get_by_label("Relative tie tolerance",exact=False).fill("0");choose("Ratio quantity","area")
                page.get_by_role("button",name="Calculate target/reference ratio").click()
                page.get_by_text("Target/reference area ratio:",exact=False).wait_for()
                with page.expect_download() as d: page.get_by_role("button",name="Download exact ratio JSON").click()
                payload=json.loads(d.value.path().read_text())
                assert payload["result"]["ratio"]["exact"]=="3/2"
                load("synthetic-b.csv",D(2))
                assert page.get_by_text("Target/reference area ratio:",exact=False).count()==0
                page.get_by_role("button",name="Pin spectrum for comparison").click()
                page.get_by_text("Spectrum comparison (2/8)").wait_for()
                with page.expect_download() as d: page.get_by_role("button",name="Export unshifted points CSV").click()
                assert len(d.value.path().read_text().splitlines())==61
                with page.expect_download() as d: page.get_by_role("button",name="Export unshifted provenance JSON").click()
                assert len(json.loads(d.value.path().read_text())["traces"])==2
                choose('Comparison view','offset')
                page.get_by_label('Offset step per trace',exact=False).fill('2')
                comparison=page.locator('.comparison-plot-workspace .js-plotly-plot')
                assert '+ display offset' in comparison.evaluate('el=>el.layout.yaxis.title.text')
                assert comparison.evaluate('el=>el.data[1].customdata[0][5]') == 2
                assert comparison.evaluate('el=>el.data[1].y[0]-el.data[1].customdata[0][3]') == 2
                assert 'Unshifted' in comparison.evaluate('el=>el.data[1].hovertemplate')
                comparison.hover()
                with page.expect_download() as d:
                    comparison.locator('.modebar-btn[data-title="Download plot"]').click()
                svg=d.value.path().read_text(encoding='utf-8')
                assert '+ display offset' in svg and 'Display offsets (source unchanged)' in svg
                assert 'Y offset 0' in svg and 'Y offset 2' in svg
                if os.environ.get('CX67_SCREENSHOTS'):
                    from pathlib import Path
                    comparison.screenshot(path=str(Path(os.environ['CX67_SCREENSHOTS'])/'ftir-offset-disclosure.png'))
                choose('Comparison view','overlay')
                assert '+ display offset' not in comparison.evaluate('el=>el.layout.yaxis.title.text')
                with page.expect_download() as d: page.get_by_role("button",name="Save FTIR session").click()
                saved=d.value.path().read_bytes()
                parsed=json.loads(saved)
                assert base64.b64decode(parsed["traces"][0]["raw_base64"])==spectrum(D(1))
                assert base64.b64decode(parsed["traces"][1]["raw_base64"])==spectrum(D(2))
                page.get_by_role("button",name="Remove trace_1").click()
                page.get_by_text("Spectrum comparison (1/8)").wait_for()
                def restore(data):
                    page.get_by_label("Open saved FTIR session",exact=False).set_input_files(
                        {"name":"session.json","mimeType":"application/json","buffer":data})
                parsed["traces"][1]["source_token"]="0"*64
                restore(json.dumps(parsed).encode())
                page.get_by_text("do not match their recorded digests",exact=False).wait_for()
                page.get_by_text("Spectrum comparison (1/8)").wait_for()
                restore(saved)
                page.get_by_text("Spectrum comparison (2/8)").wait_for()
                page.get_by_role("button",name="Use trace_1 for analysis").click()
                page.evaluate("document.querySelectorAll('details.ftir-manual').forEach(d=>d.open=true)")  # CL-66: manual entry is under Advanced
                for name,value in zip(("Target anchors lower (cm⁻¹)","Target anchors upper (cm⁻¹)","Target band lower (cm⁻¹)","Target band upper (cm⁻¹)",
                    "Reference anchors lower (cm⁻¹)","Reference anchors upper (cm⁻¹)","Reference band lower (cm⁻¹)","Reference band upper (cm⁻¹)"),(1008,1020,1010,1018,1034,1046,1036,1044)):
                    page.get_by_label(name,exact=True).fill(str(value))
                page.get_by_label("Relative tie tolerance",exact=False).fill("0");choose("Ratio quantity","area")
                page.get_by_role("button",name="Calculate target/reference ratio").click()
                page.get_by_text("Target/reference area ratio:",exact=False).wait_for()
                with page.expect_download() as d: page.get_by_role("button",name="Download exact ratio JSON").click()
                assert json.loads(d.value.path().read_text())["result"]["ratio"]["exact"]=="3/2"
                choose("Signal","transmittance_percent")
                load("incompatible.csv",D(1))
                page.get_by_role("button",name="Pin spectrum for comparison").click()
                page.get_by_text("Overlay requires identical",exact=False).wait_for()
                page.get_by_text("Spectrum comparison (2/8)").wait_for()
                page.get_by_role("button",name="Remove trace_1").click()
                page.get_by_text("Spectrum comparison (1/8)").wait_for()
                browser.close()
        finally:
            proc.terminate();proc.wait(timeout=10)
    print("PASS browser: FTIR reference ratio, overlay persistence, mismatch refusal, CSV/JSON export, session restore and tamper refusal")


if __name__=="__main__":main()
