"""TH-03 and TH-05. Adapted from archived TH-02 (246185fb). Uses a synthetic, isolated library and the built app. No external services."""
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
from workspace_nav import choose_sample

BASE = "http://127.0.0.1:5173"
EX = Path("examples/workbook/th02")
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

    def sheet(name, quantities, folder=EX):
        label("Open data file").set_input_files(folder / (name+".csv"))
        button("Create dataset and plot").click()
        page.get_by_role("tab", name=name).wait_for()
        for col, quantity in zip("ABCD", quantities):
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
        page.locator(".th-readout").filter(has_text=f"{start} → {end} ").wait_for()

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

    def analyze(expected=None):
        with page.expect_response(lambda r:r.url.endswith("/thermal/analyze")) as call:
            button("Analyze").click()
        assert call.value.ok, call.value.text()[:400]
        r = call.value.json()
        values = [m["value"] for m in r["metrics"]]
        print(r["method"],values,flush=True)
        assert expected is None or abs(values[0]-expected)<.001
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
        path=OUT/(saved["title"]+"-"+saved["method"]+".json")
        with page.expect_download() as downloaded:
            button("Result JSON").click()
        downloaded.value.save_as(path)
        assert json.loads(path.read_text(encoding="utf-8"))==saved
        return saved

    def screen(name):
        page.mouse.move(8,8)
        page.evaluate("window.scrollTo(0,0)")
        page.locator(".th-work .js-plotly-plot").wait_for()
        page.screenshot(path=OUT/(name+".png"),full_page=True)

    def vector(name):
        doc = ElementTree.parse(export(name)).getroot()
        for attr,mm in (("width",140),("height",90)):
            assert abs(float(doc.attrib[attr].removesuffix("pt"))*25.4/72-mm)<.001
        print(name,doc.attrib["width"],doc.attrib["height"])
        export(name,"pdf")
        return doc

    def technique(name):
        page.locator(".wb-toolbar").get_by_role("button", name=name, exact=True).click()

    def method(name):
        label("Thermal method").select_option(name)
        page.locator(".th-readout").wait_for()

    def change_sheet(name):
        label("Thermal dataset").select_option(label=name)
        page.locator(".th-readout").wait_for()

    try:
        page.goto(BASE)
        button("Workbook").click()
        for name in ("TGA-Two","TGA-One"):
            sheet(name,["Temperature","Time","Mass","DTG"])
        technique("TGA")
        page.locator(".th-readout").wait_for()
        label("Atmosphere").fill("N₂")
        label("Mass reference").select_option("first")
        pick(300)
        page.get_by_text("Clear pick · row 101").wait_for()
        summary = analyze(60)
        assert abs(summary["metrics"][3]["value"]-20)<1e-8
        assert [x["loss_percent"] for x in summary["thresholds"]]==[5,10,50]
        button("Library").click()
        page.once("dialog",lambda p:p.accept("TH-03"))
        button("New project").click()
        page.once("dialog",lambda p:p.accept("Polymer"))
        button("New sample").click()
        page.get_by_text("TH-03 / Polymer",exact=True).wait_for()
        project, sample = label("Library project").input_value(),label("Library sample").input_value()
        button("Library").click()
        mass = archive("Pan A")
        screen("01-TGA-thresholds")
        method("supplied")
        label("DTG sign").select_option("signed")
        raw = analyze(300)
        assert raw["metrics"][1]["value"]==.15 and raw["conditions"]["source"]=="supplied"
        method("maxdtg")
        page.get_by_role("button",name="Initial baseline").click()
        region(120,200)
        page.get_by_role("button",name="DTG window").click()
        region(250,350)
        onset = analyze()
        assert abs(onset["metrics"][0]["value"]-(300-4/.149875))<1e-6
        tangent = archive()
        screen("02-TGA-onset")
        button("Send to Figure Studio").click()
        label("Figure name").fill("Thermogravimetry")
        fig = save()
        curves = fig["design"]["panels"][0]["snapshot"]["traces"]
        assert {c["pin"]["analysis_id"] for c in curves} == {tangent["analysis_id"]}
        assert {c["axis"] for c in curves}=={"y1","y2"}
        vector("TGA")
        button("← Back to source").click()
        method("dtg")
        analyze(300)
        archive()
        button("Adjust region").click()
        label("DTG smoothing").select_option("local")
        label("Smoothing window").fill("10")
        smooth = analyze(300)
        assert smooth["conditions"]["smoothing"]["window_c"]=="10" and smooth["series"][1]["name"].startswith("Smoothed")
        page.get_by_role("table",name="Smoothing window comparison").wait_for()
        archive()
        screen("02b-TGA-smoothed")
        button("Adjust region").click()
        assert label("Smoothing window").input_value()=="10"
        label("DTG smoothing").select_option("")
        analyze(300)
        button("Pin for comparison").click()
        change_sheet("TGA-Two")
        label("Atmosphere").fill("N₂")
        analyze(420)
        second = archive("Pan B")
        page.locator(".th-work .legendtext").filter(has_text="TGA-One").first.wait_for()
        screen("03-TGA-comparison")
        button("Unpin").click()
        method("steps")
        label("Mass reference").select_option("manual")
        label("Reference mass").fill("10")
        region(220,300)
        button("+ Add step").click()
        region(380,460)
        analyze(3)
        steps = archive()
        assert steps["metrics"][2]["value"]==5
        screen("04-TGA-steps")
        page.get_by_role("table",name="Comparison table").wait_for() if page.get_by_role("table",name="Comparison table").count() else None
        method("mass")
        label("Atmosphere").fill("N₂")
        label("Residue temperatures").fill("450")
        page.get_by_text("Analysis settings",exact=True).click()
        label("Excluded rows").fill("130-140")
        label("Plot as % of the reference").check()
        masked = analyze()
        assert masked["series"][0]["unit"]=="%" and masked["conditions"]["excluded_rows"]==list(range(130,141))
        screen("04b-TGA-excluded")
        posts.clear()
        button("Send to Figure Studio").click()
        button("Start new figure").click()
        capture("04c-TGA-studio")
        for name,saved in [("TGA",fig)]:
            label("Reopen composition").select_option(saved["id"])
            ready()
            assert json.loads(export(name,"json").read_text())["design"] == saved["design"]
        page.goto(BASE)
        button("Workbook").click()
        button("Library").click()
        label("Library project").select_option(project)
        label("Library sample").select_option(sample)
        button("Library").click()
        sheet("DSC-Cycles",["Temperature","Heat flow"],Path("examples/workbook/th05"))
        technique("DSC")
        page.locator(".th-readout").wait_for()
        label("Scan segment").select_option("2")
        label("Thermal method").select_option("cycles")
        page.get_by_text("Second heating · rows 882–1321").wait_for()
        screen("06-DSC-passes")
        assert button("Analyze").is_disabled()
        page.get_by_text("Pass rule",exact=True).click()
        label("Minimum pass span").fill("300")
        page.get_by_text("No heating or cooling pass of at least 300 °C was found.").wait_for()
        label("Minimum pass span").fill("5")
        page.get_by_text("Second heating · rows 882–1321").wait_for()
        label("I checked these passes against the instrument method").check()
        loops = analyze()
        assert [s["name"] for s in loops["series"]]==["First heating","First cooling","Second heating"]
        cycles = archive("Pan C")
        assert page.locator(".th-work .ytitle").text_content()=="Heat flow (mW)"
        screen("07-DSC-cycles")
        method("step")
        label("Scan segment").select_option("2")
        region(20,90)
        page.get_by_role("button",name="Pre baseline").click()
        region(20,50)
        page.get_by_role("button",name="Post baseline").click()
        region(70,90)
        label("Onset and endset · manual tangent").check()
        region(57,63)
        label("Endotherm").select_option("endo-up")
        label("Calculate apparent ΔCp · constant rate").check()
        label("Scan rate").fill("10")
        label("Sample mass").fill("5")
        tg = {m["name"]:m["value"] for m in analyze(60)["metrics"]}
        assert abs(tg["Tg onset · manual tangent"]-55)<1e-6 and abs(tg["Tg endset · manual tangent"]-65)<1e-6 and abs(tg["Apparent ΔCp"]-.3)<1e-6
        glass = archive()
        screen("08-DSC-Tg")
        button("Pin for comparison").click()
        for name,lo,hi,peak,heat in (("cold_crystallization",95,125,110,-15),("melting",165,195,180,30)):
            method(name)
            label("Scan segment").select_option("2")
            region(lo,hi)
            label("Use straight baseline through selected endpoints").check()
            if name=="melting":
                screen("09-DSC-baseline")
            event = analyze(peak)
            assert abs(event["metrics"][-1]["value"]-heat)<1e-6
            melt = archive()
        screen("10-DSC-melting")
        posts.clear()
        button("Send to Figure Studio").click()
        capture("11-DSC-studio")
        label("Figure name").fill("Melting")
        assert {t["pin"]["analysis_id"] for t in save()["design"]["panels"][0]["snapshot"]["traces"]}=={melt["analysis_id"]}
        button("← Back to source").click()
        label("Saved thermal results").select_option(cycles["analysis_id"])
        page.get_by_text("Saved result · "+cycles["analysis_id"][:8]).wait_for()
        button("Send to Figure Studio").click()
        button("Start new figure").click()
        label("Figure name").fill("Cycles")
        save()
        page.goto(BASE)
        button("Workbook").click()
        button("Library").click()
        label("Library project").select_option(project)
        label("Library sample").select_option(sample)
        button("Library").click()
        for tool, reports in (("TGA",[mass,tangent,steps]),("DSC",[cycles,glass,melt])):
            technique(tool)
            for r in reports:
                label("Saved thermal results").select_option(r["analysis_id"])
                page.get_by_text("Saved result · "+r["analysis_id"][:8]).wait_for()
            button("← Back to workbook").click()
        button("Research Workspace").click()
        label("Project").select_option(project)
        choose_sample(page,sample_id=sample)
        table=page.get_by_role("table",name="Saved measurements")
        row=table.locator("tbody tr").filter(has_text="Pan B")
        row.get_by_text("Analysed · 2 saved").wait_for()
        row.get_by_role("button").click()
        page.get_by_role("button",name=second["analysis_id"][:8]).click()
        page.get_by_text("Saved result · "+second["analysis_id"][:8]).wait_for()
        screen("05-TGA-library")
        assert not any("/thermal/analyze" in url for url in posts)
        assert not errors,errors
        print("Saved and reopened TGA and DSC revisions and figures without reanalysis.")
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
