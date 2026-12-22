import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from drive import app, EX
OUT, SH = Path(sys.argv[1]), Path(sys.argv[2]); R = []


def note(k, v):
    R.append([k, v]); print(k, "→", v, flush=True)


with app(5173, scale=2) as u:
    p = u.p
    p.goto(u.base); u.b("Workbook").click()
    u.sheet(EX/"dma_temperature_sweep.csv", ["Temperature", "Storage modulus", "Loss modulus", "Loss factor"])
    u.l("Plot role column B").select_option("y"); u.l("Plot role column C").select_option(""); u.l("Plot role column D").select_option("y2")
    u.b("Send to Figure Studio").click(); u.ready(); d0 = u.design()

    # direct manipulation of the rendered figure
    im = p.locator(".fs-preview img"); im.scroll_into_view_if_needed(); bx = im.bounding_box()
    at = lambda fx, fy: (bx["x"]+bx["width"]*fx, bx["y"]+bx["height"]*fy)
    note("tab order reaches the preview image", p.evaluate("()=>document.querySelector('.fs-preview img').tabIndex"))
    n = len(u.posts)
    for name, xy in dict(y_label=(.02, .5), x_label=(.5, .97), curve=(.3, .15), legend=(.75, .12)).items():
        p.mouse.click(*at(*xy)); p.mouse.dblclick(*at(*xy)); p.mouse.click(*at(*xy), button="right"); p.keyboard.press("Escape")
    p.mouse.move(*at(.75, .12)); p.mouse.down(); p.mouse.move(*at(.4, .5), steps=8); p.mouse.up()
    p.mouse.move(*at(.5, .5)); p.mouse.wheel(0, -300); p.wait_for_timeout(500)
    note("click/double-click/right-click/drag/wheel on the figure: edits sent", len(u.posts)-n)
    note("design unchanged by those gestures", u.design() == d0)

    # edit → rendered latency
    p.evaluate("window.scrollTo(0,0)"); lat = []
    for c in ("#aa0000", "#00aa00", "#0000aa"):
        t = time.time(); u.l("Curve color").fill(c); p.wait_for_function("()=>document.querySelector('.fs-preview img')?.style.opacity!='1'"); u.ready(); lat.append(round(time.time()-t, 2))
    note("seconds from colour change to new preview", lat)

    # undo
    p.keyboard.press("Escape"); p.locator("h3", has_text="Curves").click(); p.keyboard.press("Control+z"); p.wait_for_timeout(500)
    note("Ctrl+Z restores previous colour", u.l("Curve color").input_value() != "#0000aa")
    note("Undo control present", u.p.get_by_role("button", name="Undo").count())

    # switching a range to Manual
    p.get_by_text("Left Y · MPa · range and ticks").click()
    u.f("Left Y range").select_option("manual"); p.locator(".fs-preview p.warning").wait_for()
    note("Auto→Manual: preview replaced by", p.locator(".fs-preview p.warning").inner_text())
    p.evaluate("window.scrollTo(0,0)"); u.shot(SH/"raw_manual_range.png", False)
    u.f("Left Y minimum (MPa)").fill("1"); u.f("Left Y maximum (MPa)").fill("3000"); u.ready()
    # incompatible: log with zero limit
    u.f("Left Y minimum (MPa)").fill("0"); u.l("Left Y logarithmic").check(); p.locator(".fs-preview p.warning").wait_for()
    note("Log with minimum 0", p.locator(".fs-preview p.warning").inner_text())
    u.f("Left Y range").select_option("auto"); u.ready()

    # legend placement choices, annotation tools
    note("legend positions", u.l("Legend position").locator("option").all_inner_texts())
    note("annotation / text / arrow controls", p.locator(".fs-composer").get_by_text("nnotat").count()+p.locator(".fs-composer").get_by_role("button", name="Text").count())
    note("fonts offered", (p.locator(".fs-type summary").click(), u.l("Font").locator("option").all_inner_texts())[1])
    u.l("Left Y title").fill("$E'$ (10^3 MPa), T_g"); u.ready()
    from xml.etree import ElementTree
    note("sub/superscript markup in titles", [t for t in ElementTree.parse(u.export("svg", OUT/"tmp.svg")).getroot().itertext() if "E'" in t]); (OUT/"tmp.svg").unlink()
    u.l("Left Y title").fill("Storage modulus")

    # laptop viewport: can the user see the preview while editing the lowest control?
    p.set_viewport_size(dict(width=1366, height=768)); p.evaluate("window.scrollTo(0,0)"); p.wait_for_timeout(300)
    y = p.evaluate("()=>{const r=s=>{const b=document.querySelector(s).getBoundingClientRect();return [Math.round(b.top),Math.round(b.bottom)]};return {preview:r('.fs-preview'),inspector:r('.fs-inspector'),export:r('.fs-export')}}")
    note("1366×768, page top: vertical extents (px)", y); u.shot(SH/"raw_laptop.png", False)
    p.get_by_text("Right Y · 1 · range and ticks").click(); u.f("Right Y tick spacing (1)").scroll_into_view_if_needed(); p.wait_for_timeout(200)
    y = p.evaluate("()=>{const b=document.querySelector('.fs-preview').getBoundingClientRect();return Math.round(100*Math.max(0,Math.min(innerHeight,b.bottom)-Math.max(0,b.top))/b.height)}")
    note("% of preview visible while editing right-axis ticks", y); u.shot(SH/"raw_laptop_scrolled.png", False)
    p.set_viewport_size(dict(width=1500, height=1000))

    # loss of a draft
    dialogs = []; p.on("dialog", lambda d: (dialogs.append(d.message), d.accept()))
    u.l("Figure name").fill("My edited draft"); u.l("Curve color").fill("#123456"); u.ready()
    u.b("Save new figure").click(); p.locator(".fs-status").first.wait_for(); u.ready()
    u.l("Curve color").fill("#654321"); u.ready(); u.b("Save new figure").click(); p.wait_for_timeout(900)
    note("saved entries after saving the same figure twice", u.l("Reopen composition").locator("option").all_inner_texts()[1:])
    note("rename/delete/overwrite saved figure controls", sum(p.locator(".fs-composer").get_by_role("button", name=n).count() for n in ("Delete", "Rename", "Update", "Overwrite")))
    u.l("Curve color").fill("#ff00ff"); u.ready()
    ids = u.l("Reopen composition").locator("option").evaluate_all("o=>o.map(x=>x.value)")
    u.l("Reopen composition").select_option(ids[2]); p.wait_for_timeout(900); u.ready()
    note("Reopen over unsaved edits: confirmation shown", list(dialogs)); note("unsaved colour after reopen", u.l("Curve color").input_value())
    u.l("Curve color").fill("#ff00ff"); u.ready()
    u.b("← Back to source").click(); u.b("Send to Figure Studio").click(); u.b("Start new figure").click(); u.ready()
    note("Start new figure over unsaved edits: confirmation shown", list(dialogs)); note("colour after start new", u.l("Curve color").input_value())
    u.l("Curve color").fill("#ff00ff"); u.ready(); p.reload(); p.wait_for_timeout(1200)
    note("Reload with unsaved draft: prompts", list(dialogs)); note("composer draft after reload", p.locator(".fs-composer").count())
    note("page errors", u.errors)
(OUT/"cp3_observations.json").write_text(json.dumps(R, indent=1, ensure_ascii=False))
