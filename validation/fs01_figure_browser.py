"""Use a synthetic, isolated library and the built app. No external services."""
import csv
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

from PIL import Image
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validation.studio_parts import select_part, unfold  # noqa: E402

BASE = "http://127.0.0.1:5173"
EX = Path("examples/workbook")
OUT = Path(os.environ.get("OUT", "shots"))


def seed(folder):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from vitrifit2 import numeric_dataset as nd, numeric_kinetics as nk, numeric_relaxation as nr
    from vitrifit2.persistence import VitriFitStore

    store = VitriFitStore(folder)
    project = store.create_project("FS-01 references")
    sample = store.create_sample(project, "Polymer A")
    ids = []
    for c in (120, 140, 160, 180, 200):
        stem = f"Arrhenius-{c}C"
        with (EX / "sr01" / (stem + ".csv")).open() as f:
            values = list(csv.reader(f))[2:]
        ds = {"format": nd.FORMAT, "workbook": {"id": stem},
              "columns": [{"id": "t", "name": "Elapsed", "quantity": "Time", "unit": "s"},
                          {"id": "g", "name": "G(t)", "quantity": "Relaxation modulus", "unit": "MPa"}],
              "rows": [[float(t), float(g)] for t, g in values], "display": {"x": "t", "y1": "g", "y2": None}}
        rec = nd.save_dataset(store, sample, request_id="dataset-" + stem, title=stem, kind="workbook", dataset=ds)
        mapping = {"time": "t", "modulus": "g", "first_row": 1, "last_row": 321, "temperature": c,
                   "temperature_unit": "°C", "model": "Single_KWW", "component": "characteristic",
                   "plateau_mode": "Zero", "start_s": 0, "end_s": 1200}
        ids.append(nr.save_fit(store, rec["id"], mapping=mapping, request_id="analysis-" + stem)["run_id"])
    k = nk.kinetics(store, run_ids=ids, kinetic_model="Arrhenius", name="Arrhenius series")
    return project, sample, k


def demonstrate(browser, project, sample, series):
    errors, posts = [], []
    page = browser.new_page(viewport={"width": 1550, "height": 1140}, accept_downloads=True)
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
            copy = button("Save copy")  # the name of the button while a saved figure is open
            (copy if copy.count() else button("Save new figure")).click()
        assert response.value.status == 201, response.value.text()[:400]
        page.locator(".fs-status").first.wait_for()
        return response.value.json()

    try:
        page.goto(BASE)
        button("Workbook").click()
        label("Open data file").set_input_files(EX / "dma_temperature_sweep.csv")
        button("Create dataset and plot").click()
        page.get_by_role("tab", name="dma_temperature_sweep").wait_for()
        for col, quantity in zip("ABD", ["Temperature", "Storage modulus", "Loss factor"]):
            label("Quantity column " + col).fill(quantity)
        label("Plot role column B").select_option("y")
        label("Plot role column C").select_option("")
        label("Plot role column D").select_option("y2")
        button("Send to Figure Studio").click()
        label("Figure name").fill("Dynamic mechanical response")
        label("Left Y title").fill("Storage modulus E′")
        select_part(page, "Left Y scale")
        page.get_by_label("Left Y scale").select_option("log")
        label("Right Y title").fill("tan δ")
        label("Curve color").fill("#1b528e")
        label("Curve label").fill("Storage modulus")
        label("Marker style").select_option("none")
        button("Edit curve 2").click()
        label("Curve label").fill("tan δ")
        label("Curve color").fill("#be5017")
        label("Marker style").select_option("none")
        label("Legend position").select_option("upper right")
        label("Preset name").count()  # selects Page and style
        unfold(page, "Typography and reusable style")
        label("Preset name").fill("Polymer • article")
        button("Save style").click()
        page.get_by_text("Style saved without data", exact=False).wait_for()
        button("Edit curve 2").click()
        label("Curve color").fill("#121212")
        label("Style preset").select_option(label="Polymer • article")
        button("Edit curve 2").click()
        assert label("Curve color").input_value() == "#be5017"
        capture("01-dma")
        export("DMA")
        raw = json.loads(export("DMA", "json").read_text())["design"]["panels"][0]["snapshot"]
        assert [t["axis"] for t in raw["traces"]] == ["y1", "y2"]
        assert [t["yUnit"] for t in raw["traces"]] == ["MPa", "1"]
        print("Quick workbook dual-axis, preset, SVG and JSON", flush=True)

        page.goto(BASE)
        button("Workbook").click()
        button("Library").click()
        label("Library project").select_option(project)
        label("Library sample").select_option(sample)
        button("Library").click()
        button("Stress relaxation").click()
        label("Saved kinetics").select_option(series["id"])
        page.get_by_text("Reopened the saved regression", exact=False).wait_for()
        page.locator(".sr-title nav button").nth(1).click()
        label("Curve display").select_option("ratio")
        button("Send to Figure Studio").click()
        button("Start new figure").click()  # the unsaved DMA figure is open again after the page load
        page.get_by_role("dialog").get_by_role("button", name="Discard changes").click()
        select_part(page, "X scale")
        page.get_by_label("X scale").select_option("log")
        button("Edit curve 2").click()
        label("Line style").select_option("dash")
        label("Line width").fill("1.8")
        label("Curve color").fill("#063c52")
        saved = save()
        traces = saved["design"]["panels"][0]["snapshot"]["traces"]
        assert len(traces) == 10 and traces[1]["dash"] == "dash"
        assert set(series["run_ids"]) == set(saved["provenance"]["run_ids"])
        capture("02-relaxation")
        export("Relaxation")
        button("← Back to source").click()
        page.locator(".sr-title nav button").nth(2).click()
        button("Send to Figure Studio").click()
        button("Start new figure").click()
        capture("03-arrhenius")
        export("Arrhenius")
        label("Reopen composition").select_option(saved["id"])
        ready()
        restored = json.loads(export("Relaxation", "json").read_text())
        assert restored["design"] == saved["design"]
        print("Ten relaxation curves. Saved and reopened. Exported frozen Arrhenius.", flush=True)
        button("← Back to source").click()
        button("Send to Figure Studio").click()
        button("Add as panel (b)").click()
        label("Figure name").fill("Relaxation and temperature dependence")
        both = save()
        kinetic = both["design"]["panels"][1]["snapshot"]["kinetics"]
        assert kinetic["report"] == series["report"]
        assert kinetic["id"] == series["id"]
        doc = ElementTree.parse(export("Composite")).getroot()
        assert {"(a)", "(b)"} <= set(doc.itertext())
        assert "mathdefault" not in "".join(doc.itertext())
        for key, mm in (("width",170), ("height",90)):
            assert abs(float(doc.attrib[key].removesuffix("pt"))*25.4/72-mm)<.001
        export("Composite", "pdf")
        export("Composite", "json")
        for fmt in ("tiff", "png"):
            with Image.open(export("Composite", fmt)) as im:
                assert im.size == (2008, 1063) and abs(im.info["dpi"][0]-300)<.1
        capture("04-composite")
        assert not any("relaxation" in r or "/compare" in r for r in posts), posts
        assert not errors, errors
        print("Two-panel publication. SVG 170 × 90 mm. PNG & TIFF 2008 × 1063 at 300 dpi. No solver POST.", flush=True)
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
        fixture = seed(folder)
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
                    demonstrate(browser, *fixture)
                finally:
                    browser.close()
        finally:
            server.terminate()
            server.wait(timeout=10)
