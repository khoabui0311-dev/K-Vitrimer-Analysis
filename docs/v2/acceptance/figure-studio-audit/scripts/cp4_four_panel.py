"""Four panels through the real UI. All input is SIMULATED (repository fixtures and vitrifit_dma.synthetic)."""
import hashlib, json, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from drive import app, EX
from validation.fs01_figure_browser import seed
from vitrifit_dma import synthetic
OUT, SH, FG = map(Path, sys.argv[1:4]); R = []


def note(k, v): R.append([k, v]); print(k, "→", v, flush=True)


tmp = Path(tempfile.mkdtemp()); d = synthetic.tensile(e_mpa=900, yield_mpa=32, hardening_mpa=9, strain_break=1.2, step=.004)
n = d["break_index"]+1
(tmp/"tensile_simulated.csv").write_text("Strain,Stress\n%,MPa\n"+"\n".join(f"{100*a:.6g},{b:.6g}" for a, b in zip(d["strain"][:n], d["stress_mpa"][:n])))
with app(5173, scale=2, seed=seed) as u:
    p = u.p; project, sample, series = u.fixture
    p.goto(u.base); u.b("Workbook").click(); u.b("Library").click(); u.l("Library project").select_option(project); u.l("Library sample").select_option(sample); u.b("Library").click()
    u.b("Stress relaxation").click(); u.l("Saved kinetics").select_option(series["id"]); p.get_by_text("Reopened the saved regression").wait_for()
    p.locator(".sr-title nav button").nth(1).click(); u.l("Curve display").select_option("ratio"); u.b("Send to Figure Studio").click(); u.l("X logarithmic").check(); u.ready()
    u.l("Journal size").select_option(label="Double column"); u.ready(); before = u.design()["style"]
    u.b("← Back to source").click(); u.b("← Back to workbook").click()
    u.sheet(EX/"th01/DMA-A.csv", ["Temperature", "Storage modulus", "Loss modulus", "Loss factor"])
    u.b("DMA").click(); p.get_by_label("Show E′ on a separate axis").check(); p.locator(".th-work .y2tick").first.wait_for(); u.region(30, 155)
    with p.expect_response(lambda r: r.url.endswith("/thermal/analyze")): u.b("Analyze").click()
    u.b("Send to Figure Studio").click(); u.b("Add as panel (b)").click(); u.ready(); after = u.design()["style"]
    note("size before adding a panel", [before["pub_preset"], before["pub_w"], before["pub_h"]]); note("size after adding a panel", [after["pub_preset"], after["pub_w"], after["pub_h"]])
    u.b("Move earlier").click(); u.ready()
    u.b("← Back to source").click(); u.b("← Back to workbook").click()
    u.sheet(tmp/"tensile_simulated.csv", ["Strain", "Stress"]); u.b("Send to Figure Studio").click(); u.b("Add as panel (c)").click(); u.ready()
    u.b("← Back to source").click(); u.sheet(EX/"th01/DSC-Melt.csv", ["Temperature", "Mass-normalized heat flow"])
    u.b("DSC").click(); p.get_by_label("Thermal method", exact=True).select_option("melting"); p.locator(".th-readout").wait_for(); u.region(65, 135)
    p.get_by_label("Endotherm", exact=True).select_option("endo-up"); p.get_by_label("Use straight baseline").check()
    with p.expect_response(lambda r: r.url.endswith("/thermal/analyze")): u.b("Analyze").click()
    u.b("Send to Figure Studio").click(); u.b("Add as panel (d)").click(); u.ready()
    note("panels", [x["snapshot"]["kind"] for x in u.design()["panels"]])
    u.l("Figure name").fill("SIMULATED four-panel figure"); u.l("Journal size").select_option(label="Double column"); p.wait_for_timeout(900)
    e = p.locator(".fs-preview p.warning"); note("170×140 mm with defaults", e.inner_text() if e.count() else "rendered")
    # independent styles, one panel only
    p.locator(".fs-tabs button").nth(2).click(); u.l("Marker style").select_option("none"); u.l("Curve color").fill("#8a3ffc"); u.l("Line width").fill("1.6")
    u.l("Curve label").fill("Simulated film"); u.l("Legend position").select_option("lower right"); u.ready()
    note("line widths per panel (first curve)", [x["snapshot"]["traces"][0]["width"] for x in u.design()["panels"]])
    note("shared legend control", p.locator(".fs-composer").get_by_text("hared legend").count())
    p.evaluate("window.scrollTo(0,0)"); u.shot(SH/"raw_four_panel.png")
    for f in ("svg", "pdf", "png", "tiff"): u.export(f, FG/("simulated_four_panel."+f))
    dz = u.design(); (OUT/"four_panel_design.json").write_text(json.dumps(dz))
    with p.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/api/figure-compositions")) as c: u.b("Save new figure").click()
    sv = c.value.json(); note("saved", c.value.status)
    note("saved design equals draft", sv["design"]["panels"] and [a["snapshot"] for a in sv["design"]["panels"]] == [a["snapshot"] for a in dz["panels"]])
    # reload with an empty workbook: saved figure still reopens?
    p.on("dialog", lambda q: q.accept()); p.goto(u.base); u.b("Figure Studio").first.click(); u.b("Multi-panel Studio").click()
    s = p.locator("select").filter(has=p.locator(f"option[value='{sv['id']}']")).first; s.select_option(sv["id"]); u.ready()
    note("reopened design identical", u.design() == sv["design"])
    f2 = u.export("png", tmp/"again.png"); note("reopened PNG identical bytes", hashlib.sha256(f2.read_bytes()).hexdigest() == hashlib.sha256((FG/"simulated_four_panel.png").read_bytes()).hexdigest())
    # tensile studio: is there a route into the composer?
    p.goto(u.base); u.b("DMA & Tensile").click(); fr = p.frame_locator('iframe[title="DMA and Tensile Studio"]'); fr.get_by_role("button", name="Load synthetic demo").click(); fr.locator("#topTag").wait_for()
    fr.get_by_role("tab", name="Figure", exact=True).click(); fr.get_by_alt_text("Figure preview").wait_for()
    note("DMA & Tensile Studio: 'Send to Figure Studio' buttons", fr.get_by_role("button", name="Figure Studio").count()+u.b("Send to Figure Studio").count()); u.shot(SH/"raw_mechanical_figure.png", False)
    note("page errors", u.errors)
(OUT/"cp4_observations.json").write_text(json.dumps(R, indent=1, ensure_ascii=False))
