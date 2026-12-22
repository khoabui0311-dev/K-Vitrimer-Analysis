import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from drive import app, EX
OUT, SH = Path(sys.argv[1]), Path(sys.argv[2]); R = []


def note(k, v): R.append([k, v]); print(k, "→", v, flush=True)


Q = ["Temperature", "Storage modulus", "Loss modulus", "Loss factor"]
with app(8000) as u:
    p = u.p; p.goto(u.base); u.b("Workbook").click()
    u.sheet(EX/"th01/DMA-A.csv", Q)
    u.b("DMA").click(); p.locator(".th-readout").wait_for(); u.region(35, 150); p.wait_for_timeout(300)
    a = u.readout(); n = len(u.posts)
    g = p.locator(".th-work .js-plotly-plot"); g.hover(); p.locator(".th-work .modebar-btn[data-title='Zoom']").click()
    u.region(60, 110, False); p.wait_for_timeout(500)
    note("zoomed x range", [round(v, 1) for v in g.evaluate("g=>g._fullLayout.xaxis.range")])
    note("selection before zoom", a); note("selection after zoom", u.readout()); note("analysis requests caused by zoom", len(u.posts)-n)
    with p.expect_response(lambda r: r.url.endswith("/thermal/analyze")) as c: u.b("Analyze").click()
    m = c.value.json()["metrics"]; note("peak after zoomed analysis (known 85 °C, 0.635)", [x["value"] for x in m])
    u.b("Send to Figure Studio").click(); u.ready(); d = u.design()["panels"][0]["snapshot"]
    note("zoom carried into the figure", d["axes"]["x"]["rangeMode"]); note("points transferred (35–150 °C = 116)", len(d["traces"][0]["x"]))
    # second, different file: overlay on the same panel
    u.b("← Back to source").click(); u.b("← Back to workbook").click(); u.sheet(EX/"th01/DMA-B.csv", Q)
    u.b("DMA").click(); p.locator(".th-readout").wait_for(); u.region(35, 150)
    with p.expect_response(lambda r: r.url.endswith("/thermal/analyze")) as c: u.b("Analyze").click()
    note("B peak (known 95 °C, 0.635)", [x["value"] for x in c.value.json()["metrics"]])
    u.b("Send to Figure Studio").click()
    ov = p.get_by_role("button", name="Overlay on (a)"); note("overlay offered", ov.count())
    ov.click(); u.ready(); t = u.design()["panels"][0]["snapshot"]["traces"]
    note("overlay: legend label / colour / source", [[x["label"], x["color"], x["pin"].get("title")] for x in t if x["inLegend"]])
    p.evaluate("window.scrollTo(0,0)"); u.shot(SH/"raw_overlay_identical.png"); u.export("png", OUT/"overlay_identical.png")
    note("page errors", u.errors)
(OUT/"cp3_zoom_overlay.json").write_text(json.dumps(R, indent=1, ensure_ascii=False))
