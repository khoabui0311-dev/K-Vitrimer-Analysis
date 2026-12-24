"""FS-05: state of the audit backlog P2-1 to P2-13, measured in the running app. Synthetic, isolated library.

    OUT=shots python validation/fs05_backlog_browser.py mechanical|workbook|calculated
Prints one JSON object. It records states and does not judge them, so that it can run on any build.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validation import fs02_figure_stability_browser as fs02  # noqa: E402
from validation.fs04_publication_browser import Mechanical, settle, watch  # noqa: E402

IMG = "document.querySelector('.fs-canvas img')"


def visible_part(u):
    """Share of the preview picture inside the window."""
    return u.p.evaluate("()=>{const r=%s.getBoundingClientRect();return Math.max(0,Math.min(r.bottom,innerHeight)-Math.max(r.top,0))/r.height}" % IMG)


def choice(u, label):
    return u.p.locator("label.field").filter(has_text=re.compile("^" + label)).locator("select")


def mechanical(u, fixture):
    out = {}
    watch(u)
    u.p.set_viewport_size({"width": 1366, "height": 768})
    m = Mechanical(u)
    m.open()
    m.figure("DMA", "F1", only=["Film A-1"])
    m.send()
    m.back()
    m.figure("Tensile", "T1", only=["Film A-1", "Blend B-1"])
    m.send("Add as panel (b)")
    m.back()
    m.figure("Tensile", "T4", property="tensile_strength")
    m.send("Add as panel (c)")
    settle(u)
    out["P2-7 panel tabs"] = u.p.locator(".fs-tabs button").all_inner_texts()
    first = u.design()["design"]
    u.f("Curve color").fill("#cc0000")
    u.b("Undo").click()
    out["P2-1 undo restores the exact design"] = u.design()["design"] == first
    # Press on the first curve and on the first axis of panel (b).
    settle(u)
    box, g = u.p.locator(".fs-canvas img").bounding_box(), u.geometry[1]["box"]
    u.p.mouse.click(box["x"] + (g[0] + g[2]) / 2 * box["width"], box["y"] + (g[3] + .03) * box["height"])
    u.p.wait_for_timeout(200)
    out["P2-2 click below panel (b) opens its X axis"] = u.p.locator(".fs-axis details[open] summary").all_inner_texts()
    out["P2-2 legend handle"] = u.p.get_by_role("button", name=re.compile("[Mm]ove legend")).count()
    out["P2-2 click changed the design"] = u.design()["design"] != first
    ratio = u.p.evaluate("()=>{const i=%s;return [i.naturalWidth,i.clientWidth]}" % IMG)
    out["P2-9 picture px per CSS px"] = round(ratio[0] / ratio[1], 2)
    # Manual range.
    u.p.locator(".fs-tabs button").first.click()
    u.p.locator(".fs-axis summary").filter(has_text="Left Y").click()
    choice(u, "Left Y range").select_option("manual")
    shown = u.p.locator(".fs-canvas img").count()
    settle(u)
    out["P2-3 preview while switching to manual"] = bool(shown)
    out["P2-3 limits filled"] = [u.f(f"Left Y {k} (MPa)").input_value() for k in ("minimum", "maximum")]
    u.f("Left Y maximum (MPa)").fill("9000")
    settle(u)
    choice(u, "Left Y range").select_option("auto")
    settle(u)
    drawn = [u.geometry[0]["y1"][k] for k in ("min", "max")]
    choice(u, "Left Y range").select_option("manual")
    settle(u)
    out["P2-3 second switch keeps the current view"] = [drawn, [u.geometry[0]["y1"][k] for k in ("min", "max")]]
    # Sticky preview.
    last = u.p.locator(".fs-axis summary").filter(has_text="Right Y")
    (last if last.count() else u.p.locator(".fs-source summary")).first.scroll_into_view_if_needed()
    u.p.locator(".fs-source summary").scroll_into_view_if_needed()
    out["P2-4 share of the preview visible at the last control"] = round(visible_part(u), 2)
    out["P2-6 legend positions"] = u.p.get_by_label("Legend position").first.locator("option").all_inner_texts() if u.p.get_by_label("Legend position").count() else []
    out["P2-6 shared legend control"] = u.p.get_by_label(re.compile("[Ss]hared legend|[Ff]igure legend")).count()
    out["P2-10 marker spacing control"] = u.p.get_by_label(re.compile("[Mm]arker spacing")).count()
    out["P2-12 caption"] = u.p.locator(".fs-caption p").all_inner_texts()
    # Saving.
    u.saving(u.p.get_by_role("button", name=re.compile("^Save (new figure|as new figure|copy)")).first)
    u.p.wait_for_timeout(300)
    out["P2-5 actions after saving"] = [n for n in ("Save changes", "Rename", "Delete") if u.p.get_by_role("button", name=re.compile("^" + n)).count()]
    u.f("Export format").select_option("svg")
    text = u.p.locator(".fs-artwork").inner_text() if u.p.locator(".fs-artwork").count() else ""
    out["P2-13 thinned lines stated"] = "thin" in text.lower()
    out["P2-13 SVG fonts stated"] = "font" in text.lower() and "embed" in text.lower()
    u.shot("backlog-mechanical")
    return out


def workbook(u, fixture):
    out = {}
    u.p.goto(u.base)
    u.b("Workbook").click()
    u.dma("DMA-A")
    graph = u.p.locator(".th-work .js-plotly-plot")
    graph.evaluate("g=>window.Plotly?window.Plotly.relayout(g,{'xaxis.range':[60,120]}):null")
    u.send()
    u.ready()
    out["P2-8 offers the zoomed range"] = u.p.get_by_role("button", name=re.compile("zoom|current view", re.I)).count()
    # P2-11: an altered request.
    draft = u.design()["design"]
    draft["panels"][0]["snapshot"]["traces"][0]["y"][3] *= 1.5
    reply = u.p.evaluate("""async d=>{const r=await fetch('/api/figure-compositions/export?fmt=svg',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify(d)});return [r.status,r.headers.get('X-VitriFit-Notices')]}""", draft)
    out["P2-11 export of altered coordinates"] = reply
    return out


def calculated(u, fixture):
    out = {}
    u.p.goto(u.base)
    u.b("Figure Studio").first.click()
    u.b("Multi-panel Studio").click()
    u.p.get_by_label("Figure project name").wait_for()
    u.p.get_by_role("button", name="Remove").nth(1).click()
    u.p.locator(".composer-source input").first.check()
    u.b("Preview composition").click()
    u.p.get_by_alt_text("Rendered multi-panel figure preview").wait_for()
    out["P2-1 undo in the calculated editor"] = u.b("Undo").count()
    out["P2-2 direct editing of calculated panels"] = u.p.locator(".fs-layer").count()
    out["calculated preview shows server notices"] = u.p.locator(".saved-figure-preview [role=status]").count()
    u.p.screenshot(path=fs02.OUT / "backlog-calculated.png", full_page=True)
    return out


def seed_fits(folder, seed=fs02.seed):
    """The FS-02 library plus saved relaxation fits of two materials at three temperatures."""
    import numpy as np

    from vitrifit2.persistence import VitriFitStore
    from vitrifit2.science import fit_saved_curve
    result, store = seed(folder), VitriFitStore(folder)
    project = store.create_project("Relaxation")
    for name, slow in (("Material A", 1.), ("Material B", 1.5)):
        t = np.geomspace(.02, 300, 160)
        curves = store.import_experiment(store.create_sample(project, name), name + ".csv", name.encode(), [
            {"source_curve_id": str(i), "temperature_c": c, "time_s": t.tolist(), "modulus_mpa": (slow * np.exp(-t / (tau * slow))).tolist()}
            for i, (c, tau) in enumerate([(100, 45), (120, 15), (140, 5)])])["curve_ids"]
        for c in curves:
            fit_saved_curve(store, c, "Maxwell")
    return result


fs02.seed = seed_fits  # adds saved relaxation fits


def part(work):
    def run(u, fixture):
        result = work(u, fixture)
        (fs02.OUT / f"backlog-{work.__name__}.json").write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(result, indent=1, ensure_ascii=False), flush=True)
    return run


for name, work, port in (("mechanical", mechanical, 5173), ("workbook", workbook, 8000), ("calculated", calculated, 8000)):
    setattr(fs02, name, part(work))
    fs02.PORTS[name] = port

if __name__ == "__main__":
    fs02.run(sys.argv[1])
