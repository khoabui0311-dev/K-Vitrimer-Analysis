"""Use a synthetic, isolated library and the built app. No external services."""
import json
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

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validation.studio_parts import select_part  # noqa: E402

BASE = "http://127.0.0.1:5173"
EX = Path("examples/workbook/th01")
OUT = Path(os.environ.get("OUT", "shots"))


def demonstrate(browser):
    errors, posts = [], []
    page = browser.new_page(viewport={"width": 1500, "height": 990}, accept_downloads=True)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
    page.on("response", lambda r: print("HTTP", r.status, r.url, flush=True) if r.status >= 400 else None)
    page.set_default_timeout(10000)

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def label(name):
        select_part(page, name)
        return page.get_by_label(name, exact=True)

    def ready():
        page.wait_for_function("""() => {
            const img = document.querySelector('.fs-preview img');
            return img && img.complete && img.naturalWidth && img.style.opacity == '1';
        }""")
        page.locator(".fs-composer").evaluate("el=>el.scrollIntoView({block:'start'})")

    def capture(name):
        ready()
        page.screenshot(path=OUT / (name + ".png"), full_page=True)

    def export(name, fmt="svg"):
        ready()
        if fmt != "json":
            label("Export format").select_option(fmt)
        path = OUT / (name + "." + fmt)
        with page.expect_download() as download:
            button("Data JSON" if fmt == "json" else "Export figure").click()
        download.value.save_as(path)
        return path

    def save():
        ready()
        with page.expect_response(lambda r: r.request.method=="POST" and r.url.endswith("/api/figure-compositions")) as response:
            button("Save new figure").click()
        assert response.value.status == 201, response.value.text()[:400]
        page.locator(".fs-status").first.wait_for()
        return response.value.json()

    def sheet(name, quantities):
        label("Open data file").set_input_files(EX / (name+".csv"))
        button("Create dataset and plot").click()
        page.get_by_role("tab", name=name).wait_for()
        for col, quantity in zip("ABCD", ["Temperature", *quantities]):
            label("Quantity column "+col).fill(quantity)

    def graph():
        gd = page.locator(".th-work .js-plotly-plot")
        box = gd.locator(".nsewdrag").first.bounding_box()
        return gd, box

    def region(start, end):
        gd, box = graph()
        left, right = gd.evaluate("(g,xs)=>xs.map(x=>g._fullLayout.xaxis.l2p(x))", [start,end])
        y = box["y"] + box["height"]*.45
        page.mouse.move(box["x"]+left,y)
        page.mouse.down()
        page.mouse.move(box["x"]+right,y,steps=14)
        page.mouse.up()
        page.locator(".th-readout").filter(has_text=f"{start} → {end} °C").wait_for()

    def move_handle(start, end):
        gd, box = graph()
        left, right = gd.evaluate("(g,xs)=>xs.map(x=>g._fullLayout.xaxis.l2p(x))", [start,end])
        y = box["y"]+box["height"]*.4
        # CL68 uses Plotly editable shapes. Click to activate the selected boundary.
        page.wait_for_function("""(x)=>[...document.querySelectorAll('.th-work .shapelayer path')].some(
            n=>n.style.pointerEvents==='stroke' && Math.abs(n.getBoundingClientRect().left-x)<2)""",arg=box["x"]+left)
        page.mouse.click(box["x"]+left,y)
        page.wait_for_function("""(x)=>[...document.querySelectorAll('.th-work .shapelayer path')].some(
            n=>n.style.pointerEvents==='all' && Math.abs(n.getBoundingClientRect().left-x)<2)""",arg=box["x"]+left)
        page.mouse.move(box["x"]+left,y)
        page.mouse.down()
        page.mouse.move(box["x"]+right,y,steps=15)
        page.mouse.up()

    def pick(temp):
        gd, box = graph()
        x,y = gd.evaluate("""(g,t)=>{
            const i=g.data[0].x.indexOf(t), axis=g._fullLayout;
            return [axis.xaxis.l2p(t),axis.yaxis.l2p(g.data[0].y[i])];
        }""",temp)
        page.mouse.move(box["x"]+x,box["y"]+y)
        page.locator(".th-work .hovertext").first.wait_for()
        page.mouse.click(box["x"]+x,box["y"]+y)

    def analyze(expected):
        with page.expect_response(lambda r:r.url.endswith("/thermal/analyze")) as call:
            button("Analyze").click()
        assert call.value.ok, call.value.text()[:400]
        r = call.value.json()
        values = [m["value"] for m in r["metrics"]]
        print(r["method"],values,flush=True)
        assert abs(values[0]-expected)<.001
        button("Adjust region").wait_for()
        return r

    def archive(specimen=None):
        if specimen:
            label("New specimen label").fill(specimen)
        with page.expect_response(lambda r:r.url.endswith("/thermal") and r.request.method=="POST") as call:
            button("Save result").click()
        assert call.value.status==201, call.value.text()[:400]
        saved = call.value.json()
        page.get_by_text("Saved result · "+saved["analysis_id"][:8]).wait_for()
        return saved

    def screen(name):
        page.mouse.move(8,8)
        page.evaluate("window.scrollTo(0,0)")
        page.locator(".th-work .js-plotly-plot").wait_for()
        page.screenshot(path=OUT/(name+".png"),full_page=True)

    def vector(name):
        doc = ElementTree.parse(export(name)).getroot()
        for attr,mm in (("width",140 if name=="DMA" else 170),("height",90)):
            assert abs(float(doc.attrib[attr].removesuffix("pt"))*25.4/72-mm)<.001
        print(name,doc.attrib["width"],doc.attrib["height"])
        export(name,"pdf")
        return doc

    try:
        page.goto(BASE)
        button("Workbook").click()
        for name in ("DMA-B","DMA-A"):
            sheet(name,["Storage modulus","Loss modulus","Loss factor"])
        button("DMA").click()
        page.get_by_label("Show E′ on a separate axis").check()
        page.locator(".th-work .y2tick").first.wait_for()
        region(30,155)
        move_handle(30,35)
        page.locator(".th-readout").filter(has_text="35 → 155 °C").wait_for()
        move_handle(155,150)
        page.locator(".th-readout").filter(has_text="35 → 150 °C").wait_for()
        pick(85)
        page.get_by_text("Clear pick · row 66").wait_for()
        screen("01-DMA-selection")
        analyze(85)
        button("Library").click()
        page.once("dialog",lambda p:p.accept("TH-01"))
        button("New project").click()
        page.once("dialog",lambda p:p.accept("Polymer"))
        button("New sample").click()
        page.get_by_text("TH-01 / Polymer",exact=True).wait_for()
        project, sample = label("Library project").input_value(),label("Library sample").input_value()
        button("Library").click()
        a = archive("Film A")
        button("Pin for comparison").click()
        label("Thermal dataset").select_option(label="DMA-B")
        page.locator(".th-readout").wait_for()
        region(35,150)
        analyze(95)
        b = archive("Film B")
        page.locator(".th-work .legendtext").filter(has_text="DMA-A").first.wait_for()
        screen("02-DMA-comparison")
        button("Send to Figure Studio").click()
        label("Figure name").fill("DMA comparison")
        label("Legend position").select_option("upper right")
        fig = save()
        curves = fig["design"]["panels"][0]["snapshot"]["traces"]
        assert {c["pin"]["analysis_id"] for c in curves} == {a["analysis_id"],b["analysis_id"]}
        assert [c["axis"] for c in curves]==["y1","y2","y2"]*2
        vector("DMA")
        button("← Back to source").click()
        button("Unpin").click()
        label("Thermal method").select_option("point")
        page.locator(".th-readout").wait_for()
        pick(135)
        page.wait_for_function("()=>document.querySelector('.th-work input[type=number]').value==='135'")
        analyze(12.0149896)
        label("Thermal method").select_option("plateau")
        page.locator(".th-readout").wait_for()
        region(125,155)
        analyze(12.004295)
        archive()
        screen("03-DMA-plateau")
        button("← Back to workbook").click()

        sheet("DSC-Melt",["Mass-normalized heat flow"])
        sheet("DSC-Step",["Heat flow"])
        button("DSC").click()
        page.locator(".th-readout").wait_for()
        region(30,130)
        page.get_by_role("button",name="Pre baseline").click()
        region(35,55)
        page.get_by_role("button",name="Post baseline").click()
        region(105,125)
        label("Endotherm").select_option("endo-up")
        page.get_by_label("Calculate apparent ΔCp").check()
        label("Scan rate").fill("10")
        label("Sample mass").fill("10")
        screen("04-DSC-windows")
        report = analyze(80)
        assert abs(report["metrics"][-1]["value"]-.6)<1e-8
        step = archive("Pan A")
        screen("05-DSC-step")
        button("Send to Figure Studio").click()
        button("Start new figure").click()
        ready()
        button("← Back to source").click()
        label("Thermal dataset").select_option(label="DSC-Melt")
        label("Thermal method").select_option("melting")
        page.locator(".th-readout").wait_for()
        region(65,135)
        label("Endotherm").select_option("endo-up")
        page.get_by_label("Use straight baseline").check()
        page.get_by_label("Calculate window ΔH").check()
        assert not label("Sample mass").count()
        label("Scan rate").fill("10")
        report = analyze(100)
        assert abs(report["metrics"][-1]["value"]-180)<1e-8
        melt = archive("Pan B")
        screen("06-DSC-melting")
        button("Adjust region").click()
        page.locator(".th-readout").filter(has_text="65 → 135 °C").wait_for()
        assert label("Scan rate").input_value()=="10"
        assert page.get_by_label("Use straight baseline").is_checked()
        label("Saved thermal results").select_option(melt["analysis_id"])
        page.get_by_text("Saved result · "+melt["analysis_id"][:8]).wait_for()
        posts.clear()
        button("Send to Figure Studio").click()
        button("Add as panel (b)").click()
        label("Figure name").fill("DSC transitions")
        both = save()
        assert len(both["design"]["panels"])==2
        assert {"(a)", "(b)"}<=set(vector("DSC").itertext())
        capture("07-DSC-studio")
        label("Reopen composition").select_option(fig["id"])
        ready()
        assert json.loads(export("DMA","json").read_text())["design"] == fig["design"]
        label("Reopen composition").select_option(both["id"])
        ready()
        assert json.loads(export("DSC","json").read_text())["design"] == both["design"]
        page.goto(BASE)
        button("Workbook").click()
        button("Library").click()
        label("Library project").select_option(project)
        label("Library sample").select_option(sample)
        button("Library").click()
        for tool, reports in (("DMA",[a,b]),("DSC",[step,melt])):
            button(tool).click()
            for r in reports:
                label("Saved thermal results").select_option(r["analysis_id"])
                page.get_by_text("Saved result · "+r["analysis_id"][:8]).wait_for()
            button("← Back to workbook").click()
        assert not any("/thermal/analyze" in url for url in posts)
        assert not errors,errors
        print("Saved and reopened thermal results and both figures without reanalysis.")
    except Exception:
        print(page.locator("body").inner_text()[-1400:], errors, flush=True)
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
