"""FS-02 browser checks: overlay identity, unsaved edits, figure size and disclosures. Synthetic, isolated library.

    OUT=shots python validation/fs02_figure_stability_browser.py            # both parts, in parallel
    OUT=shots python validation/fs02_figure_stability_browser.py identity   # one part
"""
import json
import os
import re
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
from validation.fs01_figure_browser import EX, seed  # noqa: E402
from validation.studio_parts import ORDER, choose, select_part, unfold  # noqa: E402

OUT = Path(os.environ.get("OUT", "shots"))
SCALE = 1
PORTS = {"identity": 5173, "drafts": 8000}  # the app accepts these origins only
DMA = ["Temperature", "Storage modulus", "Loss modulus", "Loss factor"]


class Studio:
    def __init__(self, page, base):
        self.p, self.base, self.errors, self.dialogs = page, base, [], []
        page.set_default_timeout(9000)
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.accept = True

        def answer(d):
            self.dialogs.append(d.type)
            d.accept() if self.accept else d.dismiss()
        page.on("dialog", answer)

    def b(self, name):
        if name in ORDER:
            select_part(self.p, name)
        return self.p.get_by_role("button", name=name, exact=True)

    def f(self, name):
        select_part(self.p, name)
        return self.p.get_by_label(name, exact=True)

    def part(self, name): choose(self.p, name)

    def fold(self, title, field="Journal size"):
        """Open the folded settings with this title. They stand beside `field`, in Page and style by default."""
        select_part(self.p, field)
        unfold(self.p, title)

    def view(self, name):
        """Sources, Figure or Saved version of a figure from saved analyses."""
        button = self.p.get_by_role("group", name="Show").get_by_role("button", name=name, exact=True)
        if button.get_attribute("aria-pressed") != "true":
            button.click()

    def ask(self): return self.p.get_by_role("dialog", name="Save changes to this figure?")

    def ready(self):
        self.p.wait_for_function("()=>{const i=document.querySelector('.fs-preview img');"
                                 "return i&&i.complete&&i.naturalWidth&&i.style.opacity=='1'}")

    def design(self):
        with self.p.expect_download() as d:
            self.b("Data JSON").click()
        return json.loads(Path(d.value.path()).read_text())

    def draft(self):
        d = self.design()
        return d["name"], d["design"]

    def sheet(self, path, quantities):
        path = Path(path)
        self.f("Open data file").set_input_files(path)
        self.b("Create dataset and plot").click()
        self.p.get_by_role("tab", name=path.stem).wait_for()
        for column, quantity in zip("ABCDEF", quantities):
            self.f("Quantity column " + column).fill(quantity)

    def dma(self, name, a=35, b=150):
        """Import a film, drag the analysis window and return the calculated report."""
        self.sheet(EX / "th01" / (name + ".csv"), DMA)
        self.b("DMA").click()
        self.p.locator(".th-readout").wait_for()
        graph = self.p.locator(".th-work .js-plotly-plot")
        box = graph.locator(".nsewdrag").first.bounding_box()
        l, r = graph.evaluate("(g,xs)=>xs.map(x=>g._fullLayout.xaxis.l2p(x))", [a, b])
        y = box["y"] + box["height"] * .45
        self.p.mouse.move(box["x"] + l, y)
        self.p.mouse.down()
        self.p.mouse.move(box["x"] + r, y, steps=14)
        self.p.mouse.up()
        self.p.locator(".th-readout").filter(has_text=f"{a} → {b} °C").wait_for()
        with self.p.expect_response(lambda r: r.url.endswith("/thermal/analyze")) as reply:
            self.b("Analyze").click()
        return reply.value.json()

    def send(self, choice=None):
        self.b("Send to Figure Studio").click()
        if choice:
            self.b(choice).click()

    def back(self):
        self.b("← Back to source").click()
        if self.b("← Back to workbook").count():
            self.b("← Back to workbook").click()

    def save(self):
        self.ready()
        """Store an independent figure. The button is called Save copy once a saved figure is open."""
        copy = self.b("Save copy")
        return self.saving(copy if copy.count() else self.b("Save new figure"))

    def saving(self, button):
        with self.p.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/api/figure-compositions")) as reply:
            button.click()
        assert reply.value.status == 201, reply.value.text()[:400]
        return reply.value.json()

    def reopen(self, record): self.f("Reopen composition").select_option(record["id"])
    def saved(self): return json.loads(urlopen(self.base + "/api/figure-compositions").read())

    def export(self, name, fmt):
        self.ready()
        self.f("Export format").select_option(fmt)
        with self.p.expect_download() as d:
            self.b("Export figure").click()
        path = OUT / f"{name}.{fmt}"
        d.value.save_as(path)
        return path

    def shot(self, name):
        self.ready()
        self.p.evaluate("window.scrollTo(0,0)")
        self.p.screenshot(path=OUT / (name + ".png"), full_page=True)

    def size(self): return [float(self.f(k + " (mm)").input_value()) for k in ("Width", "Height")]
    def notices(self): return self.p.locator(".fs-gap[role=status]").all_inner_texts()


def physical(path):
    """Width and height in mm, measured in the exported file."""
    if path.suffix == ".svg":
        root = ElementTree.parse(path).getroot()
        return [float(root.attrib[k].removesuffix("pt")) * 25.4 / 72 for k in ("width", "height")]
    if path.suffix == ".pdf":
        box = re.search(rb"/MediaBox\s*\[\s*0 0 ([\d.]+) ([\d.]+)", path.read_bytes()).groups()
        return [float(v) * 25.4 / 72 for v in box]
    with Image.open(path) as im:
        return [n / d * 25.4 for n, d in zip(im.size, im.info["dpi"])]


def identity(u, fixture):
    project, sample, series = fixture
    u.p.goto(u.base)
    u.b("Workbook").click()
    reports = [u.dma("DMA-A")]
    u.send()
    u.ready()
    u.back()
    reports.append(u.dma("DMA-B"))
    u.send("Overlay on (a)")
    u.shot("after-1-overlay")
    traces = u.design()["design"]["panels"][0]["snapshot"]["traces"]
    assert [t["label"] for t in traces if t["inLegend"]] == [
        "DMA-A · tan δ", "DMA-A · Tα · tan δ peak", "DMA-B · tan δ", "DMA-B · Tα · tan δ peak"]
    colors = [{t["color"] for t in traces if t["pin"]["title"] == n} for n in ("DMA-A", "DMA-B")]
    assert not colors[0] & colors[1], colors
    source = [s for r in reports for s in r["series"]]
    assert [(t["x"], t["y"], t["rows"], t["yUnit"]) for t in traces] == [(s["x"], s["y"], s["rows"], s["unit"]) for s in source]
    assert [t["pin"]["digest"] for t in traces] == [r["digest"] for r in reports for _ in r["series"]]
    svg = u.export("overlay", "svg").read_text()
    assert "DMA-A · tan δ" in svg and "DMA-B · tan δ" in svg
    print("Overlay: distinct labels and colours; coordinates, rows and digests equal the source", flush=True)

    overlay = u.save()
    # Styles a person chose survive a further overlay.
    u.b("Edit curve 3").click()
    u.f("Curve label").fill("Annealed film")
    u.f("Curve color").fill("#cc0000")
    u.f("Line width").fill("2.4")
    u.b("← Back to source").click()
    u.send("Overlay on (a)")
    u.ready()
    more = u.design()["design"]["panels"][0]["snapshot"]["traces"]
    assert [more[2][k] for k in ("label", "color", "width")] == ["Annealed film", "#cc0000", 2.4]
    visible = [t["label"] for t in more if t["inLegend"]]
    assert len(set(visible)) == len(visible) == 6, visible
    print("Edited label, colour and width kept after a third overlay", flush=True)
    u.reopen(overlay)
    u.ask().get_by_role("button", name="Discard changes").click()
    u.p.wait_for_function("n=>document.querySelectorAll('.fs-traces>div').length===n", arg=len(traces))
    u.ready()
    assert u.draft() == (overlay["name"], overlay["design"])

    # A chosen journal size survives adding, moving and removing panels.
    u.f("Journal size").select_option(label="Double column")
    assert u.size() == [170, 140]
    u.back()
    u.b("Library").click()
    u.f("Library project").select_option(project)
    u.f("Library sample").select_option(sample)
    u.b("Library").click()
    u.b("Stress relaxation").click()
    u.f("Saved kinetics").select_option(series["id"])
    u.p.get_by_text("Reopened the saved regression", exact=False).wait_for()
    u.p.locator(".sr-title nav button").nth(1).click()
    u.send("Add as panel (b)")
    u.ready()
    assert u.size() == [170, 140] and u.f("Journal size").input_value().startswith("ACS/RSC Double")
    u.back()
    u.sheet(EX / "dma_temperature_sweep.csv", ["Temperature", "Storage modulus"])
    u.send("Add as panel (c)")
    u.ready()
    assert u.size() == [170, 140]
    u.shot("after-2-size")
    u.f("Figure name").fill("Three panels")
    three = u.save()
    for fmt in ("svg", "pdf", "png", "tiff"):
        measured = physical(u.export("three-panels", fmt))
        assert all(abs(a - b) < .06 for a, b in zip(measured, (170, 140))), (fmt, measured)
    first = (OUT / "three-panels.png").read_bytes()
    u.b("(b) relaxation").click()
    u.b("Remove panel").click()
    u.ready()
    assert u.size() == [170, 140]
    u.reopen(three)
    u.ask().get_by_role("button", name="Discard changes").click()
    u.b("(c) workbook").wait_for()
    assert u.draft() == ("Three panels", three["design"])
    assert u.export("three-panels", "png").read_bytes() == first
    pins = [t["pin"] for p in three["design"]["panels"] for t in p["snapshot"]["traces"]]
    listed = [s for p in three["provenance"]["panels"] for s in p["sources"]]
    assert len(pins) == len(listed) and all(p.items() <= s.items() for p, s in zip(pins, listed))
    # Custom dimensions are kept too.
    u.f("Width (mm)").fill("160")
    u.f("Height (mm)").fill("150")
    u.back()
    u.send("Add as panel (d)")
    u.ready()
    assert u.size() == [160, 150]
    print("Size: 170 × 140 and 160 × 150 mm kept. SVG, PDF, PNG and TIFF measured. Reopened PNG identical", flush=True)


def drafts(u, fixture):
    path = Path(tempfile.mkdtemp()) / "no_units.csv"
    path.write_text("Temperature,Signal\n" + "\n".join(f"{t},{t*t/100}" for t in range(20, 121, 10)))
    u.p.goto(u.base)
    u.b("Workbook").click()
    u.sheet(path, ["Temperature", "Signal"])
    u.send()
    u.ready()
    assert any("Unit not set" in n for n in u.notices()) and any("not saved in the Research Library: no_units" in n for n in u.notices())
    assert not any("outside" in n for n in u.notices())
    before = u.draft()[1]["panels"][0]["snapshot"]["traces"]
    u.part("Edit X axis")
    axis = u.p.locator(".fs-axis").first
    axis.locator("label.field").filter(has_text="X range").locator("select").select_option("manual")
    for i, limit in enumerate(("50", "100")):
        axis.locator(".axis-limits input").nth(i).fill(limit)
    u.p.get_by_text("5 of 11 point(s) outside the axis limits").wait_for()
    u.shot("after-3-warnings")
    name, edited = u.draft()
    axis = edited["panels"][0]["snapshot"]["axes"]["x"]
    assert (axis["rangeMode"], float(axis["min"]), float(axis["max"])) == ("manual", 50, 100)
    assert edited["panels"][0]["snapshot"]["traces"] == before
    print("Warnings: clipped points, unit not set, unsaved source. Limits and data unchanged", flush=True)

    # Start new figure: cancel, Escape, then save.
    u.back()
    u.send("Start new figure")
    u.ask().wait_for()
    u.p.screenshot(path=OUT / "after-4-unsaved.png")
    u.ask().get_by_role("button", name="Cancel").click()
    assert u.draft() == (name, edited)
    u.b("Start new figure").click()
    u.p.keyboard.press("Escape")
    assert not u.ask().count() and u.draft() == (name, edited) and u.saved() == []
    u.f("Figure name").fill("")
    u.b("Start new figure").click()
    assert u.ask().get_by_role("button", name="Save as new figure").is_disabled()
    u.ask().get_by_role("button", name="Cancel").click()
    u.f("Figure name").fill("First")
    u.b("Start new figure").click()
    first = u.saving(u.ask().get_by_role("button", name="Save as new figure"))
    u.p.locator(".fs-offer").wait_for(state="detached")
    u.ready()
    assert first["name"] == "First" and first["design"]["panels"][0]["snapshot"] == edited["panels"][0]["snapshot"]
    assert u.draft()[1]["panels"][0]["snapshot"]["axes"]["x"]["rangeMode"] == "auto"
    print("Start new figure: Cancel and Escape keep the exact draft; Save stores it, then continues", flush=True)

    # An untouched plot needs no question. A saved figure is never overwritten.
    u.reopen(first)
    u.p.locator(".fs-status").filter(has_text="First").wait_for()
    assert not u.ask().count() and u.draft() == ("First", first["design"])
    u.f("Curve color").fill("#123456")
    changed = u.draft()
    u.back()
    assert u.p.locator(".fs-composer").is_hidden()
    u.send()
    assert u.draft() == changed
    u.p.locator(".fs-offer").get_by_role("button", name="Cancel").click()
    second = u.save()
    assert second["id"] != first["id"] and len(u.saved()) == 2
    u.f("Curve color").fill("#654321")
    changed = u.draft()
    u.reopen(first)
    u.ask().get_by_role("button", name="Cancel").click()
    assert u.draft() == changed and u.f("Reopen composition").input_value() == second["id"]
    u.reopen(first)
    third = u.saving(u.ask().get_by_role("button", name="Save copy"))
    u.p.locator(".fs-status").filter(has_text=first["id"][:8]).wait_for()
    assert u.draft() == ("First", first["design"])
    assert third["design"]["panels"][0]["snapshot"]["traces"][0]["color"] == "#654321" and len(u.saved()) == 3
    record = json.loads(urlopen(u.base + "/api/figure-compositions/" + first["id"]).read())
    assert record["design"] == first["design"] and record["provenance"] == first["provenance"]
    print("Reopen: Cancel keeps the draft; Save adds a record; the first figure is unchanged", flush=True)

    # Page reload, with an empty workbook so that only the composer can ask.
    u.p.goto(u.base)
    u.b("Figure Studio").first.click()
    u.b("Figure Composer").click()
    u.p.locator("select").filter(has=u.p.locator(f"option[value='{first['id']}']")).select_option(first["id"])
    u.ready()
    u.dialogs.clear()
    u.f("Curve color").fill("#00aa00")
    changed = u.draft()
    u.accept = False
    u.p.evaluate("setTimeout(()=>location.reload(),0)")
    u.p.wait_for_timeout(600)
    assert u.dialogs == ["beforeunload"] and u.draft() == changed
    u.accept = True
    u.save()
    u.dialogs.clear()
    u.p.reload()
    assert u.dialogs == []
    print("Reload: asks with unsaved edits, staying keeps the draft, no question after saving", flush=True)

    # The computed-panel composer is protected when a plot arrives.
    u.b("Figure Studio").first.click()
    u.b("Figure Composer").click()
    u.p.get_by_label("Figure project name").fill("Computed draft")
    u.b("Quick Analysis").click()
    u.b("Workbook").click()  # the temporary sheet is restored after a reload
    u.send()
    u.ask().get_by_role("button", name="Cancel").click()
    assert u.p.get_by_label("Figure project name").input_value() == "Computed draft"
    print("Computed-panel draft kept when a plot is sent and the question is cancelled", flush=True)


def run(part):
    port = PORTS[part]
    base = f"http://127.0.0.1:{port}"
    try:
        urlopen(base, timeout=1)
        raise SystemExit(f"Port {port} is in use. Stop the running app first.")
    except OSError:
        pass
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        fixture = seed(folder)
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "vitrifit2.api:app", "--host", "127.0.0.1",
                                   "--port", str(port), "--log-level", "warning"],
                                  env=dict(os.environ, VITRIFIT2_DATA_DIR=folder, VITRIFIT2_PROFILE="full"))
        try:
            for _ in range(120):
                try:
                    urlopen(base + "/api/health", timeout=1).close()
                    break
                except OSError:
                    time.sleep(.25)
            with sync_playwright() as driver:
                browser = driver.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"))
                page = browser.new_page(viewport={"width": 1500, "height": 1000}, accept_downloads=True, device_scale_factor=SCALE)
                u = Studio(page, base)
                try:
                    globals()[part](u, fixture)
                    assert not u.errors, u.errors
                except Exception:
                    page.screenshot(path=OUT / f"failed-{part}.png", full_page=True)
                    raise
                finally:
                    browser.close()
        finally:
            server.terminate()
            server.wait(timeout=10)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        run(sys.argv[1])
    else:
        jobs = [subprocess.Popen([sys.executable, __file__, part]) for part in PORTS]
        sys.exit(max(job.wait() for job in jobs))
